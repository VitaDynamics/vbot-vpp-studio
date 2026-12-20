# Optional Windows x64 launcher for a machine without Python or uv. Run from the checkout root.
$ErrorActionPreference = "Stop"
$bin = Join-Path $PWD ".vpp/uv-0.11.25-win64"
$exe = Join-Path $bin "uv.exe"
if (!(Test-Path -LiteralPath $exe -PathType Leaf)) {
    $url = "https://files.pythonhosted.org/packages/64/66/784f9fb457b640dbb96cdd175f4902235b42ffe740dbaee9ea5fc649d8b2/uv-0.11.25-py3-none-win_amd64.whl"
    $sha = "560b0fbaa6356af533923a349658c21d4f410d16e835787d8a05da451d4ee859"
    $temp = Join-Path $bin ([guid]::NewGuid().ToString())
    New-Item -ItemType Directory -Path $temp -Force | Out-Null
    try {
        $archive = Join-Path $temp "uv.zip"
        $ProgressPreference = "SilentlyContinue"
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $archive -TimeoutSec 180
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $sha) {
            throw "uv wheel checksum mismatch"
        }
        Expand-Archive -LiteralPath $archive -DestinationPath $temp
        Move-Item -LiteralPath (Join-Path $temp "uv-0.11.25.data/scripts/uv.exe") -Destination $exe
    } finally {
        Remove-Item -LiteralPath $temp -Recurse -Force
    }
}

$previous = $env:UV_PYTHON_INSTALL_DIR, $env:UV_PYTHON_BIN_DIR, $env:PATH
try {
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $PWD ".vpp/python"
    $env:UV_PYTHON_BIN_DIR = $bin
    $env:PATH = "$bin;$env:PATH"
    & $exe run --no-project --managed-python --python 3.13 vpp.py @args
    exit $LASTEXITCODE
} finally {
    $env:UV_PYTHON_INSTALL_DIR, $env:UV_PYTHON_BIN_DIR, $env:PATH = $previous
}
