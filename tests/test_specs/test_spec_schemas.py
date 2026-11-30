"""Tests for the packaged spec schemas (aitaem/specs/schemas/) and spec_schema()."""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from aitaem.specs import spec_schema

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
