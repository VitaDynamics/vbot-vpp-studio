"""Rebuild the offline debugger mesh from vbot-lab/assets/robots/foot_quadruped.

Developer-only dependencies: numpy 2.2.6, fast-simplification 0.1.12,
scipy 1.15.3, scikit-image 0.25.2.
Run python tools/build_preview_model.py ../vbot-lab/assets/robots/foot_quadruped
"""
from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import xml.etree.ElementTree as ET

import fast_simplification
import numpy as np
from scipy import ndimage
from skimage.measure import marching_cubes

OUT = Path(__file__).resolve().parents[1] / "simulator/web_preview/babo.mesh"
FACES = dict(base=5500, hip=700, thigh=1500, calf=850, foot=330, yaw=420, pitch=6000, logo=500)


def mesh(path, limit):
    record = np.dtype([("normal", "<f4", 3), ("points", "<f4", (3, 3)), ("attr", "<u2")])
    points = np.fromfile(path, dtype=record, offset=84)["points"].reshape(-1, 3)
    # Sample the surface, then reconstruct only the outer shell. This removes
    # hidden electronics, fasteners and coincident internal faces from the CAD.
    triangles = points.reshape(-1, 3, 3)
    edges = triangles[:, 1:] - triangles[:, :1]
    areas = np.linalg.norm(np.cross(edges[:, 0], edges[:, 1]), axis=1).astype(float)
    pitch = max(0.00055, np.ptp(points, axis=0).max() / 215)
    start = points.min(0) - 5 * pitch
    grid = np.zeros(np.ceil((points.max(0) - start) / pitch + 5).astype(int), dtype=bool)
    rng = np.random.default_rng(42)
    for _ in range(4):
        index = rng.choice(len(areas), int(areas.sum() / pitch**2), p=areas / areas.sum())
        bary = rng.dirichlet([1, 1, 1], len(index))
        samples = np.einsum("ij,ijk->ik", bary, triangles[index])
        grid[tuple(np.rint((samples - start) / pitch).astype(int).T)] = True
    solid = ndimage.binary_fill_holes(ndimage.binary_dilation(grid, iterations=2))
    smooth = ndimage.gaussian_filter(ndimage.binary_erosion(solid, iterations=2).astype("f"), 1.05)
    verts, faces, _, _ = marching_cubes(smooth, level=.42, gradient_direction="ascent")
    verts = verts * pitch + start
    if len(faces) > limit:
        verts, faces = fast_simplification.simplify(verts, faces.copy(), target_count=limit)
    # Average adjacent unit normals so small bevels still pick up the light.
    a, b, c = verts[faces].transpose(1, 0, 2)
    normals = np.zeros_like(verts)
    face = np.cross(b - a, c - a)
    face /= np.maximum(1e-12, np.linalg.norm(face, axis=1, keepdims=True))
    for column in faces.T:
        np.add.at(normals, column, face)
    normals /= np.maximum(1e-12, np.linalg.norm(normals, axis=1, keepdims=True))
    assert len(verts) < 65536 and np.max(np.abs(verts)) < 3
    print(path.stem, len(faces), verts.min(0).round(3), verts.max(0).round(3))
    return (np.rint(verts * 10000).astype("<i2"), np.rint(normals * 127).astype("i1"), faces.astype("<u2"))


def build(root):
    robot = ET.parse(root / "urdf/VbotBaboEDU.urdf")
    links = {link.get("name"): link.find("visual") for link in robot.findall("link")}
    parts = []
    body = bytearray()
    for joint in [None, *robot.findall("joint")]:
        name, parent, origin, axis = "base", None, [0, 0, 0], [0, 0, 0]
        if joint is not None:
            name = joint.find("child").get("link")
            parent = joint.find("parent").get("link")
            origin = list(map(float, joint.find("origin").get("xyz").split()))
            assert joint.find("origin").get("rpy") == "0 0 0"
            if joint.get("type") != "fixed":
                axis = list(map(float, joint.find("axis").get("xyz").split()))
        visual = links[name]
        assert all(float(v) == 0 for value in visual.find("origin").attrib.values() for v in value.split())
        filename = Path(visual.find("geometry/mesh").get("filename")).name
        points, normals, faces = mesh(root / "meshes" / filename, FACES[name.split("_")[-1]])
        parts.append(dict(name=name, parent=parent, origin=origin, axis=axis, points=len(points), faces=len(faces)))
        body.extend(points.tobytes() + faces.tobytes() + normals.tobytes())
        if len(body) % 2:
            body.append(0)
    header = json.dumps(parts, separators=(",", ":")).encode()
    if len(header) % 2:
        header += b" "
    OUT.write_bytes(struct.pack("<I", len(header)) + header + body)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
