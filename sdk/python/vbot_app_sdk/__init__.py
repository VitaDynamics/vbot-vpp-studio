"""Device-side VPP SDK. Endpoints and credentials come from the platform."""

from .runtime import AppError, CallContext, Runtime

__all__ = ["AppError", "CallContext", "Runtime"]
