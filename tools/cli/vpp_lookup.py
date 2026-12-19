"""Token-efficient, single-call SDK/capability/recipe/guide lookup for Coding Agents."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]

# High-signal domain aliases -> capability IDs (or guide sections for MCP/runtime)
TOPIC_ALIASES: dict[str, list[str]] = {
    "actions": ["robot.operations.v1", "robot.operations.loop.v1", "input.interrupt.v1"],
    "action": ["robot.operations.v1", "robot.operations.loop.v1"],
    "expression": ["robot.operations.v1"],
    "ear_light": ["robot.operations.v1"],
    "earlight": ["robot.operations.v1"],
    "light": ["robot.operations.v1"],
    "head": ["robot.operations.v1"],
    "stand": ["robot.operations.v1"],
    "lie_down": ["robot.operations.v1"],
    "motion": ["robot.operations.v1", "motion.state.v1"],
    "posture": ["robot.operations.v1", "motion.state.v1"],
    "status": ["sensor.bms_state.v1", "navigation.odometry.v1", "motion.state.v1"],
    "snapshot": ["sensor.bms_state.v1", "navigation.odometry.v1", "motion.state.v1"],
    "teleop": ["robot.teleop.v1"],
    "joystick": ["robot.teleop.v1"],
    "tts": ["tts.speak.v1"],
    "speak": ["tts.speak.v1"],
    "pcm": ["audio.session.v1", "audio.focus.v1", "audio.position.v1"],
    "audio_session": ["audio.session.v1", "audio.focus.v1", "audio.position.v1"],
    "audio": ["audio.file.v1", "tts.speak.v1", "audio.session.v1"],
    "audio_file": ["audio.file.v1", "audio.file.continue.v1", "audio.file.volume.v1"],
    "music": ["audio.file.v1", "audio.file.continue.v1", "audio.file.volume.v1", "storage.usb.read.v1"],
    "usb": ["storage.usb.read.v1", "storage.usb.file_read.v1"],
    "screen": ["display.image.v1", "display.image.animated.v1", "display.slideshow.v1", "display.transition.v1"],
    "display": ["display.image.v1", "display.image.animated.v1", "display.slideshow.v1", "display.transition.v1"],
    "gif": ["display.image.v1", "display.image.animated.v1"],
    "slideshow": ["display.image.v1", "display.slideshow.v1", "display.transition.v1"],
    "video": ["video.file.v1"],
    "battery": ["sensor.bms_state.v1"],
    "bms": ["sensor.bms_state.v1"],
    "odometry": ["navigation.odometry.v1"],
    "odom": ["navigation.odometry.v1"],
    "remote": ["remote.state.v1"],
    "uwb": ["remote.state.v1"],
    "location": ["location.geographic.v1"],
    "gnss": ["location.geographic.v1"],
    "gps": ["location.geographic.v1"],
    "detections": ["perception.detections2d.v1"],
    "yolo": ["perception.detections2d.v1"],
    "poses": ["perception.poses.v1"],
    "pose": ["perception.poses.v1"],
    "touch": ["input.touch.v1"],
    "buttons": ["input.buttons.v1"],
    "speech": ["speech.events.v1"],
    "asr": ["speech.events.v1"],
    "wakeup": ["speech.events.v1"],
    "power": ["system.power_state.v1", "system.power_control.v1"],
    "power_saving": ["system.power_state.v1", "system.power_control.v1"],
    "firmware": ["system.firmware_version.motor.v1"],
    "motor": ["system.firmware_version.motor.v1"],
    "calibration": ["camera.left.calibration.v1", "camera.right.calibration.v1"],
    "jpeg": ["camera.jpeg.v1"],
    "photo": ["camera.jpeg.v1"],
    "snapshot": ["camera.jpeg.v1"],
    "h265": ["camera.left.video.h265.v1", "camera.left.video.h265.half.v1", "camera.left.video.h265.quarter.v1"],
    "camera": ["camera.jpeg.v1", "camera.left.video.h265.quarter.v1", "camera.left.calibration.v1"],
    "bev": ["perception.bev_map.v1"],
    "bev_map": ["perception.bev_map.v1"],
    "depth": ["perception.depth.v1"],
    "mic": ["audio.microphone.v1"],
    "microphone": ["audio.microphone.v1"],
    "utterances": ["audio.remote.utterances.v1"],
    "http": ["services.http.v1", "services.http.state.v1"],
    "web": ["services.http.v1", "services.http.state.v1"],
    "internet": ["network.internet.v1"],
    "network": ["network.internet.v1"],
    "vpu": ["codec.vpu.v1"],
    "codec": ["codec.vpu.v1"],
}

# Map capability prefix/ID -> relevant (module, class_or_func) entries in catalog/sdk-api-index.json
CAP_TO_API: list[tuple[str, list[tuple[str, str]]]] = [
    ("robot.operations.", [("effects", "Actions"), ("effects", "Expression"), ("effects", "EarLight"), ("effects", "Motion"), ("effects", "Operation")]),
    ("input.interrupt.v1", [("broker", "Robot")]),
    ("robot.teleop.v1", [("teleop", "Teleop"), ("teleop", "TeleopSession")]),
    ("tts.speak.v1", [("broker", "Robot")]),
    ("audio.session.v1", [("broker", "AudioSession"), ("broker", "AudioFocusState")]),
    ("audio.focus.v1", [("broker", "AudioSession"), ("broker", "AudioFocusState")]),
    ("audio.position.v1", [("broker", "AudioSession")]),
    ("storage.usb.", [("media_files", "UsbStorage"), ("media_files", "UsbVolume"), ("media_files", "UsbEntry"), ("media_files", "UsbFileRef")]),
    ("audio.file.", [("media_files", "FileAudio"), ("media_files", "FilePlayback"), ("media_files", "FilePlaybackState")]),
    ("display.", [("screen", "Screen"), ("screen", "SlideItem"), ("screen", "Transition"), ("screen", "ScreenContent"), ("screen", "Slideshow"), ("screen", "ScreenState")]),
    ("video.file.v1", [("video", "Video"), ("video", "VideoPlayback"), ("video", "VideoState")]),
    ("sensor.bms_state.v1", [("device", "StateReader"), ("models", "BatteryState"), ("models", "Sample")]),
    ("navigation.odometry.v1", [("device", "StateReader"), ("models", "Odometry"), ("models", "Sample")]),
    ("motion.state.v1", [("device", "StateReader"), ("models", "MotionState"), ("models", "PostureState"), ("models", "BodyActionStatus"), ("models", "HeadStatus")]),
    ("remote.state.v1", [("device", "StateReader"), ("models", "RemoteState"), ("models", "RemoteConnection"), ("models", "Ranging")]),
    ("location.geographic.v1", [("device", "StateReader"), ("models", "Location")]),
    ("perception.detections2d.v1", [("device", "StateReader"), ("models", "Detections2D"), ("models", "Detection2D"), ("models", "BBox2D")]),
    ("perception.poses.v1", [("device", "EventReader"), ("models", "PoseEvent"), ("models", "Keypoint2D")]),
    ("input.touch.v1", [("device", "EventReader"), ("models", "TouchEvent")]),
    ("input.buttons.v1", [("device", "EventReader"), ("models", "ButtonEvent")]),
    ("speech.events.v1", [("device", "EventReader"), ("models", "SpeechEvent")]),
    ("system.power_state.v1", [("device", "System")]),
    ("system.power_control.v1", [("device", "System")]),
    ("system.firmware_version.motor.v1", [("device", "MotorFirmware"), ("models", "MotorFirmwareVersions"), ("models", "MotorVersion")]),
    ("camera.left.calibration.v1", [("device", "Calibration"), ("models", "CameraCalibration")]),
    ("camera.right.calibration.v1", [("device", "Calibration"), ("models", "CameraCalibration")]),
    ("camera.jpeg.v1", [("device", "Camera"), ("models", "JpegImage")]),
    ("camera.left.video.h265", [("device", "Camera"), ("data", "ReceiveSession"), ("data", "Frame")]),
    ("camera.right.video.h265", [("device", "Camera"), ("data", "ReceiveSession"), ("data", "Frame")]),
    ("perception.bev_map.v1", [("device", "Vision"), ("models", "BevMapFrame"), ("models", "SampleMetadata")]),
    ("perception.depth.v1", [("device", "Vision"), ("models", "DepthFrame"), ("models", "SampleMetadata")]),
    ("audio.microphone.v1", [("device", "Microphone"), ("models", "AudioFrame"), ("models", "AudioFormat")]),
    ("audio.remote.utterances.v1", [("device", "RemoteAudio"), ("models", "RemoteUtterance")]),
    ("device.data.v1", [("data", "DeviceData")]),
    ("device.streams.v1", [("data", "Streams"), ("data", "ReceiveSession"), ("data", "Frame")]),
    ("services.http.", [("runtime", "Runtime"), ("runtime", "HttpService"), ("runtime", "HttpServiceState")]),
    ("network.internet.v1", [("runtime", "Runtime")]),
]

EXTRA_TOPICS: dict[str, dict[str, Any]] = {
    "timezone": {
        "guide_section": "3.18",
        "recipe": "recipes/11-timezone-and-power/recipe.py",
        "apis": [],
        "note": "Device local time and zoneinfo use Python's standard library. No capability is required.",
    },
    "mcp": {
        "guide_section": "3.13",
        "recipe": "recipes/07-internet-and-mcp-agent/recipe.py",
        "apis": [("contracts", "tool"), ("mcp_server", "application"), ("mcp_server", "serve")],
        "note": "Internal MCP service: declare components.agent.skills (1 skill), components.agent.internal_mcp (path='/mcp'), services.<name> (protocol='streamable-http', allowed_callers=['platform.harness']), and device/requirements.lock with mcp==1.30.0.",
    },
    "runtime": {
        "guide_section": "3.1",
        "recipe": "templates/device-web-app/device/main.py",
        "apis": [("runtime", "Runtime"), ("runtime", "CallContext"), ("runtime", "AppError")],
        "note": "Always call await runtime.ready() in pure-Device and public LAN HTTP apps after binding sockets.",
    },
    "manifest": {
        "guide_section": "2",
        "recipe": "templates/agent-mcp-app/manifest.json",
        "apis": [],
        "note": "Use spec_version='1.0.0' (no legacy startup field). runtime_profile is 'python310-s100-v1' (Device) or 'agent-content-v1' (Skill-only). Pick limits.resource_profile='perception-small-v1' for JPEG/H.265/BEV/depth/VPU apps. Package limits: .vbot archive <= 512 MiB, unpacked payload <= 1 GiB, <= 10,000 files, path <= 256 chars, metadata <= 1 MiB. Full schema: schemas/manifest.v1.0.0.schema.json.",
    },
    "limits": {
        "guide_section": "2.5",
        "recipe": None,
        "apis": [],
        "note": "Package limits: .vbot archive <= 512 MiB, unpacked payload <= 1 GiB, <= 10,000 files, path <= 256 chars, metadata <= 1 MiB. Runtime limits: shared 3 GiB RAM pool across up to 8 Devices (no swap), 64 tasks/Device, 64 MiB /data (not preserved across upgrades/reinstalls), 32 MiB /tmp.",
    },
    "package": {
        "guide_section": "2.5",
        "recipe": None,
        "apis": [],
        "note": "Package limits: .vbot archive <= 512 MiB, unpacked payload <= 1 GiB, <= 10,000 files, path <= 256 chars, metadata <= 1 MiB. Pre-checked by `vpp_dev.py check`, hard-enforced by `pack-app` and `validate`.",
    },
    "errors": {
        "guide_section": "4",
        "recipe": None,
        "apis": [("runtime", "AppError")],
        "note": "Standard AppError.code categories from catalog/error-codes.json. Always inspect err.code (e.g., BAD_REQUEST, RATE_LIMITED with retry_after_ms, CAPABILITY_NOT_DECLARED, TELEOP_PREEMPTED).",
    },
    "error": {
        "guide_section": "4",
        "recipe": None,
        "apis": [("runtime", "AppError")],
        "note": "Standard AppError.code categories from catalog/error-codes.json. Always inspect err.code (e.g., BAD_REQUEST, RATE_LIMITED with retry_after_ms, CAPABILITY_NOT_DECLARED, TELEOP_PREEMPTED).",
    },
}


def _load_json(rel: str) -> dict[str, Any]:
    return json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))


def _extract_guide_section(section: str) -> str | None:
    guide = (REPO_ROOT / "docs/guides/vpp-sdk-developer-guide.md").read_text(encoding="utf-8")
    if "." in section:
        pattern = re.compile(rf"^(### {re.escape(section)}\b.*?)(?=\n---\n|\n### |\n## |\Z)", re.M | re.S)
    else:
        pattern = re.compile(rf"^(## {re.escape(section)}\.\s.*?)(?=\n## |\Z)", re.M | re.S)
    m = pattern.search(guide)
    return m.group(1).strip() if m else None


def _resolve_api_entry(api_index: dict[str, Any], mod: str, symbol: str) -> dict[str, Any] | None:
    mod_data = api_index.get("modules", {}).get(mod, {})
    if symbol in mod_data.get("classes", {}):
        entry = dict(mod_data["classes"][symbol])
        entry["kind"] = "class"
        entry["symbol"] = f"{mod}.{symbol}"
        return entry
    if symbol in mod_data.get("functions", {}):
        return {"kind": "function", "symbol": f"{mod}.{symbol}", "signature": mod_data["functions"][symbol]}
    return None


def list_topics_markdown() -> str:
    caps = _load_json("catalog/capabilities.json")["capabilities"]
    by_sec: dict[str, list[dict[str, Any]]] = {}
    for c in caps:
        by_sec.setdefault(c.get("guide_section", "-"), []).append(c)

    lines = [
        "# VPP 1.0.0 Quick Lookup Index",
        "",
        "Run: `python3 tools/cli/vpp_dev.py lookup <topic_or_capability...>` (add `--with-guide` for full section prose, `--format json` for JSON).",
        "",
        "| Section | Keywords | Capabilities | `max_hz` | Recipe |",
        "| --- | --- | --- | --- | --- |",
    ]
    sec_keywords = {
        "3.2": "actions, expression, ear_light, head, motion",
        "3.3": "tts, speak, pcm, audio_session",
        "3.4": "usb",
        "3.5": "audio_file, music",
        "3.6": "screen, display, gif, slideshow",
        "3.7": "video",
        "3.8": "battery, odometry, motion, remote, location, detections",
        "3.9": "touch, buttons, poses, speech",
        "3.10": "calibration, firmware",
        "3.11": "jpeg, h265, bev, depth, mic, utterances",
        "3.12": "device.data.v1, device.streams.v1",
        "3.13": "mcp",
        "3.14": "http, web",
        "3.15": "internet, network",
        "3.16": "vpu, codec",
        "3.17": "teleop, joystick",
        "3.18": "power, power_saving, timezone",
    }
    def sec_key(s: str) -> tuple[int, int]:
        parts = s.split(".")
        return (int(parts[0]), int(parts[1])) if len(parts) == 2 and all(p.isdigit() for p in parts) else (99, 99)

    all_secs = sorted(set(by_sec.keys()) | {"3.13"}, key=sec_key)
    for sec in all_secs:
        items = by_sec.get(sec, [])
        if sec == "3.13":
            lines.append(f"| 3.13 | mcp | *(agent MCP + Skill)* | — | `recipes/07-internet-and-mcp-agent/recipe.py` |")
            continue
        cap_names = ", ".join(f"`{c['id']}`" for c in items[:3]) + (f" (+{len(items)-3})" if len(items) > 3 else "")
        hz_vals = sorted({f"{c['max_hz']}" for c in items if c.get("supports_max_hz_downsample")})
        hz_str = ("/".join(hz_vals) + " Hz") if hz_vals else "—"
        recipe = items[0].get("recipe", "") if items else ""
        lines.append(f"| {sec} | {sec_keywords.get(sec, '')} | {cap_names} | {hz_str} | `{recipe}` |")
    return "\n".join(lines)


def lookup(queries: list[str], *, include_recipe: bool = True, include_guide: bool = False) -> dict[str, Any]:
    caps_list = _load_json("catalog/capabilities.json")["capabilities"]
    caps_by_id = {c["id"]: c for c in caps_list}
    api_index = _load_json("catalog/sdk-api-index.json")

    matched_cap_ids: list[str] = []
    matched_extras: list[str] = []
    seen_caps: set[str] = set()

    def add_cap(cid: str) -> None:
        if cid in caps_by_id and cid not in seen_caps:
            seen_caps.add(cid)
            matched_cap_ids.append(cid)

    for raw_q in queries:
        q = raw_q.strip().lower()
        if not q:
            continue
        if q in EXTRA_TOPICS and q not in matched_extras:
            matched_extras.append(q)
            continue
        if q in caps_by_id:
            add_cap(q)
            continue
        if q in TOPIC_ALIASES:
            for cid in TOPIC_ALIASES[q]:
                add_cap(cid)
            continue
        # Substring search across id, sdk_entry, recommended_for, guide_section
        for c in caps_list:
            hay = " ".join([
                c["id"],
                c.get("sdk_entry", ""),
                c.get("recommended_for", ""),
                c.get("guide_section", ""),
            ]).lower()
            if q in hay:
                add_cap(c["id"])

    matched_caps = [caps_by_id[cid] for cid in matched_cap_ids]

    # Collect minimal relevant APIs
    api_refs: list[tuple[str, str]] = []
    seen_apis: set[tuple[str, str]] = set()
    for cid in matched_cap_ids:
        for prefix, refs in CAP_TO_API:
            if cid == prefix or cid.startswith(prefix):
                for ref in refs:
                    if ref not in seen_apis:
                        seen_apis.add(ref)
                        api_refs.append(ref)
    for ex in matched_extras:
        for ref in EXTRA_TOPICS[ex]["apis"]:
            if ref not in seen_apis:
                seen_apis.add(ref)
                api_refs.append(ref)

    apis = []
    for mod, sym in api_refs:
        resolved = _resolve_api_entry(api_index, mod, sym)
        if resolved is not None:
            apis.append(resolved)

    # Collect unique recipes & guide sections
    recipes: dict[str, str] = {}
    sections: list[str] = []
    for c in matched_caps:
        rec = c.get("recipe")
        if include_recipe and rec and rec not in recipes:
            recipes[rec] = (REPO_ROOT / rec).read_text(encoding="utf-8")
        sec = c.get("guide_section")
        if sec and sec not in sections:
            sections.append(sec)
    for ex in matched_extras:
        rec = EXTRA_TOPICS[ex].get("recipe")
        if include_recipe and rec and rec not in recipes:
            recipes[rec] = (REPO_ROOT / rec).read_text(encoding="utf-8")
        sec = EXTRA_TOPICS[ex].get("guide_section")
        if sec and sec not in sections:
            sections.append(sec)

    # Compact action/expression preset summary when robot.operations.v1 is queried
    presets_summary: dict[str, list[str]] | None = None
    if "robot.operations.v1" in seen_caps:
        actions_data = _load_json("catalog/actions.json")["actions"]
        presets_summary = {}
        for item in actions_data:
            presets_summary.setdefault(item["category"], []).append(item["name"])

    # Compact error code taxonomy when errors/error is queried
    error_categories: dict[str, list[str]] | None = None
    if "errors" in matched_extras or "error" in matched_extras:
        error_categories = _load_json("catalog/error-codes.json").get("categories", {})

    guides: dict[str, str] = {}
    if include_guide:
        for sec in sections:
            txt = _extract_guide_section(sec)
            if txt:
                guides[sec] = txt

    return {
        "queries": queries,
        "capabilities": matched_caps,
        "extra_topics": {k: EXTRA_TOPICS[k]["note"] for k in matched_extras},
        "apis": apis,
        "action_expression_presets": presets_summary,
        "error_categories": error_categories,
        "guide_sections": sections,
        "recipes": recipes,
        "guides": guides,
    }


def format_lookup_markdown(result: dict[str, Any]) -> str:
    if not result["capabilities"] and not result["extra_topics"]:
        return (
            f"No capabilities matched {result['queries']!r}.\n"
            "Run `python3 tools/cli/vpp_dev.py lookup --list` to see all available topics and capabilities."
        )
    lines: list[str] = []

    if result["capabilities"]:
        lines.append("## Capabilities & Limits")
        lines.append("")
        lines.append("| Capability ID | Requires | `max_hz` | Downsample | Rate / Burst | SDK Entry |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for c in result["capabilities"]:
            req = ", ".join(c.get("requires", [])) or "—"
            hz = f"{c['max_hz']} Hz" if "max_hz" in c and c["max_hz"] else "—"
            ds = "Yes" if c.get("supports_max_hz_downsample") else ("No (omit `max_hz`)" if "max_hz" in c else "—")
            rb = (
                f"{c['rate_bytes_per_sec']:,} / {c['burst_bytes']:,} B"
                if "rate_bytes_per_sec" in c
                else "—"
            )
            lines.append(f"| `{c['id']}` | `{req}` | {hz} | {ds} | {rb} | `{c.get('sdk_entry', '')}` |")
        notes = [f"- **`{c['id']}`**: {c['recommended_for']}" for c in result["capabilities"] if c.get("recommended_for")]
        if notes:
            lines.append("")
            lines.extend(notes)

    if result["extra_topics"]:
        lines.append("")
        lines.append("## Topic Notes")
        for k, note in result["extra_topics"].items():
            lines.append(f"- **{k}**: {note}")

    if result["apis"]:
        lines.append("")
        lines.append("## Exact SDK Signatures & Models")
        for a in result["apis"]:
            if a["kind"] == "function":
                lines.append(f"- `{a['symbol']}`: `{a['signature']}`")
            else:
                lines.append(f"- **`{a['symbol']}`**")
                for mname, sig in a.get("methods", {}).items():
                    lines.append(f"  - `{sig}`")
                if a.get("fields"):
                    lines.append("  - fields: `" + "`, `".join(a["fields"]) + "`")

    if result["action_expression_presets"]:
        lines.append("")
        total_presets = sum(len(names) for names in result["action_expression_presets"].values())
        lines.append(f"## Default {total_presets} Action & Expression Presets (`catalog/actions.json`, preset names only, no numeric IDs)")
        for cat, names in result["action_expression_presets"].items():
            lines.append(f"- **{cat}** ({len(names)}): " + ", ".join(f"`{n}`" for n in names))

    if result.get("error_categories"):
        lines.append("")
        lines.append("## Standard `AppError.code` Taxonomy (`catalog/error-codes.json`)")
        for cat, codes in result["error_categories"].items():
            lines.append(f"- **{cat}**: " + ", ".join(f"`{c}`" for c in codes))

    if result["recipes"]:
        lines.append("")
        lines.append("## Runnable Reference Code")
        for rec_path, code in result["recipes"].items():
            lang = "json" if rec_path.endswith(".json") else "python"
            lines.append(f"### `{rec_path}`")
            lines.append(f"```{lang}")
            lines.append(code.rstrip())
            lines.append("```")

    if result["guides"]:
        lines.append("")
        lines.append("## Developer Guide Sections")
        for sec, text in result["guides"].items():
            lines.append(text)
    elif result["guide_sections"]:
        secs = ", ".join(result["guide_sections"])
        lines.append("")
        lines.append(f"_Guide sections: {secs} (re-run with `--with-guide` to inline full section prose)_")

    return "\n".join(lines)
