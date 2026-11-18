# Plan 43 — Agent improvements: spec design from short requests, sampled source statistics, robust outputs

**Scope:** changes to `aitaem.agent` (Plan 42) before the v3.0 release. A user should be able to
point the agent at a dataset and name the specs they want ("metrics: total sales, order count;
segments: product category"), and the spec coordinator and its executors work out tables, keys,
and spec fields, asking the user only where a choice is theirs. The design targets datasets of
tens of tables (§4). Plus the analysis-side fixes the probes found.

**References:** "§AN" points to a section of
[`plans/agent_module/ARCHITECTURE.md`](agent_module/ARCHITECTURE.md); a bare "§N" points to this
plan. Plan 42's instruction rules ([Plan 42 §1](42-aitaem-agent-v3.md#1-agent-instructions))
apply to every `instructions.md` this plan touches.

| Note | Used for |
|---|---|
| [43-agent-workflow-probes](../research/agent_module/43-agent-workflow-probes.md) | Every finding this plan addresses (§1) |
| [43-source-sampling](../research/agent_module/43-source-sampling.md) | Sampling method, escalation, what samples can show (SF-2, SF-3) |
| [42-workflow-options](../research/agent_module/42-workflow-options.md) | YAML text output, kept (SF-12) |

**Compatibility:** v3.0 is unreleased, so the toolsets' names, parameters, and facts (semver-stable
per `docs/agent/stability.md` once released) can change here without a deprecation path.

---

## 1. Findings and decisions

