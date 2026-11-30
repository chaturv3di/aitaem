"""Unit tests for aitaem.utils.validation."""

import pytest

from aitaem.specs import spec_schema
from aitaem.utils.validation import (
    _PATTERN_RULES,
    METRIC_FORMAT_VALUES,
    validate_metric_spec,
    validate_segment_spec,
    validate_slice_spec,
)

# ---------------------------------------------------------------------------
# Minimal valid spec dicts (only fields needed to avoid unrelated errors)
# ---------------------------------------------------------------------------

VALID_METRIC = {
    "name": "my_metric",
    "source": "duckdb://db/t",
    "numerator": "SUM(x)",
    "timestamp_col": "ts",
}

VALID_SLICE = {
    "name": "my_slice",
    "values": [{"name": "a", "where": "x = 1"}],
}

VALID_SEGMENT = {
    "name": "my_segment",
    "source": "duckdb://db/t",
    "values": [{"name": "a", "where": "x = 1"}],
}


# ---------------------------------------------------------------------------
# Spec names must be SQL identifiers
# ---------------------------------------------------------------------------


class TestSpecNameIdentifier:
    @pytest.mark.parametrize(
        "name",
        [
            "my_metric",
            "MyMetric",
            "revenue",
            "_private",
            "_",
            "a",
            "A1",
            "snake_case_name",
            "ALLCAPS",
            "mixed123",
            "x1y2z3",
        ],
    )
    def test_valid_names(self, name):
        result = validate_metric_spec({**VALID_METRIC, "name": name})
        assert [e for e in result.errors if e.field == "name"] == []

    @pytest.mark.parametrize(
        "name",
        [
            "english speaking countries",  # space
            "revenue-2024",  # hyphen
            "2024_signups",  # starts with digit
            "schema.metric",  # dot
            "my!metric",  # exclamation
            "my metric",  # space
            "a b",  # space
            "café",  # non-ASCII
            "my/metric",  # slash
            "",  # empty (edge)
            " total ",  # surrounding whitespace
        ],
    )
    def test_invalid_names(self, name):
        result = validate_metric_spec({**VALID_METRIC, "name": name})
        assert len([e for e in result.errors if e.field == "name"]) == 1


# ---------------------------------------------------------------------------
# validate_metric_spec — name field
# ---------------------------------------------------------------------------


class TestMetricSpecNameValidation:
    def test_valid_name_passes(self):
        result = validate_metric_spec(VALID_METRIC)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert name_errors == []

    @pytest.mark.parametrize(
        "bad_name",
        [
            "english speaking countries",
            "revenue-2024",
            "2024_signups",
            "Net Revenue",
            "my.metric",
        ],
    )
    def test_invalid_name_produces_error(self, bad_name):
        spec = {**VALID_METRIC, "name": bad_name}
        result = validate_metric_spec(spec)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert len(name_errors) == 1
        assert "not a valid SQL identifier" in name_errors[0].message
        assert bad_name in name_errors[0].message

    def test_invalid_name_includes_suggestion(self):
        spec = {**VALID_METRIC, "name": "my metric"}
        result = validate_metric_spec(spec)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert name_errors[0].suggestion is not None
        assert "my_metric" in name_errors[0].suggestion

    def test_missing_name_not_double_reported(self):
        spec = {**VALID_METRIC, "name": ""}
        result = validate_metric_spec(spec)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert len(name_errors) == 1
        assert "not a valid SQL identifier" not in name_errors[0].message


# ---------------------------------------------------------------------------
# validate_slice_spec — name field
# ---------------------------------------------------------------------------


class TestSliceSpecNameValidation:
    def test_valid_name_passes(self):
        result = validate_slice_spec(VALID_SLICE)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert name_errors == []

    @pytest.mark.parametrize(
        "bad_name",
        [
            "English speaking countries",
            "geo-region",
            "1st_slice",
            "slice type",
        ],
    )
    def test_invalid_name_produces_error(self, bad_name):
        spec = {**VALID_SLICE, "name": bad_name}
        result = validate_slice_spec(spec)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert len(name_errors) == 1
        assert "not a valid SQL identifier" in name_errors[0].message

    def test_invalid_name_includes_suggestion(self):
        spec = {**VALID_SLICE, "name": "geo region"}
        result = validate_slice_spec(spec)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert name_errors[0].suggestion is not None
        assert "geo_region" in name_errors[0].suggestion

    def test_missing_name_not_double_reported(self):
        spec = {**VALID_SLICE, "name": "   "}
        result = validate_slice_spec(spec)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert len(name_errors) == 1
        assert "not a valid SQL identifier" not in name_errors[0].message


# ---------------------------------------------------------------------------
# validate_segment_spec — name field
# ---------------------------------------------------------------------------


