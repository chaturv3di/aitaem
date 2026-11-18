# Agent workflow probes: spec design from a short request, analysis output failures

**Date:** 2026-11-14

**Sources:**

- `aitaem` at `fff2259` (branch `feature/agent-improvements`), pydantic-ai-slim 2.67.0 (signatures
  also read on 2.60.0), anthropic 2.8.0, ibis-framework 12.0.0.
- Models `anthropic:claude-sonnet-5-5` (main session, coordinators) and
  `anthropic:claude-haiku-5-5` (executors), on the BigQuery dataset `kaggle_retail` (fact table
  `fact_sales_normalized`, 1M rows; six `dim_*` tables).
- The saved outputs of the user's notebook `PyNB/aitaem/aitaem_agent.ipynb` (a run before this
  note), and four new sessions run through a probe script. The script wraps both models in a
  `WrapperModel` that logs every request's new parts and every response, and persists the session
  between turns with `dump()`/`load()`.

**Used by:** [Plan 43](../../plans/43-agent-improvements.md).

Unmarked claims were observed in these runs or read in source, as stated.

---

## 1. Runs

| Run | Request | Outcome |
|---|---|---|
| Notebook | A detailed brief: tables, timestamp, join keys, `where: <column>` for segments, approval in advance | All 7 specs saved; analysis questions answered except the monthly trend (`Exceeded maximum output retries (1)`) |
| Baseline | "kaggle_retail; `fact_sales_normalized` is the fact table and `dim_*` its dimensions. Metrics: total sales, order count, average order value, unique customers. Segments: product category, store type, customer segment." | 4 turns; segments saved only after the user explained wildcard segments |
| Monthly 1–3 | "Show monthly total sales for 2024. Which month had the largest increase over the month before?" (fresh sessions on the baseline's specs) | 3 of 3 answered (February, +147.4M); 2 of 3 needed an output retry |

## 2. Spec design without a schema reference

No role instructions and no tool description state the fields of a metric, slice, or segment
spec. `validate_spec`'s description says only that the YAML sits "under a top-level `metric:`,
`slice:`, or `segment:` key".

Baseline, turn by turn:

1. The main session has no data tools, so it launched the **connections coordinator only to list
   tables** and get source URIs (`a001`–`a010`). The spec coordinator sent one executor to the
   fact table and asked it to check `sales_id` uniqueness and nulls; the executor has only
   `describe_table` and `date_range`, so it returned `inconclusive` (`a015`). The coordinator
   then drafted metrics with fields that do not exist (`aggregation: sum`, `column:
   total_amount`); `validate_spec` rejected them (`a018`–`a020`: `'numerator' must be a non-empty
   SQL expression`), and the rewrite with `numerator:` passed.
2. A segment draft failed (`a035`: `entity_id` and one of `values`/`where` missing). The
   coordinator read a segment as "a defined subset" and asked the user for values. `sample_rows`
   returned the first 20 rows of each DIM table, which are sorted: one value per column.
3. The coordinator concluded: *"There is no 'every value' option. The spec has to name the
   values"*, proposed slices joined on keys (slices have no join), and asked the user to run
   `SELECT DISTINCT` in BigQuery.
4. After the user explained `where: <column>`, the coordinator saved three correct segments.

In the notebook run, the brief named the wildcard form, and the coordinator learned `numerator`
and `entity_id` from validator errors (its handoff: *"The validator required a numerator on
metrics and an entity_id on segments, which your brief didn't mention."*).

Tools the spec flow lacks:

- No tool returns a column's values. `column_distribution` returns `distinct_count` but no values,
  and takes a **catalog metric name**: Plan 37 restricted it so a percentile used as a threshold
  always traces to a reviewed metric (threshold governance, checked by
  `tests/evals/test_threshold_evals.py`). Before a metric is committed, it cannot run at all.
- The spec coordinator's instructions limit `sample_rows` and `column_distribution` to "the
  tables and columns the user names".
- The spec executor cannot sample rows, check keys, or validate a draft. The coordinator drafted
  and validated all seven specs itself in both runs; the fan-out ran one executor each time.

## 3. Source URIs

`SpecParams.sources` holds source URIs, but the main session fills it from the user's words. In
the notebook run the intake carried `project.dataset.table`; every executor call failed with
`InvalidURIError` (`a003`–`a006`) before the executor retried with the `bigquery://` prefix. The
spec coordinator has `list_tables`, which returns exact URIs, but its instructions do not mention
it. In the baseline the main session worked around this with the connections coordinator (§2).

## 4. Output validation failures

Every role writes its reply or handoff as YAML text, checked by an output validator; no role sets
output retries, so pydantic-ai's default of 1 applies. Across the four probe sessions, 5 of 59
text outputs failed validation:

| Role | Output | Error |
|---|---|---|
| spec_executor (×2) | A prose sentence, then a fenced YAML block | `mapping values are not allowed here` |
| main_session (×2) | A prose sentence, then a fenced YAML block | `mapping values are not allowed here` |
| main_session (×1) | Plain markdown, no YAML | `while scanning an alias … found '*'` |

Every failure is in the wrapper around the document; none is in the YAML inside it. `load_yaml`
accepts a fence only when it wraps the whole text (`_FENCE` is anchored at both ends). Replies may
nest fenced spec YAML inside `response:` (baseline turn 1), which the end-anchored match handles.

The notebook's monthly-trend error came from the **main session**: the analysis coordinator's run
appears in the turn's trace, and `record_run` runs only after a run completes; the main session's
run does not appear. Two consecutive invalid replies exhaust one retry.

On a failed run, `_main_turn` leaves `main_conversation` unchanged, so the failed turn's question
and the coordinator's handoff leave the main session's history (the artifacts remain), and the
trace keeps no record of the failed run's messages (read in `session.py`, `trace.py`).

Retries are set with `Agent(retries=…)`, typed `int | AgentRetries | None`; `AgentRetries` has
`tools` and `output` keys on 2.60.0 and 2.67.0 (signatures read). `retries=5` raises the output
validator's retries (existing `tests/test_agent/test_documents.py`). The `{"output": n}` form:
**[verify]**.

Options:

- **Tolerant parsing plus more retries.** Parse the span between the first and last fence lines
  when the whole text is not a YAML document, and raise output retries. Addresses 4 of the 5
  failures directly; retries cover plain markdown.
- **Native structured output** (pydantic-ai output tools). Removes format failures, but reverses
  the YAML-text decision of [42-workflow-options](42-workflow-options.md) (multi-line free text
  without JSON escaping).

Recommendation: tolerant parsing plus retries; the evidence shows the YAML itself is sound.

## 5. Compute results and the stats tools

`MetricCompute.compute()` returns a fixed long schema (11 columns: `period_type`,
`period_start_date`, `period_end_date`, `entity_id`, `metric_name`, `metric_format`,
`slice_type`, `slice_value`, `segment_name`, `segment_value`, `metric_value`). Besides the
breakdown rows, each result has baseline rows: one no-slice series (`slice_type="none"`,
`slice_value="all"`) and, with a segment, one no-segment series (`segment_name="none"`,
`segment_value="all"`); a composite slice has `slice_type` and `slice_value` joined by `|`
(`QueryBuilder._build_queries_for_metric`, `(len(slices) + 1) × (2 if segment else 1)`
expressions per metric). Neither `compute_metrics`' description nor any role's instructions
describe this.

The stats tools mix baseline rows with breakdown rows:

- `contribution_share` divides by the sum over `metric_name`, which includes the "all" row, so
  every share is halved (notebook artifact `a052`; the coordinator noticed and corrected it by
  hand).
- `rank_by_value` without `group_by` orders all rows; the "all" row ranks first (executed on a
  memtable).
- `distribution_summary` groups by `metric_name` by default, so the "all" row enters the mean and
  std (executed on a memtable).
- `period_over_period` groups by its series keys, so baseline rows form their own series.

## 6. `compute()` parameters

`MetricComputeParams` passes `metrics`, `slices`, `time_window`, `period_type`, and `by_entity`
through, and `segment` as a name. Core's `segments` also takes `{segment_name: fact_fk_col}` to
join on a fact column whose name differs from the segment's `entity_id`; the agent cannot pass it.

## 7. Main session observations

Recorded only; no change follows from them yet.

- After the baseline's spec handoff, the main session launched four `run_analysis` calls in one
  response, unrequested, to check the catalog, although its instructions say to launch
  coordinators one at a time. The tasks were independent and all completed.
- Notebook run (before this note): the main session once claimed the user had not confirmed
  drafts, and the spec coordinator committed `total_sales` twice in one run.
