"""Tests for the packaged spec schemas (aitaem/specs/schemas/) and spec_schema()."""

from __future__ import annotations

import dataclasses
import logging
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from aitaem.specs import (
    MetricSpec,
    SegmentSpec,
    SegmentValue,
    SliceSpec,
    SliceValue,
    spec_schema,
)

SPEC_TYPES = ["metric", "slice", "segment"]
REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# SF-1: schemas and spec_schema()
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("spec_type", SPEC_TYPES)
def test_schema_is_valid_draft_2020_12(spec_type):
    schema = spec_schema(spec_type)
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


@pytest.mark.parametrize("spec_type", SPEC_TYPES)
def test_schema_examples_validate(spec_type):
    schema = spec_schema(spec_type)
    validator = Draft202012Validator(schema)
    assert schema["examples"]
    for example in schema["examples"]:
        assert list(validator.iter_errors(example)) == [], example


@pytest.mark.parametrize("spec_type", SPEC_TYPES)
def test_every_key_has_a_description(spec_type):
    def walk(schema):
        for key, prop in schema.get("properties", {}).items():
            yield key, prop
            yield from walk(prop.get("items", {}))

    for key, prop in walk(spec_schema(spec_type)):
        assert prop.get("description"), key


@pytest.mark.parametrize("spec_type", SPEC_TYPES)
def test_examples_use_every_key(spec_type):
    schema = spec_schema(spec_type)
    used: set[str] = set()
    for example in schema["examples"]:
        used |= set(example)
    assert used == set(schema["properties"])


def test_spec_schema_returns_a_copy():
    first = spec_schema("metric")
    first["properties"]["name"]["pattern"] = "changed"
    first["required"].append("extra")
    second = spec_schema("metric")
    assert second["properties"]["name"]["pattern"] == "^[A-Za-z_][A-Za-z0-9_]*$"
    assert "extra" not in second["required"]


def test_spec_schema_unknown_type():
    with pytest.raises(ValueError, match="nope"):
        spec_schema("nope")  # type: ignore[arg-type]


def test_spec_schema_exported():
    import aitaem.specs

    assert "spec_schema" in aitaem.specs.__all__


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is needed to build the wheel")
def test_schemas_are_in_the_built_wheel(tmp_path):
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path), str(REPO_ROOT)],
        check=True,
        capture_output=True,
    )
    (wheel,) = tmp_path.glob("*.whl")
    names = set(zipfile.ZipFile(wheel).namelist())
    for spec_type in SPEC_TYPES:
        assert f"aitaem/specs/schemas/{spec_type}.schema.yaml" in names


# ---------------------------------------------------------------------------
# SF-3: from_yaml logs unknown keys
# ---------------------------------------------------------------------------

UNKNOWN_KEY_YAML = {
    MetricSpec: """
metric:
  name: m
  source: duckdb://db/t
  numerator: SUM(x)
  timestamp_col: ts
  colum: x
""",
    SliceSpec: """
slice:
  name: s
  colum: x
  values:
    - name: a
      where: x = 1
      label: A
""",
    SegmentSpec: """
segment:
  name: g
  source: duckdb://db/dim
  entity_id: id
  where: tier
  colum: x
""",
}
UNKNOWN_KEYS = {
    MetricSpec: ["colum"],
    SliceSpec: ["colum", "values[0].label"],
    SegmentSpec: ["colum"],
}


@pytest.mark.parametrize("cls", [MetricSpec, SliceSpec, SegmentSpec])
def test_from_yaml_warns_about_unknown_keys(cls, caplog):
    with caplog.at_level(logging.WARNING):
        spec = cls.from_yaml(UNKNOWN_KEY_YAML[cls])
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    for key in UNKNOWN_KEYS[cls]:
        assert key in warnings[0].getMessage()
    assert "colum" not in spec.to_yaml()


# ---------------------------------------------------------------------------
# SF-4: dataclasses agree with the schemas
# ---------------------------------------------------------------------------

CLASSES = {"metric": MetricSpec, "slice": SliceSpec, "segment": SegmentSpec}
VALUE_CLASSES = {"slice": SliceValue, "segment": SegmentValue}
# Dataclass fields whose YAML key differs from the field name.
YAML_KEYS = {"column": "where"}


def _examples(spec_type):
    return spec_schema(spec_type)["examples"]


@pytest.mark.parametrize("spec_type", SPEC_TYPES)
def test_examples_load_without_warnings_and_round_trip(spec_type, caplog):
    cls = CLASSES[spec_type]
    for example in _examples(spec_type):
        with caplog.at_level(logging.WARNING):
            spec = cls.from_yaml(yaml.safe_dump({spec_type: example}))
        assert spec.validate().valid
        assert cls.from_yaml(spec.to_yaml()) == spec
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


@pytest.mark.parametrize("spec_type", SPEC_TYPES)
def test_to_yaml_keys_equal_schema_properties(spec_type):
    cls = CLASSES[spec_type]
    schema = spec_schema(spec_type)
    keys: set[str] = set()
    value_keys: set[str] = set()
    for example in _examples(spec_type):
        emitted = yaml.safe_load(cls.from_yaml(yaml.safe_dump({spec_type: example})).to_yaml())
        keys |= set(emitted[spec_type])
        for value in emitted[spec_type].get("values", []):
            value_keys |= set(value)
    assert keys == set(schema["properties"])
    if "values" in schema["properties"]:
        assert value_keys == set(schema["properties"]["values"]["items"]["properties"])


def _assert_matches_dataclass(schema, cls):
    fields = dataclasses.fields(cls)
    assert list(schema["properties"]) == [YAML_KEYS.get(f.name, f.name) for f in fields]
    required = [
        YAML_KEYS.get(f.name, f.name)
        for f in fields
        if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
    ]
    assert schema["required"] == required


@pytest.mark.parametrize("spec_type", SPEC_TYPES)
def test_schema_properties_and_required_follow_the_dataclass(spec_type):
    schema = spec_schema(spec_type)
    _assert_matches_dataclass(schema, CLASSES[spec_type])
    if spec_type in VALUE_CLASSES:
        _assert_matches_dataclass(schema["properties"]["values"]["items"], VALUE_CLASSES[spec_type])
