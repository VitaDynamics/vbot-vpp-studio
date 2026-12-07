# 01-actions-expression-earlight：动作、表情、耳灯、基础运动与输入打断

<p align="center"><a href="README.md">English</a> | 中文</p>

**涉及能力**：`robot.operations.v1`, `robot.operations.loop.v1`, `input.interrupt.v1`

演示机器人预设动作（`components="motion"` 单独执行、单次与循环）、按预设名称展示表情（完整 27 项目录见 `catalog/actions.json`）、RGB 耳灯动效、跨模态自由混搭与随机组合编排（`run_random_combo`）、头部与基础姿态控制，以及监听用户输入打断事件并及时清理任务。

完整参考代码见 [`recipe.py`](recipe.py)。
