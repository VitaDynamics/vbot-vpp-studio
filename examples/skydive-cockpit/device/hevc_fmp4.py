"""Zero-dependency pure-Python HEVC (H.265) Annex-B to fragmented MP4 (fMP4) remuxer for MSE."""
from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import Iterable

TIMESCALE = 90_000


def _box(box_type: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), box_type) + payload


def _full_box(box_type: bytes, version: int, flags: int, payload: bytes) -> bytes:
    header = struct.pack(">I", ((version & 0xFF) << 24) | (flags & 0xFFFFFF))
    return _box(box_type, header + payload)


def split_annexb_nals(data: bytes) -> list[bytes]:
    """Split an H.265 Annex-B byte buffer into raw NAL unit payloads (without start codes)."""
    nals: list[bytes] = []
    n = len(data)
    i = 0
    start = -1
    while i < n:
        if i + 2 < n and data[i] == 0 and data[i + 1] == 0:
            if data[i + 2] == 1:
                if start >= 0 and i > start:
                    nals.append(data[start:i])
                i += 3
                start = i
                continue
            if i + 3 < n and data[i + 2] == 0 and data[i + 3] == 1:
                if start >= 0 and i > start:
                    nals.append(data[start:i])
                i += 4
                start = i
                continue
        i += 1
    if start >= 0 and start < n:
        nals.append(data[start:n])
    return [nal for nal in nals if len(nal) >= 2]


def nal_unit_type(nal: bytes) -> int:
    return (nal[0] >> 1) & 0x3F


def _rbsp_from_ebsp(data: bytes) -> bytes:
    """Remove H.265 emulation prevention 0x03 bytes from a NAL unit body."""
    out = bytearray()
    zeros = 0
    for b in data:
        if zeros >= 2 and b == 3:
            zeros = 0
            continue
        out.append(b)
        zeros = zeros + 1 if b == 0 else 0
    return bytes(out)


class _BitReader:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self._bit_pos = 0
        self._total_bits = len(data) * 8

    def read_bits(self, count: int) -> int:
        val = 0
        for _ in range(count):
            if self._bit_pos >= self._total_bits:
                return val
            byte_idx = self._bit_pos >> 3
            bit_idx = 7 - (self._bit_pos & 7)
            val = (val << 1) | ((self._data[byte_idx] >> bit_idx) & 1)
            self._bit_pos += 1
        return val

    def read_ue(self) -> int:
        zeros = 0
        while self._bit_pos < self._total_bits and self.read_bits(1) == 0:
            zeros += 1
            if zeros > 31:
                return 0
        if zeros == 0:
            return 0
        return ((1 << zeros) - 1) + self.read_bits(zeros)


@dataclass(frozen=True)
class HevcSpsInfo:
    width: int
    height: int
    profile_space: int
    tier_flag: int
    profile_idc: int
    profile_compat_flags: int
    constraint_bytes: bytes
    level_idc: int
    chroma_format_idc: int
    bit_depth_luma_minus8: int
    bit_depth_chroma_minus8: int
    num_temporal_layers: int
    temporal_id_nested: int

    @property
    def codec_string(self) -> str:
        """RFC 6381 / ISO 14496-15 E.3 hvc1 codec string for browser MSE."""
        space_prefix = ("", "A", "B", "C")[self.profile_space & 3]
        # Bit-reverse 32-bit compatibility flags per ISO 14496-15 Annex E.3
        rev = 0
        for bit in range(32):
            if (self.profile_compat_flags >> (31 - bit)) & 1:
                rev |= 1 << bit
        tier = "H" if self.tier_flag else "L"
        trimmed = self.constraint_bytes.rstrip(b"\x00") or b"\x00"
        constraints = ".".join(f"{b:X}" for b in trimmed)
        return f"hvc1.{space_prefix}{self.profile_idc}.{rev:X}.{tier}{self.level_idc}.{constraints}"


