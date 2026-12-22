import os
from typing import Any


def resolve_secrets(value: Any) -> Any:
    """Replace ``env:VAR_NAME`` strings with the current environment."""
    if isinstance(value, str) and value.startswith("env:"):
        name = value[4:]
        if not name or name not in os.environ:
            raise KeyError(f"Missing environment variable {name}")
        return os.environ[name]
    if isinstance(value, dict):
        return {key: resolve_secrets(item) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve_secrets(item) for item in value]
    return value
