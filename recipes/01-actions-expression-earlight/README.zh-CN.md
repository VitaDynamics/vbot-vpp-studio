# 01-actions-expression-earlight：动作、表情、耳灯、基础运动与输入打断

<p align="center"><a href="README.md">English</a> | 中文</p>

**涉及能力**：`robot.operations.v1`, `robot.operations.loop.v1`, `input.interrupt.v1`

演示机器人预设动作（`components="motion"` 单独执行、单次与循环）、按预设名称展示表情（完整 22 项目录见 `catalog/actions.json`）、RGB 耳灯动效、跨模态自由混搭与随机组合编排（`run_random_combo`）、头部与基础姿态控制，以及监听用户输入打断事件并及时清理任务。

`robot.motion.head(pitch, yaw, task_id, ctx)` 使用弧度，方向以机器人自身为准。`pitch` 低头为正、抬头为负，`yaw` 左转为正、右转为负。示例中的 `(0.1, 0.0)` 表示稍微低头，`(0.0, 0.0)` 表示回中。

完整参考代码见 [`recipe.py`](recipe.py)。
