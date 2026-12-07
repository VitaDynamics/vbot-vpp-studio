# 02-tts-and-pcm-streaming：TTS 语音播报、16 kHz PCM 推流与音频焦点仲裁

<p align="center"><a href="README.md">English</a> | 中文</p>

**涉及能力**：`tts.speak.v1`, `audio.session.v1`, `audio.position.v1`, `audio.focus.v1`

演示 TTS 语音播报、16 kHz 单声道 s16LE 原始 PCM 推流、播放进度查询，以及通过 `watch_focus` 响应音频焦点被系统抢占的场景。

完整参考代码见 [`recipe.py`](recipe.py)。