class TestSegmentSpecNameValidation:
    def test_valid_name_passes(self):
        result = validate_segment_spec(VALID_SEGMENT)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert name_errors == []

    @pytest.mark.parametrize(
        "bad_name",
        [
            "customer value tier",
            "high-value",
            "3rd_segment",
            "segment.name",
        ],
    )
    def test_invalid_name_produces_error(self, bad_name):
        spec = {**VALID_SEGMENT, "name": bad_name}
        result = validate_segment_spec(spec)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert len(name_errors) == 1
        assert "not a valid SQL identifier" in name_errors[0].message

    def test_invalid_name_includes_suggestion(self):
        spec = {**VALID_SEGMENT, "name": "customer value tier"}
        result = validate_segment_spec(spec)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert name_errors[0].suggestion is not None
        assert "customer_value_tier" in name_errors[0].suggestion

    def test_missing_name_not_double_reported(self):
        spec = {**VALID_SEGMENT, "name": None}
        result = validate_segment_spec(spec)
        name_errors = [e for e in result.errors if e.field == "name"]
        assert len(name_errors) == 1
        assert "not a valid SQL identifier" not in name_errors[0].message


# ---------------------------------------------------------------------------
# validate_segment_spec — wildcard 'where' field
# ---------------------------------------------------------------------------

VALID_WILDCARD_SEGMENT = {
    "name": "by_region",
    "source": "duckdb://db/dim_customers",
    "entity_id": "customer_id",
    "where": "region",
}


class TestSegmentSpecWildcardValidation:
    def test_single_column_valid(self):
        result = validate_segment_spec(VALID_WILDCARD_SEGMENT)
        assert result.valid is True

    def test_multi_column_valid(self):
        spec = {**VALID_WILDCARD_SEGMENT, "where": ["region", "tier"]}
        result = validate_segment_spec(spec)
        assert result.valid is True

    def test_invalid_column_identifier_rejected(self):
        spec = {**VALID_WILDCARD_SEGMENT, "where": "my region"}
        result = validate_segment_spec(spec)
        assert result.valid is False
        assert any("not a valid SQL identifier" in e.message for e in result.errors)

    def test_invalid_column_identifier_in_list_rejected(self):
        spec = {**VALID_WILDCARD_SEGMENT, "where": ["region", "my tier"]}
        result = validate_segment_spec(spec)
        assert result.valid is False
        assert any("not a valid SQL identifier" in e.message for e in result.errors)

    def test_dot_qualified_column_rejected(self):
        result = validate_segment_spec({**VALID_WILDCARD_SEGMENT, "where": "dim.region"})
        (error,) = result.errors
        assert error.field == "where"
        assert "not a valid SQL identifier" in error.message
        assert error.suggestion is None

    def test_dot_qualified_column_in_list_rejected(self):
        spec = {**VALID_WILDCARD_SEGMENT, "where": ["region", "dim.tier"]}
        result = validate_segment_spec(spec)
        (error,) = result.errors
        assert error.field == "where[1]"
        assert "not a valid SQL identifier" in error.message

    def test_duplicate_column_rejected(self):
        spec = {**VALID_WILDCARD_SEGMENT, "where": ["region", "region"]}
        result = validate_segment_spec(spec)
        assert result.valid is False
        assert any(e.field == "where" and "duplicate entries" in e.message for e in result.errors)

    def test_column_overlapping_entity_id_rejected(self):
        spec = {**VALID_WILDCARD_SEGMENT, "where": "customer_id"}
        result = validate_segment_spec(spec)
        assert result.valid is False
        assert any("overlaps with entity_id" in e.message for e in result.errors)

    def test_column_overlapping_join_keys_rejected(self):
        spec = {**VALID_WILDCARD_SEGMENT, "where": "buyer_id", "join_keys": ["buyer_id"]}
        result = validate_segment_spec(spec)
        assert result.valid is False
        assert any("overlaps with entity_id" in e.message for e in result.errors)

    def test_both_values_and_where_rejected(self):
        spec = {**VALID_WILDCARD_SEGMENT, "values": [{"name": "a", "where": "x = 1"}]}
        result = validate_segment_spec(spec)
        assert result.valid is False

    def test_neither_values_nor_where_rejected(self):
        spec = {k: v for k, v in VALID_WILDCARD_SEGMENT.items() if k != "where"}
        result = validate_segment_spec(spec)
        assert result.valid is False

    def test_referenced_columns_where_key_single_column(self):
        result = validate_segment_spec(VALID_WILDCARD_SEGMENT)
        assert result.referenced_columns["where"] == ["region"]

    def test_referenced_columns_where_key_multi_column(self):
        spec = {**VALID_WILDCARD_SEGMENT, "where": ["region", "tier"]}
        result = validate_segment_spec(spec)
        assert result.referenced_columns["where"] == ["region", "tier"]

    def test_empty_string_where_rejected(self):
        spec = {**VALID_WILDCARD_SEGMENT, "where": ""}
        result = validate_segment_spec(spec)
        assert result.valid is False
        assert any(e.field == "where" for e in result.errors)

    def test_empty_string_entry_in_where_list_rejected(self):
        spec = {**VALID_WILDCARD_SEGMENT, "where": ["", "region"]}
        result = validate_segment_spec(spec)
        assert result.valid is False
        assert any("non-empty string" in e.message for e in result.errors)


