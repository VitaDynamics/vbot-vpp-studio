'use strict';

// The packed mesh is produced by tools/build_preview_model.py. All lengths
// below are metres. X is forward, Y is left, Z is up, as in the robot URDF.
async function loadRobot() {
  const response = await fetch('./babo.mesh');
  if (!response.ok) throw Error(response.status);
  const data = await response.arrayBuffer();
  const size = new DataView(data).getUint32(0, true);
  const parts = JSON.parse(new TextDecoder().decode(new Uint8Array(data, 4, size)));
  let offset = 4 + size;
  function take(type, count) {
    const view = new type(data, offset, count);
    offset += view.byteLength;
    return view;
  }
  for (const part of parts) {
    part.xyz = take(Int16Array, 3 * part.points);
    part.indices = take(Uint16Array, 3 * part.faces);
    part.normals = take(Int8Array, 3 * part.points);
    offset += offset % 2;
    part.projected = new Float32Array(4 * part.points);
  }
  return parts;
}

function rotate([x, y, z], angle) {
  const c = Math.cos(angle),
    s = Math.sin(angle);
  if (x) return [1, 0, 0, 0, c, -s, 0, s, c];
  if (y) return [c, 0, s, 0, 1, 0, -s, 0, c];
  return [c, -s, 0, s, c, 0, 0, 0, 1];
}
function mul(a, b) {
  return a.map((_, i) => {
    const j = i - (i % 3),
      k = i % 3;
    return a[j] * b[k] + a[j + 1] * b[k + 3] + a[j + 2] * b[k + 6];
  });
}
function transform(r, [x, y, z], offset = [0, 0, 0]) {
  return offset.map((v, i) => v + r[i * 3] * x + r[i * 3 + 1] * y + r[i * 3 + 2] * z);
}

// The simulator exposes discrete postures, not individual leg encoders.
// Use representative joint angles; head orientation is live telemetry.
function poseRobot(parts, state, pose) {
  const lying = state.posture === 'LYING';
  const frames = {};
  for (const part of parts) {
    const { name, parent, origin, axis } = part;
    const frame = frames[parent];
    if (!frame) {
      frames[name] = { r: rotate([0, 0, 1], pose.yaw), p: [pose.x, pose.y, 0] };
      continue;
    }
    const angle =
      {
        hip: (name[1] === 'R' ? -1 : 1) * 0.04,
        thigh: lying ? 1.36 : 0.8,
        calf: lying ? -2.45 : -1.5,
        pitch: state.head.pitch,
        yaw: state.head.yaw,
      }[name.split('_')[1]] || 0;
    frames[name] = { r: mul(frame.r, rotate(axis, angle)), p: transform(frame.r, origin, frame.p) };
  }
  const feet = Object.keys(frames)
    .filter((k) => k.endsWith('_foot'))
    .map((k) => frames[k].p);
  const lift = 0.021 - Math.min(...feet.map((f) => f[2]));
  for (const frame of Object.values(frames)) frame.p[2] += lift;
  return { frames, feet };
}

// The source STL is untextured. Restore the dark shoulder grilles, visor
// and joint markers in link-local coordinates so they follow each joint.
const shell = [82, 86, 93],
  rubber = [45, 48, 55],
  glass = [23, 28, 35],
  trim = [231, 76, 44],
  silver = [180, 184, 188];
