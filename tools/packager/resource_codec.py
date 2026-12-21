"""Build-host resource codecs. Transport decoding never imports App code."""

import array
import ctypes as c
import ctypes.util
from functools import lru_cache
import hashlib
import io
import os
import shutil
import stat
import struct
import sys
import tarfile
import zipfile
from pathlib import Path

from file_ops import open_source


class TransportError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise TransportError(message)


def _safe_path(path):
    return (isinstance(path, str) and 0 < len(path.encode()) <= 256 and not path.startswith("/")
            and "\\" not in path and ":" not in path and all(ord(ch) >= 32 for ch in path)
            and all(p not in ("", ".", "..") for p in path.split("/")))


class Slice(io.RawIOBase):
    def __init__(self, stream, offset, size):
        self.stream, self.offset, self.size, self.position = stream, offset, size, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        offset += self.position if whence == 1 else self.size if whence == 2 else 0
        require(0 <= offset <= self.size, "resource seek outside encoded range")
        self.position = offset
        return offset

    def read(self, size=-1):
        size = self.size - self.position if size < 0 else min(size, self.size - self.position)
        self.stream.seek(self.offset + self.position)
        data = self.stream.read(size)
        require(len(data) == size, "truncated encoded resource")
        self.position += len(data)
        return data


class Writer:
    def __init__(self, stream, limit):
        self.stream, self.limit, self.count = stream, limit, 0

    def write(self, data):
        require(len(data) <= self.limit - self.count, "decoded resource exceeds declared size")
        self.stream.write(data)
        self.count += len(data)


def _library(name):
    if os.name == "nt":
        dll = Path(__file__).resolve().parents[2] / "runtime" / "native" / f"lib{name}.dll"
        path = str(dll) if dll.is_file() else None
    else:
        path = ctypes.util.find_library(name)
    require(path is not None, f"build host requires lib{name}")
    try:
        return c.CDLL(path)
    except OSError as error:
        raise TransportError(f"cannot load build-host lib{name}") from error


def _bind(lib, name, args, result):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn


class Buffer(c.Structure):
    _fields_ = [("data", c.c_void_p), ("size", c.c_size_t), ("pos", c.c_size_t)]


@lru_cache()
def _zstd():
    lib = _library("zstd")
    for name in ("C", "D"):
        _bind(lib, f"ZSTD_create{name}Stream", [], c.c_void_p)
        _bind(lib, f"ZSTD_free{name}Stream", [c.c_void_p], c.c_size_t)
    _bind(lib, "ZSTD_initCStream", [c.c_void_p, c.c_int], c.c_size_t)
    _bind(lib, "ZSTD_initDStream", [c.c_void_p], c.c_size_t)
    _bind(lib, "ZSTD_DCtx_setParameter", [c.c_void_p, c.c_int, c.c_int], c.c_size_t)
    _bind(lib, "ZSTD_compressStream", [c.c_void_p, c.POINTER(Buffer), c.POINTER(Buffer)], c.c_size_t)
    _bind(lib, "ZSTD_decompressStream", [c.c_void_p, c.POINTER(Buffer), c.POINTER(Buffer)], c.c_size_t)
    _bind(lib, "ZSTD_endStream", [c.c_void_p, c.POINTER(Buffer)], c.c_size_t)
    _bind(lib, "ZSTD_isError", [c.c_size_t], c.c_uint)
    return lib


