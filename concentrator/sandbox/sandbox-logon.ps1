# Windows Sandbox logon script for the Benchmark Actor persona (ecosystem-control#498); runs as WDAGUtilityAccount.
# The LogonCommand has already opened the workstation's Open WebUI in Edge. C:\kit, C:\Tools\VSCode and C:\Tools\node are mapped
# read-only; C:\exchange is the only read-write host folder and receives just the heartbeat, the IPv4, the sshd host public key
# and this log. Nothing here names a host: the laptop passes the Ollama URL over SSH.
$ErrorActionPreference = 'Continue'
$Kit = 'C:\kit'; $Code = 'C:\Tools\VSCode'; $Node = 'C:\Tools\node'; $Ex = 'C:\exchange'
$Local = 'C:\lba'; $ExtDir = "$Local\extensions"; $DataDir = "$Local\user-data"; $Bin = "$Local\bin"

# The heartbeat tells the laptop that this sandbox is the one its entry started; it runs for the life of the sandbox.
$beat = "`$n = 0; while (`$true) { `$n++; Set-Content -Encoding ASCII -Path '$Ex\heartbeat.txt' -Value `$n; Start-Sleep 5 }"
Start-Process powershell.exe -WindowStyle Hidden -ArgumentList '-NoProfile', '-NonInteractive', '-Command', $beat

Start-Transcript -Path "$Ex\logon.log" -Force | Out-Null
function Step($m) { Write-Output ("[{0}] {1}" -f (Get-Date -Format HH:mm:ss), $m) }
function Fail($m) { Step "ERROR: $m"; Stop-Transcript | Out-Null; exit 1 }

