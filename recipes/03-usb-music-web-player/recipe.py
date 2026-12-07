"""Recipe 03: Scan USB audio files, adjust file volume, play and continue seamlessly."""
import uuid
from vbot_app_sdk.broker import Robot


async def play_usb_tracks(robot: Robot, volume_percent: int = 70) -> dict:
    vol = await robot.storage.usb.snapshot()
    if vol.state != "ready":
        return {"state": "usb_absent", "tracks": 0}
    tracks = [
        entry async for entry in robot.storage.usb.list_files(vol, recursive=True)
        if entry.is_regular_file and entry.name.lower().endswith((".wav", ".mp3", ".flac"))
    ]
    if not tracks:
        return {"state": "empty", "tracks": 0}
    applied_vol = await robot.audio.set_file_volume(volume_percent)
    header = await robot.storage.usb.read(tracks[0].file, offset=0, size=16)
    pb = await robot.audio.play_file(tracks[0].file, playback_id=uuid.uuid4().hex)
    started = await pb.wait_started(timeout=10)
    await pb.pause()
    await pb.resume()
    end = await pb.stop()
    return {
        "state": end.state,
        "tracks": len(tracks),
        "volume": applied_vol,
        "header_bytes": len(header),
        "output_started": started.output_started,
    }