def parse_hevc_sps(sps_nal: bytes) -> HevcSpsInfo:
    """Parse essential dimensions and profile/tier/level fields from an HEVC SPS NAL."""
    rbsp = _rbsp_from_ebsp(sps_nal[2:])
    br = _BitReader(rbsp)

    _vps_id = br.read_bits(4)
    max_sub_layers_minus1 = br.read_bits(3)
    temporal_id_nested = br.read_bits(1)

    profile_space = br.read_bits(2)
    tier_flag = br.read_bits(1)
    profile_idc = br.read_bits(5)
    profile_compat = br.read_bits(32)
    constraint_bytes = bytes(br.read_bits(8) for _ in range(6))
    level_idc = br.read_bits(8)

    sub_prof = [br.read_bits(1) for _ in range(max_sub_layers_minus1)]
    sub_lvl = [br.read_bits(1) for _ in range(max_sub_layers_minus1)]
    if max_sub_layers_minus1 > 0:
        for _ in range(max_sub_layers_minus1, 8):
            br.read_bits(2)
    for i in range(max_sub_layers_minus1):
        if sub_prof[i]:
            br.read_bits(88)
        if sub_lvl[i]:
            br.read_bits(8)

    _sps_id = br.read_ue()
    chroma_format_idc = br.read_ue()
    if chroma_format_idc == 3:
        br.read_bits(1)  # separate_colour_plane_flag

    pic_w = br.read_ue() or 640
    pic_h = br.read_ue() or 360

    conf_win = br.read_bits(1)
    crop_l = crop_r = crop_t = crop_b = 0
    if conf_win:
        crop_l = br.read_ue()
        crop_r = br.read_ue()
        crop_t = br.read_ue()
        crop_b = br.read_ue()

    sub_w = 2 if chroma_format_idc in (1, 2) else 1
    sub_h = 2 if chroma_format_idc == 1 else 1
    width = max(16, pic_w - (crop_l + crop_r) * sub_w)
    height = max(16, pic_h - (crop_t + crop_b) * sub_h)

    bit_depth_luma_minus8 = br.read_ue()
    bit_depth_chroma_minus8 = br.read_ue()

    return HevcSpsInfo(
        width=width,
        height=height,
        profile_space=profile_space,
        tier_flag=tier_flag,
        profile_idc=profile_idc,
        profile_compat_flags=profile_compat,
        constraint_bytes=constraint_bytes,
        level_idc=level_idc,
        chroma_format_idc=chroma_format_idc,
        bit_depth_luma_minus8=bit_depth_luma_minus8,
        bit_depth_chroma_minus8=bit_depth_chroma_minus8,
        num_temporal_layers=max_sub_layers_minus1 + 1,
        temporal_id_nested=temporal_id_nested,
    )


def build_hvcc(sps_info: HevcSpsInfo, vps: bytes, sps: bytes, pps: bytes) -> bytes:
    """Build an ISO/IEC 14496-15 hvcC (HEVCDecoderConfigurationRecord) box."""
    byte1 = ((sps_info.profile_space & 0x3) << 6) | ((sps_info.tier_flag & 0x1) << 5) | (sps_info.profile_idc & 0x1F)
    fixed = (
        struct.pack(">BBI", 1, byte1, sps_info.profile_compat_flags)
        + sps_info.constraint_bytes
        + struct.pack(
            ">BHB",
            sps_info.level_idc,
            0xF000,  # reserved(4)=1111 + min_spatial_segmentation_idc(12)=0
            0xFC,    # reserved(6)=111111 + parallelismType(2)=0
        )
        + struct.pack(
            ">BBB",
            0xFC | (sps_info.chroma_format_idc & 0x03),
            0xF8 | (sps_info.bit_depth_luma_minus8 & 0x07),
            0xF8 | (sps_info.bit_depth_chroma_minus8 & 0x07),
        )
        + struct.pack(
            ">HBB",
            0,  # avgFrameRate = 0 (unspecified)
            ((sps_info.num_temporal_layers & 0x07) << 3)
            | ((sps_info.temporal_id_nested & 0x01) << 2)
            | 3,  # lengthSizeMinusOne = 3 (4-byte NAL length prefix)
            3,  # numOfArrays = 3 (VPS, SPS, PPS)
        )
    )
    assert len(fixed) == 23
    arrays = bytearray()
    for ntype, nal in ((32, vps), (33, sps), (34, pps)):
        # array_completeness=1 (bit 7), reserved=0 (bit 6), NAL_unit_type (bits 5..0)
        arrays.extend(struct.pack(">BHH", 0x80 | ntype, 1, len(nal)))
        arrays.extend(nal)
    return _box(b"hvcC", fixed + bytes(arrays))


