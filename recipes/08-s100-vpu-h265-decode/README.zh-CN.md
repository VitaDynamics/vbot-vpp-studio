# 08-s100-vpu-h265-decode：地瓜 S100 硬件 VPU H.265 直解（`codec.vpu.v1`）

<p align="center"><a href="README.md">English</a> | 中文</p>

**涉及能力**：`codec.vpu.v1`, `device.streams.v1`, `camera.left.video.h265.quarter.v1`

演示启动在 `components.device.executables` 中声明的 AArch64 原生程序，并将相机 H.265 码流实时送入地瓜 S100 硬件 VPU 进行硬解码。

完整参考代码见 [`recipe.py`](recipe.py)。
