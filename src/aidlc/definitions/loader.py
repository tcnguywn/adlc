"""Strict YAML loader forbidding duplicate mapping keys."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


class DuplicateKeyError(ValueError):
    """Raised when a YAML mapping contains duplicate keys."""


class _UniqueKeySafeLoader(yaml.SafeLoader):
    pass


def _construct_mapping_no_duplicates(
    loader: yaml.SafeLoader,
    node: yaml.MappingNode,
    deep: bool = False,
) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise DuplicateKeyError(f"Duplicate YAML key detected: {key!r} (line {key_node.start_mark.line + 1})")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeySafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_mapping_no_duplicates,
)


def load_yaml_strict(text: str, *, source: str = "<memory>") -> Any:
    try:
        return yaml.load(text, Loader=_UniqueKeySafeLoader)
    except DuplicateKeyError as exc:
        raise DuplicateKeyError(f"{source}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in {source}: {exc}") from exc


def load_yaml_file_strict(path: Path) -> Any:
    return load_yaml_strict(path.read_text(encoding="utf-8"), source=str(path))
