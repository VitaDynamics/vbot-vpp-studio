"""Recipe 10: Read-only BEV occupancy/height grid and rectified 16UC1 depth stream."""
from __future__ import annotations

import struct
from vbot_app_sdk import CallContext
from vbot_app_sdk.broker import Robot


def _quat_rotate_wxyz(q: list[float], p: tuple[float, float, float]) -> tuple[float, float, float]:
    w, x, y, z = q
    px, py, pz = p
    r00 = 1.0 - 2.0 * (y * y + z * z)
    r01 = 2.0 * (x * y - w * z)
    r02 = 2.0 * (x * z + w * y)
    r10 = 2.0 * (x * y + w * z)
    r11 = 1.0 - 2.0 * (x * x + z * z)
    r12 = 2.0 * (y * z - w * x)
    r20 = 2.0 * (x * z - w * y)
    r21 = 2.0 * (y * z + w * x)
    r22 = 1.0 - 2.0 * (x * x + y * y)
    return (
        r00 * px + r01 * py + r02 * pz,
        r10 * px + r11 * py + r12 * pz,
        r20 * px + r21 * py + r22 * pz,
    )


async def sample_bev_and_depth(robot: Robot, *, max_hz: float = 5.0) -> dict:
    """Read one BEV height-grid frame and one rectified 16UC1 depth frame with 3D body projection."""
    async with robot.vision.open_bev_map(CallContext.new(), max_hz=max_hz) as bev_stream:
        async with await anext(bev_stream) as bev:
            raw_bev = bev.copy()
            occupied = 0
            max_z_m = bev.z_min_m
            for row in range(bev.height):
                x_m = bev.x_min_m + (row + 0.5) * bev.resolution_m
                if not (0.2 <= x_m <= 2.0):
                    continue
                row_off = row * bev.width
                for col in range(bev.width):
                    y_m = bev.y_min_m + (col + 0.5) * bev.resolution_m
                    if abs(y_m) > 0.6:
                        continue
                    level = bev.payload[row_off + col]
                    if level > 0:
                        occupied += 1
                        z_m = bev.z_min_m + (level - 0.5) * bev.z_resolution_m
                        if z_m > max_z_m:
                            max_z_m = z_m
            bev_summary = {
                "width": bev.width,
                "height": bev.height,
                "encoding": bev.encoding,
                "frame_id": bev.frame_id,
                "bytes": len(raw_bev),
                "occupied_cells_front": occupied,
                "max_height_m": round(max_z_m, 3),
            }

    async with robot.vision.open_depth(CallContext.new(), max_hz=max_hz) as depth_stream:
        async with await anext(depth_stream) as depth:
            u = depth.width // 2
            v = depth.height // 2
            depth_mm = struct.unpack_from("<H", depth.payload, (v * depth.width + u) * 2)[0]
            depth_m = None if depth_mm == 0 else depth_mm / 1000.0
            point_body = None
            degraded = depth.camera_calibration is None
            if depth_m is not None and depth.camera_calibration is not None:
                cal = depth.camera_calibration
                sx = float(cal.get("scale_x", 1.0))
                sy = float(cal.get("scale_y", 1.0))
                fx, fy = cal["fx"] * sx, cal["fy"] * sy
                cx, cy = cal["cx"] * sx, cal["cy"] * sy
                p_cam = ((u - cx) * depth_m / fx, (v - cy) * depth_m / fy, depth_m)
                extr = cal["extrinsic_b_c"]
                rot = _quat_rotate_wxyz(extr["orientation_wxyz"], p_cam)
                tx, ty, tz = extr["translation_xyz"]
                point_body = (round(rot[0] + tx, 4), round(rot[1] + ty, 4), round(rot[2] + tz, 4))
            depth_summary = {
                "width": depth.width,
                "height": depth.height,
                "encoding": depth.encoding,
                "unit": depth.unit,
                "frame_id": depth.frame_id,
                "center_depth_m": depth_m,
                "point_body": point_body,
                "degraded": degraded,
            }

    return {"bev": bev_summary, "depth": depth_summary}
