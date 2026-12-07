"""Simulator bootstrap injected via PYTHONPATH when running real VPP apps locally.

Active ONLY when VBOT_SIM_RUNTIME_CONFIG is set by simulator.mock_runtime.runner.
Never alters vbot_app_sdk behavior on real devices or normal Python sessions.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

_CFG_PATH = os.environ.get("VBOT_SIM_RUNTIME_CONFIG")
if _CFG_PATH:
    from vbot_app_sdk import runtime as _rt

    def _sim_from_env(cls):
        cfg = json.loads(Path(_CFG_PATH).read_text(encoding="utf-8"))
        services = {
            name: _rt.HttpService(**svc)
            for name, svc in cfg.get("services", {}).items()
        }
        return cls(
            app_id=cfg["app_id"],
            app_version=cfg["app_version"],
            installation_id=cfg["installation_id"],
            run_id=cfg["run_id"],
            generation=cfg["generation"],
            resources=Path(cfg["resources"]),
            data=Path(cfg["data"]),
            temp=Path(cfg["temp"]),
            broker_socket=Path(cfg["broker_socket"]),
            mcp_host=cfg["mcp_host"],
            mcp_port=cfg["mcp_port"],
            mcp_path=cfg["mcp_path"],
            credential=cfg["credential"],
            data_socket=Path(cfg["data_socket"]),
            capabilities=cfg["capabilities"],
            data_control_socket=Path(cfg["data_control_socket"]),
            services=services,
        )

    _rt.Runtime.from_env = classmethod(_sim_from_env)
