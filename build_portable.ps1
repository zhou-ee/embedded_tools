$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = 'E:\AI_Develop\conda\envs\soft_dev\python.exe'
$distRoot = Join-Path $root 'dist'
$workRoot = Join-Path $root 'build\portable'
$bundleRoot = Join-Path $distRoot 'embedded_tool'

if (Test-Path $bundleRoot) {
    Remove-Item -Recurse -Force $bundleRoot
}
if (Test-Path $workRoot) {
    Remove-Item -Recurse -Force $workRoot
}

New-Item -ItemType Directory -Force $workRoot | Out-Null

$pyinstallerArgs = @(
    '-m', 'PyInstaller',
    '--noconfirm',
    '--clean',
    '--onedir',
    '--windowed',
    '--name', 'embedded_tool',
    '--distpath', $distRoot,
    '--workpath', $workRoot,
    '--specpath', $workRoot,
    '--collect-all', 'qtawesome',
    '--collect-all', 'pyocd',
    (Join-Path $root 'main.py')
)

& $python @pyinstallerArgs
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

function Copy-Tree {
    param(
        [Parameter(Mandatory = $true)] [string] $Source,
        [Parameter(Mandatory = $true)] [string] $Destination
    )
    if (-not (Test-Path $Source)) {
        return
    }
    Copy-Item $Source $Destination -Recurse -Force
}

Copy-Tree (Join-Path $root 'tools') $bundleRoot
Copy-Tree (Join-Path $root 'user_configs') $bundleRoot
Copy-Tree (Join-Path $root 'scope_preview.png') $bundleRoot

Write-Host "Portable bundle created at: $bundleRoot"
