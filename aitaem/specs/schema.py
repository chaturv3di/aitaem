"""
aitaem.specs.schema - The packaged JSON Schemas of the spec YAML format

One JSON Schema (draft 2020-12) per spec type, in ``aitaem/specs/schemas/``. They define the
YAML keys, their types, the structural rules, a description of every key, and examples.
"""

from __future__ import annotations

import copy
import functools
from importlib import resources
from typing import Any, Literal, get_args

import yaml

SpecType = Literal["metric", "slice", "segment"]
_SPEC_TYPES: tuple[str, ...] = get_args(SpecType)


@functools.cache
def _load(spec_type: str) -> dict[str, Any]:
    path = resources.files("aitaem.specs").joinpath("schemas", f"{spec_type}.schema.yaml")
    schema: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return schema


def spec_schema(spec_type: SpecType) -> dict[str, Any]:
    """Return the JSON Schema (draft 2020-12) of one spec type's YAML format.

    The schema describes the mapping under the spec's top-level key (``metric:``, ``slice:``,
    ``segment:``): its keys, their types and structural rules, a ``description`` of each key,
    and ``examples``. Rules a schema cannot express (SQL syntax, aggregate calls, unique value
    names) are stated in the descriptions and checked by the spec's ``validate()``.

    Args:
        spec_type: ``"metric"``, ``"slice"``, or ``"segment"``.

    Returns:
        A copy of the schema; changing it does not affect validation.

    Raises:
        ValueError: if ``spec_type`` is not a spec type.
    """
    if spec_type not in _SPEC_TYPES:
        raise ValueError(f"Unknown spec type {spec_type!r}; expected one of {list(_SPEC_TYPES)}")
    return copy.deepcopy(_load(spec_type))
