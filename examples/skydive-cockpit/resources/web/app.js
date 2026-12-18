(() => {
  const INSTANCE_ID = document.body.dataset.instanceId || "";
  const SKYDIVE_PROMPT = [
    "You are piloting a physical VBOT quadruped robot through this browser cockpit.",
    "1. Left panel shows the live 30fps H.265 robot FPV video with LEFT/CENTER/RIGHT zones and 2D object detection boxes.",
    "2. Top-right shows the BEV obstacle radar and front clearance banner (GREEN = clear, RED = obstacle blocked).",
    "3. Prefer clicking the discrete step buttons (FORWARD 1.0m, CREEP 0.25m, TURN LEFT/RIGHT 90 deg) one step at a time, waiting for LAST: ... DONE in the top HUD bar before the next step.",
    "4. If the clearance banner turns RED or an obstacle blocks the front, NEVER click Forward — turn away or click STOP ALL (Space).",
    "5. After reaching the target, you can click an expression button (e.g., EXCITED_B, LOVE, SING_A) or type a short sentence in the TTS box and click SPEAK."
  ].join("\n");

  const el = (id) => document.getElementById(id);
  const fpvVideo = el("fpv-video");
  const fpvImg = el("fpv-img");
  const streamBadge = el("stream-badge");
  const overlayCanvas = el("overlay-canvas");
  const bevCanvas = el("bev-canvas");
  const toastEl = el("toast");

  let toastTimer = null;
  let actionsRendered = false;
  let videoStarted = false;
  let videoAbort = null;
  let fallbackTimer = null;
  let liveCodec = "hvc1.1.6.L93.90";

  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove("show"), 2600);
  }

  async function postApi(path, body = {}) {
    const res = await fetch(path, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-VPP-Instance": INSTANCE_ID,
      },
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({ ok: false, message: res.statusText }));
    if (!data.ok && data.message) {
      showToast(`${data.code || "ERR"}: ${data.message}`);
    }
    return data;
  }

  function pickSupportedHevcMime(codec) {
    const MS = window.MediaSource || window.ManagedMediaSource;
    if (!MS || typeof MS.isTypeSupported !== "function") return null;
    const candidates = [
      codec,
      "hvc1.1.6.L120.B0",
      "hvc1.1.6.L93.B0",
      "hvc1.1.6.L93.90",
      "hvc1.1.6.L120.90",
      "hev1.1.6.L120.B0",
    ].filter(Boolean);
    for (const c of candidates) {
      const mime = `video/mp4; codecs="${c}"`;
      if (MS.isTypeSupported(mime)) return { MS, mime };
    }
    return null;
  }

  function startJpegFallback(reason) {
    stopVideoStream();
    fpvVideo.hidden = true;
    fpvImg.hidden = false;
    streamBadge.className = "stream-badge fallback";
    streamBadge.textContent = `JPEG 1Hz (${reason})`;
    const refresh = () => {
      fpvImg.src = `./api/camera.jpg?t=${Date.now()}`;
    };
    refresh();
    fallbackTimer = setInterval(refresh, 1150);
  }

  function stopVideoStream() {
    if (videoAbort) {
      videoAbort.abort();
      videoAbort = null;
    }
    if (fallbackTimer) {
      clearInterval(fallbackTimer);
      fallbackTimer = null;
    }
  }

  function startHevcMse(codecHint) {
    stopVideoStream();
    const support = pickSupportedHevcMime(codecHint || liveCodec);
    if (!support) {
      startJpegFallback("browser has no HEVC MSE");
      return;
    }
    fpvImg.hidden = true;
    fpvVideo.hidden = false;
    streamBadge.className = "stream-badge";
    streamBadge.textContent = "H.265 CONNECTING...";

    const { MS, mime } = support;
    const ms = new MS();
    const objectUrl = URL.createObjectURL(ms);
    fpvVideo.src = objectUrl;
    const abortCtrl = new AbortController();
    videoAbort = abortCtrl;

    ms.addEventListener("sourceopen", async () => {
      URL.revokeObjectURL(objectUrl);
      let sb;
      try {
        sb = ms.addSourceBuffer(mime);
        sb.mode = "segments";
      } catch (err) {
        startJpegFallback("SourceBuffer unsupported");
        return;
      }

      const queue = [];
      let appending = false;

      const pump = () => {
        if (appending || !queue.length || sb.updating || ms.readyState !== "open") return;
        appending = true;
        try {
          // Trim old buffer aggressively to keep memory flat during long sessions
          if (sb.buffered.length > 0) {
            const start = sb.buffered.start(0);
            const end = sb.buffered.end(sb.buffered.length - 1);
            if (end - start > 6.0 && fpvVideo.currentTime - start > 3.0) {
              sb.remove(start, fpvVideo.currentTime - 2.0);
              return;
            }
          }
          sb.appendBuffer(queue.shift());
        } catch (err) {
          appending = false;
          if (!abortCtrl.signal.aborted) {
            setTimeout(() => startHevcMse(liveCodec), 800);
          }
        }
      };

      sb.addEventListener("error", () => {
        if (!abortCtrl.signal.aborted) {
          startJpegFallback("MSE decode error");
        }
      });

      sb.addEventListener("updateend", () => {
        appending = false;
        // Chase live edge to keep end-to-end latency under ~200ms
        try {
          if (sb.buffered.length > 0) {
            const end = sb.buffered.end(sb.buffered.length - 1);
            if (fpvVideo.paused) {
              fpvVideo.play().catch(() => {});
            }
            if (end - fpvVideo.currentTime > 0.30) {
              fpvVideo.currentTime = Math.max(0, end - 0.04);
            }
          }
        } catch {}
        pump();
      });

      try {
        const res = await fetch(`./api/video.mp4?t=${Date.now()}`, { signal: abortCtrl.signal });
        if (!res.ok || !res.body) {
          throw new Error(`HTTP ${res.status}`);
        }
        const reader = res.body.getReader();
        while (!abortCtrl.signal.aborted) {
          const { value, done } = await reader.read();
          if (done) break;
          if (value && value.byteLength > 0) {
            // Drop stale queued chunks if tab was backgrounded
            if (queue.length > 16) queue.splice(0, queue.length - 4);
            queue.push(value);
            pump();
          }
        }
      } catch (err) {
        if (!abortCtrl.signal.aborted) {
          streamBadge.className = "stream-badge";
          streamBadge.textContent = "H.265 RECONNECTING...";
          setTimeout(() => startHevcMse(liveCodec), 1000);
        }
      }
    });
  }

  function renderActions(actions) {
    if (actionsRendered || !Array.isArray(actions) || !actions.length) return;
    actionsRendered = true;
    const grid = el("action-grid");
    grid.innerHTML = "";
    for (const item of actions) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn-action";
      btn.textContent = `${item.name} (${item.label})`;
      btn.addEventListener("click", () => postApi("./api/action", { name: item.name }));
      grid.appendChild(btn);
    }
  }

  function drawOverlay(detections) {
    const rect = overlayCanvas.getBoundingClientRect();
    const w = Math.max(1, Math.round(rect.width));
    const h = Math.max(1, Math.round(rect.height));
    if (overlayCanvas.width !== w || overlayCanvas.height !== h) {
      overlayCanvas.width = w;
      overlayCanvas.height = h;
    }
    const ctx = overlayCanvas.getContext("2d");
    ctx.clearRect(0, 0, w, h);

    ctx.strokeStyle = "rgba(56, 189, 248, 0.35)";
    ctx.lineWidth = 1;
    ctx.setLineDash([6, 6]);
    for (const frac of [1 / 3, 2 / 3]) {
      ctx.beginPath();
      ctx.moveTo(w * frac, 0);
      ctx.lineTo(w * frac, h);
      ctx.stroke();
    }
    ctx.setLineDash([]);

    for (const det of detections || []) {
      const bw = det.w * w;
      const bh = det.h * h;
      const x = det.cx * w - bw / 2;
      const y = det.cy * h - bh / 2;
      ctx.strokeStyle = "#facc15";
      ctx.lineWidth = 3;
      ctx.strokeRect(x, y, bw, bh);
      const tag = `${det.label} ${Math.round(det.score * 100)}%`;
      ctx.font = "bold 14px ui-monospace, monospace";
      const tw = ctx.measureText(tag).width + 10;
      ctx.fillStyle = "rgba(2, 6, 23, 0.85)";
      ctx.fillRect(x, Math.max(0, y - 22), tw, 20);
      ctx.fillStyle = "#fde047";
      ctx.fillText(tag, x + 5, Math.max(15, y - 7));
    }
  }

  function drawBev(b64, size) {
    const ctx = bevCanvas.getContext("2d");
    const cw = bevCanvas.width;
    const ch = bevCanvas.height;
    ctx.fillStyle = "#020617";
    ctx.fillRect(0, 0, cw, ch);

    ctx.strokeStyle = "rgba(56, 189, 248, 0.2)";
    ctx.lineWidth = 1;
    for (const r of [28, 56, 76]) {
      ctx.beginPath();
      ctx.arc(cw / 2, ch / 2, r, 0, Math.PI * 2);
      ctx.stroke();
    }

    if (b64 && size && size[0] > 0 && size[1] > 0) {
      const bin = atob(b64);
      const [rows, cols] = size;
      const cellW = cw / cols;
      const cellH = ch / rows;
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          const v = bin.charCodeAt(r * cols + c);
          if (v <= 0) continue;
          const py = ch - (r + 1) * cellH;
          const px = cw - (c + 1) * cellW;
          ctx.fillStyle = v > 120 ? "#ef4444" : v > 40 ? "#f59e0b" : "#22c55e";
          ctx.fillRect(px, py, Math.ceil(cellW), Math.ceil(cellH));
        }
      }
    }

    ctx.fillStyle = "#38bdf8";
    ctx.beginPath();
    ctx.moveTo(cw / 2, ch / 2 - 9);
    ctx.lineTo(cw / 2 - 6, ch / 2 + 6);
    ctx.lineTo(cw / 2 + 6, ch / 2 + 6);
    ctx.closePath();
    ctx.fill();
  }

  function applyState(payload) {
    const p = payload.perception || {};
    const c = payload.controller || {};
    const v = p.video || {};

    el("conn-dot").classList.add("ok");
    el("hud-posture").textContent = `POSTURE: ${p.posture || "UNKNOWN"}`;

    const telEl = el("hud-teleop");
    telEl.textContent = `TELEOP: ${c.teleop_status || "READY"}`;
    telEl.classList.toggle("warn", ["PREEMPTED", "AUTO_BRAKE", "STOPPED"].includes(c.teleop_status));

    el("hud-last").textContent = `LAST: ${c.last_cmd || "IDLE"} -> ${c.last_result || "READY"}`;
    el("hud-battery").textContent = p.battery_soc != null ? `BAT: ${p.battery_soc}%` : "BAT: --%";
    const odom = p.odometry || {};
    el("hud-odom").textContent = `ODOM: ${odom.x ?? 0}, ${odom.y ?? 0} / ${odom.yaw_deg ?? 0}°`;

    if (v.codec) liveCodec = v.codec;
    if (!videoStarted && v.ready) {
      videoStarted = true;
      startHevcMse(v.codec);
    }
    if (!fpvVideo.hidden && v.ready) {
      const resStr = v.resolution && v.resolution[0] ? `${v.resolution[0]}x${v.resolution[1]}` : "";
      streamBadge.className = "stream-badge live";
      streamBadge.textContent = `H.265 LIVE · ${v.fps || 0} fps ${resStr}`.trim();
    }

    const clr = p.front_clearance_m;
    const banner = el("clearance-banner");
    const thresh = c.brake_threshold_m || 0.45;
    if (clr == null) {
      banner.className = "clearance-banner clear";
      banner.textContent = "FRONT CLEAR: NO OBSTACLE IN RANGE";
    } else if (clr < thresh) {
      banner.className = "clearance-banner danger";
      banner.textContent = `OBSTACLE FRONT ${clr.toFixed(2)}m — TURN OR STOP`;
    } else if (clr < 0.9) {
      banner.className = "clearance-banner caution";
      banner.textContent = `CAUTION FRONT ${clr.toFixed(2)}m — DRIVE SLOW`;
    } else {
      banner.className = "clearance-banner clear";
      banner.textContent = `FRONT CLEAR ${clr.toFixed(2)}m`;
    }

    el("m-clear").textContent = clr != null ? `${clr.toFixed(2)} m` : "clear";
    el("m-depth").textContent = p.depth_center_m != null ? `${p.depth_center_m.toFixed(2)} m` : "--";
    el("m-bev").textContent = String(p.bev_front_occupied ?? 0);

    const badges = el("sensor-badges");
    badges.innerHTML = "";
    for (const [k, val] of Object.entries(p.sensors || {})) {
      const sp = document.createElement("span");
      sp.className = `s-badge ${val === "ok" ? "ok" : ""}`;
      sp.textContent = `${k}:${val}`;
      badges.appendChild(sp);
    }

    const dets = p.detections || [];
    el("detections-strip").textContent = dets.length
      ? "DETECTED: " + dets.map((d) => `${d.label}(${Math.round(d.score * 100)}%)`).join(", ")
      : "DETECTED: none";

    drawOverlay(dets);
    drawBev(p.bev_grid_b64, p.bev_size);
    renderActions(c.available_actions);
  }

  fpvVideo.addEventListener("error", () => {
    if (!fpvVideo.hidden) {
      startJpegFallback("video decode error");
    }
  });

  // Wire controls
  document.querySelectorAll("[data-move]").forEach((btn) => {
    btn.addEventListener("click", () => postApi("./api/move", { preset: btn.dataset.move }));
  });
  document.querySelectorAll("[data-posture]").forEach((btn) => {
    btn.addEventListener("click", () => postApi("./api/posture", { posture: btn.dataset.posture }));
  });
  document.querySelectorAll("[data-head]").forEach((btn) => {
    btn.addEventListener("click", () => postApi("./api/head", { direction: btn.dataset.head }));
  });
  el("btn-stop").addEventListener("click", () => postApi("./api/stop"));
  el("btn-reconnect-video").addEventListener("click", () => startHevcMse(liveCodec));
  el("btn-snap").addEventListener("click", () => {
    window.open(`./api/camera.jpg?t=${Date.now()}`, "_blank", "noopener");
  });
  el("chk-auto-brake").addEventListener("change", (ev) => {
    postApi("./api/safety", { auto_brake: ev.target.checked });
  });
  el("tts-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const input = el("tts-input");
    const text = input.value.trim();
    if (!text) return;
    const res = await postApi("./api/speak", { text });
    if (res.ok) {
      input.value = "";
      showToast(`Spoke: ${res.text}`);
    }
  });
  el("btn-copy-prompt").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(SKYDIVE_PROMPT);
      showToast("Skydive System Prompt copied to clipboard!");
    } catch {
      window.prompt("Copy this Skydive Prompt:", SKYDIVE_PROMPT);
    }
  });

  window.addEventListener("keydown", (ev) => {
    if (document.activeElement && ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) {
      return;
    }
    const key = ev.key.toLowerCase();
    const map = { w: "forward", s: "backward", a: "strafe_left", d: "strafe_right", q: "turn_left", e: "turn_right" };
    if (ev.code === "Space") {
      ev.preventDefault();
      postApi("./api/stop");
    } else if (map[key]) {
      ev.preventDefault();
      postApi("./api/move", { preset: map[key] });
    }
  });

  // Initial fetch + SSE live stream
  fetch("./api/status").then((r) => r.json()).then(applyState).catch(() => {});
  const es = new EventSource("./api/events");
  es.onmessage = (ev) => {
    try {
      applyState(JSON.parse(ev.data));
    } catch {}
  };
  es.onerror = () => el("conn-dot").classList.remove("ok");
})();
