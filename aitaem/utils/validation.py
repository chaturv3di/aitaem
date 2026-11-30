"""
aitaem.utils.validation - Spec validation utilities

Two-tier validation:
1. Structural: the spec dict against its packaged JSON Schema (``aitaem.specs.spec_schema``)
2. Semantic: SQL syntax and aggregate calls via sqlglot, unique value names, wildcard columns
   distinct from the join keys
"""

from __future__ import annotations

import functools
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import field as _dc_field
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema import ValidationError as SchemaError
from jsonschema.exceptions import best_match

from aitaem.specs.schema import SpecType, spec_schema

logger = logging.getLogger(__name__)

_Path = tuple[str | int, ...]

METRIC_FORMAT_VALUES: frozenset[str] = frozenset(
    next(
        branch["enum"]
        for branch in spec_schema("metric")["properties"]["format"]["anyOf"]
        if "enum" in branch
    )
)

# Wording of each pattern used in the schemas. tests/test_utils/test_validation.py checks that
# every schema pattern has an entry.
_IDENTIFIER_PATTERN = r"^[A-Za-z_][A-Za-z0-9_]*$"
_SOURCE_PATTERN = r"^(?!://).*://"
_PATTERN_RULES: dict[str, str] = {
    _IDENTIFIER_PATTERN: f"is not a valid SQL identifier (must match {_IDENTIFIER_PATTERN})",
    r"^[A-Za-z_][A-Za-z0-9_.]*$": (
        "must be a plain column identifier (e.g. 'industry' or 'schema.table.col'), "
        "not a SQL expression"
    ),
    _SOURCE_PATTERN: "must be a source URI with a scheme (e.g. 'duckdb://...')",
    r"^currency:[A-Z]{3}$": (
        "must be 'currency:<CODE>', where CODE is a 3-letter uppercase ISO 4217 currency code "
        "(e.g. 'currency:USD')"
    ),
    r"\S": "must be a non-empty string",
    r"^$|\S": "must be a non-empty string",
}
_TYPE_WORDS = {"string": "a string", "array": "a list", "object": "a mapping"}


@dataclass
class ValidationError:
    field: str
    message: str
    suggestion: str | None = None


@dataclass
class ValidationResult:
    valid: bool
    errors: list[ValidationError]
    referenced_columns: dict[str, list[str]] | None = None
    """Maps each spec field to the unqualified column names it references.

    Populated only when ``valid is True``; ``None`` when the spec is invalid.
    Always check ``result.valid`` before using this field.

    Keys for metric specs: ``"numerator"``, ``"denominator"`` (if set),
    ``"timestamp_col"``, ``"entities"`` (if set).

    Keys for slice leaf specs: ``"values[i].where"`` (one per value).
    Keys for wildcard slice specs: ``"where"``.
    Keys for composite slice specs: empty dict ``{}``.

    Keys for segment specs: ``"entity_id"``, ``"join_keys"`` (if non-empty),
    ``"values[i].where"`` (one per value) for leaf specs, ``"where"`` for
    wildcard specs.
    """
    warnings: list[str] = _dc_field(default_factory=list)
    """Keys absent from the spec's schema, at any level (e.g. ``"colum"``,
    ``"values[0].label"``). They do not make the spec invalid; ``from_yaml`` ignores them."""


# ── structural validation ───────────────────────────────────────────────────


@functools.cache
def _validator(spec_type: SpecType) -> Draft202012Validator:
    return Draft202012Validator(spec_schema(spec_type))


def _field(path: Sequence[str | int]) -> str:
    """Render a path as a field name: ``("values", 0, "where")`` → ``"values[0].where"``."""
    out = ""
    for part in path:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += f".{part}" if out else str(part)
    return out


def _drop_nulls(value: Any) -> Any:
    """Drop keys whose value is ``None``, at every level: a null key counts as absent."""
    if isinstance(value, dict):
        return {k: _drop_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_drop_nulls(v) for v in value]
    return value


def _or(words: Sequence[str]) -> str:
    quoted = [f"'{w}'" for w in words]
    if len(quoted) <= 2:
        return " or ".join(quoted)
    return ", ".join(quoted[:-1]) + f", or {quoted[-1]}"


