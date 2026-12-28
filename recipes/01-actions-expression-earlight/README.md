# 01-actions-expression-earlight: Actions, Expression, EarLight, Motion & Input Interrupt

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

**Capabilities**: `robot.operations.v1`, `robot.operations.loop.v1`, `input.interrupt.v1`

Demonstrates playing robot actions (standalone `components="motion"`, single & loop), showing preset-name expressions (see `catalog/actions.json`), setting RGB ear-light effects, freely mixing or randomly sampling cross-modal combinations (`run_random_combo`), performing head/posture motion, and reacting to user input interrupts.

`robot.motion.head(pitch, yaw, task_id, ctx)` takes angles in radians from the robot's perspective. Positive `pitch` looks down and negative `pitch` looks up. Positive `yaw` turns left and negative `yaw` turns right. The example uses `(0.1, 0.0)` to look slightly down. Use `(0.0, 0.0)` to center the head.

See [`recipe.py`](recipe.py) for the complete runnable snippet.