# ---------------------------------------------------------------------------
# Structural validation from the schemas
# ---------------------------------------------------------------------------


class TestStructuralValidation:
    def test_root_one_of_none_present_names_its_keys(self):
        result = validate_slice_spec({"name": "s"})
        assert not result.valid
        (error,) = result.errors
        assert error.field == "values"
        assert error.message == "exactly one of 'values', 'cross_product', or 'where' is required"

    def test_root_one_of_several_present_names_them(self):
        result = validate_segment_spec({**VALID_WILDCARD_SEGMENT, **VALID_SEGMENT})
        (error,) = result.errors
        assert error.field == "values"
        assert "exactly one of 'values' or 'where' is allowed" in error.message
        assert "['values', 'where']" in error.message

    def test_nested_error_field_is_its_path(self):
        spec = {**VALID_SLICE, "values": [{"name": "a", "where": "x = 1"}, {"name": "b"}]}
        result = validate_slice_spec(spec)
        (error,) = result.errors
        assert error.field == "values[1].where"
        assert error.message == "'values[1].where' is required"

    def test_nested_type_error_field_is_its_path(self):
        result = validate_metric_spec({**VALID_METRIC, "entities": ["user_id", 3]})
        (error,) = result.errors
        assert error.field == "entities[1]"
        assert "must be a string" in error.message

    def test_value_item_not_a_mapping(self):
        result = validate_slice_spec({"name": "s", "values": ["a"]})
        (error,) = result.errors
        assert error.field == "values[0]"
        assert "must be a mapping" in error.message

    def test_missing_required_keys_each_reported(self):
        result = validate_metric_spec({"name": "m"})
        fields = sorted(e.field for e in result.errors)
        assert fields == ["numerator", "source", "timestamp_col"]

    def test_surrounding_whitespace_in_name_rejected(self):
        result = validate_metric_spec({**VALID_METRIC, "name": " total "})
        (error,) = result.errors
        assert error.field == "name"
        assert "not a valid SQL identifier" in error.message
        assert error.suggestion == "rename to 'total'"

    def test_dot_qualified_wildcard_slice_column_accepted(self):
        assert validate_slice_spec({"name": "s", "where": "public.campaigns.country"}).valid

    def test_surrounding_whitespace_in_column_identifier_rejected(self):
        result = validate_slice_spec({"name": "s", "where": " country "})
        (error,) = result.errors
        assert error.field == "where"
        assert "plain column identifier" in error.message

    @pytest.mark.parametrize("key", ["denominator", "entities", "format", "description"])
    def test_null_valued_optional_key_counts_as_absent(self, key):
        result = validate_metric_spec({**VALID_METRIC, key: None})
        assert result.valid, result.errors

    def test_null_valued_required_key_reported_as_missing(self):
        result = validate_metric_spec({**VALID_METRIC, "numerator": None})
        (error,) = result.errors
        assert error.field == "numerator"
        assert error.message == "'numerator' is required"

    def test_null_valued_one_of_key_counts_as_absent(self):
        result = validate_slice_spec({**VALID_SLICE, "where": None, "cross_product": None})
        assert result.valid, result.errors

    def test_null_valued_nested_key_reported_as_missing(self):
        result = validate_slice_spec({"name": "s", "values": [{"name": "a", "where": None}]})
        (error,) = result.errors
        assert error.field == "values[0].where"

    def test_empty_denominator_means_none(self):
        result = validate_metric_spec({**VALID_METRIC, "denominator": ""})
        assert result.valid, result.errors
        assert "denominator" not in result.referenced_columns

    def test_blank_denominator_rejected(self):
        result = validate_metric_spec({**VALID_METRIC, "denominator": "  "})
        (error,) = result.errors
        assert error.field == "denominator"
        assert "non-empty string" in error.message

    def test_invalid_format_names_the_allowed_values(self):
        result = validate_metric_spec({**VALID_METRIC, "format": "currency:usd"})
        (error,) = result.errors
        assert error.field == "format"
        assert "['absolute', 'currency', 'percentage', 'ratio']" in error.message
        assert "currency:<CODE>" in error.message

    @pytest.mark.parametrize("fmt", ["percentage", "absolute", "ratio", "currency", "currency:EUR"])
    def test_valid_formats(self, fmt):
        assert validate_metric_spec({**VALID_METRIC, "format": fmt}).valid

    def test_source_without_scheme_rejected(self):
        result = validate_metric_spec({**VALID_METRIC, "source": "db/t"})
        (error,) = result.errors
        assert error.field == "source"
        assert "scheme" in error.message
        assert error.suggestion is not None

    def test_source_with_empty_scheme_rejected(self):
        result = validate_metric_spec({**VALID_METRIC, "source": "://db/t"})
        assert [e.field for e in result.errors] == ["source"]

    def test_where_of_wrong_type_names_both_forms(self):
        result = validate_segment_spec({**VALID_WILDCARD_SEGMENT, "where": 3})
        (error,) = result.errors
        assert error.field == "where"
        assert "must be a string or a list" in error.message

    def test_cross_product_rules(self):
        result = validate_slice_spec({"name": "s", "cross_product": ["a", "a"]})
        (error,) = result.errors
        assert error.field == "cross_product"
        assert "duplicate entries: ['a']" in error.message
        result = validate_slice_spec({"name": "s", "cross_product": ["a"]})
        (error,) = result.errors
        assert "at least 2 items" in error.message

    def test_semantic_error_keeps_its_suggestion(self):
        result = validate_metric_spec({**VALID_METRIC, "numerator": "revenue"})
        (error,) = result.errors
        assert error.field == "numerator"
        assert "aggregate function" in error.message
        assert (
            error.suggestion == "Wrap the column in an aggregate, e.g. 'SUM(revenue)' or 'COUNT(*)'"
        )

    def test_semantic_checks_skip_fields_with_structural_errors(self):
        spec = {"name": "s", "values": [{"name": 1, "where": "x ="}, {"name": 1, "where": "y = 1"}]}
        result = validate_slice_spec(spec)
        fields = sorted(e.field for e in result.errors)
        # Two type errors on the names, the SQL error; no duplicate-name error for non-strings.
        assert fields == ["values[0].name", "values[0].where", "values[1].name"]

    def test_semantic_and_structural_errors_reported_together(self):
        result = validate_metric_spec({**VALID_METRIC, "source": "x", "numerator": "revenue"})
        assert sorted(e.field for e in result.errors) == ["numerator", "source"]

    def test_duplicate_value_names_rejected(self):
        values = [{"name": "a", "where": "x = 1"}, {"name": "a", "where": "x = 2"}]
        result = validate_slice_spec({"name": "s", "values": values})
        (error,) = result.errors
        assert error.field == "values"
        assert error.message == "Duplicate slice value name: 'a'"

    def test_metric_format_values_unchanged(self):
        assert METRIC_FORMAT_VALUES == frozenset({"percentage", "absolute", "ratio", "currency"})

    def test_every_schema_pattern_has_a_wording(self):
        def patterns(node):
            if isinstance(node, dict):
                if isinstance(node.get("pattern"), str):
                    yield node["pattern"]
                for value in node.values():
                    yield from patterns(value)
            elif isinstance(node, list):
                for value in node:
                    yield from patterns(value)

        for spec_type in ("metric", "slice", "segment"):
            for pattern in patterns(spec_schema(spec_type)):
                assert pattern in _PATTERN_RULES, (spec_type, pattern)