def _rule(err: SchemaError) -> tuple[str, str | None, bool]:
    """Describe the rule an error broke: (phrase, suggestion, whether to show the value)."""
    value = err.instance
    if err.validator == "pattern":
        if isinstance(value, str) and not value.strip():
            return "must be a non-empty string", None, False
        pattern = str(err.validator_value)
        suggestion = None
        if pattern == _IDENTIFIER_PATTERN and tuple(err.absolute_path) == ("name",):
            suggestion = f"rename to '{re.sub(r'[^A-Za-z0-9_]', '_', value.strip())}'"
        elif pattern == _SOURCE_PATTERN:
            suggestion = "Use format 'duckdb://path/table' or similar"
        return _PATTERN_RULES.get(pattern, f"must match {pattern!r}"), suggestion, True
    if err.validator == "type":
        types = (
            err.validator_value if isinstance(err.validator_value, list) else [err.validator_value]
        )
        words = [_TYPE_WORDS.get(str(t), str(t)) for t in types]
        return "must be " + " or ".join(words), None, True
    if err.validator == "minItems":
        n = int(err.validator_value)
        return f"must contain at least {n} item{'s' if n != 1 else ''}", None, False
    if err.validator == "uniqueItems":
        seen: list[Any] = []
        dupes: list[Any] = []
        for item in value:
            if item in seen and item not in dupes:
                dupes.append(item)
            seen.append(item)
        return f"has duplicate entries: {dupes}", None, False
    if err.validator == "enum":
        return f"must be one of {sorted(err.validator_value)}", None, True
    return err.message, None, False


def _message(field_name: str, phrase: str, value: Any, show_value: bool) -> str:
    message = f"'{field_name}' {phrase}"
    if show_value:
        message += f"; got: {value!r}"
    return message


def _translate(err: SchemaError, reported: set[_Path]) -> list[tuple[_Path, ValidationError]]:
    """Turn one jsonschema error into (path, ValidationError) pairs."""
    path: _Path = tuple(err.absolute_path)
    name = _field(path)

    if err.validator == "required":
        out = []
        for key in err.validator_value:
            key_path = (*path, key)
            if key not in err.instance and key_path not in reported:
                reported.add(key_path)
                key_name = _field(key_path)
                out.append((key_path, ValidationError(key_name, f"'{key_name}' is required")))
        return out

    if err.validator in ("oneOf", "anyOf"):
        branches = err.validator_value
        if not path and all(set(b) == {"required"} for b in branches):
            # A root one-of rule over keys, e.g. exactly one of values / cross_product / where.
            keys = [k for b in branches for k in b["required"]]
            present = [k for k in keys if k in err.instance]
            if present:
                message = f"exactly one of {_or(keys)} is allowed; got: {present}"
            else:
                message = f"exactly one of {_or(keys)} is required"
            return [(path, ValidationError(present[0] if present else keys[0], message))]
        # A key's own alternatives: drop the branches whose type does not apply.
        context = [
            e for e in err.context if not (e.validator == "type" and tuple(e.absolute_path) == path)
        ]
        if not context:
            words = [_TYPE_WORDS.get(b.get("type", ""), b.get("type", "")) for b in branches]
            phrase = "must be " + " or ".join(w for w in words if w)
            return [(path, ValidationError(name, _message(name, phrase, err.instance, True)))]
        if all(tuple(e.absolute_path) == path for e in context):
            rules = [_rule(e) for e in context]
            phrase = ", or ".join(r[0] for r in rules)
            suggestion = next((r[1] for r in rules if r[1]), None)
            show = any(r[2] for r in rules)
            message = _message(name, phrase, err.instance, show)
            return [(path, ValidationError(name, message, suggestion))]
        best = best_match(context)
        return _translate(best, reported) if best is not None else []

    phrase, suggestion, show = _rule(err)
    return [(path, ValidationError(name, _message(name, phrase, err.instance, show), suggestion))]


def _structural_errors(spec_type: SpecType, spec_dict: dict) -> list[tuple[_Path, ValidationError]]:
    reported: set[_Path] = set()
    out: list[tuple[_Path, ValidationError]] = []
    for err in _validator(spec_type).iter_errors(spec_dict):
        out.extend(_translate(err, reported))
    return out


