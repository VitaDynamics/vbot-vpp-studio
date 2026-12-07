# 06-camera-and-audio-streams：相机 JPEG 抓拍、标定查询、H.265 流、麦克风 PCM 与遥控器 ADPCM

<p align="center"><a href="README.md">English</a> | 中文</p>

**涉及能力**：`device.data.v1`, `device.streams.v1`, `camera.left.calibration.v1`, `camera.jpeg.v1`, `camera.left.video.h265.quarter.v1`, `audio.microphone.v1`, `audio.remote.utterances.v1`, `system.firmware_version.motor.v1`

演示查询电机固件与相机标定参数、按 1 Hz 限频抓拍双目 JPEG 图像（**适合拍照、抓拍等静图类应用**），以及消费 H.265 视频流（**适合实时视频、录像与连续视觉类任务**）、麦克风 PCM 流与遥控器 ADPCM 录音流。

完整参考代码见 [`recipe.py`](recipe.py)。
