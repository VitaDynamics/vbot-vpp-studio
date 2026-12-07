# 06-camera-and-audio-streams: Camera JPEG Capture, Calibration, H.265 Stream, Mic PCM & Remote ADPCM

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

**Capabilities**: `device.data.v1`, `device.streams.v1`, `camera.left.calibration.v1`, `camera.jpeg.v1`, `camera.left.video.h265.quarter.v1`, `audio.microphone.v1`, `audio.remote.utterances.v1`, `system.firmware_version.motor.v1`

Demonstrates querying motor firmware and camera calibration, capturing stereo JPEG frames (1 Hz limit — **recommended for photo / snapshot apps**), and consuming H.265 video (**recommended for continuous video / streaming / recording tasks**), microphone PCM, and remote ADPCM streams.

See [`recipe.py`](recipe.py) for the complete runnable snippet.
