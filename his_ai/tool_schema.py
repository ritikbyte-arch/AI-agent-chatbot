"""Strict validation of model-supplied tool arguments against the tool's declared JSON schema.

Only the schema subset used by the HIS tool registry is supported. An unsupported type fails closed.
"""

from __future__ import annotations

import re
from typing import Any


class ToolArgumentError(ValueError):
    pass


_INTEGER_TEXT = re.compile(r"[+-]?\d{1,15}")
_NUMBER_TEXT = re.compile(r"[+-]?(?:\d{1,15}(?:\.\d{1,8})?|\.\d{1,8})")


def validate_arguments(schema: dict[str, Any], arguments: Any) -> dict[str, Any]:
    """Return normalized arguments, or raise ``ToolArgumentError`` describing the first violation."""
    value = _validate(schema or {"type": "object", "properties": {}}, arguments, "arguments")
    if not isinstance(value, dict):
        raise ToolArgumentError("arguments must be an object")
    return value


def _validate(schema: dict[str, Any], value: Any, path: str) -> Any:
    kind = schema.get("type")
    if kind == "object":
        value = _object(schema, value, path)
    elif kind == "string":
        if not isinstance(value, str):
            raise ToolArgumentError(f"{path} must be a string")
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", 10_000):
            raise ToolArgumentError(f"{path} has an invalid length")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise ToolArgumentError(f"{path} has an invalid format")
    elif kind in ("integer", "number"):
        value = _number(kind, value, path)
        if "minimum" in schema and value < schema["minimum"]:
            raise ToolArgumentError(f"{path} is below the minimum")
        if "maximum" in schema and value > schema["maximum"]:
            raise ToolArgumentError(f"{path} is above the maximum")
    elif kind == "boolean":
        if not isinstance(value, bool):
            raise ToolArgumentError(f"{path} must be true or false")
    elif kind == "array":
        if not isinstance(value, list):
            raise ToolArgumentError(f"{path} must be a list")
        items = schema.get("items")
        if isinstance(items, dict):
            value = [_validate(items, item, f"{path}[{index}]") for index, item in enumerate(value)]
    else:
        raise ToolArgumentError(f"{path} uses an unsupported schema type")
    if "enum" in schema and value not in schema["enum"]:
        raise ToolArgumentError(f"{path} must be one of the allowed values")
    return value


def _object(schema: dict[str, Any], value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ToolArgumentError(f"{path} must be an object")
    properties: dict[str, Any] = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    if not properties and "additionalProperties" not in schema:
        return dict(value)  # free-form object such as calculator params
    result: dict[str, Any] = {}
    for key, item in value.items():
        if key not in properties:
            if schema.get("additionalProperties", True) is False:
                raise ToolArgumentError(f"{path}.{key} is not an allowed argument")
            continue
        if item is None or (item == "" and key not in required):
            continue  # an empty optional value means "not supplied"
        result[key] = _validate(properties[key], item, f"{path}.{key}")
    missing = sorted(required - result.keys())
    if missing:
        raise ToolArgumentError(f"{path} is missing required argument(s): {', '.join(missing)}")
    return result


def _number(kind: str, value: Any, path: str) -> int | float:
    if isinstance(value, bool):
        raise ToolArgumentError(f"{path} must be a {kind}")
    if isinstance(value, str):
        text = value.strip()
        if kind == "integer" and _INTEGER_TEXT.fullmatch(text):
            return int(text)
        if kind == "number" and _NUMBER_TEXT.fullmatch(text):
            return float(text)
        raise ToolArgumentError(f"{path} must be a {kind}")
    if kind == "integer":
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        raise ToolArgumentError(f"{path} must be an integer")
    if isinstance(value, (int, float)):
        return value
    raise ToolArgumentError(f"{path} must be a number")