def _zstd_stream(source, destination, encode=False):
    lib = _zstd()
    ctx = lib.ZSTD_createCStream() if encode else lib.ZSTD_createDStream()
    require(ctx, "cannot allocate zstd context")
    def check(value):
        require(not lib.ZSTD_isError(value), "invalid zstd stream or window exceeds 8 MiB")
        return value
    output = c.create_string_buffer(65536)
    ended = False
    try:
        check(lib.ZSTD_initCStream(ctx, 9) if encode else lib.ZSTD_initDStream(ctx))
        if not encode:
            check(lib.ZSTD_DCtx_setParameter(ctx, 100, 23))  # ZSTD_d_windowLogMax
        while chunk := source.read(65536):
            require(not ended, "trailing zstd bytes or concatenated frames")
            data = c.create_string_buffer(chunk)
            inp = Buffer(c.cast(data, c.c_void_p), len(chunk), 0)
            draining = False
            while inp.pos < inp.size or draining:
                out = Buffer(c.cast(output, c.c_void_p), len(output), 0)
                previous = inp.pos
                code = check((lib.ZSTD_compressStream if encode else lib.ZSTD_decompressStream)(ctx, c.byref(out), c.byref(inp)))
                destination.write(output.raw[:out.pos])
                draining = not encode and out.pos == out.size
                if not encode and code == 0:
                    require(inp.pos == inp.size, "trailing zstd bytes")
                    ended = True
                    break
                if not encode and inp.pos == inp.size and out.pos == 0:
                    break
                require(inp.pos != previous or out.pos, "stalled zstd stream")
        if encode:
            while True:
                out = Buffer(c.cast(output, c.c_void_p), len(output), 0)
                code = check(lib.ZSTD_endStream(ctx, c.byref(out)))
                destination.write(output.raw[:out.pos])
                if code == 0:
                    break
        else:
            require(ended, "truncated zstd stream")
    finally:
        (lib.ZSTD_freeCStream if encode else lib.ZSTD_freeDStream)(ctx)


def _wave_layout(path):
    size = path.stat().st_size
    with path.open("rb") as stream:
        header = stream.read(12)
        require(len(header) == 12 and header[:4] == b"RIFF" and header[8:] == b"WAVE"
                and struct.unpack_from("<I", header, 4)[0] + 8 == size, "FLAC transport requires RIFF PCM WAV")
        position, fmt, data = 12, None, None
        while position + 8 <= size:
            stream.seek(position)
            kind, length = struct.unpack("<4sI", stream.read(8))
            require(length <= size - position - 8, "invalid WAV chunk")
            if kind == b"fmt ":
                require(fmt is None and length >= 16, "invalid WAV fmt")
                fmt = struct.unpack("<HHIIHH", stream.read(16))
            elif kind == b"data":
                require(data is None, "multiple WAV data chunks")
                data = position + 8, length
            position += 8 + length + (length & 1)
        require(position == size and fmt and data, "incomplete WAV chunks")
        encoding, channels, rate, byte_rate, align, bits = fmt
        require(encoding == 1 and bits == 16 and 1 <= channels <= 8 and 0 < rate <= 655350
                and align == channels * 2 and byte_rate == rate * align and data[1] % align == 0,
                "FLAC transport supports PCM16 WAV, 1..8 channels")
        require(data[0] <= 65536 and size - sum(data) <= 65536, "WAV metadata exceeds transport limit")
        stream.seek(0)
        prefix = stream.read(data[0])
        stream.seek(sum(data))
        suffix = stream.read()
    return prefix, suffix, channels, rate, data[1] // align


@lru_cache()
def _flac():
    lib = _library("FLAC")
    ptr, uint, boolean = c.c_void_p, c.c_uint, c.c_int
    _bind(lib, "FLAC__stream_encoder_new", [], ptr)
    _bind(lib, "FLAC__stream_encoder_delete", [ptr], None)
    for field in ("verify", "channels", "bits_per_sample", "sample_rate", "compression_level"):
        _bind(lib, "FLAC__stream_encoder_set_" + field, [ptr, uint], boolean)
    _bind(lib, "FLAC__stream_encoder_set_total_samples_estimate", [ptr, c.c_uint64], boolean)
    _bind(lib, "FLAC__stream_encoder_init_file", [ptr, c.c_char_p, ptr, ptr], c.c_int)
    _bind(lib, "FLAC__stream_encoder_process_interleaved", [ptr, c.POINTER(c.c_int32), uint], boolean)
    _bind(lib, "FLAC__stream_encoder_finish", [ptr], boolean)
    _bind(lib, "FLAC__stream_decoder_new", [], ptr)
    _bind(lib, "FLAC__stream_decoder_delete", [ptr], None)
    _bind(lib, "FLAC__stream_decoder_set_md5_checking", [ptr, boolean], boolean)
    _bind(lib, "FLAC__stream_decoder_set_metadata_ignore_all", [ptr], boolean)
    _bind(lib, "FLAC__stream_decoder_init_stream", [ptr] * 10, c.c_int)
    _bind(lib, "FLAC__stream_decoder_process_until_end_of_stream", [ptr], boolean)
    _bind(lib, "FLAC__stream_decoder_finish", [ptr], boolean)
    _bind(lib, "FLAC__stream_decoder_get_decode_position", [ptr, c.POINTER(c.c_uint64)], boolean)
    for field in ("channels", "bits_per_sample", "sample_rate", "blocksize", "state"):
        _bind(lib, "FLAC__stream_decoder_get_" + field, [ptr], uint)
    return lib


