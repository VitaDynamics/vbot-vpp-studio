# 10-bev-map-and-depth-streams: Read-Only BEV Occupancy Grid & Rectified Depth Streams

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

**Capabilities**: `device.streams.v1`, `perception.bev_map.v1`, `perception.depth.v1`

Demonstrates streaming the local 2D LiDAR BEV max-z occupancy grid (`robot.vision.open_bev_map`, `128x128` uint8 in `base_link`, up to 10 Hz with `max_hz` downsampling) and rectified `stereo_right` metric depth (`robot.vision.open_depth`, little-endian `16UC1` in mm, `0` = invalid) with 3D `camera_to_body` projection and graceful fallback when `camera_calibration` is `None`.

Recommended `limits.resource_profile`: `perception-small-v1`.

See [`recipe.py`](recipe.py) for the complete runnable snippet.
