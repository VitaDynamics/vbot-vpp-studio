# 09-teleop-joystick-control: Normalized Joystick Teleop (`robot.teleop.v1`)

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

**Capabilities**: `robot.teleop.v1`

Demonstrates acquiring a `robot.teleop.session(task_id, ctx)`, sending normalized `base_link` joystick commands (`vx`, `vy`, `wz` in `[-1, 1]` with `0.12` deadzone and 50 Hz rate limit), using `move_for()` and `stop()`, and handling `POSTURE_NOT_READY` or `TELEOP_PREEMPTED` cleanly.

See [`recipe.py`](recipe.py) for the complete runnable snippet.
