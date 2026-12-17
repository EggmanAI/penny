# Starts Penny in the background at sign-in. Remove with: autostart.ps1 -Off
param([switch]$Off)
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Penny.lnk'
if ($Off) { Remove-Item $link -ErrorAction SilentlyContinue; 'Penny no longer starts with Windows.'; return }
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = "$PSScriptRoot\.venv\Scripts\pythonw.exe"
$s.Arguments = "`"$PSScriptRoot\app\penny_app.pyw`" --background"
$s.WorkingDirectory = $PSScriptRoot
$s.IconLocation = "$PSScriptRoot\app\penny.ico,0"
$s.Save()
Start-Process $link
"Penny starts with Windows: $link"
