param(
    [switch]$CleanVenv,
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RepoRoot

function Get-AppVersion {
    $initPath = Join-Path $RepoRoot "app\__init__.py"
    $content = Get-Content -Path $initPath -Raw
    if ($content -match '__version__\s*=\s*"([^"]+)"') {
        return $Matches[1]
    }
    throw "Could not read __version__ from $initPath"
}

function Find-ISCC {
    $candidates = @(
        "C:\Users\Dell\AppData\Local\Programs\Antigravity IDE\resources\app\node_modules\innosetup\bin\ISCC.exe"
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return $c }
    }
    $fromPath = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if ($fromPath) { return $fromPath.Source }

    $defaults = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    )
    foreach ($d in $defaults) {
        if (Test-Path $d) { return $d }
    }
    return $null
}

$AppVersion = Get-AppVersion
Write-Host "=== ClutterAI Windows Build v$AppVersion ===" -ForegroundColor Cyan

# Select Python environment
$VenvDir = Join-Path $RepoRoot ".venv"
if ($CleanVenv) {
    $VenvDir = Join-Path $RepoRoot ".venv-build"
    Write-Host "Creating clean build venv at $VenvDir ..."
    if (Test-Path $VenvDir) {
        Remove-Item -Recurse -Force $VenvDir
    }
    python -m venv $VenvDir
    $PythonExe = Join-Path $VenvDir "Scripts\python.exe"
    & $PythonExe -m pip install --upgrade pip
    & $PythonExe -m pip install -r (Join-Path $RepoRoot "requirements.txt")
    & $PythonExe -m pip install -r (Join-Path $RepoRoot "requirements-dev.txt")
} else {
    $PythonExe = Join-Path $VenvDir "Scripts\python.exe"
    if (-not (Test-Path $PythonExe)) {
        throw "Expected existing virtualenv at $PythonExe. Run with -CleanVenv or create .venv first."
    }
}

Write-Host "Python: $(& $PythonExe --version)"
Write-Host "PyInstaller: $(& $PythonExe -m PyInstaller --version)"

# Ensure icon and selftest PDF exist
$IconPath = Join-Path $RepoRoot "resources\icons\ClutterAI.ico"
if (-not (Test-Path $IconPath)) {
    Write-Host "Generating $IconPath ..."
    & $PythonExe (Join-Path $RepoRoot "tools\make_icon.py")
}
$SamplePdf = Join-Path $RepoRoot "resources\assets\selftest_sample.pdf"
if (-not (Test-Path $SamplePdf)) {
    Write-Host "Generating $SamplePdf ..."
    & $PythonExe (Join-Path $RepoRoot "tools\make_selftest_pdf.py")
}

# Step 1: Run pytest suite
Write-Host "Running pytest ..." -ForegroundColor Cyan
& $PythonExe -m pytest -q
if ($LASTEXITCODE -ne 0) {
    throw "pytest failed with exit code $LASTEXITCODE. Aborting build."
}

# Step 2: Run PyInstaller
Write-Host "Building with PyInstaller ..." -ForegroundColor Cyan
$SpecPath = Join-Path $RepoRoot "clutterai.spec"
& $PythonExe -m PyInstaller --noconfirm --clean $SpecPath
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE."
}

# Step 3: Verify PDFium DLL presence inside dist
$DistDir = Join-Path $RepoRoot "dist\ClutterAI"
$ExePath = Join-Path $DistDir "ClutterAI.exe"
if (-not (Test-Path $ExePath)) {
    throw "Expected executable not found: $ExePath"
}
$PdfiumDlls = Get-ChildItem -Path $DistDir -Recurse -Filter "*pdfium*.dll"
if (-not $PdfiumDlls) {
    throw "PDFium DLL not found anywhere under $DistDir"
}
Write-Host "Found PDFium DLL(s): $($PdfiumDlls.FullName -join ', ')"

# Step 4: Run headless self-test against frozen exe
Write-Host "Running frozen exe self-test ..." -ForegroundColor Cyan
$SelfTestJson = Join-Path $RepoRoot "dist\selftest.json"
if (Test-Path $SelfTestJson) {
    Remove-Item -Force $SelfTestJson
}
$TempDataDir = Join-Path $env:TEMP ("clutterai_build_selftest_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $TempDataDir | Out-Null
try {
    $env:CLUTTERAI_DATA_DIR = $TempDataDir
    $argLine = "--selftest --selftest-out `"$SelfTestJson`""
    $proc = Start-Process -FilePath $ExePath -ArgumentList $argLine -Wait -PassThru -NoNewWindow
    $SelfTestCode = $proc.ExitCode
} finally {
    Remove-Item Env:\CLUTTERAI_DATA_DIR -ErrorAction SilentlyContinue
    if (Test-Path $TempDataDir) {
        Remove-Item -Recurse -Force $TempDataDir -ErrorAction SilentlyContinue
    }
}

if (-not (Test-Path $SelfTestJson)) {
    throw "Self-test JSON was not written: $SelfTestJson (exit code $SelfTestCode)"
}
if ($SelfTestCode -ne 0) {
    Write-Host (Get-Content -Path $SelfTestJson -Raw)
    throw "Frozen exe self-test FAILED with exit code $SelfTestCode."
}
Write-Host "Self-test PASSED! JSON: $SelfTestJson" -ForegroundColor Green

# Step 5: Report dist size
$DistBytes = (Get-ChildItem -Path $DistDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
$DistMB = [math]::Round($DistBytes / 1MB, 2)
Write-Host "dist\ClutterAI size: $DistMB MB ($DistBytes bytes)" -ForegroundColor Cyan

# Step 6: Build installer with Inno Setup 6
if ($SkipInstaller) {
    Write-Host "Skipping installer (-SkipInstaller specified)."
    exit 0
}

$IsccExe = Find-ISCC
if (-not $IsccExe) {
    Write-Warning "ISCC.exe not found. Install Inno Setup 6 from https://jrsoftware.org/isinfo.php to build the setup exe."
    exit 0
}

Write-Host "Using ISCC: $IsccExe" -ForegroundColor Cyan
$IssPath = Join-Path $RepoRoot "installer\ClutterAI.iss"
& $IsccExe "/DAppVersion=$AppVersion" $IssPath
if ($LASTEXITCODE -ne 0) {
    throw "ISCC failed with exit code $LASTEXITCODE."
}

$SetupExe = Join-Path $RepoRoot "installer\Output\ClutterAI-Setup-$AppVersion.exe"
if (Test-Path $SetupExe) {
    $SetupBytes = (Get-Item $SetupExe).Length
    $SetupMB = [math]::Round($SetupBytes / 1MB, 2)
    Write-Host "Installer built: $SetupExe ($SetupMB MB)" -ForegroundColor Green
} else {
    throw "Expected installer not found: $SetupExe"
}
