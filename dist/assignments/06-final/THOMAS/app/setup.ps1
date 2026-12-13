# THOMAS one-time setup. Run from this folder:
#   powershell -ExecutionPolicy Bypass -File setup.ps1
param([switch]$NoShortcut,         # -NoShortcut: test installs leave the desktop shortcut alone
      [switch]$Launch,             # -Launch: start THOMAS when setup is done (Install THOMAS.bat uses this)
      [switch]$NoCheck)            # -NoCheck: tests skip step 8 (it loads the brain onto the graphics card)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
# Any problem: show one plain red line (not PowerShell's code listing) and stop with exit code 1
trap { Write-Host "`nProblem: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
Set-Location $PSScriptRoot
$model = "qwen3:8b"

[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

function Step($msg) { Write-Host "`n== $msg" -ForegroundColor DarkYellow }

# Programs (pip, ollama, python) don't stop the script when they fail, so check each one: a half-finished
# install must not be marked as done.
function Assert-Ok($what) {
    if ($LASTEXITCODE -ne 0) { throw "$what didn't finish. Check your internet connection." }
}

function Need-Winget($what) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "Can't install $what automatically on this PC (the Windows 'App Installer' is missing). Install 'App Installer' from the Microsoft Store, then run this again."
    }
}

function Find-Python {
    $candidates = @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "C:\Program Files\Python312\python.exe")
    foreach ($p in $candidates) { if (Test-Path $p) { return $p } }
    return $null
}

function Find-Ollama {
    $p = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
    if (Test-Path $p) { return $p }
    $c = Get-Command ollama -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    return $null
}

Step "1/8  Python 3.12"
$python = Find-Python
if (-not $python) {
    Need-Winget "Python"
    winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements | Out-Host
    $python = Find-Python
    if (-not $python) { throw "Python install not found. Install Python 3.12 from python.org, then run this again." }
}
Write-Host "Using $python"

Step "2/8  Ollama (runs the language model on your GPU)"
$ollama = Find-Ollama
if (-not $ollama) {
    Need-Winget "Ollama"
    winget install -e --id Ollama.Ollama --silent --accept-package-agreements --accept-source-agreements | Out-Host
    $ollama = Find-Ollama
    if (-not $ollama) { throw "Ollama install not found. Install it from ollama.com, then run this again." }
}
Write-Host "Using $ollama"
try { Invoke-RestMethod http://127.0.0.1:11434/api/tags -TimeoutSec 3 | Out-Null }
catch {
    Start-Process $ollama -ArgumentList "serve" -WindowStyle Hidden
    foreach ($i in 1..20) {                 # give it up to 20 s to come up
        Start-Sleep 1
        try { Invoke-RestMethod http://127.0.0.1:11434/api/tags -TimeoutSec 2 | Out-Null; break } catch {}
    }
}

Step "3/8  Windows parts THOMAS needs (only what's missing)"
function Install-WithWinget($id, $what) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "Installing $what..."
        winget install -e --id $id --accept-package-agreements --accept-source-agreements --silent | Out-Host
    } else {
        Write-Host "  Can't install $what automatically (winget is missing). Get it from Microsoft's website." -ForegroundColor Red
    }
}
# 1) WebView2: THOMAS's window and his hidden research browser run on it (built into Windows 11)
$wvKeys = @("HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
            "HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
            "HKCU:\Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}")
$wv = $wvKeys | ForEach-Object { (Get-ItemProperty $_ -ErrorAction SilentlyContinue).pv } | Where-Object { $_ -and $_ -ne "0.0.0.0" }
if ($wv) { Write-Host "WebView2 (his window): already installed." } else { Install-WithWinget "Microsoft.EdgeWebView2Runtime" "WebView2 (his window)" }
# 2) Visual C++ runtime: the voice (Kokoro) and hearing (Whisper) engines need it to load
$vc = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64" -ErrorAction SilentlyContinue
if ($vc -and $vc.Installed -eq 1) { Write-Host "Visual C++ runtime (voice and hearing engines): already installed." }
else { Install-WithWinget "Microsoft.VCRedist.2015+.x64" "the Visual C++ runtime (voice and hearing engines)" }
# 3) Windows text recognition (OCR): lets him read text in apps that don't share it (terminals, games, images)
$ocrLangs = @()
try {
    [void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
    $ocrLangs = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag })
} catch {}
if ($ocrLangs.Count -gt 0) { Write-Host "Text recognition for screen reading: already installed ($($ocrLangs -join ', '))." }
else {
    Write-Host "Adding English text recognition for screen reading (Windows will ask for permission)..."
    try {
        Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile -Command "Add-WindowsCapability -Online -Name Language.OCR~~~en-US~0.0.1.0"'
    } catch { Write-Host "  Skipped. Screen reading still works in most apps; add it later in Settings > Language." -ForegroundColor Yellow }
}

