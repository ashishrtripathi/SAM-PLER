# Build SAM-PLER VST3 + Standalone on Windows (Visual Studio 2022)
param(
    [string]$Config = "Release",
    [switch]$InstallSystemVST3
)

$ErrorActionPreference = "Stop"
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vsPath = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vsPath) { throw "Visual Studio C++ Build Tools not found." }

$cmake = Join-Path $vsPath "Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"
if (-not (Test-Path $cmake)) {
    $cmakeCmd = Get-Command cmake -ErrorAction SilentlyContinue
    if ($cmakeCmd) { $cmake = $cmakeCmd.Source } else { throw "cmake.exe not found." }
}

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$buildDir = Join-Path $root "build"

Write-Host "Configuring SAM-PLER VST3..." -ForegroundColor Cyan
& $cmake -S $root -B $buildDir -G "Visual Studio 17 2022" -A x64
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Building SAM-PLER ($Config)..." -ForegroundColor Cyan
& $cmake --build $buildDir --config $Config --target SAM_PLER_VST3 SAM_PLER_Standalone --parallel
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$vst3 = Join-Path $buildDir "SAM_PLER_artefacts\$Config\VST3\SAM-PLER.vst3"
$exe  = Join-Path $buildDir "SAM_PLER_artefacts\$Config\Standalone\SAM-PLER.exe"
Write-Host "`nBuilt VST3:       $vst3" -ForegroundColor Green
Write-Host "Built Standalone: $exe" -ForegroundColor Green

if ($InstallSystemVST3 -and (Test-Path $vst3)) {
    $sysVst3 = "C:\Program Files\Common Files\VST3\SAM-PLER.vst3"
    Copy-Item -Recurse -Force $vst3 $sysVst3
    Write-Host "Installed VST3 to: $sysVst3" -ForegroundColor Yellow
}