def _flac_encode(path, output):
    prefix, suffix, channels, rate, frames = _wave_layout(path)
    lib = _flac()
    encoder = lib.FLAC__stream_encoder_new()
    require(encoder, "cannot allocate FLAC encoder")
    try:
        for field, value in [("verify", 1), ("channels", channels), ("bits_per_sample", 16),
                             ("sample_rate", rate), ("compression_level", 8), ("total_samples_estimate", frames)]:
            require(getattr(lib, "FLAC__stream_encoder_set_" + field)(encoder, value), "unsupported FLAC encoder parameters")
        require(lib.FLAC__stream_encoder_init_file(encoder, os.fsencode(output), None, None) == 0, "FLAC encoder initialization failed")
        with path.open("rb") as stream:
            stream.seek(len(prefix))
            remaining = frames
            while remaining:
                count = min(4096, remaining)
                samples = array.array("h", stream.read(count * channels * 2))
                if sys.byteorder != "little":
                    samples.byteswap()
                values = array.array("i", samples)
                buffer = (c.c_int32 * len(values)).from_buffer(values)
                require(lib.FLAC__stream_encoder_process_interleaved(encoder, buffer, count), "FLAC encoding failed")
                remaining -= count
        require(lib.FLAC__stream_encoder_finish(encoder), "FLAC verification failed")
    finally:
        lib.FLAC__stream_encoder_delete(encoder)
    return {"wav_prefix": prefix.hex(), "wav_suffix": suffix.hex()}


def _flac_decode(source, destination, spec):
    lib = _flac()
    decoder = lib.FLAC__stream_decoder_new()
    require(decoder, "cannot allocate FLAC decoder")
    errors = []
    read_type = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_void_p, c.POINTER(c.c_size_t), c.c_void_p)
    tell_type = c.CFUNCTYPE(c.c_int, c.c_void_p, c.POINTER(c.c_uint64), c.c_void_p)
    write_type = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_void_p, c.POINTER(c.POINTER(c.c_int32)), c.c_void_p)
    error_type = c.CFUNCTYPE(None, c.c_void_p, c.c_int, c.c_void_p)
    @read_type
    def read(_, buffer, count, __):
        try:
            data = source.read(min(count[0], 65536))
            count[0] = len(data)
            c.memmove(buffer, data, len(data))
            return 0 if data else 1
        except Exception as error:
            errors.append(error)
            return 2
    @tell_type
    def tell(_, offset, __):
        offset[0] = source.tell()
        return 0
    @write_type
    def write(ctx, _, buffers, __):
        try:
            channels = lib.FLAC__stream_decoder_get_channels(ctx)
            block = lib.FLAC__stream_decoder_get_blocksize(ctx)
            require(lib.FLAC__stream_decoder_get_bits_per_sample(ctx) == 16 and 1 <= channels <= 8
                    and 0 < block <= 65535, "unsupported decoded FLAC format")
            require(block * channels * 2 <= destination.limit - destination.count, "FLAC output exceeds declared size")
            planes = [array.array("i", c.string_at(buffers[ch], block * 4)) for ch in range(channels)]
            pcm = array.array("h", (planes[ch][i] for i in range(block) for ch in range(channels)))
            if sys.byteorder != "little":
                pcm.byteswap()
            destination.write(pcm.tobytes())
            return 0
        except Exception as error:
            errors.append(error)
            return 1
    @error_type
    def error(_, status, __):
        errors.append(TransportError(f"FLAC integrity error {status}"))
    try:
        destination.write(bytes.fromhex(spec["wav_prefix"]))
        require(lib.FLAC__stream_decoder_set_md5_checking(decoder, 1)
                and lib.FLAC__stream_decoder_set_metadata_ignore_all(decoder), "cannot configure FLAC decoder")
        require(lib.FLAC__stream_decoder_init_stream(decoder, read, None, tell, None, None,
                                                    write, None, error, None) == 0, "FLAC decoder initialization failed")
        processed = lib.FLAC__stream_decoder_process_until_end_of_stream(decoder)
        position = c.c_uint64()
        exact = lib.FLAC__stream_decoder_get_decode_position(decoder, c.byref(position)) and position.value == source.size
        finished = lib.FLAC__stream_decoder_finish(decoder)
        require(processed and finished and exact and not errors, "invalid, truncated or trailing FLAC stream")
        destination.write(bytes.fromhex(spec["wav_suffix"]))
    finally:
        lib.FLAC__stream_decoder_delete(decoder)


