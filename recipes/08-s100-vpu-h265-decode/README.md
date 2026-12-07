# 08-s100-vpu-h265-decode: Direct S100 Hardware VPU H.265 Decoding (`codec.vpu.v1`)

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

**Capabilities**: `codec.vpu.v1`, `device.streams.v1`, `camera.left.video.h265.quarter.v1`

Demonstrates launching an AArch64 native helper declared in `components.device.executables` and piping camera H.265 frames into S100 hardware VPU decoding.

See [`recipe.py`](recipe.py) for the complete runnable snippet.
