# The concentrator installer's partner choice (labview-benchmark-actor discussion #151, K1), for Windows PowerShell 5.1. It installs
# the LabVIEW Benchmark Actor VSIX pinned in sandbox-kit.json into the user's VS Code, after checking its size and SHA-256, and changes
# nothing else: the download goes into this script's folder (the installer's plug-ins folder) and is deleted at the end.
# Exit codes: 0 installed; 20 the pin file (or the test download base) is not valid; 21 no VS Code command line, so nothing was
# downloaded; 22 the download failed; 23 the size differs from the pin; 24 the SHA-256 differs from the pin (the download is deleted in
# both cases); 25 VS Code did not install the file; 26 VS Code does not list the pinned version; 27 any other error.
param(
    [Parameter(Mandatory = $true)][string]$Manifest,
    # Test only: the tests serve the release from http://127.0.0.1:<port>. The installer never passes it.
    [string]$TestDownloadBase = ''
)

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$ExtensionId = 'svelderrainruiz.labview-benchmark-actor'
$Official = 'https://github.com/'
$Attempts = 3
$MaxRedirects = 5
$script:ExitCode = 27
$script:Download = ''
$script:Why = ''
$script:CodeLines = @()
$script:CodeExit = 0

function Step([string]$Message) {
    Write-Host ('[{0}] {1}' -f (Get-Date -Format 'HH:mm:ss'), $Message)
}

function Stop-Partner([int]$Code, [string]$Message) {
    Step ('ERROR: {0}' -f $Message)
    $script:ExitCode = $Code
    throw $Message
}

function Remove-Download {
    if ($script:Download -and (Test-Path -LiteralPath $script:Download)) {
        Remove-Item -LiteralPath $script:Download -Force
        Step ('Deleted the download {0}' -f (Split-Path -Leaf $script:Download))
    }
}

function Read-Pin([string]$Path) {
    $kit = $null
    $problem = ''
    try {
        $kit = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        $problem = $_.Exception.Message
    }
    if ($problem) { Stop-Partner 20 ('Cannot read the pin file {0}: {1}' -f $Path, $problem) }
    $entries = @($kit.files | Where-Object { $_.role -ceq 'vsix' })
    if ($entries.Count -ne 1) { Stop-Partner 20 ('The pin file {0} does not hold exactly one vsix entry' -f $Path) }
    $name = $entries[0].name
    $url = $entries[0].url
    $sha = $entries[0].sha256
    $size = $entries[0].size
    if (-not ($name -is [string] -and $name -cmatch '^labview-benchmark-actor-([0-9]+\.[0-9]+\.[0-9]+)\.vsix\z')) {
        Stop-Partner 20 'The vsix entry has no name of the form labview-benchmark-actor-X.Y.Z.vsix'
    }
    $version = $Matches[1]
    $urlOk = $url -is [string]
    if ($urlOk) { $urlOk = $url.StartsWith($Official, [StringComparison]::Ordinal) -and $url.Contains('/releases/download/') }
    if ($urlOk) { $urlOk = $url.EndsWith('/' + $name, [StringComparison]::Ordinal) }
    if ($urlOk) {
        foreach ($c in $url.ToCharArray()) {
            if ([int]$c -lt 33 -or [int]$c -gt 126) { $urlOk = $false }
        }
    }
    if (-not $urlOk) { Stop-Partner 20 'The vsix entry has no official GitHub release URL that ends in its name' }
    if (-not ($sha -is [string] -and $sha -cmatch '^[0-9a-f]{64}\z')) {
        Stop-Partner 20 'The vsix entry has no SHA-256 of 64 lowercase hex digits'
    }
    if (-not (($size -is [int] -or $size -is [long]) -and $size -gt 0)) { Stop-Partner 20 'The vsix entry has no size above 0' }
    return @{ Name = $name; Url = $url; Sha256 = $sha; Size = [long]$size; Version = $version }
}