def _zip_decode(source, destination):
    require(source.size >= 22, "truncated resource ZIP")
    source.seek(max(0, source.size - 65557))
    tail = source.read()
    pos = tail.rfind(b"PK\x05\x06")
    require(pos >= 0 and pos + 22 <= len(tail), "missing resource ZIP directory")
    _, disk, start, count, total, size, offset, comment = struct.unpack_from("<4s4H2LH", tail, pos)
    require(not disk and not start and count == total == 1 and size <= 65536
            and pos + 22 + comment == len(tail) and offset + size == source.size - len(tail) + pos,
            "resource ZIP must contain one ordinary file")
    source.seek(0)
    with zipfile.ZipFile(source) as archive:
        entry = archive.infolist()[0]
        require(not entry.flag_bits & ~0x080e and not entry.flag_bits & 1
                and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and entry.file_size == destination.limit
                and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG)
                and not entry.is_dir(), "unsupported resource ZIP entry")
        require(_safe_path(entry.filename), "unsafe resource ZIP path")
        source.seek(entry.header_offset)
        header = source.read(30)
        require(len(header) == 30 and header[:4] == b"PK\x03\x04"
                and struct.unpack_from("<H", header, 6)[0] == entry.flag_bits
                and struct.unpack_from("<H", header, 8)[0] == entry.compress_type,
                "resource ZIP local header mismatch")
        name_length, extra_length = struct.unpack_from("<HH", header, 26)
        data_start = entry.header_offset + 30 + name_length + extra_length
        require(data_start <= offset and entry.compress_size <= offset - data_start,
                "resource ZIP data range invalid")
        with archive.open(entry) as stream:
            while chunk := stream.read(65536):
                destination.write(chunk)


