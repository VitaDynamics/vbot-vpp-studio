# S100 硬件 VPU 编解码模板（`codec.vpu.v1`）

<p align="center"><a href="README.md">English</a> | 中文</p>

在打包生成 `.vbot` 之前，请在配套的 S100 系统镜像或交叉编译 sysroot 中将 `device/codec_decode.c` 编译为 AArch64 ELF 可执行文件：

```bash
gcc -O2 -I/usr/hobot/include device/codec_decode.c -L/usr/hobot/lib -lmultimedia -o device/codec_decode
```

地瓜机器人 S100 硬件编解码官方文档：
- 中文：https://developer.d-robotics.cc/rdk_s_doc/Advanced_development/multimedia_development/S100/codec
- English：https://developer.d-robotics.cc/rdk_s_doc/en/Advanced_development/multimedia_development/S100/codec
