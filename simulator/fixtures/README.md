# Simulator Test Fixtures

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

Lightweight sample assets for local `simulator/mock_runtime` testing:

- `sample_16k_mono.wav`: 200 ms 16 kHz mono PCM16 WAV for `audio.session.v1` / `audio.file.v1` tests.
- `sample_tone_16k.wav`: 500 ms 16 kHz mono 440 Hz sine-tone WAV for audible/signal playback tests.
- `sample_image.jpg`: Minimal valid JPEG for `display.image.v1` / `display.slideshow.v1` tests.
- `sample_anim.gif`: Minimal valid GIF89a for `display.image.animated.v1` tests.
- `sample_anim_multiframe.gif`: Valid 3-frame animated GIF89a (`NETSCAPE2.0` loop) for animated slideshow/transition tests.
- `sample_h265_annexb.h265`: Annex-B H.265 VPS+SPS+PPS+IDR test bitstream (3 GOPs) for `camera.*.video.h265*.v1` pipeline tests.