def import_resource(source, target, codec, limit, member=None):
    """Import an explicitly declared build input; compressed assets are not guessed."""
    require(codec in ("none", "zip", "zstd"), "unsupported resource input codec")
    require(member is None or codec == "zip" and isinstance(member, str), "member requires ZIP input")
    fd = open_source(source)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_size <= 512 * 1024 * 1024, "invalid resource input file")
        with os.fdopen(fd, "rb", closefd=False) as stream, target.open("xb") as destination:
            writer = Writer(destination, limit)
            if codec == "zstd":
                _zstd_stream(stream, writer)
            elif codec == "none":
                while chunk := stream.read(65536):
                    writer.write(chunk)
            else:
                stream.seek(max(0, info.st_size - 65557))
                tail = stream.read()
                pos = tail.rfind(b"PK\x05\x06")
                require(pos >= 0 and pos + 22 <= len(tail), "missing input ZIP directory")
                _, disk, start, count, total, size, offset, comment = struct.unpack_from("<4s4H2LH", tail, pos)
                require(not disk and not start and 0 < count == total <= 10000 and size <= 1024 * 1024
                        and pos + 22 + comment == len(tail) and offset + size == info.st_size - len(tail) + pos,
                        "unsupported input ZIP directory")
                stream.seek(0)
                with zipfile.ZipFile(stream) as archive:
                    names, entries = set(), []
                    for entry in archive.infolist():
                        name = entry.filename.rstrip("/")
                        require(_safe_path(name) and entry.filename not in names,
                                "unsafe or duplicate input ZIP path")
                        names.add(entry.filename)
                        require(not entry.flag_bits & 1 and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                                and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG, stat.S_IFDIR),
                                "unsupported input ZIP member")
                        if not entry.is_dir():entries.append(entry)
                    chosen = [entry for entry in entries if entry.filename == member] if member else entries
                    require(len(chosen) == 1 and chosen[0].file_size <= limit,
                            "ZIP input needs one selected file within the decoded size limit")
                    with archive.open(chosen[0]) as decoded:
                        while chunk := decoded.read(65536):writer.write(chunk)
            return writer.count
    finally:
        os.close(fd)


def _copy_count(source, destination, size):
    while size:
        chunk = source.read(min(size, 65536))
        require(chunk, "truncated transport")
        destination.write(chunk)
        size -= len(chunk)