Step "4/8  Python packages (virtual environment in .venv)"
if (-not (Test-Path ".venv\Scripts\python.exe")) { & $python -m venv .venv; Assert-Ok "Making the Python environment" }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip --disable-pip-version-check
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt --disable-pip-version-check
Assert-Ok "Installing the Python packages"

Step "5/8  THOMAS's voice (Kokoro, ~340 MB)"
New-Item -ItemType Directory -Force models | Out-Null
$base = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
foreach ($f in @("kokoro-v1.0.onnx", "voices-v1.0.bin")) {
    if (-not (Test-Path "models\$f")) {
        Write-Host "Downloading $f..."
        Invoke-WebRequest "$base/$f" -OutFile "models\$f.part" -UseBasicParsing     # .part: a cut-off download is retried next time
        Move-Item "models\$f.part" "models\$f" -Force
    }
}

Step "6/8  Checking your graphics card, then THOMAS's brains (only the ones you don't have yet) and ears"
# Pick the brain that fits this PC's graphics memory. The choice goes in machine.json (this PC only; config.py
# reads it). An existing machine.json is kept, so a hand-made choice is never overwritten.
function Get-VideoMemoryGB {
    $best = @{ gb = 0.0; name = "none found"; usable = $false }
    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if (-not $smi -and (Test-Path "$env:WINDIR\System32\nvidia-smi.exe")) { $smi = "$env:WINDIR\System32\nvidia-smi.exe" }
    if ($smi) {
        try {
            foreach ($line in (& $smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>$null)) {
                $parts = $line -split ","
                $gb = [double]$parts[-1].Trim() / 1024
                if ($gb -gt $best.gb) { $best = @{ gb = $gb; name = $parts[0].Trim(); usable = $true } }
            }
        } catch {}
    }
    # Other cards (AMD...): Windows keeps the real size in the display driver's registry entry
    $class = "HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    Get-ChildItem $class -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -match '^\d{4}$' } | ForEach-Object {
        $k = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
        $bytes = $k.'HardwareInformation.qwMemorySize'
        if (-not $bytes) { $bytes = $k.'HardwareInformation.MemorySize' }
        if ($bytes -is [byte[]]) { $bytes = [BitConverter]::ToUInt32($bytes, 0) }
        if ($bytes) {
            $gb = [double]$bytes / 1GB
            $name = "$($k.DriverDesc)"
            $usable = $name -match "NVIDIA|GeForce|RTX|GTX|Quadro|AMD|Radeon"     # Ollama can't use Intel graphics
            if ($usable -and $gb -gt $best.gb) { $best = @{ gb = $gb; name = $name; usable = $true } }
        }
    }
    return $best
}
if (-not (Test-Path "machine.json")) {
    $gpu = Get-VideoMemoryGB
    $ramGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
    $vram = [math]::Round($gpu.gb, 1)
    if ($gpu.usable -and $gpu.gb -ge 7.5) {
        $pick = @{ MODEL = "qwen3:8b"; GAME_MODEL = "qwen3:4b-instruct-2507-q4_K_M"; CONTEXT_TOKENS = 10240 }
        $why = "plenty of room: the full brain"
    } elseif ($gpu.usable -and $gpu.gb -ge 5) {
        $pick = @{ MODEL = "qwen3:4b"; GAME_MODEL = "qwen3:1.7b"; CONTEXT_TOKENS = 10240 }
        $why = "a lighter brain that fits"
    } elseif ($gpu.usable -and $gpu.gb -ge 3.5) {
        $pick = @{ MODEL = "qwen3:4b"; GAME_MODEL = "qwen3:1.7b"; CONTEXT_TOKENS = 6144 }
        $why = "a lighter brain with a smaller memory window"
    } else {
        $pick = @{ MODEL = "qwen3:1.7b"; GAME_MODEL = "qwen3:1.7b"; CONTEXT_TOKENS = 6144; KEEP_ALIVE = "10m" }
        $why = "no usable graphics card: the smallest brain, on the processor (slower replies)"
    }
    $pick.DETECTED = @{ graphics = $gpu.name; graphics_memory_gb = $vram; ram_gb = $ramGB }
    ($pick | ConvertTo-Json -Depth 3) | Set-Content -Encoding utf8 "machine.json"
    Write-Host "Graphics: $($gpu.name) ($vram GB). RAM: $ramGB GB. Using $($pick.MODEL): $why."
} else {
    Write-Host "Keeping this PC's existing brain choice (machine.json)."
}
# Ask the running Ollama what's already downloaded (this also finds models kept in a custom folder)
$have = @()
try { $have = (Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 10).models.name } catch {}
$model = (& .\.venv\Scripts\python.exe -c "import config; print(config.MODEL)").Trim()
$gameModel = (& .\.venv\Scripts\python.exe -c "import config; print(config.GAME_MODEL)").Trim()
$embedModel = (& .\.venv\Scripts\python.exe -c "import config; print(getattr(config, 'EMBED_MODEL', 'nomic-embed-text'))").Trim()
foreach ($m in @(@($model, "main brain"), @($gameModel, "light brain for games"), @($embedModel, "file search, ~0.3 GB"))) {
    $name = $m[0]
    if ($have -contains $name -or $have -contains "$name`:latest") {
        Write-Host "Already have $name ($($m[1])), skipping."
    } else {
        Write-Host "Downloading $name ($($m[1]))..."
        & $ollama pull $name
        Assert-Ok "Downloading $name"
    }
}
& .\.venv\Scripts\python.exe -c "from faster_whisper import WhisperModel; WhisperModel('small.en', device='cpu', compute_type='int8'); print('Whisper ready')"
Assert-Ok "Downloading the speech recognition model (Whisper)"

