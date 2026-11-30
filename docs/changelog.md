# Changelog

## Unreleased

### Added

- **`to_yaml()` on `MetricSpec`, `SliceSpec`, and `SegmentSpec`.** Serializes a spec in the
  same YAML format `from_yaml` reads.
- **`SpecCache.save(metric_dir=None, slice_dir=None, segment_dir=None)`.** Writes each cached
  spec to `<dir>/<name>.yaml` and deletes the directory's other `*.yaml`/`*.yml` files, so each
  directory mirrors the cache. Every spec is validated before any file is written or deleted.
- **Remote spec locations.** `SpecCache.from_yaml` and `SpecCache.save` accept fsspec URLs
  (`gs://`, `s3://`, `abfs://`, ...) as well as local paths. Remote URLs need the matching
  fsspec driver (`gcsfs`, `s3fs`, `adlfs`), installed separately.
- **New core dependency: `fsspec`.**
- **`AitaemAgent`** (`aitaem.agent`, breaking replacement for the v2 bots). One multi-turn agent
  session: a main session that talks to the user and launches coordinators for connections,
  spec design (talking with the user directly), and analysis (with parallel executors that find
  catalog specs). Every tool call writes an artifact to a session directory; compute results stay
  lazy on their source backend. `chat()`, `trace()`, `dump()`/`load()`, and `cleanup()`.
- **New `aitaem.agent` exports:** `AitaemAgent`, `Response`, `ResponseAttachment`, `ArtifactRef`,
  `ArtifactStore`, `SessionDeps`, `ToolResult`, and the toolsets `stats_toolset`, `data_toolset`,
  `aitaem_toolset`, and `artifact_toolset`.
- **`RunTrace.runs`** (`AgentRun`): every run of a turn, with its tool calls and its own usage,
  cache reads and writes included.
- **`examples/01_aitaem_agent_example.py`** and the "Tool Groups" docs page.
- **Spec schemas.** The YAML format of metric, slice, and segment specs is defined by packaged
  JSON Schemas (draft 2020-12) in `aitaem/specs/schemas/`, with a description of every key and
  examples of every form. **`spec_schema(spec_type)`** (`aitaem.specs`) returns one as a dict.
- **`ValidationResult.warnings`** lists keys a spec carries that its schema does not define, at
  any level. `from_yaml` logs them at warning level (previously debug) and ignores them, as
  before.
- **New core dependency: `jsonschema>=4.18`.**

### Changed

- **Spec structure is validated against the schemas.** `ValidationError.field` is the path of
  the offending key (e.g. `values[0].where`), and structural error messages are reworded.
  Values of the wrong type that were accepted are rejected: identifiers with surrounding
  whitespace (`name: " total "`, which was cached under the unstripped name, and likewise
  `entity_id`, `join_keys`, and wildcard `where` columns), a non-string `description`, a
  non-string `denominator` such as `0` or `false`, and dot-qualified wildcard segment `where`
  columns, which `compute()` looks up by exact name on the DIM table (breaking).

- **Python ≥ 3.11** (breaking). Support for Python 3.10, end of life since October 2026, is
  dropped.
- **pydantic-ai ≥ 2.60.** The agent extras (`agent-core`, `agent-anthropic`, `agent`,
  `agent-evals`) require `pydantic-ai-slim>=2.60,<3`.
- **sqlglot < 30.18.** sqlglot 30.18.0 breaks DuckDB `create_table(obj=...)` in
  ibis-framework 12.0.0, which `MetricCompute` uses to combine results from different backends.
- **`ToolCall.result_id` is renamed `ToolCall.artifact_id`** (breaking).

### Fixed

- **`MetricSpec(denominator="")` is treated as no denominator**, as YAML `denominator: ''`
  already was. It previously produced invalid SQL.

### Removed

- **The v2 bots and their public names in `aitaem.agent`** (breaking): `Bot`, `BotResponse`,
  `ResultEntry`, `ResultStore`, `TabularEntry`, `TextEntry`, `WrongEntryKindError`, `QueryBot`,
  `QueryResponse`, `QueryPayload`, `MetricIntent`, `ResolvedSpec`, `ExactMatch`, `NearMiss`,
  `SpecMatchResult`, `RecordIntentResult`, `ResolveIntentResult`, `SpecResolver`,
  `DefinitionBot`, `DefinitionResponse`, `DefinitionPayload`, `DefinitionIntent`, `SpecDraft`,
  `ColumnInfo`, `ListTablesResult`, `DescribeTableResult`, `DraftSpecResult`,
  `ValidateSpecResult`, `ValidationIssue`. `Status`, `RunTrace`, `ToolCall`, and `Usage` remain.
