"""Recipe 05: Read status snapshot, location, remote UWB, and subscribe to touch/speech events."""
from vbot_app_sdk import CallContext
from vbot_app_sdk.broker import Robot


async def read_all_states(robot: Robot) -> dict:
    snap = await robot.status.snapshot(CallContext.new())
    remote = await robot.remote.state.get(CallContext.new())
    loc = await robot.location.get(CallContext.new())
    dets = await robot.vision.detections.get(CallContext.new())
    return {
        "soc": snap.battery.sample.value.soc_percent if snap.battery.sample else None,
        "posture": snap.motion.sample.value.posture.value.posture.value if snap.motion.sample and snap.motion.sample.value.posture.value else None,
        "uwb_distance": remote.value.ranging.value.distance if remote.value.ranging.value else None,
        "lat": loc.value.latitude,
        "detections": len(dets.value.detections or ()),
    }