| Finding ([probes](../research/agent_module/43-agent-workflow-probes.md)) | Decision |
|---|---|
| No role knows the spec fields; the coordinator invented `aggregation:`/`column:` and denied that wildcard segments exist (§2) | A packaged **spec reference**, embedded in the instructions of the roles that draft or review specs (SF-7) |
| The spec executor only describes tables; the coordinator drafts every spec itself (§2) | **Executors find the data and draft; the coordinator decides with the user.** The coordinator cannot know which tables serve a spec, and must not read every schema. Code plans the work as intakes of a few specs × a few tables covering every pair; each executor drafts the specs its tables serve, or none. Fit across specs is checked after drafting, in code. Only the coordinator commits (§2, SF-8 to SF-11) |
| No tool returns a column's values; `column_distribution` takes a catalog metric name, so it cannot run before a table's first metric exists (Plan 37 threshold governance) (§2) | **`column_distribution(source, column)`** on any table, with distinct count and top values for every column. Plan 37's metric-only rule is retired: it tied a percentile to a table with a metric, never to the metric's definition; the artifact's facts trace each statistic to its source, column, filter, and sample, and the user approves the drafts that use it (SF-3) |
| Column statistics read whole tables; `sample_rows` uses `LIMIT`, which reads the whole table on BigQuery, and returned sorted rows with one value per column ([sampling §3](../research/agent_module/43-source-sampling.md#3-bigquery), [probes §2](../research/agent_module/43-agent-workflow-probes.md#2-spec-design-without-a-schema-reference)) | `column_distribution` computes its statistics over a **block sample of at least 10,000 rows**, or the whole table when it has ≤ 10,000, in code (SF-2). The sample is sized from the table's unfiltered row count (a fraction aimed at 30,000 rows, growing tenfold if a draw holds fewer than 10,000). **`sample_rows` is removed:** `column_distribution` returns each column's values and counts. `date_range` stays exact. Compute results and stats tools stay exact |
| Source URIs come from the user's words; executor calls fail with `InvalidURIError` (§3) | Executors receive source URIs from code: `plan_spec_intakes` lists the tables and assigns them to intakes; revision intakes take the URIs of the drafts they revise. The spec intake carries tables as the user names them, matched against the listing in code. A source that does not resolve, or a table pattern that matches nothing, gets an error naming the closest connected tables (SF-4, SF-9) |
| Compute result schema and baseline rows are undocumented; `contribution_share` halves shares, `rank_by_value` and `distribution_summary` mix in the "all" rows (§5) | `compute_metrics`' description states the schema (SF-5). Stats tools work **within each breakdown** by default, so baseline rows never mix with breakdown rows (SF-6) |
| The segment join key from `compute()` cannot be passed (§6) | `MetricComputeParams.segment_join_key` (SF-5) |
| 5 of 59 outputs failed validation, all outside the YAML; one retry (§4) | Tolerant parsing of the fenced document and 3 output retries on every role; YAML text output stays (SF-12). Failed runs are kept in the trace (SF-13) |
| `column_distribution` (source tables) and `distribution_summary` (compute results) both summarize distributions; `tabular()` lets every stats tool take any table artifact (read in `tools/__init__.py`) | **Two families of statistics, separated in code.** `column_distribution` takes a source URI and reads a sample of a data table. Stats tools take a compute result: their `result_id` must be a table with every column of `STANDARD_COLUMNS`, the compute result schema, or the call errors and names `compute_metrics` and `column_distribution`. Descriptions state each family's input (SF-3, SF-6) |
| Main session: unrequested parallel launches (§7) | No change; observe in later runs |

## 2. Spec design workflow

```mermaid
sequenceDiagram
    actor U as User
    participant M as Main session
    participant S as Spec coordinator
    participant E as Spec executors
    U->>M: request (tables and spec names in the user's words)
    M->>S: launch (intake ID)
    S->>S: list_specs (requested specs already in the catalog)
    S->>S: plan_spec_intakes (requested specs, tables as the user names them) → intakes
    S->>E: run_spec_executors (the planned intakes), awaits all
    E-->>S: per intake: validated drafts or none, choices, questions
    S->>S: check_compatibility (draft and catalog metrics × slices and segments)
    loop until the specs are done or the user leaves
        S-->>U: per requested spec: the draft, the candidates to choose from, or no table serves it
        U->>S: answers, approvals
        opt revision
            S->>S: edit and validate_spec
            S->>E: or run_spec_executors (one intake the coordinator writes)
        end
        opt spec approved
            S->>S: commit_spec
        end
    end
    S-->>M: handoff ID
```

**Why the work splits this way.** Every spec is drafted from one table: a metric's `source` is
one fact table, a segment's `source` one DIM table, and a slice (which has no `source`) names
columns of the metric source tables it will be used with. What crosses tables is fit: a slice's
columns, or a segment's join key, in a metric's source table. Code checks fit after drafting
(`check_compatibility`), so no executor needs a table outside its intake and no role needs to
know in advance which table serves a spec.

**One interface to the executors.** An executor intake is `{instructions, params: {specs,
sources}}`: specs in the coordinator's words, the table URIs to search. (The coordinator's own
intake, from the main session, carries the requested specs and the tables as the user names
them.) `run_spec_executors(intakes)` runs
one executor per intake and is the only way to invoke them. The intakes come from two places:

- `plan_spec_intakes(specs, tables=[], instructions="")`, code, for the first fan-out: it splits
  the specs into groups of `SPECS_PER_EXECUTOR = 3` and the matched tables into batches of
  `TABLES_PER_EXECUTOR = 5`, one intake per (group, batch), so every spec meets every table once
  (6 specs over 30 tables: 12 intakes). The coordinator passes the list on without reading it.
- The coordinator, for a revision: one intake with the spec, the URIs of the tables it concerns
  (from the drafts), and instructions carrying the current draft's YAML and the change.

| Part | Sees | Does |
|---|---|---|
| Spec coordinator | The request, the catalog, the drafts, the user | Plans and runs the intakes; reviews each requested spec's drafts; checks fit; shows the user, per requested spec, the draft, the candidates to choose from, or that no table serves it; revises; commits what the user approves |
| Spec executor | Its intake: a few specs, a few tables | For each spec, decides from the schemas whether a table in the intake serves it; if so, profiles the columns the spec uses, drafts it from the spec reference, and fixes it with `validate_spec` until it passes. Several serving tables: drafts from the best one and names the others. No serving table is a normal answer |

**The coordinator's steps** (the substance of its instructions, SF-11):

1. Check the catalog with `list_specs`. A requested spec that already exists is the user's call:
   keep, change, or replace. A change starts from its YAML (`read_spec`) and goes through step 5;
   a deletion goes through `delete_spec` once the user confirms.
2. Plan executor intakes with `plan_spec_intakes` (the requested specs, the tables from your
   intake) and run them with `run_spec_executors`.
3. Review the result per requested spec: one draft, several candidates, or none. Run
   `check_compatibility` on the draft slices and segments with the draft metrics, or with the
   catalog metrics the user means them for.
4. Show the user, per requested spec: the draft's YAML and its choices, the candidates to choose
   from, or that no table serves it; pairings that do not fit; the executors' questions.
5. Revise with the user:
   - a choice between candidates: keep the chosen draft;
   - an edit: edit the YAML and run `validate_spec`;
   - a change that needs data: one intake with the spec, its draft's source, the current YAML,
     and the change;
   - a pairing that does not fit (e.g. the fact key is `product_sk`, the DIM key `product_id`):
     one intake with that spec and both tables, so the executor can set `join_keys`; or the user
     drops the pairing;
   - failed intakes from the result: run them again.
6. Commit the drafts the user approves with `commit_spec`.
7. The handoff and leaving steps as now.

Executors call `validate_spec`; `commit_spec` and `delete_spec` stay with the coordinator.

## 3. Tool changes

| Group | Tool | Change |
|---|---|---|
| data | `column_distribution(source, column, filter=None, top_n=20)` | Replaces `column_distribution(metric_name, column=None, filter=None)`. Statistics over a block sample of ≥ 10,000 rows, or the whole table at ≤ 10,000 (SF-2); the filter applies to the sampled rows. Facts: `source`, `column`, `filter`, `count`, `null_count`, `distinct_count`, `min_val`, `max_val` (bounds of the sample), `top_values` (value and count, most frequent first, at most `top_n` ≤ 50); numeric columns add `mean`, `std`, `p25`, `median`, `p75`; `sample_fraction`, `sample_size` (rows sampled, before the filter) |
| data | `sample_rows` | Removed (§1) |
| data | `date_range` | Unchanged (exact) |
| data | `describe_table`, `column_distribution`, `date_range` | Bad URI or unknown table → error naming the closest URIs from the connected backends |
| aitaem | `validate_spec` | Same source error for an unknown table |
| aitaem | `check_compatibility(metrics=[], slices=[], segments=[], draft_ids=[])` | Also takes validated `spec_draft` IDs, so `metrics` becomes optional; each metric is checked on its own, so candidate drafts sharing a name are each checked (SF-10) |
| aitaem | `compute_metrics(params)` | `MetricComputeParams.segment_join_key: str \| None`; description states the result schema |
| spec coordinator (role tools) | `plan_spec_intakes(specs, tables=[], instructions="")` | New: plans the first fan-out's intakes (§2, SF-9) |
| spec coordinator (role tools) | `run_spec_executors(intakes)` | Intakes take `SpecTaskParams`; the result lists the drafts, notes, empty and failed intakes (§2, SF-9) |
| stats | all seven | `result_id` must be a table with every column of `STANDARD_COLUMNS`: a compute result, or a stats output that keeps them and adds its own; descriptions say so (SF-6) |
| stats | `rank_by_value`, `distribution_summary`, `contribution_share` | Default grouping by breakdown (SF-6) |

## 4. Out of scope

| Item | Reason |
|---|---|
| Main session behavior (parallel launches, unrequested computes) | Observe first (§1) |
| Native structured output | YAML text stays ([probes §4](../research/agent_module/43-agent-workflow-probes.md#4-output-validation-failures)) |
| Latest-partition sampling | Backend-specific metadata; block sampling covers every backend |
| Candidate tables per spec at hundreds of tables (name or description similarity, embeddings) | Planning every spec against every table covers tens of tables; candidate generation comes with scale, as later tools |
| Spec coordinator's double commit, main session's false claim (notebook run) | Not reproduced in the probes; observe |
| `_normalize_bigquery_source` in `validate_spec` | Unchanged |
| The user's notebook (`PyNB/aitaem/aitaem_agent.ipynb`) | Outside the repo; its brief can shrink once this lands |

## 5. Sub-features

Order: SF-1 first; SF-2 → SF-3; SF-4, SF-5, SF-6 independent; SF-7 → SF-8 (after SF-3) → SF-9
(after SF-4) → SF-11, with SF-10 before SF-11; SF-12, SF-13 independent; SF-14, SF-15 last.

### Phase 1 — Decisions

#### SF-1 — Architecture update

**Files:** `plans/agent_module/ARCHITECTURE.md`

- Version 1.5; the research table lists the two 43 notes.
- §1 "Coordinator → executors": spec executors find the data for the specs in their intake and
  draft and validate them; code plans the first fan-out's intakes, the coordinator writes
  revision intakes (§2); the coordinator decides with the user and alone commits.
- §5 data group: the table's `column_profile` (never implemented) becomes `column_distribution`
  on any table; `sample_rows` removed; the sampling rule; `date_range` exact. aitaem group:
  `check_compatibility` takes drafts. Stats group: compute results only.
- §6.3 spec design diagram replaced by §2's.

**Tests:** none (document).

### Phase 2 — Tools

#### SF-2 — Sampling helper

**Files:** `aitaem/agent/tools/__init__.py`

- `draw(table, columns, filter, dialect) -> tuple[pa.Table, float, int]`:
  1. `N = table.count()`, unfiltered (free on BigQuery, milliseconds on DuckDB;
     [sampling, row counts](../research/agent_module/43-source-sampling.md#update--2026-11-16-row-counts)).
  2. `f = 1.0` when `N ≤ SAMPLE_MIN_ROWS = 10_000`, otherwise
     `min(1.0, SAMPLE_MARGIN × SAMPLE_MIN_ROWS / N)` with `SAMPLE_MARGIN = 3` (1 short draw in 250
     on DuckDB; [sampling, margin](../research/agent_module/43-source-sampling.md#update--2026-11-16-fraction-with-a-3-margin)).
  3. One query fetches `columns` and the filter's result as a flag from
     `table.sample(f, method="block")` (the unsampled table at 1.0).
  4. While the sample holds fewer than 10,000 rows and `f < 1.0`, `f` is multiplied by 10 and
     step 3 repeated.

  Returns the sampled rows that pass the filter, `f`, and the sample size. Every statistic of one
  call comes from one sample: separate queries would draw separate samples.
- Used by `column_distribution` only. `date_range` reads one column exactly; the stats tools take
  compute results, which are never sampled (SF-6).

**Tests (DuckDB):** a 1M-row table draws below 1.0 with ≥ 10,000 rows; a 500-row table draws
every row at 1.0 with one count query and one draw; a draw short of 10,000 rows grows tenfold; a
filter selects rows from the sample while the sample size counts rows before it; an empty table
draws at 1.0 with 0 rows.

#### SF-3 — `column_distribution` on source tables

**Files:** `aitaem/agent/tools/data.py`

- `column_distribution`'s description: a column of a source data table, read from a sample; for
  compute results, the stats tools.
- `column_distribution` per §3: one `draw` of the column, then `distribution_agg` plus
  `distinct_count` and top values on the sampled rows, locally. Top values cast to string; nulls
  excluded from them. The filter is checked by `reject_unsafe_filter` as now and evaluated on
  the sampled table (BigQuery's `TABLESAMPLE` applies to tables, not subqueries).
- `sample_rows` and `SAMPLE_ROWS_MAX` removed from `data.py` and `data_toolset`.
- Plan 37's docstring note on metric-only use is removed.

**Tests (DuckDB fixture):** `column_distribution` on a table with no catalog metric → ok; counts,
distinct count, and top values in order for a string column; percentiles for a numeric column;
facts carry source, column, `sample_fraction`, and `sample_size`; a filter narrows `count` but
not `sample_size`; the v2 metric-name tests and the `sample_rows` tests are removed.

#### SF-4 — Source resolution errors

**Files:** `aitaem/agent/tools/data.py`, `aitaem/agent/tools/aitaem.py`

- `_source_table` catches the URI and table-not-found errors and raises a `ValueError` naming up
  to five closest URIs from `list_tables`' listing of the connected backends (`difflib`), or all
  URIs when none is close. `validate_spec`'s source check uses the same message.

**Tests:** `project.dataset.table`-style and misspelled sources on a DuckDB fixture → error artifact
naming the right URI.

#### SF-5 — `compute_metrics`: join key and result schema

**Files:** `aitaem/agent/tools/aitaem.py`

- `MetricComputeParams.segment_join_key: str | None = None` (description: the fact-table column to
  join the segment's DIM table on; the segment's `entity_id` when omitted). With it set,
  `compute()` gets `segments={segment: segment_join_key}`; without a segment it is an error.
- The tool description states the result: the 11 columns, one row per metric, period, slice
  value, and segment value, plus the baseline series (`slice_type="none"`/`slice_value="all"`;
  `segment_name="none"`/`segment_value="all"` when a segment is set), and `|`-joined composite
  slices.

**Tests:** a segment whose `entity_id` differs from the fact column computes with
`segment_join_key`; `segment_join_key` without `segment` → error artifact; facts include the key.

#### SF-6 — Stats tools: compute results only, within each breakdown

**Files:** `aitaem/agent/tools/stats.py`

- Input: a stats-specific loader over `tabular()` rejects a `result_id` whose table lacks any
  column of `STANDARD_COLUMNS` (`aitaem.utils.formatting`); the row-preserving stats outputs
  (filters, `rank_by_value` with `group_by`, `period_over_period`, `contribution_share`) keep
  every input column, so they chain. The error says stats tools take compute results and names
  `compute_metrics`, and `column_distribution` for source tables. `filter_by_result`'s `other_id`
  stays any table (a key list). Module docstring and each description name the input as a
  compute result.
- Breakdown keys: `metric_name`, `period_type`, `period_start_date`, `slice_type`,
  `segment_name` (all present in every input).
- `contribution_share`: share and cumulative share within each breakdown, so the "all" row is its
  own group (share 1.0).
- `rank_by_value` with `group_by` omitted: top N within each breakdown; an explicit `group_by`
  works as now.
- `distribution_summary` with `group_by` omitted: grouped by the breakdown keys.
- Descriptions say what the default grouping is.

**Tests:** the notebook case (six categories and the "all" row) → category shares sum to 1.0 and
match value / total; the "all" row is never ranked among categories; the summary of categories
excludes the "all" row; a `column_distribution` artifact, or a table missing one standard
column → error naming `compute_metrics`; a stats output chains into another stats tool;
`filter_by_result` still takes a key list as `other_id`. Existing fixtures without the full
compute result schema gain it.

### Phase 3 — Spec design

#### SF-7 — Spec reference

**Files:** `aitaem/agent/agent_roles/spec_reference.md` (new), `aitaem/agent/agent_roles/__init__.py`

- One page covering metric, slice, and segment specs: required and optional fields and what each
  means; one example of each form (metric with and without `denominator`, `entities`, `format`;
  enumerated, wildcard, and composite slices; enumerated and wildcard segments, single and
  multi-column); how a segment joins (`source` is the DIM table, `entity_id` its key, the fact
  column defaults to the same name, `join_keys`); that `source` is a URI from the intake. Drawn
  from `docs/user-guide/specs.md`; no corner cases.
- `load_instructions(package, *extra)` appends packaged pages after the role's own instructions.

**Tests:** every fenced YAML example in the reference loads with its spec class's `from_yaml`; the
page is in the built wheel.

#### SF-8 — Spec executor

**Files:** `aitaem/agent/agent_roles/spec_executor/`

- `TableResearchParams` → `SpecTaskParams`: `specs: list[str]` (names and descriptions in the
  coordinator's words) and `sources: list[str]` (the table URIs to search).
- Tools: `describe_table`, `column_distribution`, `date_range`, `validate_spec`. Instructions: the
  spec reference appended.
- Instructions (Plan 42 §1 rules), in substance: the executor's row of §2; when the intake
  carries a draft, revise it as asked. The handoff says, per spec in the intake, its draft ID or
  that no table here serves it; the choices each draft makes (table, columns, join key, wildcard
  or listed values) and the other tables that could serve it; and questions for the user. Draft
  IDs go in `result_ids`.

**Tests (FunctionModel):** an intake whose tables serve its specs → validated drafts' IDs in
`result_ids`; an intake whose tables serve none → `complete` with no drafts; the tool list has no
`list_tables`, `commit_spec`, or `delete_spec`.

#### SF-9 — Planning and running executor intakes

**Files:** `aitaem/agent/agent_roles/spec_executor/agent.py`, `aitaem/agent/tools/data.py` (the
table listing shared with `list_tables`)

- `plan_spec_intakes(specs, tables=[], instructions="")`: code, no executor runs.
  - `tables`: each entry, case-insensitively, is a full URI (matches itself), a dataset or
    table name (matches URIs with that path segment), or a glob over the URI (`*dim_*`). Empty:
    every table of the connected backends. An entry that matches nothing → error naming the
    closest URIs (SF-4).
  - Returns the intakes of §2 (each with `instructions` and `SpecTaskParams`) in its facts, with
    their count, and stores them as an artifact.
- `run_spec_executors(intakes: list[Intake[SpecTaskParams]])`: as now through `run_executors`.
  Its result, built in code: every `spec_draft` artifact the executors produced, with ID, spec
  type, name, source, validity, YAML, and its intake's index; the handoffs that drafted or asked
  something, with their response and questions; the indexes of intakes with no drafts; the
  failed intakes themselves, to run again.

**Tests:** 4 specs × 7 tables → 2 × 2 intakes covering every pair; patterns narrow the tables; a
full URI matches only itself (`dim_store` never matches `dim_stores`); an unmatched pattern →
error naming close URIs; the planned intakes run unchanged through `run_spec_executors`; drafts
from two intakes appear with their sources; an intake with no drafts is listed as empty; a
failing executor appears as a failed intake and its siblings complete.

#### SF-10 — `check_compatibility` on drafts

**Files:** `aitaem/agent/tools/aitaem.py`

- `draft_ids: list[str] = []`: validated `spec_draft` artifacts, each placed by its spec type
  beside the named catalog specs; `metrics` defaults to `[]`, since the metrics may all be
  drafts. Each metric, catalog or draft, is checked in its own
  `SpecCache` with the slices and segments, so two candidate drafts named `total_sales` with
  different sources are both checked. Verdicts name drafts by ID.
- An invalid draft or a non-draft ID → error artifact.

**Tests:** a draft segment against a catalog metric and a draft metric; drafts only, with no
catalog names; two same-named metric
drafts with different sources → a verdict for each; an invalid draft → error.

#### SF-11 — Spec coordinator

**Files:** `aitaem/agent/agent_roles/spec_coordinator/`, `aitaem/agent/agent_roles/main_session/agent.py`
(intake type only)

- `SpecParams.sources` → `tables: list[str]` (the tables or dataset as the user names them).
- Tools: `list_specs`, `read_spec`, `validate_spec`, `commit_spec`, `delete_spec`,
  `check_compatibility`, `plan_spec_intakes`, `run_spec_executors`. No data tools: questions
  about the data go to an executor intake. Instructions: the spec reference appended.
- Instructions, in substance: the coordinator's steps of §2.

**Tests (FunctionModel):** a short request → `list_specs`, `plan_spec_intakes`,
`run_spec_executors`, `check_compatibility`, a reply with drafts; a revision needing data → one
`run_spec_executors` intake with the draft's source and YAML; approval → commits; the intake
artifact carries `tables`; the tool list matches the list above.

### Phase 4 — Outputs and traces

#### SF-12 — Tolerant documents and output retries

**Files:** `aitaem/agent/agent_roles/documents.py`, each role's `agent.py`

- `load_yaml`: when the whole text is not a YAML mapping, parse the span from the first fence line
  to the last fence line; prose outside it is dropped.
- Every role: `retries={"output": 3}` **[verify]** (`AgentRetries` with an `output` key on 2.60
  and 2.67, [probes §4](../research/agent_module/43-agent-workflow-probes.md#4-output-validation-failures)).

**Tests:** the probes' failing outputs as fixtures: prose then fenced handoff → parsed; prose then
fenced reply with a nested fenced spec → parsed; plain markdown → retry, then success; three
invalid outputs then a valid one → success.

#### SF-13 — Failed runs in the trace

**Files:** `aitaem/agent/trace.py`, `aitaem/agent/session.py`, `aitaem/agent/agent_roles/__init__.py`

- `AgentRun.error: str | None`. A run that raises is recorded with its messages so far
  (`capture_run_messages`) and the error; its tool calls appear in the trace.
- **[verify]** first: `capture_run_messages` around nested runs (a coordinator inside the main
  session's tool call) captures each run's own messages.

**Tests:** a main session whose output fails validation past its retries → the turn's trace has
its run with `error` set and its tool calls; an executor that raises → its run with `error`.

### Phase 5 — Evals and docs

#### SF-14 — Evals

**Files:** `tests/evals/test_spec_design_evals.py`, `tests/evals/test_threshold_evals.py`

- Spec design (scripted): a short request on a DuckDB star-schema fixture (a fact table, its DIM
  tables, and unrelated tables) plans and runs the intakes and commits a wildcard segment and a
  ratio metric.
- Spec design (live, skipped without `ANTHROPIC_API_KEY`): the baseline's short request against
  the same fixture → the requested specs validate, segments wildcard, no invented fields, intakes
  of unrelated tables come back empty.
- Threshold grounding (`test_threshold_evals.py`): the scripted case
  `percentiles_need_a_catalog_metric` becomes `percentiles_from_a_source_table`
  (`column_distribution(source=..., column="amount")` → ok, facts carry the sample fraction);
  `date_range_is_bounds_only` and the live cases stay.

**Tests:** `python -m pytest tests/evals/`.

#### SF-15 — Docs

**Files:** `docs/agent/tool-groups.md`, `docs/agent/evaluating-your-agent.md`, `docs/changelog.md`

- Tool groups: `column_distribution(source, column, ...)`; `sample_rows` removed from the data
  group; the "percentile statistics come from catalog metrics" bullet becomes "column statistics
  come from a sample of the source table; `date_range` bounds are exact"; the stats group's scope
  "Compute results and tables only" becomes "Compute results only"; breakdown grouping of the
  stats tools; `segment_join_key`; `check_compatibility`'s `draft_ids`.
- Evaluating your agent: "threshold governance" becomes "threshold grounding".
- Changelog, Unreleased: folded into the `AitaemAgent` entries (v3 is unreleased), including the
  planned spec intakes.

**Tests:** `mkdocs build --strict`.

## 6. Known limitations

- A sample cannot prove a key unique: `distinct_count < count` shows duplicates; equal counts
  mean none were seen.
- `min_val` and `max_val` of `column_distribution` are the sample's bounds; `date_range` gives
  exact bounds of date columns only.
- Postgres `COUNT(*)` reads the table, so sizing a sample costs one scan there
  ([sampling, row counts](../research/agent_module/43-source-sampling.md#update--2026-11-16-row-counts)).
- Planned intakes grow with specs × tables: fit for tens of tables (§4).
- Block samples cluster by storage order ([sampling §3](../research/agent_module/43-source-sampling.md#3-bigquery)).

## 7. Files changed

| File | Change |
|---|---|
| `plans/agent_module/ARCHITECTURE.md` | SF-1 |
| `aitaem/agent/tools/__init__.py`, `data.py`, `aitaem.py`, `stats.py` | SF-2 to SF-6, SF-9 (table listing), SF-10 |
| `aitaem/agent/agent_roles/spec_reference.md`, `agent_roles/__init__.py` | SF-7 |
| `aitaem/agent/agent_roles/spec_executor/`, `spec_coordinator/`, `main_session/agent.py` | SF-8, SF-9, SF-11 |
| `aitaem/agent/agent_roles/documents.py`, each role's `agent.py` | SF-12 |
| `aitaem/agent/trace.py`, `session.py`, `agent_roles/__init__.py` | SF-13 |
| `tests/test_agent/*`, `tests/evals/*` | Tests per sub-feature, SF-14 |
| `docs/agent/tool-groups.md`, `docs/agent/evaluating-your-agent.md`, `docs/changelog.md` | SF-15 |