# ---------------------------------------------------------------------------
# Unknown keys warn
# ---------------------------------------------------------------------------


class TestUnknownKeyWarnings:
    def test_top_level_unknown_key(self):
        result = validate_metric_spec({**VALID_METRIC, "colum": "x"})
        assert result.valid
        assert result.warnings == ["colum"]

    def test_nested_unknown_key(self):
        spec = {**VALID_SLICE, "values": [{"name": "a", "where": "x = 1", "label": "A"}]}
        result = validate_slice_spec(spec)
        assert result.valid
        assert result.warnings == ["values[0].label"]

    def test_unknown_keys_listed_on_an_invalid_spec(self):
        result = validate_segment_spec({"name": "s", "colum": "x"})
        assert not result.valid
        assert result.warnings == ["colum"]

    def test_null_valued_unknown_key_still_listed(self):
        assert validate_metric_spec({**VALID_METRIC, "colum": None}).warnings == ["colum"]

    @pytest.mark.parametrize(
        ("validate", "spec"),
        [
            (validate_metric_spec, VALID_METRIC),
            (validate_slice_spec, VALID_SLICE),
            (validate_segment_spec, VALID_WILDCARD_SEGMENT),
        ],
    )
    def test_no_unknown_keys_no_warnings(self, validate, spec):
        assert validate(spec).warnings == []
