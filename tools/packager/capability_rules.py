"""Public VPP contract definitions shared by the packager and native host."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    kind: str
    base: str = ""
    rate: int = 0
    burst: int = 0


SPEC_VERSION = "1.0.0"
HTTP = "services.http.v1"
HTTP_STATE = "services.http.state.v1"
OPERATIONS = {
    "state": ("get", "subscribe"), "event": ("subscribe",), "query": ("query",),
    "continuous_media": ("open", "state", "close"), "utterances": ("open", "state", "close"),
    "bounded_result": ("capture", "state", "close"),
    "task": ("start_task", "status", "feedback", "result", "cancel"),
}
KiB = 1024
MiB = 1024 * KiB


def data(id, kind, rate=64 * KiB, burst=256 * KiB):
    return Rule(id, kind, rate=rate, burst=burst)


RULES = (
    Rule("robot.teleop.v1", "control"), Rule("system.power_control.v1", "control"),
    Rule("video.file.v1", "control"),
    Rule("display.image.v1", "control"),
    Rule("display.image.animated.v1", "control", "display.image.v1"),
    Rule("display.slideshow.v1", "control", "display.image.v1"),
    Rule("display.transition.v1", "control", "display.image.v1"),
    Rule("audio.focus.v1", "control"), Rule("audio.file.v1", "control"),
    Rule("audio.file.continue.v1", "control", "audio.file.v1"),
    Rule("audio.file.volume.v1", "control", "audio.file.v1"),
    Rule("tts.speak.v1", "control"), Rule("audio.session.v1", "control"),
    Rule("robot.operations.v1", "control"), Rule("audio.position.v1", "control"),
    Rule("input.interrupt.v1", "control"),
    Rule("robot.operations.loop.v1", "control", "robot.operations.v1"),
    Rule("device.data.v1", "platform"), Rule("device.streams.v1", "platform"),
    Rule("codec.vpu.v1", "platform"), Rule("storage.usb.read.v1", "platform"),
    Rule("network.internet.v1", "platform"),
    Rule("storage.usb.file_read.v1", "platform", "storage.usb.read.v1"),
    Rule(HTTP, "platform"), Rule(HTTP_STATE, "platform", HTTP),
    data("sensor.bms_state.v1", "state"), data("navigation.odometry.v1", "state", 256 * KiB),
    data("motion.state.v1", "state"), data("remote.state.v1", "state"),
    data("input.touch.v1", "event"), data("input.buttons.v1", "event"),
    data("location.geographic.v1", "state"), data("camera.left.calibration.v1", "state"),
    data("camera.right.calibration.v1", "state"),
    data("perception.detections2d.v1", "state", 256 * KiB),
    data("perception.poses.v1", "event", 128 * KiB),
    data("perception.bev_map.v1", "continuous_media", 512 * KiB, MiB),
    data("perception.depth.v1", "continuous_media", 3 * MiB, 4 * MiB),
    *(data(f"camera.{side}.video.h265{suffix}.v1", "continuous_media", rate, 8 * MiB)
      for side in ("left", "right")
      for suffix, rate in (("", 3 * MiB), (".half", MiB), (".quarter", 512 * KiB))),
    Rule("system.power_state.v1", "state", "device.data.v1", 64 * KiB, 256 * KiB),
    data("system.firmware_version.motor.v1", "query"),
    data("camera.jpeg.v1", "bounded_result", 4 * MiB, 4 * MiB + 49152 + 60),
    data("speech.events.v1", "event"), data("audio.microphone.v1", "continuous_media", 512 * KiB, MiB),
    data("audio.remote.utterances.v1", "utterances", 64 * KiB, MiB),
)
BY_ID = {rule.id: rule for rule in RULES}


def data_table():
    rows = ["| Source | Operations | Bytes/second | Burst bytes |", "| --- | --- | ---: | ---: |"]
    for rule in RULES:
        if rule.kind in OPERATIONS:
            ops = ", ".join(OPERATIONS[rule.kind])
            rows.append(f"| `{rule.id}` | {ops} | {rule.rate:,} | {rule.burst:,} |")
    return "\n".join(rows)


def host_header():
    import json
    quote = json.dumps
    lines = ['#pragma once', '#include "common.h"', '#include <string_view>',
             'namespace vita::vpp::rules {',
             f'inline constexpr auto spec_version = {quote(SPEC_VERSION)};',
             'struct Rule { const char *id, *kind, *base; size_t rate, burst; };',
             'inline constexpr Rule catalog[] = {']
    for rule in RULES:
        fields = [quote(rule.id), quote(rule.kind), quote(rule.base), str(rule.rate), str(rule.burst)]
        lines.append('    {' + ', '.join(fields) + '},')
    lines += ['};', f'inline constexpr auto http = {quote(HTTP)};',
              f'inline constexpr auto http_state = {quote(HTTP_STATE)};',
              'inline const Rule* Find(std::string_view id) {',
              '  for (const auto& rule : catalog) if (id == rule.id) return &rule;',
              '  return nullptr;', '}',
              'inline Json Operations(std::string_view kind) {']
    for kind, operations in OPERATIONS.items():
        lines.append(f'  if (kind == {quote(kind)}) return Json::array({{' +
                     ', '.join(map(quote, operations)) + '});')
    lines += ['  throw Error("BAD_CONFIG", "unknown data capability kind");', '}', '}']
    return "\n".join(lines)


if __name__ == "__main__":
    print(host_header())