def build_init_segment(sps_info: HevcSpsInfo, vps: bytes, sps: bytes, pps: bytes) -> bytes:
    """Build fMP4 initialization segment (ftyp + moov) for MSE video/mp4."""
    ftyp = _box(b"ftyp", b"isom" + struct.pack(">I", 0x200) + b"isomiso6mp41hvc1")

    identity_matrix = struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000)
    mvhd = _full_box(
        b"mvhd",
        0,
        0,
        struct.pack(">4IIH10s", 0, 0, TIMESCALE, 0, 0x00010000, 0x0100, b"\x00" * 10)
        + identity_matrix
        + b"\x00" * 24
        + struct.pack(">I", 2),
    )

    tkhd = _full_box(
        b"tkhd",
        0,
        3,  # track_enabled | track_in_movie
        struct.pack(">5I8sHHHH", 0, 0, 1, 0, 0, b"\x00" * 8, 0, 0, 0, 0)
        + identity_matrix
        + struct.pack(">II", sps_info.width << 16, sps_info.height << 16),
    )

    mdhd = _full_box(b"mdhd", 0, 0, struct.pack(">4IHH", 0, 0, TIMESCALE, 0, 0x55C4, 0))
    hdlr = _full_box(b"hdlr", 0, 0, struct.pack(">I4s12s", 0, b"vide", b"\x00" * 12) + b"VideoHandler\x00")
    vmhd = _full_box(b"vmhd", 0, 1, struct.pack(">4H", 0, 0, 0, 0))
    dref = _full_box(b"dref", 0, 0, struct.pack(">I", 1) + _full_box(b"url ", 0, 1, b""))
    dinf = _box(b"dinf", dref)

    hvcc = build_hvcc(sps_info, vps, sps, pps)
    hvc1_body = (
        b"\x00" * 6
        + struct.pack(">H", 1)  # data_reference_index
        + b"\x00" * 16
        + struct.pack(">HHII", sps_info.width, sps_info.height, 0x00480000, 0x00480000)
        + struct.pack(">IH", 0, 1)
        + b"\x00" * 32  # compressorname
        + struct.pack(">Hh", 0x0018, -1)
        + hvcc
    )
    stsd = _full_box(b"stsd", 0, 0, struct.pack(">I", 1) + _box(b"hvc1", hvc1_body))
    stts = _full_box(b"stts", 0, 0, struct.pack(">I", 0))
    stsc = _full_box(b"stsc", 0, 0, struct.pack(">I", 0))
    stsz = _full_box(b"stsz", 0, 0, struct.pack(">II", 0, 0))
    stco = _full_box(b"stco", 0, 0, struct.pack(">I", 0))
    stbl = _box(b"stbl", stsd + stts + stsc + stsz + stco)
    minf = _box(b"minf", vmhd + dinf + stbl)
    mdia = _box(b"mdia", mdhd + hdlr + minf)
    trak = _box(b"trak", tkhd + mdia)

    trex = _full_box(b"trex", 0, 0, struct.pack(">5I", 1, 1, 3000, 0, 0x01010000))
    mvex = _box(b"mvex", trex)
    moov = _box(b"moov", mvhd + trak + mvex)
    return ftyp + moov


def build_media_segment(
    vcl_nals: Iterable[bytes],
    *,
    seq: int,
    decode_time: int,
    duration: int,
    is_keyframe: bool,
) -> bytes:
    """Build a single-frame fMP4 media segment (moof + mdat) for ultra-low-latency MSE playback."""
    mdat_body = bytearray()
    for nal in vcl_nals:
        mdat_body.extend(struct.pack(">I", len(nal)))
        mdat_body.extend(nal)
    sample_size = len(mdat_body)
    if sample_size == 0:
        return b""

    sample_flags = 0x02000000 if is_keyframe else 0x01010000
    mfhd = _full_box(b"mfhd", 0, 0, struct.pack(">I", seq))
    tfhd = _full_box(b"tfhd", 0, 0x020000, struct.pack(">I", 1))
    tfdt = _full_box(b"tfdt", 1, 0, struct.pack(">Q", max(0, decode_time)))

    # trun flags: data_offset(0x1) | sample_duration(0x100) | sample_size(0x200) | sample_flags(0x400)
    trun_flags = 0x000701
    trun_placeholder = _full_box(
        b"trun", 0, trun_flags, struct.pack(">IiIII", 1, 0, duration, sample_size, sample_flags)
    )
    traf_len = 8 + len(tfhd) + len(tfdt) + len(trun_placeholder)
    moof_len = 8 + len(mfhd) + traf_len
    data_offset = moof_len + 8  # mdat header is 8 bytes

    trun = _full_box(
        b"trun", 0, trun_flags, struct.pack(">IiIII", 1, data_offset, duration, sample_size, sample_flags)
    )
    traf = _box(b"traf", tfhd + tfdt + trun)
    moof = _box(b"moof", mfhd + traf)
    mdat = _box(b"mdat", bytes(mdat_body))
    return moof + mdat


def extract_hevc_access_unit(annexb_frame: bytes) -> tuple[bytes | None, bytes | None, bytes | None, list[bytes], bool]:
    """Extract (vps, sps, pps, vcl_nals, is_keyframe) from one H.265 Annex-B frame."""
    vps = sps = pps = None
    vcl_nals: list[bytes] = []
    is_keyframe = False
    for nal in split_annexb_nals(annexb_frame):
        ntype = nal_unit_type(nal)
        if ntype == 32:
            vps = nal
        elif ntype == 33:
            sps = nal
        elif ntype == 34:
            pps = nal
        elif 0 <= ntype <= 31:
            if ntype in (19, 20, 21):
                is_keyframe = True
            vcl_nals.append(nal)
    return vps, sps, pps, vcl_nals, is_keyframe