def check_envelope(envelope, limit, files):
    require(set(envelope) == {"format_version", "payload_sha256", "payload_bytes", "transport_sha256",
                             "transport_bytes", "resources"}, "invalid transport envelope fields")
    require(type(envelope["format_version"]) is int and envelope["format_version"] == 3, "invalid resource transport version")
    for name in ("payload_bytes", "transport_bytes"):
        require(type(envelope[name]) is int and 0 < envelope[name] <= limit, "invalid transport size")
    for name in ("payload_sha256", "transport_sha256"):
        value = envelope[name]
        require(isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value), "invalid transport digest")
    resources = envelope["resources"]
    require(isinstance(resources, list) and 0 < len(resources) <= files, "invalid resource count")
    previous, encoded, paths = 0, 0, set()
    for spec in resources:
        require(isinstance(spec, dict) and spec.get("codec") in ("none", "zip", "zstd", "flac"), "unsupported resource codec")
        keys = {"path", "codec", "offset", "decoded_bytes", "encoded_bytes"}
        if spec["codec"] == "flac":
            keys |= {"wav_prefix", "wav_suffix"}
        require(set(spec) == keys, "invalid resource fields")
        for key in ("offset", "decoded_bytes", "encoded_bytes"):
            require(type(spec[key]) is int and 0 <= spec[key] <= limit, "invalid resource size/offset")
        if spec["codec"] == "flac":
            for key in ("wav_prefix", "wav_suffix"):
                text = spec[key]
                require(isinstance(text, str) and len(text) <= 131072 and len(text) % 2 == 0
                        and all(c in "0123456789abcdef" for c in text), "invalid WAV metadata")
            require(sum(len(spec[k]) // 2 for k in ("wav_prefix", "wav_suffix")) <= spec["decoded_bytes"], "WAV metadata exceeds decoded size")
        path = spec["path"]
        require(_safe_path(path) and path.startswith("resources/") and path not in paths,
                "invalid or duplicate resource path")
        paths.add(path)
        offset, decoded, packed = spec["offset"], spec["decoded_bytes"], spec["encoded_bytes"]
        require(offset >= max(512, previous) and offset % 512 == 0 and offset <= envelope["payload_bytes"]
                and decoded <= envelope["payload_bytes"] - offset,
                "overlapping or out-of-bounds resource")
        encoded += offset - previous + packed
        require(encoded <= envelope["transport_bytes"], "resource exceeds transport")
        previous = offset + decoded
    require(encoded + envelope["payload_bytes"] - previous == envelope["transport_bytes"], "transport layout size mismatch")


def restore(transport, payload, envelope, limit, files):
    check_envelope(envelope, limit, files)
    require(transport.stat().st_size == envelope["transport_bytes"], "transport size mismatch")
    digest = hashlib.sha256()
    with transport.open("rb") as stream:
        while chunk := stream.read(65536):
            digest.update(chunk)
    require(digest.hexdigest() == envelope["transport_sha256"], "transport digest mismatch")
    previous, encoded = 0, 0
    with transport.open("rb") as source, payload.open("xb") as output:
        for spec in envelope["resources"]:
            gap = spec["offset"] - previous
            source.seek(encoded)
            _copy_count(source, output, gap)
            encoded += gap
            view = Slice(source, encoded, spec["encoded_bytes"])
            writer = Writer(output, spec["decoded_bytes"])
            codec = spec["codec"]
            if codec == "none":
                _copy_count(view, writer, view.size)
            elif codec == "zstd":
                _zstd_stream(view, writer)
            elif codec == "zip":
                _zip_decode(view, writer)
            else:
                _flac_decode(view, writer, spec)
            require(writer.count == writer.limit, "decoded resource size mismatch")
            previous = spec["offset"] + spec["decoded_bytes"]
            encoded += spec["encoded_bytes"]
        source.seek(encoded)
        _copy_count(source, output, envelope["payload_bytes"] - previous)
    with payload.open("rb") as stream:
        for spec in envelope["resources"]:
            stream.seek(spec["offset"] - 512)
            header = stream.read(512)
            name = header[:100].split(b"\0", 1)[0]
            prefix = header[345:500].split(b"\0", 1)[0]
            if prefix:
                name = prefix + b"/" + name
            try:
                size = int(header[124:136].strip(b"\0 "), 8)
            except ValueError as error:
                raise TransportError("invalid resource TAR size") from error
            require(name.decode("utf-8") == spec["path"] and size == spec["decoded_bytes"]
                    and header[156:157] in (b"0", b"\0"), "resource declaration differs from TAR member")


def encode(payload, transport, policy, overrides):
    resources, previous = [], 0
    with tarfile.open(payload) as archive, payload.open("rb") as source, transport.open("xb") as output:
        for member in archive:
            if not member.isfile() or not member.name.startswith("resources/"):
                continue
            codec = overrides.get(member.name, policy)
            if codec == "flac" and member.name not in overrides and not member.name.lower().endswith(".wav"):
                continue
            if codec == "auto":
                codec = "flac" if member.name.lower().endswith(".wav") else "none"
            if codec == "none":
                continue
            raw, packed = transport.with_suffix(".raw"), transport.with_suffix(".encoded")
            try:
                with archive.extractfile(member) as stream, raw.open("wb") as destination:
                    shutil.copyfileobj(stream, destination, 65536)
                extra = {}
                if codec == "flac":
                    try:
                        _wave_layout(raw)
                    except TransportError:
                        if overrides.get(member.name, policy) == "auto":
                            continue
                        raise
                    extra = _flac_encode(raw, packed)
                elif codec == "zstd":
                    with raw.open("rb") as stream, packed.open("wb") as destination:
                        _zstd_stream(stream, destination, encode=True)
                elif codec == "zip":
                    with zipfile.ZipFile(packed, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
                        with z.open("data", "w") as destination, raw.open("rb") as stream:
                            shutil.copyfileobj(stream, destination, 65536)
                        z.getinfo("data").create_system = 3
                else:
                    raise TransportError("unsupported resource codec")
                # Automatic policy never increases transfer size.
                if overrides.get(member.name, policy) == "auto" and packed.stat().st_size >= member.size:
                    continue
                source.seek(previous)
                _copy_count(source, output, member.offset_data - previous)
                with packed.open("rb") as stream:
                    shutil.copyfileobj(stream, output, 65536)
                resources.append({"path": member.name, "codec": codec, "offset": member.offset_data,
                                  "decoded_bytes": member.size, "encoded_bytes": packed.stat().st_size, **extra})
                previous = member.offset_data + member.size
            finally:
                raw.unlink(missing_ok=True)
                packed.unlink(missing_ok=True)
        source.seek(previous)
        shutil.copyfileobj(source, output, 65536)
    return resources
