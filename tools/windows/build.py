"""Build the offline Windows x64 ZIP on a CI host with pip, ziglang and zstandard."""
from __future__ import annotations

import argparse
import hashlib
import json
import stat
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.packager.privacy import is_private

PYTHON = "3.13.17"
EMBED = f"python-{PYTHON}-embed-amd64.zip"
NATIVE = {
    "libflac-1.5.0-h9e6b276_2.conda": ("01e607785cfcd1af7b1f8e126029ae398705c84349c4ac6a8536a2ccb67fd94d", "FLAC.dll", "libFLAC.dll"),
    "libogg-1.3.5-h7a3f0e1_2.conda": ("2c089d6c132bdd89b0a3dc23628ffd3253cb84fd91baf150c43cd8c0ca821f6c", "ogg.dll", "ogg.dll"),
    "zstd-1.5.7-h534d264_7.conda": ("ca7daae4f218a11fab82cc2857f0ea518ec3f46acec60490485347a4c22c6b3e", "libzstd.dll", "libzstd.dll"),
}


def fetch(cache, url, digest):
    file = cache / url.rsplit("/", 1)[-1]
    if not file.exists():
        with urllib.request.urlopen(url, timeout=120) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"unexpected download digest: {url}")
        file.write_bytes(data)
    if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
        raise ValueError(f"invalid cache entry: {file}")
    return file


def install_runtime(runtime, cache, source_commit):
    import zstandard

    python = runtime / "python"
    archive = fetch(cache, f"https://www.python.org/ftp/python/{PYTHON}/{EMBED}",
                    "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38")
    with zipfile.ZipFile(archive) as package:
        package.extractall(python)
    # The embedded distribution ignores PYTHONPATH. Run site for pywin32.pth.
    (python / "python313._pth").write_text(
        "python313.zip\n.\nLib/site-packages\n../../sdk/python\n../../.\nimport site\n", encoding="ascii")
    wheels = cache / "wheels"
    wheels.mkdir(exist_ok=True)
    flags = ["--platform", "win_amd64", "--implementation", "cp", "--python-version", "3.13",
             "--abi", "cp313", "--only-binary=:all:", "--no-deps", "--require-hashes",
             "-r", str(runtime.parent / "sdk/requirements-win-amd64.lock")]
    pip = [sys.executable, "-m", "pip", "--disable-pip-version-check"]
    required = {line.split("--hash=sha256:")[1] for line in (runtime.parent / "sdk/requirements-win-amd64.lock")
                .read_text(encoding="utf-8").splitlines() if "--hash=sha256:" in line}
    cached = {hashlib.sha256(file.read_bytes()).hexdigest() for file in wheels.glob("*.whl")}
    if not required.issubset(cached):
        subprocess.run(pip + ["download", "-d", str(wheels)] + flags, check=True)
    subprocess.run(pip + ["install", "--no-index", "--find-links", str(wheels), "--no-compile",
                          "--target", str(python / "Lib/site-packages")] + flags, check=True)

    # Cross-installing pip entry points would embed the builder's Python path.
    for directory in ("bin", "Scripts"):
        scripts = python / "Lib/site-packages" / directory
        if scripts.is_dir():
            shutil.rmtree(scripts)

    native = runtime / "native"
    native.mkdir()
    for name, (digest, dll, dest) in NATIVE.items():
        package = fetch(cache, "https://conda.anaconda.org/conda-forge/win-64/" + name, digest)
        with zipfile.ZipFile(package) as container:
            for member in container.namelist():
                if not member.endswith(".tar.zst"):
                    continue
                with zstandard.ZstdDecompressor().stream_reader(container.open(member)) as stream:
                    with tarfile.open(fileobj=stream, mode="r|") as files:
                        for entry in files:
                            if entry.name == "Library/bin/" + dll:
                                (native / dest).write_bytes(files.extractfile(entry).read())
                            elif entry.isfile() and entry.name.startswith("info/licenses/"):
                                (native / (dest + "-" + Path(entry.name).name)).write_bytes(files.extractfile(entry).read())
        if not (native / dest).exists() or not list(native.glob(dest + "-*")):
            raise ValueError(f"missing DLL or license for {name}")
    (runtime / "runtime-manifest.json").write_text(json.dumps({
        "python": PYTHON, "platform": "win_amd64", "dependencies": "sdk/requirements-win-amd64.lock",
        "native": list(NATIVE), "source_commit": source_commit,
    }, indent=2), encoding="utf-8")