def _unknown_keys(instance: Any, schema: dict[str, Any], path: _Path = ()) -> list[str]:
    """Keys of ``instance`` absent from ``schema``'s ``properties``, at every level."""
    out: list[str] = []
    if isinstance(instance, dict) and "properties" in schema:
        properties = schema["properties"]
        for key, value in instance.items():
            key_path = (*path, str(key))
            if key in properties:
                out.extend(_unknown_keys(value, properties[key], key_path))
            else:
                out.append(_field(key_path))
    elif isinstance(instance, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(instance):
            out.extend(_unknown_keys(item, schema["items"], (*path, i)))
    return out


class _Checked:
    """The result of the structural step: which fields passed it."""

    def __init__(self, spec_type: SpecType, raw: dict) -> None:
        self.spec = _drop_nulls(raw)
        structural = _structural_errors(spec_type, self.spec)
        self.errors = [e for _, e in structural]
        self._failed = [p for p, _ in structural if p]
        self.warnings = _unknown_keys(raw, _validator(spec_type).schema)

    def passed(self, *path: str | int) -> bool:
        """True if no structural error lies at, under, or above ``path`` (root rules aside)."""
        return not any(p[: len(path)] == path or path[: len(p)] == p for p in self._failed)

    def result(self, referenced_columns: dict[str, list[str]] | None) -> ValidationResult:
        valid = not self.errors
        return ValidationResult(
            valid=valid,
            errors=self.errors,
            referenced_columns=referenced_columns if valid else None,
            warnings=self.warnings,
        )


# ── semantic validation ─────────────────────────────────────────────────────


def _validate_sql_expression(
    expr: str, field: str, context: str = "select"
) -> ValidationError | None:
    """Validate SQL expression using sqlglot. Returns ValidationError if invalid, else None."""
    try:
        import sqlglot
    except ImportError:
        logger.warning("sqlglot is not installed; skipping SQL validation for field '%s'", field)
        return None

    try:
        if context == "select":
            sqlglot.parse_one(f"SELECT {expr}")
        else:
            sqlglot.parse_one(f"SELECT 1 WHERE {expr}")
    except Exception as e:
        return ValidationError(field=field, message=f"Invalid SQL syntax: {e}")
    return None


def _extract_columns_from_sql(expr: str, context: str = "select") -> list[str]:
    """Extract unqualified column names from a SQL expression via sqlglot AST.

    Returns an empty list if sqlglot is not installed or the expression cannot be parsed.
    Column names are deduplicated while preserving order of first appearance.
    The table qualifier is stripped — ``t.revenue`` yields ``"revenue"``.
    """
    try:
        import sqlglot
        import sqlglot.expressions as exp
    except ImportError:
        return []

    try:
        if context == "select":
            tree = sqlglot.parse_one(f"SELECT {expr}")
        else:
            tree = sqlglot.parse_one(f"SELECT 1 WHERE {expr}")
    except Exception:
        return []

    seen: dict[str, None] = {}
    for node in tree.walk():
        if isinstance(node, exp.Column):
            seen[node.name] = None
    return list(seen)


def _contains_aggregate_call(expr: str) -> bool:
    """Return True if the SQL expression contains at least one aggregate function call.

    Recognised aggregates: SUM, AVG, COUNT, MIN, MAX (case-insensitive).
    Falls back to True (skip validation) if sqlglot is not installed.
    """
    try:
        import sqlglot
        import sqlglot.expressions as exp
    except ImportError:
        logger.warning("sqlglot is not installed; skipping aggregate-call validation")
        return True

    try:
        tree = sqlglot.parse_one(f"SELECT {expr}")
    except Exception:
        # Syntax errors are caught separately by _validate_sql_expression
        return True

    return any(isinstance(node, exp.AggFunc) for node in tree.walk())


_AGGREGATE_SUGGESTIONS = {
    "numerator": "Wrap the column in an aggregate, e.g. 'SUM(revenue)' or 'COUNT(*)'",
    "denominator": "Wrap the column in an aggregate, e.g. 'SUM(impressions)'",
}


def _check_values(checked: _Checked, item_type: str) -> None:
    """Semantic checks of a ``values`` list: unique names, SQL syntax of each ``where``."""
    values = checked.spec.get("values")
    if not isinstance(values, list):
        return
    seen_names: set[str] = set()
    for i, value in enumerate(values):
        if not isinstance(value, dict):
            continue
        item_name = value.get("name")
        if isinstance(item_name, str) and checked.passed("values", i, "name"):
            if item_name in seen_names:
                checked.errors.append(
                    ValidationError(
                        field="values",
                        message=f"Duplicate {item_type} value name: '{item_name}'",
                    )
                )
            seen_names.add(item_name)
        where = value.get("where")
        if isinstance(where, str) and checked.passed("values", i, "where"):
            sql_error = _validate_sql_expression(where, f"values[{i}].where", context="where")
            if sql_error:
                checked.errors.append(sql_error)


def _values_columns(values: list) -> dict[str, list[str]]:
    return {
        f"values[{i}].where": _extract_columns_from_sql(value["where"], context="where")
        for i, value in enumerate(values)
    }


# ── public validators ───────────────────────────────────────────────────────


def validate_metric_spec(spec_dict: dict) -> ValidationResult:
    """Validate a metric spec dict. Returns ValidationResult with all errors found."""
    checked = _Checked("metric", spec_dict)
    spec = checked.spec

    for key in ("numerator", "denominator"):
        expr = spec.get(key)
        if not (isinstance(expr, str) and expr.strip() and checked.passed(key)):
            continue
        sql_error = _validate_sql_expression(expr, key, context="select")
        if sql_error:
            checked.errors.append(sql_error)
        elif not _contains_aggregate_call(expr):
            checked.errors.append(
                ValidationError(
                    field=key,
                    message=f"'{key}' must contain an aggregate function "
                    "(SUM, AVG, COUNT, MIN, MAX)",
                    suggestion=_AGGREGATE_SUGGESTIONS[key],
                )
            )

    if checked.errors:
        return checked.result(None)

    col_map: dict[str, list[str]] = {
        "numerator": _extract_columns_from_sql(spec["numerator"], context="select")
    }
    if spec.get("denominator"):
        col_map["denominator"] = _extract_columns_from_sql(spec["denominator"], context="select")
    col_map["timestamp_col"] = [spec["timestamp_col"].strip()]
    if spec.get("entities"):
        col_map["entities"] = [e.strip() for e in spec["entities"]]
    return checked.result(col_map)


def validate_slice_spec(spec_dict: dict) -> ValidationResult:
    """Validate a slice spec dict. Returns ValidationResult with all errors found.

    A SliceSpec is one of:
    - Leaf spec: has 'values'
    - Composite spec: has 'cross_product'
    - Wildcard spec: has 'where' (bare column name)

    Exactly one of the three must be present.
    """
    checked = _Checked("slice", spec_dict)
    _check_values(checked, "slice")

    if checked.errors:
        return checked.result(None)

    spec = checked.spec
    col_map: dict[str, list[str]] = {}
    if "values" in spec:
        col_map = _values_columns(spec["values"])
    elif "where" in spec:
        col_map["where"] = [spec["where"]]
    # composite: cross_product holds slice names, not SQL; col_map stays empty
    return checked.result(col_map)


def validate_segment_spec(spec_dict: dict) -> ValidationResult:
    """Validate a segment spec dict. Returns ValidationResult with all errors found."""
    checked = _Checked("segment", spec_dict)
    spec = checked.spec
    _check_values(checked, "segment")

    where = spec.get("where")
    entity_id = spec.get("entity_id")
    if where is not None and checked.passed("where") and checked.passed("entity_id"):
        join_keys = spec.get("join_keys")
        join_key_set = (
            {k for k in join_keys if isinstance(k, str)} if isinstance(join_keys, list) else set()
        )
        for i, column in enumerate(where if isinstance(where, list) else [where]):
            if column == entity_id or column in join_key_set:
                checked.errors.append(
                    ValidationError(
                        field=f"where[{i}]",
                        message=(
                            f"'where' entry '{column}' overlaps with entity_id/join_keys "
                            "— wildcarding the join key would turn every DIM row into its "
                            "own segment"
                        ),
                    )
                )

    if checked.errors:
        return checked.result(None)

    col_map: dict[str, list[str]] = {"entity_id": [spec["entity_id"]]}
    if spec.get("join_keys"):
        col_map["join_keys"] = list(spec["join_keys"])
    if "values" in spec:
        col_map.update(_values_columns(spec["values"]))
    elif where is not None:
        col_map["where"] = list(where) if isinstance(where, list) else [where]
    return checked.result(col_map)