- **Examples 01–04** (`examples/0[1-4]_*.py` / `.ipynb`) and the
  "Building Your Own Bot" docs page.

## v2.1.0 — 2026-10-12

### Added

- **Wildcard segments.** `SegmentSpec` now accepts a `where:` key (analogous to `SliceSpec`'s
  wildcard mode) instead of an enumerated `values:` list — one or more DIM-table columns whose
  distinct values, or value combinations for more than one column, become segments
  automatically at query time. A list of columns produces the cross-product of their distinct
  combinations.

## v2.0.0 — 2026-08-12

### Changed

- **Project license changed from AGPL-3.0 to Apache-2.0.** Versions before v2.0.0 remain
  under AGPL-3.0 for anyone who already has them — this change applies going forward,
  starting with this release. See [License](license.md) for what this means for you.

### Breaking changes

- **`distribution_summary`'s return shape changes: `DistributionSummaryResult.distributions`
  is now `list[ColumnDistribution]`, not `list[MetricDistribution]`.** Call signature stays
  compatible (`distribution_summary(result_id)` still works — the new `group_by` parameter is
  optional and defaults to today's `["metric_name"]` grouping), but `metric_name: str` is
  replaced by `group_key: dict[str, str]`, and `min_val`/`max_val` change from `float | None`
  to `str | None` (ISO-8601 for temporal values, `str()` otherwise):

  ```python
  # Before
  for d in result.distributions:
      print(d.metric_name, d.min_val)  # min_val: float

  # After
  for d in result.distributions:
      print(d.group_key["metric_name"], d.min_val)  # min_val: str
  ```

  `distribution_summary` also now pushes aggregation down to the backend via
  `group_by().aggregate()` instead of materializing the prior result to pandas first —
  transparent for correct usage, but any caller relying on client-side pandas execution
  (e.g. via mocking) needs to account for the new query path.

### Fixed

- **`compute()` without `by_entity` no longer fails against BigQuery with
  `ArrowNotImplementedError: Unsupported cast from int64 to null using
  function cast_null`.** `entity_id` was built from a bare, untyped
  `ibis.null()` when `by_entity` wasn't set — DuckDB tolerates this, but
  BigQuery assigns its own default type to an untyped `NULL` literal, which
  then conflicts with ibis's expected `null` dtype when pyarrow materializes
  the result. `entity_id` now uses the same explicitly-`string`-typed null
  already used for `metric_format`/`period_start_date`/`period_end_date`.
- **Non-`all_time` (period-granularity) queries against non-DuckDB backends
  (confirmed: BigQuery) no longer fail with a dialect syntax error.**
  `QueryBuilder` previously hand-assembled every query as a SQL string,
  including a `VALUES`-with-column-list periods CTE that DuckDB accepts but
  BigQuery's grammar rejects, plus hardcoded DuckDB type names. It now builds
  real Ibis expressions throughout — the periods table is generated
  server-side via `ibis.range()` and interval arithmetic instead, verified
  across DuckDB/BigQuery/Postgres. User-authored SQL (`numerator`/
  `denominator`/`where`) is spliced in via `Table.sql()`, uniformly across all
  four fragment kinds — fixing, as a byproduct, a related bug where segment
  `where` fragments were always re-emitted in DuckDB's dialect regardless of
  the query's actual target backend.
- **DefinitionBot's BigQuery URI prompt row now matches its DuckDB/Postgres
  siblings' pattern** (`bigquery://<project>/<dataset>/<table>`, all-slash),
  removing an inconsistent extra step (slash *then* dot) that caused
  multi-attempt retry loops. `validate_spec()` translates the LLM's form to
  the core-canonical `project/dataset.table` before storage. No breaking
  change — `ConnectionManager._parse_bigquery_uri` still accepts every shape
  it did before.
- **`QueryBot`'s spec catalog no longer goes stale when it shares a
  `SpecCache` with a `DefinitionBot` that commits, updates, or deletes a
  spec.** Previously `QueryBot`'s LLM-visible catalog was built once at
  construction time; a spec added by a `DefinitionBot` holding the same
  `SpecCache` instance was immediately queryable but never appeared in
  `QueryBot`'s own catalog for the rest of its session. `QueryBot` (and
  `DefinitionBot`) now rebuild their agent when `SpecCache.version` moves,
  keeping the catalog visible starting the next turn while staying
  cache-eligible (no rebuild) on turns where nothing changed.
