$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Here
$Work = Join-Path $Root "build\zakuro-src"

if (-not (Test-Path $Work)) {
    New-Item -ItemType Directory -Force (Split-Path -Parent $Work) | Out-Null
    git clone --branch v0.2.33 --depth 1 https://github.com/fearkov/zakuro.git $Work
}
if (-not (Test-Path (Join-Path $Work "vendor\3dsrecomp"))) {
    git clone --depth 1 https://github.com/fearkov/3dsrecomp.git (Join-Path $Work "vendor\3dsrecomp")
}

Set-Location $Work
git reset --hard
git apply (Join-Path $Here "sticker-star.patch")
git apply (Join-Path $Here "zakuro-archipelago.patch")
Copy-Item -Force (Join-Path $Here "recomp3ds_compile.rs") (Join-Path $Work "vendor\3dsrecomp\src\compile.rs")
Copy-Item -Force (Join-Path $Here "ap_data.rs") (Join-Path $Work "crates\zakuro\src\games\ap_data.rs")
Copy-Item -Force (Join-Path $Here "archipelago.rs") (Join-Path $Work "crates\zakuro\src\games\archipelago.rs")
Copy-Item -Force (Join-Path $Here "ap_logo.blz") (Join-Path $Work "crates\zakuro\src\games\ap_logo.blz")
Copy-Item -Force (Join-Path $Here "map_check.png") (Join-Path $Work "crates\zakuro\src\games\map_icons\check.png")

# Keep the builder's user folder out of the published exe (encoded form: the path may hold spaces)
$env:CARGO_ENCODED_RUSTFLAGS = @("--remap-path-prefix=$env:USERPROFILE=.", "-Clink-arg=/PDBALTPATH:zakuro.pdb") -join [char]0x1f
cargo build --release --bin zakuro
Copy-Item -Force (Join-Path $Work "target\release\zakuro.exe") (Join-Path $Root "zakuro.exe")
