# Creates "Life Assistant" shortcuts that open the launcher window (no console):
#   - Start Menu shortcut with the global hotkey Ctrl+Alt+Z (works from any app)
#   - Desktop shortcut for clicking
# Run once after `uv sync` (safe to re-run; it overwrites its own shortcuts):
#   powershell -ExecutionPolicy Bypass -File scripts\create_shortcut.ps1
# Change the hotkey with:  ... create_shortcut.ps1 -Hotkey "CTRL+ALT+L"
#
# The shortcut runs the project's pythonw.exe with `-m lifeassist.gui` rather than the
# generated lifeassist-gui.exe: that launcher is deleted and rewritten whenever uv
# reinstalls the project, and an interrupted reinstall can leave it missing.
param([string]$Hotkey = "CTRL+ALT+Z")

$repo = Split-Path -Parent $PSScriptRoot
$target = Join-Path $repo ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $target)) { throw "Not found: $target - run 'uv sync' first." }
$shell = New-Object -ComObject WScript.Shell

function New-LifeShortcut([string]$link, [string]$key) {
    $sc = $shell.CreateShortcut($link)
    $sc.TargetPath = $target
    $sc.Arguments = "-m lifeassist.gui"
    $sc.WorkingDirectory = $repo
    $sc.Description = "Life Assistant: start Claude Code sessions for your agent team"
    $sc.Hotkey = $key
    $sc.Save()
    Write-Host "Created $link$(if ($key) { "  (hotkey $key)" })"
}

# Windows only honors a hotkey on ONE shortcut, so it lives on the Start Menu one.
New-LifeShortcut (Join-Path ([Environment]::GetFolderPath("Programs")) "Life Assistant.lnk") $Hotkey
New-LifeShortcut (Join-Path ([Environment]::GetFolderPath("Desktop")) "Life Assistant.lnk") ""
