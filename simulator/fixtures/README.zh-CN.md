# 仿真器测试素材（Fixtures）

<p align="center"><a href="README.md">English</a> | 中文</p>

供 `simulator/mock_runtime` 本地测试与虚拟 U 盘挂载使用的轻量级标准素材：

- `sample_16k_mono.wav`：200 ms、16 kHz、单声道 PCM16 WAV 音频，适用于 `audio.session.v1` / `audio.file.v1` 测试。
- `sample_tone_16k.wav`：500 ms、16 kHz、单声道 440 Hz 正弦波 WAV 音频，适用于音频信号/播放验收测试。
- `sample_image.jpg`：最小合法 JPEG 图片，适用于 `display.image.v1` / `display.slideshow.v1` 测试。
- `sample_anim.gif`：最小合法 GIF89a 动图，适用于 `display.image.animated.v1` 测试。
- `sample_anim_multiframe.gif`：合法 3 帧循环 GIF89a 动图（含 `NETSCAPE2.0` 循环扩展），适用于动图轮播与转场测试。
- `sample_h265_annexb.h265`：含完整 Annex-B VPS+SPS+PPS+IDR 结构的 H.265 测试码流（3 个 GOP），适用于 `camera.*.video.h265*.v1` 管道测试。
