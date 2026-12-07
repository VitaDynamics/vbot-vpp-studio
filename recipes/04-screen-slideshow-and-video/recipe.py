"""Recipe 04: Display in-memory image bytes, slideshow with transition, and local video."""
from pathlib import Path
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.screen import SlideItem, Transition


async def demo_screen_and_video(robot: Robot, image_bytes: bytes, video_path: Path) -> dict:
    img = await robot.screen.show_image(image_bytes, duration_ms=5000, on_covered="pause")
    img_st = await img.wait_shown(timeout=5)
    await img.stop()

    show = await robot.screen.show_slideshow(
        [image_bytes, SlideItem(image_bytes, duration_ms=4000)],
        interval_ms=3000,
        transition=Transition(type="crossfade", duration_ms=500),
    )
    await show.wait_shown(timeout=5)
    await show.next(immediate=True)
    await show.previous(immediate=True)
    await show.go_to(1, immediate=True)
    await show.stop()

    vid = await robot.video.play_file(video_path, audio="auto", on_covered="pause")
    await vid.wait_started(timeout=5)
    v_st = await vid.wait_shown(timeout=5)
    await vid.seek(5000)
    v_end = await vid.stop()
    return {"image_shown": img_st.shown, "video_shown": v_st.shown, "video_final": v_end.state}
