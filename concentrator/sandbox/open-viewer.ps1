# Bring the sandbox VS Code to the front and run, via the Command Palette (F1):
#   View: Split Editor  ->  LabVIEW Benchmark Actor: Open Benchmark Viewer
# so the viewer sits beside the read-only series-proof note. VS Code has no CLI switch to run a command.
$wsh = New-Object -ComObject WScript.Shell
$deadline = (Get-Date).AddSeconds(120)
$w = $null
while ((Get-Date) -lt $deadline) {
    $w = Get-Process Code -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -like '*series-proof.md*' } | Select-Object -First 1
    if ($w) { break }; Start-Sleep 1
}
if (-not $w) { 'WARN VS Code window with series-proof.md not found'; return }
Start-Sleep 10   # onStartupFinished: let LBA activate and its commands register
function Palette([string]$cmd) {
    [void]$wsh.AppActivate($w.Id); Start-Sleep -Milliseconds 700
    $wsh.SendKeys('{ESC}'); Start-Sleep -Milliseconds 500
    $wsh.SendKeys('{F1}'); Start-Sleep 2
    $wsh.SendKeys($cmd); Start-Sleep 2
    $wsh.SendKeys('{ENTER}'); Start-Sleep 3
}
Palette 'View: Split Editor Right'
Palette 'LabVIEW Benchmark Actor: Open Benchmark Viewer'
"VS Code pid $($w.Id): split editor + Open Benchmark Viewer sent"
