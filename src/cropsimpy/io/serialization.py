"""JSON serialization shared by the cropsimpy data classes.

JSON is the preferred file format of cropsimpy. Every data class that inherits from
`JsonMixin` gets ``to_json()`` and ``from_json()``; the JSON keys are the field names.
"""

import dataclasses
import json
import types
import typing
from datetime import date
from os import PathLike
from pathlib import Path
from typing import Any, Self


class JsonMixin:
    """Adds ``to_dict``/``to_json`` and ``from_dict``/``from_json`` to a dataclass."""

    def to_dict(self) -> dict[str, Any]:
        """Return the object as a dictionary of JSON-compatible values."""
        return _encode(self)

    def to_json(self, path: str | PathLike[str] | None = None, *, indent: int | None = 2) -> str:
        """Return the object as JSON text, and write it to ``path`` if one is given."""
        text = json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)
        if path is not None:
            Path(path).write_text(text + "\n", encoding="utf-8")
        return text

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Build the object from a dictionary produced by `to_dict`."""
        return _decode(cls, data)

    @classmethod
    def from_json(cls, source: str | PathLike[str]) -> Self:
        """Build the object from JSON text or from the path of a JSON file."""
        if isinstance(source, PathLike) or not str(source).lstrip().startswith("{"):
            source = Path(source).read_text(encoding="utf-8")
        return cls.from_dict(json.loads(source))


def _encode(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _encode(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_encode(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _encode(item) for key, item in value.items()}
    return value


def _decode(hint: Any, value: Any) -> Any:
    if value is None:
        return None
    origin = typing.get_origin(hint)
    if origin in (typing.Union, types.UnionType):
        inner = [arg for arg in typing.get_args(hint) if arg is not type(None)]
        # A choice between plain types (float | str) needs no decoding.
        return _decode(inner[0], value) if len(inner) == 1 else value
    if origin in (list, tuple):
        (inner, *_) = typing.get_args(hint)
        items = [_decode(inner, item) for item in value]
        return items if origin is list else tuple(items)
    if origin is dict:
        _, inner = typing.get_args(hint)
        return {key: _decode(inner, item) for key, item in value.items()}
    if dataclasses.is_dataclass(hint):
        hints = typing.get_type_hints(hint)
        known = {f.name for f in dataclasses.fields(hint)}
        unknown = set(value) - known
        if unknown:
            raise ValueError(f"unknown {hint.__name__} field(s): {', '.join(sorted(unknown))}")
        return hint(**{name: _decode(hints[name], item) for name, item in value.items()})
    if hint is date:
        return date.fromisoformat(value)
    if hint is float and isinstance(value, int):
        return float(value)
    return value
