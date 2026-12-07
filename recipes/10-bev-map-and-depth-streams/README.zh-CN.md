# 10-bev-map-and-depth-streams：只读 BEV 占用高度栅格与校正深度图流

<p align="center"><a href="README.md">English</a> | 中文</p>

**涉及能力**：`device.streams.v1`, `perception.bev_map.v1`, `perception.depth.v1`

演示如何通过 `robot.vision.open_bev_map` 订阅 `base_link` 机身系局部 2D LiDAR BEV 最大占用高度栅格（`128x128` uint8，支持 `max_hz` 降频），以及通过 `robot.vision.open_depth` 接收 `stereo_right` 校正深度图（`16UC1` 小端序、单位 `mm`、`0` 为无效值），并在 `camera_calibration` 可用时完成到 `base_link` 机身系的 3D 反投影、缺失时平滑降级。

建议在清单中将 `limits.resource_profile` 设为 `perception-small-v1`。

完整参考代码见 [`recipe.py`](recipe.py)。
