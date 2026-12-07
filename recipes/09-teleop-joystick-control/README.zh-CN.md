# 09-teleop-joystick-control：归一化摇杆遥控输入（`robot.teleop.v1`）

<p align="center"><a href="README.md">English</a> | 中文</p>

**涉及能力**：`robot.teleop.v1`

演示申请 `robot.teleop.session(task_id, ctx)` 会话、按机身右手系 `base_link` 发送归一化摇杆指令（`vx`/`vy`/`wz` ∈ `[-1, 1]`，0.12 死区与 50 Hz 限频）、使用 `move_for()` 与 `stop()`，以及优雅处理 `POSTURE_NOT_READY` 与人工接管 `TELEOP_PREEMPTED`。

完整参考代码见 [`recipe.py`](recipe.py)。
