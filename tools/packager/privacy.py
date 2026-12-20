"""Shared publication policy for Studio sources and application payloads."""
from __future__ import annotations

import re

_PRIVATE = frozenset({
    ".git", ".env", ".venv", ".vpp", ".ssh", ".aws", ".netrc", ".npmrc", ".pypirc",
    "runtime.json", "mcp-credential", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa",
    "credentials.json", "secrets.json", ".ds_store", "thumbs.db",
})
_PRIVATE_SUFFIXES = (".key", ".pem", ".pfx", ".p12", ".jks", ".keystore", ".har", ".dmp")
_LOG = re.compile(r"\.log(?:\.\d+)?(?:\.(?:gz|bz2|xz|zip))?$")


def is_private(name: str) -> bool:
    """Check one component, with the same policy on case-sensitive hosts."""
    folded = name.casefold().rstrip(". ")
    return (folded in _PRIVATE or folded.startswith(".env.")
            or folded.endswith(_PRIVATE_SUFFIXES)
            or (folded.startswith("runtime.") and folded.endswith(".json"))
            or bool(_LOG.search(folded)))