function material(name, x, y, z) {
  const side = Math.abs(y);
  if (name === 'head_pitch') {
    if (x > 650) return glass;
    if (side > 725) {
      const ring = x * x + (z - 180) ** 2;
      if (ring < 290 ** 2) return ring < 238 ** 2 ? rubber : silver;
    }
    return shell;
  }
  if (name === 'base') {
    if (side > 740 && Math.abs(x) > 1340) {
      const row = Math.round(z / 83);
      const dx = (x + row * 50) / 100;
      return (dx - Math.round(dx)) ** 2 + (z / 83 - row) ** 2 < 0.085 ? glass : rubber;
    }
    if (side > 1020 && Math.abs(x) < 850 && z > -370 && z < -305) return trim;
    if (z > 740 && Math.abs(x) < 1150 && side < 485) return rubber;
    return shell;
  }
  if (name.endsWith('_thigh')) {
    if (z < -1620 && z > -1715 && Math.abs(x) < 125) return trim;
    if (z < -1790 || side > 230) return rubber;
  }
  return shell;
}
// Orthographic software rasterizer shared by the hardware and the elevation
// grid. Works in offline browsers with hardware acceleration disabled.
class Surface {
  constructor() {
    this.layer = document.createElement('canvas');
    this.ctx = this.layer.getContext('2d');
  }
  clear(w, h) {
    if (!this.image || this.layer.width !== w || this.layer.height !== h) {
      this.layer.width = w;
      this.layer.height = h;
      this.image = this.ctx.createImageData(w, h);
      this.depth = new Float32Array(w * h);
    } else this.image.data.fill(0);
    this.depth.fill(-Infinity);
  }
  triangle(vertices, a, b, c, color, part) {
    const { width: w, height: h, data } = this.image;
    const x = vertices[a],
      y = vertices[a + 1],
      z = vertices[a + 2],
      light = vertices[a + 3];
    const bx = vertices[b],
      by = vertices[b + 1],
      cx = vertices[c],
      cy = vertices[c + 1];
    const x0 = Math.max(0, Math.ceil(Math.min(x, bx, cx))),
      x1 = Math.min(w - 1, Math.floor(Math.max(x, bx, cx)));
    const y0 = Math.max(0, Math.ceil(Math.min(y, by, cy))),
      y1 = Math.min(h - 1, Math.floor(Math.max(y, by, cy)));
    const det = (bx - x) * (cy - y) - (by - y) * (cx - x);
    if (!det || x0 > x1 || y0 > y1) return;
    const xyz = part?.xyz;
    const ia = a * 0.75,
      ib = b * 0.75,
      ic = c * 0.75;
    const local = (i, u, v) => xyz[ia + i] * (1 - u - v) + u * xyz[ib + i] + v * xyz[ic + i];
    const du = (cy - y) / det,
      dv = (y - by) / det;
    for (let j = y0; j <= y1; j++) {
      let u = (x0 - x) * du + ((j - y) * (x - cx)) / det,
        v = (x0 - x) * dv + ((j - y) * (bx - x)) / det;
      for (let i = x0, k = j * w + x0; i <= x1; i++, k++, u += du, v += dv) {
        if (u < -1e-6 || v < -1e-6 || u + v > 1.000001) continue;
        const d = z + u * (vertices[b + 2] - z) + v * (vertices[c + 2] - z);
        if (d <= this.depth[k]) continue;
        this.depth[k] = d;
        const f = light + u * (vertices[b + 3] - light) + v * (vertices[c + 3] - light);
        const paint = color || material(part.name, local(0, u, v), local(1, u, v), local(2, u, v));
        data[k * 4] = paint[0] * f;
        data[k * 4 + 1] = paint[1] * f;
        data[k * 4 + 2] = paint[2] * f;
        data[k * 4 + 3] = 255;
      }
    }
  }
  robot(parts, frames, camera, project, scale) {
    for (const part of parts) {
      const { name, xyz, normals, indices, projected: v } = part;
      const { r, p } = frames[name];
      const view = mul(camera, r);
      const [x, y, z] = project(...p);
      const dark = name.endsWith('_foot') || name.endsWith('_calf') || name === 'head_yaw';
      const paint = name === 'vita_logo' ? silver : dark ? rubber : null;
      for (let i = 0, j = 0; i < xyz.length; i += 3, j += 4) {
        const a = xyz[i] / 10000,
          b = xyz[i + 1] / 10000,
          c = xyz[i + 2] / 10000;
        v[j] = x + scale * (view[0] * a + view[1] * b + view[2] * c);
        v[j + 1] = y + scale * (view[3] * a + view[4] * b + view[5] * c);
        v[j + 2] = z + view[6] * a + view[7] * b + view[8] * c;
        const nx = normals[i] / 127,
          ny = normals[i + 1] / 127,
          nz = normals[i + 2] / 127;
        const right = view[0] * nx + view[1] * ny + view[2] * nz;
        const down = view[3] * nx + view[4] * ny + view[5] * nz;
        const front = view[6] * nx + view[7] * ny + view[8] * nz;
        const diffuse = Math.max(0, -0.44 * right - 0.82 * down + 0.36 * front);
        const highlight = Math.max(0, -0.28 * right - 0.5 * down + 0.82 * front) ** 16;
        v[j + 3] = 0.38 + 0.8 * diffuse + 0.19 * (1 - Math.abs(front)) + 0.47 * highlight;
      }
      for (let i = 0; i < indices.length; i += 3)
        this.triangle(v, 4 * indices[i], 4 * indices[i + 1], 4 * indices[i + 2], paint, part);
    }
  }
  obstacle({ x, y, size, height }, project) {
    const v = [];
    const inset = 0.0015;
    for (const z of [0, height]) {
      for (const [u, w] of [
        [0, 0],
        [1, 0],
        [1, 1],
        [0, 1],
      ])
        v.push(...project(x + inset + u * (size - 2 * inset), y + inset + w * (size - 2 * inset), z), 1);
    }
    const t = Math.min(1, height / 0.64);
    const paint = t < 0.5 ? [255, 218 - 206 * t, 147 - 178 * t] : [297 - 84 * t, 179 - 128 * t, 94 - 72 * t];
    const face = (a, b, c, d, k) => {
      const color = paint.map((n) => n * k);
      this.triangle(v, 4 * a, 4 * b, 4 * c, color);
      this.triangle(v, 4 * c, 4 * d, 4 * a, color);
    };
    face(0, 1, 5, 4, 0.87);
    face(1, 2, 6, 5, 0.73);
    face(2, 3, 7, 6, 0.87);
    face(3, 0, 4, 7, 0.73);
    face(4, 5, 6, 7, 1.08);
  }
  composite(ctx) {
    this.ctx.putImageData(this.image, 0, 0);
    ctx.drawImage(this.layer, 0, 0);
  }
}