function Find-Code {
    $places = @()
    if ($env:LOCALAPPDATA) { $places += [IO.Path]::Combine($env:LOCALAPPDATA, 'Programs', 'Microsoft VS Code', 'bin', 'code.cmd') }
    # The 32-bit installer starts the 32-bit PowerShell, whose ProgramFiles is the x86 folder; ProgramW6432 is the 64-bit one.
    foreach ($root in @($env:ProgramW6432, $env:ProgramFiles)) {
        if ($root) { $places += [IO.Path]::Combine($root, 'Microsoft VS Code', 'bin', 'code.cmd') }
    }
    foreach ($place in $places) {
        if (Test-Path -LiteralPath $place -PathType Leaf) { return $place }
    }
    $onPath = Get-Command -Name 'code.cmd' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($onPath) { return $onPath.Path }
    return ''
}

# Streams one response into $Dest and stops reading past the pinned size: 'ok', 'toolong' or 'transient'.
function Save-Body($Response, [string]$Dest, [long]$Size) {
    $source = $null
    $sink = $null
    try {
        $source = $Response.GetResponseStream()
        $sink = [IO.File]::Create($Dest)
        $buffer = New-Object byte[] 65536
        $total = [long]0
        while ($true) {
            $read = $source.Read($buffer, 0, $buffer.Length)
            if ($read -le 0) { break }
            $total += $read
            if ($total -gt $Size) {
                Step ('The server sent more than the pinned {0} bytes; reading stopped' -f $Size)
                return 'toolong'
            }
            $sink.Write($buffer, 0, $read)
        }
        return 'ok'
    } catch {
        $script:Why = $_.Exception.Message
        return 'transient'
    } finally {
        if ($sink) { $sink.Close() }
        if ($source) { $source.Close() }
    }
}

# One attempt from the pinned URL: 'ok', 'toolong', 'transient' (worth another attempt) or 'permanent'. Redirects are followed here,
# not by .NET, so a hop away from https is refused before it is requested.
function Get-Once([string]$Url, [string]$Dest, [long]$Size, [string]$Base) {
    $current = $Url
    for ($hop = 0; $hop -le $MaxRedirects; $hop++) {
        $response = $null
        try {
            $request = [Net.WebRequest]::Create($current)
            $request.AllowAutoRedirect = $false
            $request.Timeout = 60000
            $request.ReadWriteTimeout = 60000
            $request.UserAgent = 'ecosystem-concentrator-partner-choice'
            $response = $request.GetResponse()
        } catch {
            $e = $_.Exception
            while ($e -and -not ($e -is [Net.WebException])) { $e = $e.InnerException }
            if (-not $e) {
                $script:Why = $_.Exception.Message
                return 'permanent'
            }
            if (-not $e.Response) {
                $script:Why = $e.Message
                if ($e.Status -eq [Net.WebExceptionStatus]::TrustFailure) { return 'permanent' }
                return 'transient'
            }
            $response = $e.Response
        }
        try {
            $status = [int]$response.StatusCode
            if (@(301, 302, 303, 307, 308) -contains $status) {
                $location = $response.Headers['Location']
                $next = $null
                if ($location) {
                    try { $next = [Uri]::new([Uri]$current, $location) } catch { $next = $null }
                }
                $allowed = $false
                if ($next -and $next.Scheme -ceq 'https') { $allowed = $true }
                if ($next -and $Base -and $next.AbsoluteUri.StartsWith($Base + '/', [StringComparison]::Ordinal)) { $allowed = $true }
                if (-not $allowed) {
                    $script:Why = 'HTTP {0} redirects away from https; the redirect was refused' -f $status
                    return 'permanent'
                }
                Step ('HTTP {0}: redirected to {1}' -f $status, $next.Host)
                $current = $next.AbsoluteUri
                continue
            }
            if ($status -ne 200) {
                $script:Why = 'HTTP {0}' -f $status
                $transient = (@(408, 425, 429, 618) -contains $status) -or ($status -ge 500 -and $status -le 599)
                if ("$($response.StatusDescription)" -match 'jwt:expired') { $transient = $true }
                if ($transient) { return 'transient' }
                return 'permanent'
            }
            return (Save-Body $response $Dest $Size)
        } finally {
            $response.Close()
        }
    }
    $script:Why = 'more than {0} redirects' -f $MaxRedirects
    return 'permanent'
}

