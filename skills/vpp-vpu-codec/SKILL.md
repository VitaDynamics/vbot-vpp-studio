---
name: vpp-vpu-codec
description: Build VPP applications that declare codec.vpu.v1 and components.device.executables to run native AArch64 ELF helpers calling D-Robotics S100 hardware VPU hb_mm_mc_* APIs.
---

# S100 Hardware VPU Codec (`codec.vpu.v1`)

Use the launcher selected in `vpp-workspace-setup` for all `python vpp.py` commands. Keep Device code compatible with Python 3.10.

1. **Manifest requirements**:
   - Declare `"codec.vpu.v1"` in `required_capabilities` or `optional_capabilities` (plus `"device.streams.v1"` and target `"camera.{left|right}.video.h265[.half|.quarter].v1"` when decoding live camera video).
   - Set `"limits": {"resource_profile": "perception-small-v1"}`.
   - List every compiled AArch64 little-endian ELF helper in `"components.device.executables"` (max 16 entries, all under `device/`).
2. **Sandbox environment exposed by platform** (do NOT bundle proprietary vendor libraries inside `.vbot`):
   - Devices: `/dev/vpu`, `/dev/ion`
   - Read-only libraries in `/usr/hobot/lib`: `libmultimedia`, `libhbmem`, `libalog`
   - Firmware directory: `/usr/hobot/lib/firmware/libmm`
3. **Official D-Robotics S100 Codec API Reference**:
   - Chinese: https://developer.d-robotics.cc/rdk_s_doc/Advanced_development/multimedia_development/S100/codec
   - English: https://developer.d-robotics.cc/rdk_s_doc/en/Advanced_development/multimedia_development/S100/codec
4. **Reference implementation**: See `templates/vpu-codec-app/` and `recipes/08-s100-vpu-h265-decode/`.
   - Compile on a matching S100 image/sysroot:
     ```bash
     gcc -O2 -I/usr/hobot/include device/codec_decode.c -L/usr/hobot/lib -lmultimedia -o device/codec_decode
     ```
   - Always return every acquired output buffer (`hb_mm_mc_queue_output_buffer`), call `hb_mm_mc_stop` / `hb_mm_mc_release` on exit, and restart the decoder subprocess whenever `frame.metadata.stream_epoch` changes.
