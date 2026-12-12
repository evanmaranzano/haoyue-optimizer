"""Single codec for values that cross the registry/JSON boundary.

``encode`` converts a native value into its JSON-safe representation;
``decode`` converts the stored representation back to a native value.
"""

from __future__ import annotations

from typing import Any


def encode_bytes(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).hex()
    return value


def decode_bytes(value: Any) -> Any:
    if isinstance(value, str):
        return bytes.fromhex(value)
    if isinstance(value, bytearray):
        return bytes(value)
    return value


def encode(value: Any, value_type: str) -> Any:
    if value_type == "binary":
        return encode_bytes(value)
    return value


def decode(value: Any, value_type: str) -> Any:
    if value_type == "binary":
        return decode_bytes(value)
    return value
