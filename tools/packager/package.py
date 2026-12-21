"""Immutable App payloads with versioned, reversible resource transport."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import tarfile
import tempfile
from dataclasses import dataclass
from typing import BinaryIO
import zipfile
import zlib
from contextlib import contextmanager

from privacy import is_private
from file_ops import filesystem_path, is_link, is_reserved, open_source, publish
from capability_rules import BY_ID, HTTP, HTTP_STATE, SPEC_VERSION
from resource_codec import TransportError, check_envelope, encode as encode_transport, import_resource, restore


class PackageError(ValueError):
    """Invalid or unsupported package; no application side effects."""


@dataclass(frozen=True)
class Limits:
    archive_bytes: int = 512 * 1024 * 1024
    payload_bytes: int = 1024 * 1024 * 1024
    files: int = 10_000
    metadata_bytes: int = 1024 * 1024
    path_chars: int = 256


@dataclass(frozen=True)
class ValidatedPackage:
    manifest: dict
    payload_digest: str
    files: int
    unpacked_bytes: int


_IDENTIFIER = re.compile(r"[a-z][a-z0-9_-]{0,47}\Z")
_VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_INDEX = "build/files.json"
_ROOTS = {"manifest.json", "device", "agent", "contracts", "resources", "config", "build"}
_OMIT_ROOTS = {".git", ".venv", "dev", "tests"}


def _unique_object(pairs: list) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            raise PackageError(f"duplicate JSON key: {key}")
        value[key] = item
    return value


def _json(data: bytes, limit: int, name: str) -> dict:
    if len(data) > limit:
        raise PackageError(f"{name}: metadata size limit exceeded")
    def reject_constant(_):
        raise PackageError(f"{name}: non-finite number")

    try:
        value = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise PackageError(f"{name}: invalid UTF-8 JSON") from error
    if not isinstance(value, dict):
        raise PackageError(f"{name}: expected an object")
    return value


def _skill_request_bytes(source: str, tools: list) -> int:
    instance = "vpp-" + "0" * 32
    begin = source.find("\nname:")
    end = source.find("\n", begin + 1)
    if begin < 0 or end < 0:
        raise PackageError("Skill frontmatter missing")
    source = source[:begin + 1] + "name: " + instance + source[end:]
    if tools:
        source += "\n\n本次平台实例的工具映射：\n"
    for item in tools:
        name = item["name"]
        source += f"- `{name}` → `mcp__{instance.replace('-', '_')}__{name}`\n"
    if tools:
        source += "优先使用上面的完整工具名，不访问其他安装实例的 MCP。\n"
    body = {"target": "user", "workingDir": "", "content": source}
    return len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 1024 - 2


def _metadata(path: Path, limits: Limits) -> bytes:
    if path.stat().st_size > limits.metadata_bytes:
        raise PackageError(f"{path.name}: metadata size limit exceeded")
    return path.read_bytes()


def bounded_zip(package: Path, *, archive_bytes: int, entries: int,
                directory_bytes: int = 64 * 1024, expected_entries: int | None = None):
    # ZipFile eagerly allocates its central directory. Bound it before asking
    # the stdlib parser to create ZipInfo objects for untrusted input.
    size = package.stat().st_size
    if size > archive_bytes:
        raise PackageError("package size limit exceeded")
    with package.open("rb") as source:
        source.seek(max(0, size - 65557))
        tail = source.read(65557)
    offset = tail.rfind(b"PK\x05\x06")
    if offset < 0 or len(tail) - offset < 22:
        raise PackageError("missing outer ZIP directory")
    _, disk, start_disk, disk_count, count, central_bytes, directory_offset, comment_bytes = struct.unpack_from(
        "<4s4H2LH", tail, offset)
    absolute_offset = size - len(tail) + offset
    if (disk or start_disk or disk_count != count or count > entries
            or expected_entries is not None and count != expected_entries
            or central_bytes > directory_bytes or len(tail) != offset + 22 + comment_bytes
            or directory_offset + central_bytes != absolute_offset):
        raise PackageError("unsupported outer ZIP directory; entry count or metadata limit exceeded")
    return zipfile.ZipFile(package)


def _outer(package: Path, limits: Limits):
    return bounded_zip(package, archive_bytes=limits.archive_bytes, entries=2, expected_entries=2)


def _encode(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode()


def _path(value: str, limits: Limits) -> str:
    if not isinstance(value, str) or not value or len(value) > limits.path_chars:
        raise PackageError("invalid package path")
    if "\\" in value or ":" in value or any(ord(c) < 32 for c in value):
        raise PackageError(f"unsafe package path: {value!r}")
    if any(part in ("", ".", "..") for part in value.split("/")):
        raise PackageError(f"unsafe package path: {value!r}")
    if os.name == "nt" and any(is_reserved(part) for part in value.split("/")):
        raise PackageError(f"unsupported Windows filename: {value!r}")
    return value


def _shape(value: object, required: set, optional: set, name: str) -> dict:
    if not isinstance(value, dict):
        raise PackageError(f"{name}: expected an object")
    missing, extra = required - value.keys(), value.keys() - required - optional
    if missing or extra:
        raise PackageError(f"{name}: missing={sorted(missing)}, unsupported={sorted(extra)}")
    return value


def _copy(source: BinaryIO, destination: BinaryIO, limit: int) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    while chunk := source.read(min(1024 * 1024, limit - size + 1)):
        size += len(chunk)
        if size > limit:
            raise PackageError("expanded size limit exceeded")
        destination.write(chunk)
        digest.update(chunk)
    return digest.hexdigest(), size


def _file_digest(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            digest.update(chunk)
    return digest.hexdigest(), size


def _manifest(root: Path, files: set[str], limits: Limits) -> dict:
    manifest = _json(_metadata(root / "manifest.json", limits), limits.metadata_bytes,
                     "manifest.json")
    public_spec = isinstance(manifest, dict) and "spec_version" in manifest
    version_key = "spec_version" if public_spec else "format_version"
    _shape(manifest, {version_key, "app_id", "version", "components", "compatibility"},
           {"display", "services", "limits", "data", "build"}, "manifest")
    if public_spec:
        if manifest["spec_version"] != SPEC_VERSION:
            raise PackageError(f"unsupported VPP specification; supported spec_version is {SPEC_VERSION}")
    elif type(manifest["format_version"]) is not int or manifest["format_version"] != 3:
        raise PackageError("unsupported legacy manifest format")
    required_keys = {"runtime_profile", "required_capabilities"}
    if not public_spec:
        required_keys.update(("runtime_api", "broker_api"))
    compatibility = _shape(manifest["compatibility"], required_keys, {"optional_capabilities"}, "compatibility")
    if not public_spec and (compatibility["runtime_api"] != "vpp-2" or compatibility["broker_api"] != "vpp-2"):
        raise PackageError("unsupported legacy runtime or Broker API")
    for key, pattern in (("app_id", _IDENTIFIER), ("version", _VERSION)):
        if not isinstance(manifest[key], str) or not pattern.fullmatch(manifest[key]):
            raise PackageError(f"invalid {key}")
    components = _shape(manifest["components"], set(), {"device", "agent"}, "components")
    if not components:
        raise PackageError("at least one device or agent component is required")
    device = None
    if "device" in components:
        device = _shape(components["device"], {"target", "runtime", "entry", "dependencies"},
                        {"executables"}, "device")
        if device["target"] != "s100" or device["runtime"] != "python":
            raise PackageError("the first device profile supports only S100 Python")
        for reference in (device["entry"], device["dependencies"]):
            if _path(reference, limits) not in files or not reference.startswith("device/"):
                raise PackageError("missing component file or invalid device reference")
        executables = device.get("executables", [])
        if not isinstance(executables, list) or len(executables) > 16:
            raise PackageError("invalid native executable list")
        seen_executables = set()
        for reference in executables:
            if (_path(reference, limits) not in files or not reference.startswith("device/")
                    or reference in seen_executables):
                raise PackageError("missing or duplicate device executable")
            seen_executables.add(reference)
            with (root / reference).open("rb") as stream:
                header = stream.read(20)
            if (len(header) < 20 or header[:6] != b"\x7fELF\x02\x01"
                    or int.from_bytes(header[16:18], "little") not in (2, 3)
                    or int.from_bytes(header[18:20], "little") != 183):
                raise PackageError("native helpers must be AArch64 little-endian ELF executables")
        if not device["entry"].endswith(".py"):
            raise PackageError("device.entry must reference Python source")
    text, contract = "", {"tools": []}
    mcp = None
    if "agent" in components:
        agent = _shape(components["agent"], set(), {"skills", "internal_mcp"}, "agent")
        skills = agent.get("skills", [])
        if not isinstance(skills, list) or len(skills) != 1:
            raise PackageError("agent.skills requires exactly one Skill path; MCP cannot replace a Skill")
        if "internal_mcp" in agent:
            if device is None:
                raise PackageError("an internal MCP service requires a device process")
            mcp = _shape(agent["internal_mcp"], {"service", "path", "contract"}, set(), "internal_mcp")
            if not isinstance(mcp["service"], str) or not _IDENTIFIER.fullmatch(mcp["service"]):
                raise PackageError("invalid logical MCP service name")
            if not isinstance(mcp["contract"], str) or not mcp["contract"].startswith("contracts/"):
                raise PackageError("internal_mcp.contract must be inside contracts/")
            if mcp["path"] != "/mcp":
                raise PackageError("the first profile supports only the /mcp path")
        if any(not isinstance(item, str) for item in skills):
            raise PackageError("agent.skills paths must be strings")
        if len(set(skills)) != len(skills):
            raise PackageError("duplicate Skill paths")
        references = [mcp["contract"]] if mcp else []
        references += [skill + "/SKILL.md" for skill in skills]
        for reference in references:
            if _path(reference, limits) not in files:
                raise PackageError(f"missing component file: {reference}")
        for skill in skills:
            if not skill.startswith("agent/skills/"):
                raise PackageError("Skills must be inside agent/skills/")
            skill_file = root / skill / "SKILL.md"
            if skill_file.stat().st_size > 65536:
                raise PackageError("SKILL.md exceeds the 64 KiB publication limit")
            text = _metadata(skill_file, limits).decode("utf-8")
            frontmatter = text.split("---", 2)
            if len(frontmatter) != 3 or frontmatter[0].strip():
                raise PackageError(f"{skill}: missing Skill frontmatter")
            name = re.search(r"(?m)^name:\s*([a-z][a-z0-9-]*)\s*$", frontmatter[1])
            description = re.search(r"(?m)^description:\s*\S.*$", frontmatter[1])
            if not name or name[1] != skill.rsplit("/", 1)[-1] or not description:
                raise PackageError(f"{skill}: invalid name or description")
        if mcp:
            contract = _json(_metadata(root / mcp["contract"], limits), limits.metadata_bytes,
                             mcp["contract"])
        _shape(contract, {"tools"}, set(), "MCP contract")
        if not isinstance(contract["tools"], list) or len(contract["tools"]) > 64:
            raise PackageError("MCP contract.tools must be a list of at most 64 tools")
        names = set()
        for tool in contract["tools"]:
            _shape(tool, {"name", "description", "inputSchema"}, {"outputSchema"}, "MCP tool")
            name = tool["name"]
            if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name) or name in names:
                raise PackageError("invalid or duplicate MCP tool name")
            names.add(name)
            if not isinstance(tool["description"], str) or not tool["description"].strip():
                raise PackageError("MCP tool description must be nonempty")
            for key in ("inputSchema", "outputSchema"):
                if key not in tool:
                    continue
                schema = tool[key]
                if not isinstance(schema, dict) or schema.get("type") != "object":
                    raise PackageError(f"{name}.{key} must describe an object")
                if key == "inputSchema" and schema.get("additionalProperties") is not False:
                    raise PackageError(f"{name}.inputSchema must prohibit additional properties")
    services = manifest.get("services", {})
    if not isinstance(services, dict) or len(services) > 2:
        raise PackageError("at most one public HTTP service and one internal MCP service are supported")
    public_services = sum(isinstance(s, dict) and s.get("protocol") == "http" for s in services.values())
    if public_services > 1:
        raise PackageError("at most one public HTTP service is supported per App")
    for name, service in services.items():
        if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
            raise PackageError("invalid service name")
        if mcp and name == mcp["service"]:
            _shape(service, {"protocol"}, {"allowed_callers"}, "service")
            if service["protocol"] != "streamable-http" or service.get("allowed_callers", ["platform.harness"]) != ["platform.harness"]:
                raise PackageError("unsupported internal MCP service")
        else:
            _shape(service, {"protocol", "exposure"}, set(), "service")
            if not device or service != {"protocol": "http", "exposure": "lan"}:
                raise PackageError("unsupported public service")
    if device:
        requirements = [line.strip() for line in (root / device["dependencies"]).read_text(encoding="utf-8").splitlines()
                        if line.strip() and not line.lstrip().startswith("#")]
        if requirements != (["mcp==1.30.0"] if mcp else []):
            raise PackageError("unsupported application dependencies for the current runtime profile")
    if "display" in manifest:
        display = _shape(manifest["display"], {"name", "description"}, set(), "display")
        if any(not isinstance(value, str) or not value.strip() for value in display.values()):
            raise PackageError("display fields must be nonempty strings")
    expected_profile = "python310-s100-v1" if device else "agent-content-v1"
    if compatibility["runtime_profile"] != expected_profile:
        raise PackageError("unsupported runtime profile")
    capabilities = compatibility["required_capabilities"]
    seen = set()
    for field in ("required_capabilities", "optional_capabilities"):
        values = compatibility.get(field, [])
        if not isinstance(values, list) or len(values) > 64:
            raise PackageError(f"{field} must be a bounded string list")
        for value in values:
            if not isinstance(value, str) or value in seen:
                raise PackageError("invalid or duplicate capability declaration")
            if field == "required_capabilities" and value not in BY_ID:
                raise PackageError(f"required capability is unsupported: {value}")
            seen.add(value)
    if public_services and HTTP not in capabilities:
        raise PackageError("HTTP services require services.http.v1")
    if HTTP_STATE in seen and not public_services:
        raise PackageError("HTTP state queries require a declared public HTTP service")
    for feature in seen:
        rule = BY_ID.get(feature)
        if rule and rule.base and rule.base not in seen:
            raise PackageError(f"{feature} requires declaration of {rule.base}")
    if not device and (capabilities or compatibility.get("optional_capabilities")):
        raise PackageError("device capabilities require a device component")
    if "limits" in manifest:
        profile = _shape(manifest["limits"], {"resource_profile"}, {"background"}, "limits")
        if profile["resource_profile"] not in {"audio-small-v1", "device-state-small-v1", "perception-small-v1"} or profile.get("background", False) is not False:
            raise PackageError("unsupported resource profile or background mode")
    if "data" in manifest:
        data = _shape(manifest["data"], {"schema_version", "private_directory"}, set(), "data")
        if type(data["schema_version"]) is not int or data["schema_version"] != 1 or data["private_directory"] is not True:
            raise PackageError("unsupported data profile")
    if "build" in manifest:
        build = _shape(manifest["build"], {"files", "runtime_digest"}, set(), "build")
        if build["files"] != _INDEX or not isinstance(build["runtime_digest"], str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", build["runtime_digest"]):
            raise PackageError("invalid build index or runtime digest")
    if text and _skill_request_bytes(text, contract["tools"]) > 65536:
        raise PackageError("Skill plus tool mapping exceeds the 64 KiB Harness request budget")
    return manifest


def _extract(payload: Path, destination: Path, limits: Limits) -> ValidatedPackage:
    seen: set[str] = set()
    files: dict[str, dict] = {}
    unpacked = 0
    with tarfile.open(payload, mode="r:") as archive:
        for member in archive:
            if len(seen) >= limits.files:
                raise PackageError("too many archive entries")
            name = _path(member.name, limits)
            if name in seen:
                raise PackageError(f"duplicate archive path: {name}")
            seen.add(name)
            if not member.isfile():
                raise PackageError(f"only ordinary file entries are accepted: {name}")
            if member.mode & 0o7000 or member.pax_headers:
                raise PackageError(f"unsupported file metadata: {name}")
            if member.size < 0:
                raise PackageError(f"invalid file size: {name}")
            if name.split("/", 1)[0] not in _ROOTS:
                raise PackageError(f"unsupported payload root: {name}")
            if any(is_private(part) or part == "__pycache__"
                   or part.endswith(".pyc") for part in name.split("/")):
                raise PackageError(f"runtime/private file cannot be packaged: {name}")
            unpacked += member.size
            if unpacked > limits.payload_bytes:
                raise PackageError("expanded payload limit exceeded")
            if name in ("manifest.json", _INDEX) and member.size > limits.metadata_bytes:
                raise PackageError(f"{name}: metadata size limit exceeded")
            target = destination / name
            if target.exists() or any(parent.as_posix() in files
                                     for parent in Path(name).parents
                                     if parent != Path(".")):
                raise PackageError(f"file/directory path collision: {name}")
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            source = archive.extractfile(member)
            if source is None:
                raise PackageError(f"missing content: {name}")
            with source, target.open("xb") as output:
                digest, size = _copy(source, output, member.size)
            if size != member.size:
                raise PackageError(f"truncated archive member: {name}")
            target.chmod(0o600)
            files[name] = {"sha256": digest, "size": size}
    if "manifest.json" not in files or _INDEX not in files:
        raise PackageError("missing manifest or file index")
    index = _json((destination / _INDEX).read_bytes(), limits.metadata_bytes, _INDEX)
    for name, entry in index.items():
        _shape(entry, {"sha256", "size"}, set(), "file index entry")
        if type(entry["size"]) is not int or not isinstance(entry["sha256"], str):
            raise PackageError("file index entry has invalid types")
    actual = {name: value for name, value in files.items() if name != _INDEX}
    if index != actual:
        raise PackageError("file index does not match payload")
    manifest = _manifest(destination, set(files), limits)
    return ValidatedPackage(manifest, "", len(files), unpacked)


@contextmanager
def staged_package(package: Path, limits: Limits = Limits(), *, parent: Path | None = None):
    """Yield validated content in private scratch space; caller may atomically move it."""
    package = filesystem_path(Path(package).absolute())
    if package.stat().st_size > limits.archive_bytes:
        raise PackageError("package size limit exceeded")
    try:
        with tempfile.TemporaryDirectory(prefix="vpp-validate-", dir=parent) as scratch:
            root = filesystem_path(Path(scratch))
            payload = root / "payload.tar"
            with _outer(package, limits) as archive:
                names = archive.namelist()
                if len(names) != 2 or set(names) not in ({"envelope.json", "payload.tar"},
                                                        {"envelope.json", "payload.bin"}):
                    raise PackageError("expected envelope.json and one supported payload")
                for member in archive.infolist():
                    mode = member.external_attr >> 16
                    if stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                        raise PackageError("unsupported outer entry")
                    if member.flag_bits & 1:
                        raise PackageError("encrypted entries are unsupported")
                    if member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                        raise PackageError("unsupported outer compression; use stored or deflate")
                metadata = archive.getinfo("envelope.json")
                if metadata.file_size > limits.metadata_bytes:
                    raise PackageError("envelope size limit exceeded")
                envelope = _json(archive.read(metadata), limits.metadata_bytes, "envelope.json")
                version = envelope.get("format_version")
                if type(version) is not int or version not in (2, 3):
                    raise PackageError("unsupported envelope version")
                if version == 2:
                    _shape(envelope, {"format_version", "payload_sha256", "payload_bytes"}, set(), "envelope")
                else:
                    check_envelope(envelope, limits.payload_bytes, limits.files)
                if not isinstance(envelope["payload_sha256"], str) or not _SHA256.fullmatch(envelope["payload_sha256"]):
                    raise PackageError("invalid payload digest")
                expected = envelope["payload_bytes"]
                if type(expected) is not int or expected <= 0 or expected > limits.payload_bytes:
                    raise PackageError("invalid payload size")
                member = "payload.tar" if version == 2 else "payload.bin"
                encoded_size = expected if version == 2 else envelope["transport_bytes"]
                if member not in names or archive.getinfo(member).file_size != encoded_size:
                    raise PackageError("payload size mismatch")
                encoded = payload if version == 2 else root / "transport.bin"
                with archive.open(member) as source, encoded.open("xb") as output:
                    digest, size = _copy(source, output, encoded_size)
                if version == 3:
                    restore(encoded, payload, envelope, limits.payload_bytes, limits.files)
                    encoded.unlink()
                    digest, size = _file_digest(payload)
                if size != expected or digest != envelope["payload_sha256"]:
                    raise PackageError("payload digest mismatch")
            content = root / "content"
            content.mkdir(mode=0o700)
            result = _extract(payload, content, limits)
            yield ValidatedPackage(result.manifest, digest, result.files, result.unpacked_bytes), content
    except (TransportError, zipfile.BadZipFile, tarfile.TarError, UnicodeError, NotImplementedError, zlib.error) as error:
        raise PackageError(f"invalid package: {error}") from error


def validate(package: Path, limits: Limits = Limits(), *, parent: Path | None = None) -> ValidatedPackage:
    """Validate privately without installing or executing application code."""
    with staged_package(package, limits, parent=parent) as (result, _):
        return result


def _snapshot(source: Path, destination: Path, limits: Limits) -> None:
    total = 0
    count = 0
    for directory, dirs, names in os.walk(source, followlinks=False):
        relative = Path(directory).relative_to(source)
        if relative == Path("."):
            dirs[:] = sorted(name for name in dirs if name not in _OMIT_ROOTS)
        for name in dirs:
            path = Path(directory) / name
            if is_link(path):
                raise PackageError(f"symbolic directory link: {path}")
        dirs[:] = sorted(name for name in dirs if name != "__pycache__")
        for name in sorted(names):
            original = Path(directory) / name
            package_path = (relative / name).as_posix()
            if package_path == _INDEX:
                raise PackageError("build/files.json is generated; remove the source copy")
            _path(package_path, limits)
            if package_path.split("/", 1)[0] not in _ROOTS:
                raise PackageError(f"unsupported source root: {package_path}")
            if any(is_private(part) for part in package_path.split("/")) or name.endswith(".pyc"):
                raise PackageError(f"runtime/private file cannot be packaged: {package_path}")
            mode = original.lstat().st_mode
            if not stat.S_ISREG(mode) or mode & 0o7000:
                raise PackageError(f"unsupported source file: {package_path}")
            fd = open_source(original)
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise PackageError(f"source changed type: {package_path}")
                count += 1
                if count + 1 > limits.files:
                    raise PackageError("too many source files")
                target = destination / package_path
                target.parent.mkdir(parents=True, exist_ok=True)
                with os.fdopen(fd, "rb", closefd=False) as stream, target.open("xb") as output:
                    _, copied = _copy(stream, output, limits.payload_bytes - total)
                total += copied
            finally:
                os.close(fd)


def pack(source: Path, output: Path, limits: Limits = Limits(), *,
         overwrite: bool = False, resource_compression: str = "none", resource_codecs: dict | None = None,
         resource_inputs: dict | None = None) -> ValidatedPackage:
    """Snapshot, validate and publish deterministically. Overwriting is opt-in."""
    source = Path(source).resolve()
    output = Path(output)
    output = output.parent.resolve() / output.name
    if not source.is_dir():
        raise PackageError("source must be a directory")
    if output.is_relative_to(source):
        raise PackageError("output must be outside the source directory")
    source, output = filesystem_path(source), filesystem_path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vpp-pack-", dir=output.parent) as scratch:
        root = Path(scratch)
        snapshot = root / "snapshot"
        snapshot.mkdir()
        _snapshot(source, snapshot, limits)
        if resource_inputs is not None and not isinstance(resource_inputs, dict):
            raise PackageError("resource inputs must be an object")
        if len(resource_inputs or {}) > limits.files:
            raise PackageError("too many resource inputs")
        total = sum(p.stat().st_size for p in snapshot.rglob("*") if p.is_file())
        for name, spec in (resource_inputs or {}).items():
            if not isinstance(name, str) or _path(name, limits) != name or not name.startswith("resources/"):
                raise PackageError("resource input must target resources/")
            if any(is_private(part) for part in name.split("/")):
                raise PackageError(f"runtime/private file cannot be packaged: {name}")
            _shape(spec, {"source", "codec"}, {"member"}, "resource input")
            if not isinstance(spec["source"], str) or not isinstance(spec["codec"], str):
                raise PackageError("invalid resource input")
            original = Path(spec["source"])
            if not original.is_absolute():original = source / original
            if filesystem_path(original.resolve()).is_relative_to(source):
                raise PackageError("compressed build inputs must be outside the App source tree")
            target = snapshot / name
            previous_size = target.stat().st_size if target.is_file() else 0
            imported = root / "imported-resource"
            try:
                copied = import_resource(original, imported, spec["codec"],
                                         limits.payload_bytes - total + previous_size, spec.get("member"))
            except (TransportError, zipfile.BadZipFile, zlib.error) as error:
                raise PackageError(str(error)) from error
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(imported, target)
            total += copied - previous_size
        codecs = {"auto", "none", "zip", "zstd", "flac"}
        if (not isinstance(resource_compression, str) or resource_compression not in codecs
                or resource_codecs is not None and not isinstance(resource_codecs, dict)):
            raise PackageError("unsupported resource compression policy")
        resource_codecs = resource_codecs or {}
        for name, codec in resource_codecs.items():
            if (not isinstance(name, str) or _path(name, limits) != name
                    or not name.startswith("resources/") or not (snapshot / name).is_file()
                    or not isinstance(codec, str) or codec not in codecs):
                raise PackageError("resource codec policy must reference an existing resource and supported codec")
        files = sorted(path for path in snapshot.rglob("*") if path.is_file())
        if len(files) + 1 > limits.files:
            raise PackageError("too many source files after resource import")
        index = {path.relative_to(snapshot).as_posix(): dict(zip(("sha256", "size"), _file_digest(path)))
                 for path in files}
        (snapshot / "build").mkdir(exist_ok=True)
        (snapshot / _INDEX).write_bytes(_encode(index))
        payload = root / "payload.tar"
        with tarfile.open(payload, "w", format=tarfile.USTAR_FORMAT) as archive:
            for path in sorted(files + [snapshot / _INDEX], key=lambda item: item.relative_to(snapshot).parts):
                info = tarfile.TarInfo(path.relative_to(snapshot).as_posix())
                info.size = path.stat().st_size
                info.mode = 0o644
                with path.open("rb") as stream:
                    archive.addfile(info, stream)
        digest, size = _file_digest(payload)
        envelope = {"format_version": 2, "payload_sha256": digest, "payload_bytes": size}
        encoded = root / "payload.bin"
        try:
            resources = encode_transport(payload, encoded, resource_compression, resource_codecs)
        except TransportError as error:
            raise PackageError(str(error)) from error
        if resources:
            transport_digest, transport_size = _file_digest(encoded)
            envelope.update(format_version=3, transport_sha256=transport_digest,
                            transport_bytes=transport_size, resources=resources)
            payload = encoded
        if len(_encode(envelope)) > limits.metadata_bytes:
            raise PackageError("transport envelope size limit exceeded")
        temporary = root / "output.vbot"
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=9) as archive:
            info = zipfile.ZipInfo("envelope.json", (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, _encode(envelope), compress_type=archive.compression,
                             compresslevel=archive.compresslevel)
            # A filename applies ZipFile's compression level and a fixed epoch;
            # an explicit ZipInfo would otherwise default to stored entries.
            member = "payload.bin" if resources else "payload.tar"
            # Payloads are capped at 1 GiB. Forced ZIP64 headers vary across Python versions.
            with archive.open(member, "w") as target, payload.open("rb") as stream:
                shutil.copyfileobj(stream, target)
            archive.getinfo(member).create_system = 3
            archive.getinfo(member).external_attr = (stat.S_IFREG | 0o644) << 16
        result = validate(temporary, limits, parent=root)
        publish(temporary, output, overwrite=overwrite)
        return result
