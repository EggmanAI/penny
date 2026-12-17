# setup.ps1 - gets Penny ready on this PC. Right-click it and choose "Run with PowerShell".
# Safe to run again: it only does what is still missing. Everything stays in this folder.
#   -NoStart: do not start her at the end
param([switch]$NoStart)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Set-Location $PSScriptRoot
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Write-Step($n, $text) { Write-Host "`n  $n of 4  " -ForegroundColor Yellow -NoNewline; Write-Host $text }

try {
    Write-Host "`n  Hi, I'm Penny. Give me a few minutes to move in." -ForegroundColor Yellow
    $room = [math]::Round((Get-PSDrive $PSScriptRoot.Substring(0, 1)).Free / 1GB, 1)
    if ($room -lt 3 -and -not (Test-Path 'models\parakeet\encoder-model.int8.onnx')) {
        throw "This drive has only $room GB free. I need about 3 GB. Make some room and run me again."
    }

    Write-Step 1 'Python'
    $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
    if (-not $uv) { $uv = @("$env:USERPROFILE\.local\bin\uv.exe", "$env:LOCALAPPDATA\Microsoft\WinGet\Links\uv.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1 }
    if (-not $uv) {
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw 'Install "App Installer" from the Microsoft Store, then run me again.' }
        winget install --id astral-sh.uv --exact --silent --accept-source-agreements --accept-package-agreements | Out-Null
        $uv = "$env:LOCALAPPDATA\Microsoft\WinGet\Links\uv.exe"
        if (-not (Test-Path $uv)) { $uv = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\astral-sh.uv*" -Filter uv.exe -Recurse | Select-Object -First 1 -ExpandProperty FullName }
        if (-not $uv) { throw 'Could not install uv. Get it from https://docs.astral.sh/uv and run me again.' }
    }
    if (-not (Test-Path '.venv\Scripts\python.exe')) {
        & $uv venv --python 3.12 --quiet .venv
        if ($LASTEXITCODE) { throw 'Could not get Python 3.12.' }
    }

    Write-Step 2 'My parts'
    & $uv pip install --quiet --python .venv\Scripts\python.exe -e . -r app\penny-requirements.txt
    if ($LASTEXITCODE) { throw 'Some parts did not install. Check your internet and run me again.' }

    Write-Step 3 'My ears and my voice (about 1 GB, this takes the longest)'
    $hear = 'https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx/resolve/main'
    $talk = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1'
    $talk1 = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0'
    $files = @(
        @('parakeet\config.json', "$hear/config.json", 'eaab520009b972fb278a2ecdadb80661031aac7d14cda8b23b6a89eefe1ddd1c'),
        @('parakeet\vocab.txt', "$hear/vocab.txt", 'ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d'),
        @('parakeet\nemo128.onnx', "$hear/nemo128.onnx", '52a876971ab68a567d3654ae5790234601146ca2808381204e00fdc5b99a3c07'),
        @('parakeet\decoder_joint-model.int8.onnx', "$hear/decoder_joint-model.int8.onnx", '17de74bc12c87e81556d22d811a836cdab8ff271ea4aedb66c8122422e692804'),
        @('voices-v1.0.bin', "$talk1/voices-v1.0.bin", 'bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d'),
        @('kokoro-v1.0.onnx', "$talk/kokoro-v1.0.onnx", 'beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a'),
        @('parakeet\encoder-model.int8.onnx', "$hear/encoder-model.int8.onnx", 'cae99be49f7c3534ca5325aa268a824cea7892041683d52e2827d6797b1da93f')
    )
    New-Item -ItemType Directory -Force 'models\parakeet' | Out-Null
    foreach ($file in $files) {
        $to, $from, $hash = "models\$($file[0])", $file[1], $file[2]
        if ((Test-Path $to) -and (Get-FileHash $to).Hash -eq $hash) { continue }
        Write-Host "          $(Split-Path $to -Leaf)" -ForegroundColor DarkGray
        & curl.exe -sSL --fail --retry 4 --retry-all-errors -C - -o "$to.part" $from
        if ($LASTEXITCODE) { throw "Could not download $(Split-Path $to -Leaf). Check your internet and run me again: it goes on where it stopped." }
        if ((Get-FileHash "$to.part").Hash -ne $hash) {
            Remove-Item "$to.part"
            throw "$(Split-Path $to -Leaf) arrived damaged. Run me again."
        }
        Move-Item -Force "$to.part" $to
    }

    Write-Step 4 'My place on your desktop'
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Penny.lnk'))
    $link.TargetPath = "$PSScriptRoot\.venv\Scripts\pythonw.exe"
    $link.Arguments = "`"$PSScriptRoot\app\penny_app.pyw`""
    $link.WorkingDirectory = "$PSScriptRoot"
    $link.IconLocation = "$PSScriptRoot\app\penny.ico,0"
    $link.Description = 'Penny, the pencil who teaches'
    $link.Save()

    Write-Host "`n  Done. Say `"Hey Penny, teach me something`"." -ForegroundColor Green
    Write-Host "  To have me there whenever the PC is on: .\autostart.ps1`n"
    if (-not $NoStart) { Start-Process $link.FullName; Start-Sleep 4 }
} catch {
    Write-Host "`n  $($_.Exception.Message)`n" -ForegroundColor Red
    if ($Host.Name -eq 'ConsoleHost' -and -not $NoStart) { Read-Host '  Press Enter to close' }
    exit 1
}
