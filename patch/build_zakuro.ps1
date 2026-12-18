# Building Zakuro with the Built-in Archipelago Client (`patch/build_zakuro.ps1`)
# Clones Zakuro v0.2.33, applies the Sticker Star Remaster patch + Archipelago hooks, and builds zakuro.exe.
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Here
$Work = Join-Path $Root "build\zakuro-src"

if (-not (Test-Path $Work)) {
    New-Item -ItemType Directory -Force (Split-Path -Parent $Work) | Out-Null
    git clone --branch v0.2.33 --depth 1 https://github.com/fearkov/zakuro.git $Work
}

Set-Location $Work
git reset --hard
git apply (Join-Path $Here "sticker-star.patch")
git apply (Join-Path $Here "zakuro-archipelago.patch")
Copy-Item -Force (Join-Path $Here "ap_data.rs") (Join-Path $Work "crates\zakuro\src\games\ap_data.rs")
Copy-Item -Force (Join-Path $Here "archipelago.rs") (Join-Path $Work "crates\zakuro\src\games\archipelago.rs")

cargo build --release -p zakuro
Copy-Item -Force (Join-Path $Work "target\release\zakuro.exe") (Join-Path $Root "zakuro.exe")
Write-Host "Built:" (Join-Path $Root "zakuro.exe")
