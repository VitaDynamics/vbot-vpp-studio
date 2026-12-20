#!/bin/sh
# Optional launcher for a machine without Python or uv. Run from the checkout root.
set -eu
case "$(uname -s)-$(uname -m)" in
    Darwin-x86_64)
        url=https://files.pythonhosted.org/packages/9c/97/d60eabb616db232ed0e682c55d858d0980175a92336429c4e0ee82a160e6/uv-0.11.25-py3-none-macosx_10_12_x86_64.whl
        sha=610650cbaa0a9b18015da39d2c28d736d287a5a124e49296d8fdef5e4022e980 ;;
    Darwin-arm64)
        url=https://files.pythonhosted.org/packages/ab/fd/9f72373e340c6abcd3eb9257d69b442434b65e90e1f7f53f333abdac11b2/uv-0.11.25-py3-none-macosx_11_0_arm64.whl
        sha=f7a78fc8d0c5e764e9fa39c99066db47a0bc465b023feed90812e3c0a6b5eb0d ;;
    Linux-x86_64)
        url=https://files.pythonhosted.org/packages/91/01/f5a01fd777ce501cc59eb71775f3bbacac258a65a64939f07804c2279c98/uv-0.11.25-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
        sha=d2bc05e17ae3e1f232abf93e7dcfb3b68702dfcde34a00c29cbce7e07d1ecbfb ;;
    Linux-aarch64)
        url=https://files.pythonhosted.org/packages/ee/c1/7cbb3f6b4a021ce7c1c453d1412d3b4b68d7d7585d15d91a57e9ab0a317e/uv-0.11.25-py3-none-manylinux_2_17_aarch64.manylinux2014_aarch64.musllinux_1_1_aarch64.whl
        sha=e3480640983e0b8e509eeb67882837e620bdd820f8776948a5f13ebbb4481d04 ;;
    *) echo "Unsupported system. See skills/vpp-workspace-setup/SKILL.md" >&2; exit 1 ;;
esac

bin="$PWD/.vpp/uv-0.11.25-$(uname -s)-$(uname -m)"
if [ ! -x "$bin/uv" ]; then
    mkdir -p "$bin"
    temp=$(mktemp -d "$bin/tmp.XXXXXXXX")
    trap 'rm -rf "$temp"' EXIT
    curl --fail --silent --show-error --retry 2 --max-time 180 "$url" -o "$temp/uv.zip"
    if command -v sha256sum >/dev/null; then
        actual=$(sha256sum < "$temp/uv.zip")
    else
        actual=$(shasum -a 256 < "$temp/uv.zip")
    fi
    if [ "${actual%% *}" != "$sha" ]; then
        echo "uv wheel checksum mismatch" >&2
        exit 1
    fi
    unzip -p "$temp/uv.zip" '*/scripts/uv' > "$temp/uv"
    chmod +x "$temp/uv"
    mv "$temp/uv" "$bin/uv"
    rm -rf "$temp"
    trap - EXIT
fi

export UV_PYTHON_INSTALL_DIR="$PWD/.vpp/python"
export UV_PYTHON_BIN_DIR="$bin"
export PATH="$bin:$PATH"
exec "$bin/uv" run --no-project --managed-python --python 3.13 vpp.py "$@"