// Camera coordinates are right, down and towards the viewer. A top-down
// view preserves the simulator convention of +X upwards and +Y to the left.
class MapScene {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.surface = new Surface();
    this.parts = [];
    this.cells = [];
  }
  setGrid(grid) {
    const key = JSON.stringify(grid);
    if (this.lastGrid === key) return;
    this.lastGrid = key;
    const raw = atob(grid.grid_b64),
      size = grid.resolution_m;
    this.cells = [];
    this.peak = null;
    for (let i = 0; i < raw.length; i++) {
      const level = raw.charCodeAt(i);
      if (!level) continue;
      const x = grid.x_min_m + Math.floor(i / grid.width) * size;
      const y = grid.y_min_m + (i % grid.width) * size;
      const height = (grid.z_min_m || 0) + level * grid.z_resolution_m;
      const cell = { x, y, height, size };
      this.cells.push(cell);
      if (!this.peak || height > this.peak.height) this.peak = cell;
    }
    this.key = null;
  }
  draw(state, view) {
    const { canvas, ctx, surface, cells, parts } = this;
    const { bev, top, zoom, panX, panY, azimuth, elevation } = view;
    const pose = bev ? { x: 0, y: 0, yaw: 0 } : state.robot_pose;
    const path = bev ? [] : state.pose_history;
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (!w || !h) return;
    const key = JSON.stringify([
      view,
      w,
      h,
      state.head,
      state.posture,
      pose,
      path,
      parts.length,
      devicePixelRatio,
    ]);
    if (this.key === key) return;
    this.key = key;
    const ratio = Math.min(Math.max(devicePixelRatio, 2), Math.sqrt(3600000 / (w * h)));
    const W = Math.round(w * ratio),
      H = Math.round(h * ratio);
    if (canvas.width !== W || canvas.height !== H) {
      canvas.width = W;
      canvas.height = H;
    }
    const a = top ? -Math.PI / 2 : azimuth,
      e = top ? Math.PI / 2 : elevation;
    const s = Math.sin(a),
      c = Math.cos(a),
      u = Math.sin(e),
      v = Math.cos(e);
    const camera = [c, s, 0, s * u, -c * u, -v, s * v, -c * v, u];
    let xmin = Infinity,
      xmax = -Infinity,
      ymin = Infinity,
      ymax = -Infinity;
    function include(x, y, z) {
      const px = c * x + s * y,
        py = u * (s * x - c * y) - v * z;
      xmin = Math.min(xmin, px);
      xmax = Math.max(xmax, px);
      ymin = Math.min(ymin, py);
      ymax = Math.max(ymax, py);
    }
    for (const dx of [-0.38, 0.3])
      for (const dy of [-0.22, 0.22]) for (const z of [0, 0.58]) include(pose.x + dx, pose.y + dy, z);
    if (bev) {
      for (const { x, y, size, height } of cells)
        for (const i of [x, x + size])
          for (const j of [y, y + size]) {
            include(i, j, 0);
            include(i, j, height);
          }
    } else {
      include(0, 0, 0);
      for (const pt of path) include(pt.x, pt.y, 0);
    }
    const scale =
      zoom *
      ratio *
      Math.min(
        (w - 56) / Math.max(bev ? 1.22 : 2, xmax - xmin),
        (h - 90) / Math.max(bev ? 0.87 : 2, ymax - ymin),
      );
    if (scale <= 0) return;
    const ox = W / 2 + panX * ratio - (scale * (xmin + xmax)) / 2,
      oy = H / 2 + panY * ratio - (scale * (ymin + ymax)) / 2;
    const project = (x, y, z = 0) => [
      ox + scale * (c * x + s * y),
      oy + scale * (u * (s * x - c * y) - v * z),
      v * (s * x - c * y) + u * z,
    ];

    ctx.fillStyle = '#f6f7f8';
    ctx.fillRect(0, 0, W, H);
    const line = (from, to, color, width = 1) => {
      ctx.strokeStyle = color;
      ctx.lineWidth = width * ratio;
      ctx.beginPath();
      ctx.moveTo(from[0], from[1]);
      ctx.lineTo(to[0], to[1]);
      ctx.stroke();
    };
    const step = scale / ratio > 120 ? 0.1 : scale / ratio > 45 ? 0.5 : 1;
    const span = Math.max(7, Math.min(100, (W + H) / scale / u));
    for (let i = -Math.floor(span / step); i <= span / step; i++) {
      const pos = i * step;
      const color = i === 0 ? '#b5bfc7' : i % 5 === 0 ? '#ced5da' : '#e2e6e9';
      line(project(pos, -span), project(pos, span), color, 0.8);
      line(project(-span, pos), project(span, pos), color, 0.8);
    }
    const shadow = (x, y, r, opacity) => {
      const [px, py] = project(x, y);
      ctx.save();
      ctx.translate(px, py);
      ctx.scale(r * scale, r * scale * u);
      const gradient = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
      gradient.addColorStop(0, 'rgba(18,26,34,' + opacity + ')');
      gradient.addColorStop(1, 'rgba(18,26,34,0)');
      ctx.fillStyle = gradient;
      ctx.fillRect(-1, -1, 2, 2);
      ctx.restore();
    };
    surface.clear(W, H);
    if (bev) {
      for (const cell of cells) {
        shadow(cell.x + cell.size / 2, cell.y + cell.size / 2, cell.size * 1.5, 0.09);
        surface.obstacle(cell, project);
      }
    } else {
      let previous = project(0, 0);
      for (const pt of path) {
        const next = project(pt.x, pt.y);
        line(previous, next, '#ec5724', 2.5);
        previous = next;
      }
    }
    if (parts.length) {
      const { frames, feet } = poseRobot(parts, state, pose);
      shadow(pose.x, pose.y, 0.43, 0.3);
      for (const [x, y] of feet) shadow(x, y, 0.08, 0.5);
      surface.robot(parts, frames, camera, project, scale);
    }
    surface.composite(ctx);
    if (bev && this.peak) {
      const { height } = this.peak;
      // Anchor the label on the upper silhouette when multiple cells tie.
      let p;
      for (const cell of cells) {
        if (cell.height !== height) continue;
        const point = project(cell.x + cell.size / 2, cell.y + cell.size / 2, height);
        if (!p || point[1] < p[1]) p = point;
      }
      const dir = p[0] < W - 110 * ratio ? 1 : -1;
      const q = [p[0] + dir * 22 * ratio, Math.max(41 * ratio, p[1] - 36 * ratio)];
      const r = [q[0] + dir * 30 * ratio, q[1]];
      line(p, q, '#b53b15');
      line(q, r, '#b53b15');
      ctx.fillStyle = '#a5320e';
      ctx.font = 'bold ' + 12 * ratio + 'px Consolas,monospace';
      ctx.textAlign = dir > 0 ? 'left' : 'right';
      ctx.fillText(Math.round(height * 100) + ' cm', r[0] + dir * 5 * ratio, r[1] + 4 * ratio);
    }
    // A small fixed frame keeps the heading readable while orbiting.
    const center = [W - 49 * ratio, 71 * ratio];
    ctx.textAlign = 'center';
    ctx.font = 'bold ' + 11 * ratio + 'px Consolas,monospace';
    for (const [i, label, color] of [
      [0, 'X', '#ba4522'],
      [1, 'Y', '#257053'],
      [2, 'Z', '#416db0'],
    ]) {
      if (top && i === 2) continue;
      const tip = (d) => [center[0] + camera[i] * ratio * d, center[1] + camera[i + 3] * ratio * d];
      line(center, tip(21), color, 1.5);
      ctx.fillStyle = color;
      const [tx, ty] = tip(31);
      ctx.fillText(label, tx, ty + 4 * ratio);
    }
    const unit = [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10].filter((n) => (n * scale) / ratio <= 92).pop() || 0.05;
    document.getElementById('ruler').style.width = (unit * scale) / ratio + 'px';
    document.getElementById('scaleLabel').textContent = unit + ' m';
  }
}