# Everything downloaded: THOMAS.exe checks for this file to know the install finished.
Set-Content -Path "$PSScriptRoot\.installed" -Value (Get-Date -Format s) -Encoding ascii

Step "7/8  Desktop shortcut"
if ($NoShortcut) { Write-Host "Skipped (-NoShortcut)." }
else {
$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\THOMAS.lnk")
$exe = Join-Path (Split-Path $PSScriptRoot -Parent) "THOMAS.exe"
if (Test-Path $exe) {                    # shared copy: THOMAS.exe sits next to the app folder
    $lnk.TargetPath = $exe
    $lnk.WorkingDirectory = Split-Path $exe -Parent
} else {
    $lnk.TargetPath = "$PSScriptRoot\.venv\Scripts\pythonw.exe"
    $lnk.Arguments = "`"$PSScriptRoot\main.py`""
    $lnk.WorkingDirectory = $PSScriptRoot
}
$lnk.IconLocation = "$PSScriptRoot\ui\thomas.ico,0"
$lnk.Description = "THOMAS voice assistant"
$lnk.Save()
Write-Host "Shortcut added to your desktop."
}

Step "8/8  Checking that every ability works on this PC"
if ($NoCheck) { Write-Host "Skipped (-NoCheck)." } else { & .\.venv\Scripts\python.exe check_install.py }

Write-Host "`nTHOMAS is installed. Next time, double-click THOMAS on your desktop (or THOMAS.exe)." -ForegroundColor Yellow
if ($Launch) {
    Write-Host "Starting THOMAS now..."
    Start-Process -FilePath "$PSScriptRoot\.venv\Scripts\pythonw.exe" -ArgumentList "`"$PSScriptRoot\main.py`"" -WorkingDirectory $PSScriptRoot
}
