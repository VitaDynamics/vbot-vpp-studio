# VPU Codec App Template (`codec.vpu.v1`)

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

Before packing into `.vbot`, compile `device/codec_decode.c` into an AArch64 ELF binary on a matching S100 image/sysroot:

```bash
gcc -O2 -I/usr/hobot/include device/codec_decode.c -L/usr/hobot/lib -lmultimedia -o device/codec_decode
```

Official D-Robotics S100 Codec API documentation:
- English: https://developer.d-robotics.cc/rdk_s_doc/en/Advanced_development/multimedia_development/S100/codec
- 中文: https://developer.d-robotics.cc/rdk_s_doc/Advanced_development/multimedia_development/S100/codec
