# 本地时间与低功耗

<p align="center"><a href="README.md">English</a> | 中文</p>

按需选用 [recipe.py](recipe.py) 中的函数。

1. 按设备本地时间调度用 `local_now()`，按指定城市调度用 `city_now("Europe/London")`。两者都无需声明权限。时区库由设备提供，缺少目标城市时应处理 `ZoneInfoNotFoundError`。存储时间建议显式使用 UTC，本地时间无需再手动加偏移。
2. 在 `compatibility` 中声明 `"required_capabilities": ["device.data.v1", "system.power_state.v1"]`。需要快照时调用 `sample = await robot.data.get("system.power_state.v1", ctx)`，读取 `sample.value.in_power_saving`。快照可复用缓存。持续监测时调用 `await monitor_power(robot, on_change)`。示例在首帧和状态变化时调用异步处理函数，忽略重复心跳。连续 3 秒无帧时重新订阅。首帧回调开始后，断流或取消监测会触发 `on_change(None)`，SDK 只提供布尔值。初始、未知和低功耗时暂停采样，仅在 `saving is False` 且传感器恢复出帧后继续。
3. 仅在提供用户主动操作时增加 `system.power_control.v1`。进入低功耗可能触发自动趴下，先确认周围安全。调用 `await request_power_change(robot, enabled)` 时传入布尔值。返回 `None` 只表示已受理，超时后请勿自动重发。可在受理后重新订阅以排除旧队列中的帧。退出时等到 `False`，再等待目标传感器的新数据。

模拟器用 `host.device.power_saving_request` 记录请求。通过 `host.device.set_power_saving(True)` 或 `False` 单独模拟状态变化。本地运行时使用开发机时区。