function Invoke-Code([string]$Cli, [string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'
    try {
        $script:CodeLines = @(& $Cli @Arguments 2>&1 | ForEach-Object { "$_" })
        $script:CodeExit = $LASTEXITCODE
    } catch {
        $script:CodeLines = @($_.Exception.Message)
        $script:CodeExit = -1
    }
}

function Invoke-Partner {
    $base = ''
    if ($TestDownloadBase) {
        if ($TestDownloadBase -cnotmatch '^http://127\.0\.0\.1:[0-9]+/?\z') {
            Stop-Partner 20 'TestDownloadBase must be http://127.0.0.1:<port>'
        }
        $base = $TestDownloadBase.TrimEnd('/')
    }
    $pin = Read-Pin $Manifest
    Step ('Pinned: {0}, {1} bytes, SHA-256 {2}' -f $pin.Name, $pin.Size, $pin.Sha256)
    $cli = Find-Code
    if (-not $cli) {
        $where = '%LOCALAPPDATA%\Programs\Microsoft VS Code\bin, in %ProgramFiles%\Microsoft VS Code\bin or on PATH'
        $what = 'Install VS Code, then run this installer again. Nothing was downloaded.'
        Stop-Partner 21 ('VS Code was not found: there is no code.cmd in {0}. {1}' -f $where, $what)
    }
    Step ('VS Code command line: {0}' -f $cli)
    $url = $pin.Url
    if ($base) { $url = $base + '/' + $pin.Url.Substring($Official.Length) }
    $script:Download = Join-Path $PSScriptRoot $pin.Name
    $outcome = ''
    for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
        Step ('Downloading {0} (attempt {1} of {2})' -f $url, $attempt, $Attempts)
        $outcome = Get-Once $url $script:Download $pin.Size $base
        if ($outcome -eq 'ok' -or $outcome -eq 'toolong') { break }
        Remove-Download
        if ($outcome -eq 'permanent' -or $attempt -eq $Attempts) { Stop-Partner 22 ('The download failed: {0}' -f $script:Why) }
        Step ('{0}; trying again in {1} s' -f $script:Why, $attempt)
        Start-Sleep -Seconds $attempt
    }
    $length = (Get-Item -LiteralPath $script:Download).Length
    if ($outcome -eq 'toolong' -or $length -ne $pin.Size) {
        Remove-Download
        Stop-Partner 23 ('The download does not have the pinned size of {0} bytes; it was deleted, not installed' -f $pin.Size)
    }
    $hash = (Get-FileHash -LiteralPath $script:Download -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($hash -cne $pin.Sha256) {
        Remove-Download
        Stop-Partner 24 ('The download has the SHA-256 {0}, not the pinned one; it was deleted, not installed' -f $hash)
    }
    Step 'The size and SHA-256 match the pin. Installing it into VS Code'
    Invoke-Code $cli @('--install-extension', $script:Download, '--force')
    foreach ($line in $script:CodeLines) {
        if ($line.Trim()) { Step ('code: {0}' -f $line.Trim()) }
    }
    if ($script:CodeExit -ne 0) { Stop-Partner 25 ('VS Code did not install the extension (code.cmd exit code {0})' -f $script:CodeExit) }
    $want = '{0}@{1}' -f $ExtensionId, $pin.Version
    Invoke-Code $cli @('--list-extensions', '--show-versions')
    $listed = @($script:CodeLines | ForEach-Object { $_.Trim() })
    if ($script:CodeExit -ne 0 -or $listed -notcontains $want) { Stop-Partner 26 ('VS Code does not list {0}' -f $want) }
    Step ('VS Code lists {0}. Reload VS Code to use it.' -f $want)
}

try {
    Invoke-Partner
    $script:ExitCode = 0
} catch {
    if ($script:ExitCode -eq 27) { Step ('ERROR: {0}' -f $_.Exception.Message) }
} finally {
    try { Remove-Download } catch { Step ('Could not delete the download: {0}' -f $_.Exception.Message) }
}
exit $script:ExitCode