- **`list_tables()`/`describe_table()` now return/accept a ready-to-use
  `source:` URI instead of a bare table name, so `DefinitionBot` never has to
  assemble one from parts.** Previously both tools dealt in bare table names,
  requiring the LLM to reconstruct a `source:` URI (project, dataset, schema)
  from memory — confirmed live to produce fabricated, non-existent
  project/dataset values that passed structural validation and committed.
  Breaking change: `describe_table`'s signature changes from
  `(table_name, backend_type)` to `(source)`; `DescribeTableResult` drops
  `table_name`/`backend_type` in favor of `source`; `ListTablesResult.tables`'
  entries are now full `source:` URIs. A `source:` that doesn't resolve to a
  real, accessible table now fails `validate_spec` (via `column_errors`)
  instead of committing with a warning.
- **`IbisConnector.get_table()` now resolves correctly against a real
  Postgres backend — previously failed for every schema, including
  `public`.** The old code joined schema and table into one dotted string
  (`"public.specs"`) before passing it to Ibis, which requires the schema as
  a separate `database=` keyword argument. `get_table()` now takes
  `(table_name, database=None)` as two explicit parameters for every backend,
  removing the join-then-resplit round trip — and, as a byproduct, the
  ambiguity a Postgres quoted identifier containing a literal `.` would
  otherwise have created. `TableOutOfScopeError` and BigQuery dataset-scope
  enforcement are removed: confirmed live that Ibis does not enforce
  `database=` against a connection's configured project/dataset, so the
  app-level check only blocked legitimate cross-dataset specs without adding
  real protection — the connection's own credentials are the actual
  boundary. `dataset_id`/`project_id` on a BigQuery connection remain
  resolution defaults only.
- **`compute()` now honors a BigQuery metric/segment source's own project
  instead of silently substituting the connection's default project.**
  The table-reference resolver used by `QueryBuilder` discarded a `source:`
  URI's project for BigQuery; a metric naming a different project than the
  connection's default silently queried the wrong (or a nonexistent) table
  under the connection's own project instead of failing loudly. Table
  reference resolution moves off `QueryBuilder` onto a new public
  `ConnectionManager.resolve_table_reference()`, shared by `describe_table()`,
  `compute()`, and `scan()`.

### Added

- **`DefinitionBot.commit_spec` and `DefinitionBot.delete_spec` tools.**
  `commit_spec(spec_draft_token)` saves a validated draft to the shared
  `SpecCache` — adding or updating based on live cache state at commit time.
  `delete_spec(spec_type, name)` removes a spec immediately, blocked by
  `SpecCache`'s referential-integrity check if another spec still depends on
  it. `DefinitionOutput`/`DefinitionPayload` gain `committed_spec_type`,
  `committed_spec_name`, and `committed_action` fields, set when either tool
  succeeds.
- **`SpecCache.update()` and `SpecCache.remove()`**, plus a transactional
  `add()`: all three mutate-then-validate-then-commit-or-rollback against
  `SpecCache`'s existing cross-reference validator, leaving the cache
  untouched on a rejected mutation. `SpecCache.version` is a new monotonic
  counter, incremented on every successful mutation (including `clear()`).
- **`QueryBot.column_distribution` tool.** Summarizes a metric's raw
  source-table column (count, null_count, min/max, and — for numeric columns —
  mean/std/p25/median/p75, or — for non-numeric columns — distinct_count)
  directly against the source table, before `compute_metrics` and with no
  `spec_token` gate. Added to let the LLM discover a metric's real column
  bounds (e.g. its actual timestamp range) instead of fabricating a
  `time_window` — confirmed live to otherwise produce either too narrow a
  window or a catastrophically wide one (`['1900-01-01', '2026-08-06']`)
  against BigQuery, the latter triggering a 10+ minute query. Accepts an
  optional `filter` (a plain SQL boolean predicate against the source table's
  own columns, e.g. `"order_value > 1000"`); rejects any filter containing a
  subquery.
