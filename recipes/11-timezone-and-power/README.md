# Local time and power saving

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

Use the helpers in [recipe.py](recipe.py) independently.

1. Use `local_now()` for a device-local schedule or `city_now("Europe/London")` for a fixed city. Neither needs a capability. The device supplies its time zone database. Handle `ZoneInfoNotFoundError` if a named zone is unavailable. Use explicit UTC for storage and remove any extra manual offset from local times.
2. Declare `"required_capabilities": ["device.data.v1", "system.power_state.v1"]` under `compatibility`. For a snapshot, use `sample = await robot.data.get("system.power_state.v1", ctx)` and read `sample.value.in_power_saving`. Snapshots may be cached. Run `await monitor_power(robot, on_change)` to subscribe. The example skips duplicate heartbeats and resubscribes after three seconds of silence. Once the first callback starts, the monitor calls `on_change(None)` on loss of state or cancellation. The SDK still emits only Booleans. Start paused and resume only when `saving is False` and the sensor has fresh data.
3. Add `system.power_control.v1` only for explicit operator commands. Entering power saving can cause automatic lie-down. Confirm safe surroundings first. Call `await request_power_change(robot, enabled)` with a Boolean. A return value of `None` means accepted. Do not resend automatically on timeout. A new subscription after acceptance avoids buffered pre-request frames. On wake, wait for `False` and then fresh sensor data.

The mock host records `host.device.power_saving_request`. Simulate a state transition separately with `host.device.set_power_saving(True)` or `False`. The simulator uses the development machine's time zone.