# The laptop verified the kit before it wrote the .wsb; check it again against the same pins before using any of it.
$Pins = (Get-Content "$Kit\sandbox-kit.json" -Raw | ConvertFrom-Json).files
$File = @{}
foreach ($f in $Pins) {
    $p = Join-Path $Kit $f.name
    if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { Fail "kit file $($f.name) is missing" }
    if ((Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash -ne $f.sha256.ToUpperInvariant()) { Fail "kit file $($f.name) does not match its pin" }
    $File[$f.role] = $p
}
Step 'kit: every file matches its pin'

# lbabus backs get_host_capabilities; the bridge and the extension find it through LBA_LBABUS_PATH.
New-Item -ItemType Directory -Force $Bin | Out-Null
Copy-Item -LiteralPath $File['lbabus'] "$Bin\lbabus.exe" -Force
$env:LBA_LBABUS_PATH = "$Bin\lbabus.exe"; $env:PATH = "$Bin;$env:PATH"
Step "lbabus: $(Split-Path $File['lbabus'] -Leaf) staged as $Bin\lbabus.exe"

# (b) sandbox-local VS Code profile + LBA from the kit VSIX, then open the Benchmark Viewer
Step "b: install $(Split-Path $File['vsix'] -Leaf)"
New-Item -ItemType Directory -Force "$DataDir\User" | Out-Null
@'
{
  "workbench.startupEditor": "none",
  "security.workspace.trust.enabled": false,
  "update.mode": "none",
  "extensions.autoUpdate": false,
  "extensions.autoCheckUpdates": false,
  "telemetry.telemetryLevel": "off",
  "workbench.tips.enabled": false,
  "workbench.welcomePage.experimentalOnboarding": false,
  "workbench.welcomePage.walkthroughs.openOnInstall": false,
  "chat.disableAIFeatures": true,
  "files.readonlyInclude": { "**/series-proof.md": true }
}
'@ | Set-Content -Encoding UTF8 "$DataDir\User\settings.json"
& "$Code\bin\code.cmd" --extensions-dir $ExtDir --user-data-dir $DataDir --install-extension $File['vsix'] --force 2>&1 | ForEach-Object { Step "  $_" }
& "$Code\bin\code.cmd" --extensions-dir $ExtDir --user-data-dir $DataDir --list-extensions --show-versions 2>&1 | ForEach-Object { Step "  installed: $_" }
# The viewer renders media/mprr-series.json but prints no hash: show the hash of that exact file (and the direct
# get_benchmark_series seriesHash) in a note opened next to the viewer.
$ExtPath = (Get-ChildItem $ExtDir -Directory -Filter 'svelderrainruiz.labview-benchmark-actor-*' | Select-Object -First 1).FullName
if (-not $ExtPath) { Fail 'the LBA extension did not install' }
$probe = & "$Node\node.exe" "$Kit\series-probe.js" $ExtPath 2>&1 | Out-String
Step "b: series probe $($probe.Trim())"
$pj = $probe | ConvertFrom-Json
@"
# Benchmark Viewer series proof (sandbox)

Viewer source : $ExtPath\media\mprr-series.json ($($pj.direct.points) points)
Viewer source seriesHash (sha256 of the rendered series): $($pj.viewerSourceSha256)
Direct MCP get_benchmark_series seriesHash              : $($pj.direct.seriesHash)
Match: $($pj.match)
"@ | Set-Content -Encoding UTF8 "$Local\series-proof.md"
Step 'b: launch VS Code'
Start-Process "$Code\Code.exe" -ArgumentList "--extensions-dir `"$ExtDir`"", "--user-data-dir `"$DataDir`"", '--new-window', '--skip-welcome', '--skip-release-notes', '--disable-workspace-trust', "`"$Local\series-proof.md`""
& "$Kit\open-viewer.ps1" | ForEach-Object { Step "b: $_" }

# (c) sshd on 22, key-only, for the sandbox admin account
Step 'c: sshd'
$Sshd = 'C:\Windows\System32\OpenSSH\sshd.exe'
if (-not (Test-Path $Sshd)) {
    # The sandbox image has no OpenSSH server: install the pinned Win32-OpenSSH zip from the kit.
    $Inst = 'C:\Program Files\OpenSSH'
    Expand-Archive -LiteralPath $File['openssh'] -DestinationPath "$Local\openssh" -Force
    Copy-Item "$Local\openssh\OpenSSH-Win64" $Inst -Recurse -Force
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Inst\install-sshd.ps1" 2>&1 | ForEach-Object { Step "  $_" }
    $Sshd = "$Inst\sshd.exe"
}
$SshBin = Split-Path $Sshd
Step "  sshd binary: $Sshd"
$PD = 'C:\ProgramData\ssh'; New-Item -ItemType Directory -Force $PD | Out-Null
& "$SshBin\ssh-keygen.exe" -A 2>&1 | ForEach-Object { Step "  $_" }
Copy-Item "$Kit\authorized_key.pub" "$PD\administrators_authorized_keys" -Force
@"
Port 22
ListenAddress 0.0.0.0
HostKey __PROGRAMDATA__/ssh/ssh_host_ed25519_key
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitEmptyPasswords no
AllowUsers $env:USERNAME
AuthorizedKeysFile .ssh/authorized_keys
Match Group administrators
       AuthorizedKeysFile __PROGRAMDATA__/ssh/administrators_authorized_keys
"@ | Set-Content -Encoding ASCII "$PD\sshd_config"
foreach ($f in @("$PD\administrators_authorized_keys") + (Get-ChildItem "$PD\ssh_host_*_key").FullName) {
    # sshd rejects keys the logged-on user can still touch: SYSTEM-owned, SYSTEM + Administrators only.
    icacls $f /setowner 'SYSTEM' | Out-Null
    icacls $f /inheritance:r /grant:r 'SYSTEM:F' 'BUILTIN\Administrators:F' | Out-Null
    icacls $f /remove:g $env:USERNAME | Out-Null
}
if (-not (Get-Service sshd -ErrorAction SilentlyContinue)) {
    New-Service -Name sshd -BinaryPathName "`"$Sshd`"" -DisplayName 'OpenSSH SSH Server (sandbox)' -StartupType Manual | Out-Null
}
Start-Service sshd; Step "  sshd service: $((Get-Service sshd).Status)"
$gw = (Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object RouteMetric | Select-Object -First 1)
$ip = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $gw.ifIndex | Select-Object -First 1).IPAddress
Get-NetFirewallRule -DisplayName 'sshd-from-laptop' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName 'sshd-from-laptop' -Direction Inbound -Protocol TCP -LocalPort 22 -RemoteAddress $gw.NextHop -Action Allow -Profile Any | Out-Null
Step '  firewall: 22/tcp inbound allowed only from the host'

# (d) exchange: host key, then the IPv4 last (the laptop polls for it)
if ((Get-Service sshd -ErrorAction SilentlyContinue).Status -eq 'Running' -and (Test-Path "$PD\ssh_host_ed25519_key.pub")) {
    Get-Content "$PD\ssh_host_ed25519_key.pub" | Set-Content -Encoding ASCII "$Ex\hostkey.pub"
    $ip | Set-Content -Encoding ASCII "$Ex\ip.txt"
    Step 'd: ip written; ssh ready'
} else { Fail 'sshd is not running; the IP is not published' }
Stop-Transcript | Out-Null