- **`record_intent` gains `column_distribution_result_id`**, an alternative to
  `time_window`: when set, `time_window` is derived server-side from a prior
  `column_distribution` result's real column bounds. `resolve_intent` then
  validates the referenced result was computed against the same metric being
  resolved — a mismatch surfaces as a new `NearMiss.why_not` value,
  `"column_distribution_metric_mismatch"`.
- **`DefinitionBot` can now ground a spec's `where:` threshold in real data
  instead of inventing a number**, via three new/reused tools: `date_range`
  (bounds of a temporal column on any raw table — for cohort/window
  boundaries), `DefinitionBot`'s own `compute_metrics` (validates a proposed
  metric/slices/segment/by_entity/period_type against the catalog the same
  way `QueryBot`'s `resolve_intent` does, then executes in one call, no
  `spec_token` gate), and `column_distribution`/`distribution_summary` —
  reused verbatim from `QueryBot`, now shared via a new
  `aitaem.agent.common_tools` module. `column_distribution` stays
  deliberately metric-only on both bots: there is no raw `source:` mode, so
  the only path to a percentile-capable statistic is through a catalog
  metric. `DefinitionDeps.dependent_metrics` / `DefinitionPayload.dependent_metrics`
  record which metrics were referenced while drafting, appended only on a
  successful `column_distribution`/`compute_metrics` call.
## v1.0.0 — 2026-07-23

This release bundles the last breaking changes expected before v1.0's stability
guarantees take effect (see Breaking changes below), alongside `aitaem[agent]`'s
[stability declaration](agent/stability.md) — from this release forward, convenience bot
constructors, primitives base classes, default tool schemas, and `RunTrace`/
`BotResponse` field shapes are semver-stable; default prompt content is explicitly not.

### Breaking changes

- **`MetricCompute.__init__` `tmp_dir` parameter removed.** Pass `tmp_dir` to
  `ConnectionManager()` or `ConnectionManager.from_yaml()` instead:

  ```python
  # Before
  mc = MetricCompute(cache, conn, tmp_dir="/data/tmp")

  # After
  conn = ConnectionManager(tmp_dir="/data/tmp")
  mc = MetricCompute(cache, conn)
  ```

