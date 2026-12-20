"""Explicit child entry point, including for isolated Windows embedded Python."""
import json
import os
from pathlib import Path
import runpy
import sys

root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(root / "sdk" / "python"))
from vbot_app_sdk._transport import SimRuntime
from vbot_app_sdk.runtime import HttpService, Runtime


def from_simulator(cls):
    cfg = json.loads(Path(os.environ["VBOT_SIM_RUNTIME_CONFIG"]).read_text(encoding="utf-8"))
    cfg.pop("app_dir")
    for name in ("resources", "data", "temp", "broker_socket", "data_socket", "data_control_socket"):
        cfg[name] = Path(cfg[name])
    cfg["services"] = {name: HttpService(**svc) for name, svc in cfg["services"].items()}
    return SimRuntime(**cfg)


if __name__ == "__main__":
    Runtime.from_env = classmethod(from_simulator)
    sys.argv.pop(0)
    sys.path.insert(1, str(Path(sys.argv[0]).parent))
    runpy.run_path(sys.argv[0], run_name="__main__")