def copy_workspace(dest, commit="HEAD"):
    """Read the pinned Git tree, never the index or files in the checkout."""
    revision = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{commit}^{{commit}}"],
        cwd=ROOT, text=True).strip()
    roots = {"sdk", "tools", "simulator", "templates", "docs", "catalog",
             "examples", "schemas", "recipes", "skills", "tests"}
    with tempfile.TemporaryFile() as stream:
        subprocess.run(["git", "-c", "core.autocrlf=false", "archive", "--format=zip", revision],
                       stdout=stream, cwd=ROOT, check=True)
        with zipfile.ZipFile(stream) as archive:
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                name = entry.filename
                path = Path(name)
                if path.parts[0] not in roots:
                    if len(path.parts) != 1 or (not name.endswith(".md") and name not in ("LICENSE", "NOTICE", "vpp.py")):
                        continue
                if (stat.S_ISLNK(entry.external_attr >> 16) or path.is_absolute() or path.drive
                        or "\\" in name or ".." in path.parts or any(is_private(p) for p in path.parts)):
                    raise ValueError(f"Unexpected workspace entry: {name}")
                (dest / path).parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as data, (dest / path).open("xb") as target:
                    shutil.copyfileobj(data, target)
    for required in ("vpp.py", "sdk/requirements-studio.lock", "tools/packager/privacy.py",
                     "simulator/mock_runtime/workspace.py", "simulator/mock_runtime/reporting.py",
                     "simulator/web_preview/debugger.js", "simulator/web_preview/debugger.css",
                     "simulator/web_preview/i18n.js", "simulator/web_preview/scene.js", "simulator/web_preview/babo.mesh",
                     "simulator/web_preview/NOTICE", "tools/cli/components.py",
                     "tools/cli/starters/device.py", "tools/cli/starters/linked.py", "tools/cli/starters/combined.py",
                     "tools/cli/verify.py", "tools/cli/studio.html", "tools/cli/run_app_tests.py", "tools/packager/file_ops.py",
                     "sdk/python/vbot_app_sdk/_transport.py", "simulator/mock_runtime/bootstrap/launch.py"):
        if not (dest / required).is_file():
            raise ValueError(f"Missing {required} in commit {revision}.")
    for agent in (".agents", ".claude"):
        shutil.copytree(dest / "skills", dest / agent / "skills")
    for folder in ("apps", "dist"):
        (dest / folder).mkdir()
    return revision


def audit_archive(archive, sources):
    """Check the actual ZIP against the selected sources before promotion."""
    expected = dict(sources)
    root = "vbot-vpp-studio/"
    launchers = {"vpp.exe", "VPP Studio.exe"}
    with zipfile.ZipFile(archive) as package:
        for entry in package.infolist():
            if entry.is_dir():
                continue
            name = entry.filename.removeprefix(root)
            ca_bundle = name == "runtime/python/Lib/site-packages/certifi/cacert.pem"
            if not entry.filename.startswith(root) or (not ca_bundle and any(is_private(p) for p in name.split("/"))):
                raise ValueError(f"Unexpected release file: {entry.filename}")
            if name in launchers:
                launchers.remove(name)
            elif not name.startswith("runtime/"):
                if expected.pop(name, None) != hashlib.sha256(package.read(entry)).digest():
                    raise ValueError(f"Untracked or modified release file: {name}")
    if expected or launchers:
        raise ValueError(f"Missing release files: {sorted(set(expected) | launchers)}")



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--commit", default="HEAD", help="Git commit to release (default: HEAD)")
    parser.add_argument("--output", type=Path, default=ROOT / "dist/vbot-vpp-studio-windows-x64.zip")
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        dest = Path(tmp) / "vbot-vpp-studio"
        revision = copy_workspace(dest, args.commit)
        sources = {p.relative_to(dest).as_posix(): hashlib.sha256(p.read_bytes()).digest()
                   for p in dest.rglob("*") if p.is_file()}
        install_runtime(dest / "runtime", args.cache, revision)
        subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu",
                        "-municode", "-Os", "-s", str(dest / "tools/windows/launcher.c"),
                        "-o", str(dest / "vpp.exe")], check=True)
        shutil.copyfile(dest / "vpp.exe", dest / "VPP Studio.exe")
        archive = shutil.make_archive(str(Path(tmp) / "studio"), "zip", tmp, dest.name)
        audit_archive(archive, sources)
        Path(archive).replace(args.output)
    print(hashlib.sha256(args.output.read_bytes()).hexdigest(), args.output)


if __name__ == "__main__":
    main()
