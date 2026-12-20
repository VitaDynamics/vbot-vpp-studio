"""Stable failure envelope shared by CLI commands, including argument parsing."""
from __future__ import annotations

import argparse

from simulator.mock_runtime.mcp_client import ContractMismatch
from simulator.mock_runtime.reporting import OutputConflict
from simulator.mock_runtime.scenario import ScenarioAssertionError


class CommandError(ValueError):
    def __init__(self, code: str, message: str, hint: str):
        super().__init__(message)
        self.code = code
        self.hint = hint


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise CommandError("INVALID_ARGUMENT", message, f"Run {self.prog} --help for valid arguments.")


_HINTS = {
    "doctor": "Check the environment with python vpp.py doctor --repair.",
    "new-app": "Check the app ID, component flags and destination directory.",
    "lookup": "Run lookup --list to see supported capabilities and topics.",
    "check": "Review errors and run check <app> --files before retrying.",
    "sim": "Review the entry point, services, declared capabilities and scenario.",
    "tests": "Read the test log on stderr and rerun the failing tests.",
    "pack": "Check the payload, resource settings and output permissions.",
    "validate": "Rebuild from the source project and validate the resulting .vbot.",
    "delivery": "Check the delivery report path and write permissions, then rerun verify.",
}


def failure(stage, error, details=None):
    data = dict(details or {})
    code = stage.upper().replace("-", "_") + "_FAILED"
    hint = _HINTS.get(stage, "Review the command arguments and retry.")
    if isinstance(error, CommandError):
        code, hint = error.code, error.hint
    elif isinstance(error, ContractMismatch):
        code = "MCP_CONTRACT_MISMATCH"
        hint = "Align the runtime tool names, inputSchema and outputSchema with the declared contract."
    elif isinstance(error, OutputConflict):
        code = "OUTPUT_CONFLICT"
        hint = "Use separate, unused output paths outside the app."
    elif isinstance(error, ScenarioAssertionError):
        code = "SCENARIO_ASSERTION_FAILED"
        hint = "Check the failing step, event timing and expected observations."
    data.update(ok=False, stage=stage, code=code, message=str(error) or type(error).__name__, hint=hint)
    return data
