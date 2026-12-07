"""Recipe 06: Capture JPEG, read calibration & motor firmware, receive H.265 & mic frames."""
from vbot_app_sdk import CallContext, models
from vbot_app_sdk.broker import Robot


async def sample_media_inputs(robot: Robot) -> dict:
    cal = await robot.camera.calibration.get(CallContext.new(), camera=models.Camera.LEFT)
    fw = await robot.system.motor_firmware.get(CallContext.new())
    jpeg = await robot.camera.capture_jpeg(CallContext.new(), camera=models.Camera.LEFT, width=1280, height=720)

    async with robot.camera.open_video(CallContext.new(), camera=models.Camera.LEFT, profile="quarter") as vstream:
        async with await anext(vstream) as h265_frame:
            h265_len = len(h265_frame.payload)

    async with robot.audio.microphone.open(CallContext.new()) as astream:
        async with await anext(astream) as mic_frame:
            mic_channels = mic_frame.format.channels
            mic_len = len(mic_frame.copy())

    return {
        "cal_width": cal.value.width,
        "motor_count": len(fw.versions),
        "jpeg_bytes": len(jpeg.payload),
        "h265_bytes": h265_len,
        "mic_channels": mic_channels,
        "mic_bytes": mic_len,
    }