- **`ValidateSpecResult.spec_draft_token` is no longer a constructor argument** —
  it's a read-only property derived from the new `result_id` field:

  ```python
  # Before
  ValidateSpecResult(spec_draft_token="dd_abc123")

  # After
  ValidateSpecResult(result_id="dd_abc123")
  ```

  `ValidateSpecResult` now also rejects unknown constructor arguments
  (`extra="forbid"`), so the old call raises `ValidationError` rather than
  silently constructing an object with `spec_draft_token=None`. Only affects
  direct construction of `ValidateSpecResult` (custom tooling, or tests
  standing in for `validate_spec()`'s return value) — callers going through
  `DefinitionBot`/`validate_spec()` see no change.

### Fixed

- **`RunTrace.tool_calls[i].result_id` is now populated** for tool calls that
  mint a new `ResultStore` entry (previously always `None` regardless of what
  the tool returned).
- **`RunTrace.tool_calls[i].duration_ms` is now populated** per tool call
  (previously always `None` — only the whole-turn `RunTrace.duration_ms`
  aggregate was set). No fields were added or removed on `RunTrace`/`ToolCall`
  — both already existed; only their population was fixed.
- **`compute_metrics` no longer permanently consumes a `spec_token` on a failed
  compute.** Previously any exception during the compute (warehouse error,
  transient connection failure, etc.) burned the token, forcing a full
  `record_intent`/`resolve_intent` round trip to retry — even though the
  failure had nothing to do with resolution validity. The token is now
  restored on failure and can be reused directly; a successful call still
  permanently consumes it.
- **`DefinitionBot`'s Anthropic prompt-cache setting now matches `QueryBot`'s.**
  It previously used `anthropic_cache` (a different, "automatic caching" mode)
  instead of `anthropic_cache_instructions`, despite its docstring claiming to
  mirror `QueryBot`'s cache config — the two bots had different actual
  cache-hit/cost behavior for a mechanism presented as shared. No public API
  change; both bots now place the cache breakpoint after the last static
  instruction block (Layer B), excluding the per-turn dynamic date context
  (Layer C) from the cached prefix.

### Added

- **`ConnectionManager.__init__` accepts `tmp_dir: str | None = "/tmp"`** to
  control where the temporary DuckDB file is written during cross-backend
  compute calls. Previously this was a `MetricCompute` concern.
- **`ConnectionManager.from_yaml()` accepts `tmp_dir` as a keyword argument.**
- **`ConnectionManager.close_all()` now also tears down the cross-backend DuckDB**
  connection and deletes its temporary file. Any `ibis.Table` objects returned by
  `compute()` that are backed by this database become invalid after `close_all()`.
- **`aitaem.agent`: tool composition primitives for `QueryBot` and `DefinitionBot`
  (Phase 5.2).** The constructor `tools=[...]` parameter, `Bot.add_tool()`, and
  the per-call `extra_tools=[...]` parameter on `chat()`/`ask()` are now
  functional — previously all three were accepted but silently inert, and
  `add_tool()` raised `NotImplementedError`. `tools=`/`add_tool()` register
  persistently for the bot's lifetime; `extra_tools=` is scoped to a single
  call. Tool-name collisions raise `pydantic_ai.exceptions.UserError` rather
  than being silently resolved. `load_history()` now warns (`UserWarning`) if
  a reloaded bundle references `add_tool()`-added tools that aren't present
  after reload — the callables themselves aren't portably serializable, so
  pass them again via `tools=[...]` or re-add them to restore. Generic
  `Bot.as_tool()` / `add_bot()` composition remains deferred (see
  `plans/agent_module/archive/v2/07-non-decisions.md`, ND-11).

  This work is intentionally sequenced ahead of Phase 4 (`SetupBot`) and
  Phase 5.1. Comprehensive user testing of these composition primitives
  hasn't happened yet — this release is what establishes whether bot
  composition is shippable at all, even as an MVP. `SetupBot` isn't being
  skipped outright; its need simply isn't assumed by default, and it's
  picked back up on an explicit ask. See `plans/28-agent-phase5.2-composition.md`.
- **`tests/evals/` — a runnable reference harness (`pydantic-evals`)** demonstrating
  how to wire tool-selection, refusal, and deterministic-correctness evaluators
  against `QueryBot`/`DefinitionBot`'s `RunTrace`/`ResultStore`/`BotResponse`
  substrate (resolves `plans/agent_module/archive/v2/07-non-decisions.md` ND-09). Runs in
  CI via the new `evals` job against scripted `FunctionModel`s — no live LLM
  calls or API keys required. Validates that the substrate is consumable by
  `pydantic_evals.Evaluator`s, not agent behavior; point it at a live model
  outside CI to evaluate actual quality. See `plans/29-agent-phase6-evals.md`.
- **Agent module docs.** A new `Agent` documentation section — Getting Started,
  Building Your Own Bot, Evaluating Your Agent, and Stability & Limitations —
  plus a full API reference page (`docs/api/agent.md`) covering all 33 public
  symbols in `aitaem.agent.__all__`.
- **`pip install "aitaem[agent]"` — a provider-neutral agent extra** (Anthropic
  + OpenAI), alongside a new `agent-core` extra (pydantic-ai with no provider
  SDK, for building/testing bots against `TestModel`/`FunctionModel`).
  `agent-anthropic` is unchanged and remains the extra every example in this
  repo is tested against.
- **`examples/04_evaluating_agents_example.py` / `.ipynb`** — writing
  `pydantic_evals` evaluations against a live `QueryBot`, including a
  `pass_rate()` helper for repeated-run confidence. The live-model companion
  to `tests/evals/`'s CI-safe substrate harness.

### Changed

- **Example files under `examples/` are now numbered** (`01_definition_bot_example`,
  `02_query_bot_example`, `03_intent_resolution_example`,
  `04_evaluating_agents_example`) to suggest a reading order. No content
  changes to the existing three examples beyond the rename.

## v0.4.0 — 2026-06-26

### Breaking changes

- **`MetricCompute.compute()` returns `ibis.Table`** instead of `pd.DataFrame`.
  Call `.to_pandas()` on the result to materialise. When all metrics share the
  same source backend the Table is a fully deferred expression — no data is
  transferred until materialised. When metrics span multiple backends the results
  are materialised internally and re-exposed as a Table backed by a temporary
  DuckDB database managed by the `MetricCompute` instance.

  ```python
  # Before (v0.3.x)
  df = mc.compute("ctr")

  # After (v0.4.0)
  table = mc.compute("ctr")   # lazy ibis.Table
  df = table.to_pandas()      # materialise when needed
  ```

- **`MetricCompute.compute()` `output_format` parameter removed.** The parameter
  had no observable effect (only `"pandas"` was supported and was the default).
  Remove it from any `compute()` call sites.
- **`QueryExecutor.execute()` `output_format` parameter removed** for the same
  reason.
- **`aitaem.connectors.Connector` removed.** The abstract base class has been
  deleted. `IbisConnector` is now a plain class and the sole connector
  implementation. `from aitaem.connectors import Connector` will raise an
  `ImportError`; remove the import and use `IbisConnector` directly.
- **SQL literals are now typed.** `metric_format` absent emits
  `CAST(NULL AS VARCHAR)` (previously untyped `NULL`). `metric_value` is always
  `CAST(... AS DOUBLE)`. This is transparent for most callers but affects anyone
  inspecting raw ibis expression schemas.

### Added

- **`MetricCompute.__init__` `tmp_dir` parameter** (`str | None`, default
  `"/tmp"`). Controls where the temporary DuckDB file is written for cross-backend
  compute calls. Set to `None` to use an in-memory DuckDB instead (safe when
  result sets are known to be small). The file is deleted automatically when the
  `MetricCompute` instance is garbage collected.

## v0.3.1 — 2026-06-03

### Added

- **`MetricCompute.scan()`** — pre-flight compatibility scan that introspects source table
  schemas and returns a `ScanResult` with one `CompatibilityResult` per metric × slice and
  per metric × segment pair. Schema introspection is batched by unique source URI.

- **`CompatibilityResult`** — frozen dataclass carrying the compatibility verdict for a single
  metric × spec pair: `compatible`, `valid_join_keys`, `missing_columns`, and `reason`.

- **`ScanResult`** — container for the full compatibility matrix with query helpers:
  `compatible_slices()`, `compatible_segments()`, `compatible_metrics()`, `for_metric()`,
  and `for_spec()`.

## v0.3.0 — 2026-06-03

### Added

- **`SegmentSpec.entity_id`** — required field identifying the primary key column on the DIM
  table. Used as the right-hand side of the generated JOIN ON condition
  (`_dim.<entity_id>`).

- **`SegmentSpec.join_keys`** — optional whitelist of fact-table FK columns that may be used
  as join keys for this segment. When non-empty, the join key supplied at `compute()` time
  must appear in this list; otherwise a `QueryBuildError` is raised.

- **`segments` dict form in `MetricCompute.compute()`** — `segments` now accepts
  `dict[str, str] | str | None`. The dict form maps exactly one segment name to an explicit
  fact-table FK column, enabling the same segment spec to be joined via different columns
  (e.g., `buyer_id` vs `seller_id` on a transactions table).

- **DIM-table JOIN in generated SQL** — when a segment has `entity_id` set, aitaem generates
  a proper JOIN from the fact table to the DIM table rather than applying segment predicates
  inline against the fact table. Unqualified column references in `values[].where` expressions
  are automatically qualified with `_dim.` via sqlglot AST rewriting.

- **`referenced_columns` for segment specs** — `ValidationResult.referenced_columns` now
  includes `"entity_id"`, `"join_keys"` (when non-empty), and `"values[i].where"` keys for
  segment specs.

### Changed (Breaking)

- **`SegmentSpec.entity_id` is now required.** Existing segment specs without this field will
  fail validation with a `SpecValidationError`. Add `entity_id: <dim_pk_column>` to every
  segment spec YAML file.

- **`SegmentSpec.source` is now used.** Previously parsed but ignored, `source` is now the
  URI of the DIM table that will be joined at query time. Ensure it points to the correct DIM
  table, not the fact table.

- **`segments` in `compute()` no longer accepts `list[str]`.** The parameter type changed from
  `str | list[str] | None` to `dict[str, str] | str | None`. Multi-segment calls are no longer
  supported in a single `compute()` call; call `compute()` once per segment instead.

## v0.2.2 — 2026-06-01

### Added

- **`ValidationResult.referenced_columns`** — populated on successful spec validation; a
  `dict[str, list[str]]` mapping each spec field to the unqualified column names it references.
  `None` when the spec is invalid. Intended for downstream consumers who hold a warehouse
  connection and want to verify that every referenced column is present in the source table
  before computing metrics. See [Column introspection](user-guide/specs.md#column-introspection)
  for usage.

## v0.2.1 — 2026-05-28

### Added

- **`MetricSpec.format`** — optional metadata field for metric value interpretation.
  Allowed values: `percentage`, `absolute`, `ratio`, `currency`, and `currency:<CODE>` where
  `<CODE>` is a 3-letter uppercase ISO 4217 currency code (e.g. `currency:USD`). Plain
  `"currency"` is valid for monetary metrics with mixed or unspecified currency. Validated at
  spec load time; invalid values raise `SpecValidationError`.

- **`metric_format` output column** — every `compute()` result now includes a `metric_format`
  column (inserted after `metric_name`) carrying the spec's `format` value, or `None` when
  `format` is not set. The output schema now has 11 columns.

- **`hourly` period type** — `period_type="hourly"` produces one output row per clock hour.
  `time_window` now accepts full ISO datetime strings (e.g. `"2024-01-15T08:00:00"`) when
  using hourly granularity; plain date strings fall back to midnight. Sub-hour precision in the
  start value is silently truncated to the nearest full hour.

- **`METRIC_FORMAT_VALUES`** — new constant exported from `aitaem`, a `frozenset` of the simple
  format values: `{"percentage", "absolute", "ratio", "currency"}`.

### Changed (Breaking)

- **`STANDARD_COLUMNS`** now has **11 entries**. The `metric_format` column is inserted at
  index 5 (after `metric_name`). Code that relies on column position or count (e.g.
  `df.iloc[:, 9]`) must be updated.

## v0.2.0 — 2026-05-27

### Changed (Breaking)
- `MetricSpec`, `SliceSpec`, `SegmentSpec`: the `name` field is now validated as a
  SQL identifier at load time. Names must match `^[A-Za-z_][A-Za-z0-9_]*$` — letters,
  digits, and underscores only, starting with a letter or underscore. Specs whose names
  contain spaces, hyphens, dots, or other characters will raise `SpecValidationError`
  at load time rather than failing silently or raising `QueryExecutionError` at compute time.

  **Migration:** rename any affected specs.
  For example: `"English speaking countries"` → `"english_speaking_countries"`,
  `"revenue-2024"` → `"revenue_2024"`. The validation error message includes a
  suggested replacement name.

- `SpecCache.from_yaml()`, `SpecCache.from_string()`, `SpecCache.add()`: now raise
  `SpecValidationError` when a spec with a duplicate name is loaded. Previously
  `from_yaml()` logged a warning and overwrote the earlier spec; `from_string()` and
  `add()` silently kept the first. Uniqueness is enforced per spec type (metrics, slices,
  and segments have independent namespaces).

  **Migration:** ensure all spec files have unique names per type. If you were relying on
  the overwrite behaviour to update a spec at runtime, use `cache.clear()` followed by a
  fresh load instead.

- `ConnectionError` renamed to `AitaemConnectionError` throughout the library to avoid
  shadowing Python's built-in `ConnectionError`.

  **Migration:** replace any `except ConnectionError` or `from aitaem... import ConnectionError`
  with `AitaemConnectionError`, which is now importable directly from `aitaem`.

### Added
- `STANDARD_COLUMNS: list[str]` is now importable directly from `aitaem`. Contains the
  ordered list of column names that `MetricCompute.compute()` always returns:
  `period_type`, `period_start_date`, `period_end_date`, `entity_id`, `metric_name`,
  `slice_type`, `slice_value`, `segment_name`, `segment_value`, `metric_value`.
- Spec types (`MetricSpec`, `SliceSpec`, `SliceValue`, `SegmentSpec`, `SegmentValue`) are
  now importable directly from `aitaem` (previously only from `aitaem.specs`).
- `IbisConnector` is now importable directly from `aitaem` (previously only from
  `aitaem.connectors` or `aitaem.connectors.ibis_connector`).
- All exception classes are now importable directly from `aitaem` (previously required
  internal import paths such as `aitaem.utils.exceptions`).
- `PeriodType` — a `Literal` type alias for valid `period_type` values; importable from
  `aitaem`. Use in Pydantic models or type annotations.
- `VALID_PERIOD_TYPES` — a `frozenset[str]` of valid `period_type` values; importable from
  `aitaem`. Derived from `PeriodType` so both are always in sync.
- `MetricCompute.compute()`: `period_type` parameter is now annotated as `PeriodType`
  (previously bare `str`), enabling IDE completions and static analysis warnings.
- `SpecCache.metrics`, `SpecCache.slices`, `SpecCache.segments` — read-only `Mapping`
  properties for iterating over all loaded specs without individual `get_*` lookups.

## v0.1.5 — 2026-04-22

### Added
- `SliceSpec`: new wildcard variant — set `where: <column_name>` at the spec level
  (instead of listing `values`) to auto-populate slice values from the column's distinct
  values at query time. Supports simple and dot-qualified column names.

### Fixed
- `MetricSpec.from_yaml()`, `SliceSpec.from_yaml()`, `SegmentSpec.from_yaml()`: no longer
  raise an unhandled `OSError` when a YAML string longer than the OS `PATH_MAX` value is
  passed. The path-existence check now wraps `path.is_file()` in `try/except OSError` and
  falls back to treating the input as YAML content.

## v0.1.4 — 2026-03-23

### Changed
- **`MetricSpec`**: removed `aggregation` field. Aggregation type is now inferred from the SQL
  function embedded in `numerator` (and `denominator`). Ratio is implied when `denominator` is
  present. Validation enforces that both `numerator` and `denominator` (when present) contain a
  recognised aggregate function call (`SUM`, `AVG`, `COUNT`, `MIN`, `MAX`).

### Migration guide
- Remove `aggregation:` from all metric YAML specs.
- Ensure `numerator` (and `denominator` when present) contain an explicit aggregate function call
  such as `SUM(col)`, `AVG(col)`, `COUNT(*)`, `MIN(col)`, or `MAX(col)`.

### Added
- `MetricSpec`: new optional `entities` field — declares which entity columns the metric supports for disaggregation (e.g. `entities: [user_id, device_id]`). Must be a non-empty list if provided.
- `MetricCompute.compute()`: new `by_entity` parameter — groups results by an entity column declared in each metric's `entities` list; raises `QueryBuildError` if any metric does not support the requested entity column.
- Standard output schema gains an `entity_id` column (position 4, between `period_end_date` and `metric_name`); `None` when `by_entity` is not set.
- Added PostgreSQL backend support via `ibis-framework[postgres]` (`pip install "aitaem[postgres]"`)
- New `aitaem.connectors.backend_specs` module with `DuckDBConfig`, `BigQueryConfig`, and `PostgresConfig` dataclasses — centralizes backend field validation for all connectors
- PostgreSQL source URI format: `postgres://schema/table` (e.g. `postgres://public/orders`)

## v0.1.3 — 2026-03-17

- New `aitaem.helpers` module for user-facing convenience functions
- New `load_csvs_to_duckdb(csv_path, db_path, overwrite=True)` helper — loads a single CSV or all top-level CSVs in a folder into a DuckDB file and returns a connected `IbisConnector`
- `MetricSpec`: unknown-fields check now uses `dataclasses.fields()` instead of a hard-coded set
- README: updated CSV loading example to use `load_csvs_to_duckdb`

## v0.1.2 — 2026-03-14

- Updated installation instructions to use PyPI
- Added CI, PyPI version, and Python version badges to README

## v0.1.1

- Bug fixes and internal improvements

## v0.1.0 — Initial release

- `MetricSpec`, `SliceSpec`, `SegmentSpec` with YAML parsing and validation
- `SpecCache` with eager loading from files, directories, or strings
- `ConnectionManager` with DuckDB and BigQuery support
- `MetricCompute` — primary user interface for computing metrics
- Cross-product (composite) slice support
- Standard 9-column output DataFrame
- Example ad campaigns dataset with sample YAML specs

---

For full release diffs, see [GitHub Releases](https://github.com/chaturv3di/aitaem/releases).
