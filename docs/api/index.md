# API Reference

Core classes, types, and exceptions are importable directly from `aitaem`:

```python
from aitaem import SpecCache, ConnectionManager, MetricCompute, IbisConnector
from aitaem import MetricSpec, SliceSpec, SliceValue, SegmentSpec, SegmentValue
from aitaem import PeriodType, VALID_PERIOD_TYPES, STANDARD_COLUMNS
from aitaem import AitaemError, SpecNotFoundError, QueryBuildError  # etc.
```

Helpers are importable from `aitaem.helpers`:

```python
from aitaem.helpers import load_csvs_to_duckdb
```

## Class Overview

| Class | Module | Purpose |
|-------|--------|---------|
| [`MetricCompute`](insights.md) | `aitaem.insights` | Primary interface — compute metrics; `compute()` returns a lazy `ibis.Table` |
| [`SpecCache`](specs.md) | `aitaem.specs.loader` | Load, cache, and save YAML specs |
| [`MetricSpec`](specs.md#aitaem.specs.metric.MetricSpec) | `aitaem.specs.metric` | Metric spec dataclass |
| [`SliceSpec`](specs.md#aitaem.specs.slice.SliceSpec) | `aitaem.specs.slice` | Slice spec dataclass |
| [`SliceValue`](specs.md#aitaem.specs.slice.SliceValue) | `aitaem.specs.slice` | Individual slice value within a `SliceSpec` |
| [`SegmentSpec`](specs.md#aitaem.specs.segment.SegmentSpec) | `aitaem.specs.segment` | Segment spec dataclass |
| [`SegmentValue`](specs.md#aitaem.specs.segment.SegmentValue) | `aitaem.specs.segment` | Individual segment value within a `SegmentSpec` |
| [`ConnectionManager`](connectors.md) | `aitaem.connectors.connection` | Manage backend connections (DuckDB, BigQuery, PostgreSQL) |
| [`IbisConnector`](connectors.md) | `aitaem.connectors.ibis_connector` | Ibis-based multi-backend connector |

## Constants and Types

| Symbol | Type | Purpose |
|--------|------|---------|
| `VALID_PERIOD_TYPES` | `frozenset[str]` | Set of valid `period_type` values |
| `PeriodType` | `Literal[...]` | Type alias for `period_type` — use in annotations and Pydantic models |
| `STANDARD_COLUMNS` | `list[str]` | Ordered list of column names that `MetricCompute.compute()` always returns as an `ibis.Table` |

```python
from aitaem import PeriodType, VALID_PERIOD_TYPES
# PeriodType = Literal["all_time", "daily", "weekly", "monthly", "yearly", "hourly"]
# VALID_PERIOD_TYPES = frozenset({"all_time", "daily", "weekly", "monthly", "yearly", "hourly"})
```

## Exceptions

All exceptions inherit from `AitaemError` and are importable from `aitaem`.

| Exception | Raised when |
|-----------|-------------|
| `AitaemError` | Base class for all aitaem errors |
| `AitaemConnectionError` | Backend connection fails |
| `ConnectionNotFoundError` | Requested backend is not configured |
| `TableNotFoundError` | Table does not exist in the backend |
| `ConfigurationError` | Configuration is invalid or incomplete |
| `InvalidURIError` | Source URI is malformed |
| `UnsupportedBackendError` | Backend type is not supported |
| `QueryBuildError` | Query construction fails (invalid specs, bad period_type, etc.) |
| `QueryExecutionError` | Query execution fails |
| `SpecValidationError` | A YAML spec fails validation or a duplicate spec name is loaded |
| `SpecNotFoundError` | A named spec is not in the cache |

## Spec Functions

| Function | Module | Purpose |
|----------|--------|---------|
| [`spec_schema`](specs.md#aitaem.specs.schema.spec_schema) | `aitaem.specs` | The JSON Schema of a spec type's YAML format |

## Helpers Overview

| Function | Module | Purpose |
|----------|--------|---------|
| [`load_csvs_to_duckdb`](helpers.md) | `aitaem.helpers` | Load CSV file(s) into a DuckDB database |

## Agent module (optional install)

`aitaem.agent` adds `AitaemAgent`, a multi-turn agent session that connects sources, designs
specs with the user, and answers analytical questions on top of the deterministic compute layer
documented above. It's an optional install (`pip install "aitaem[agent-anthropic]"`) and
lives in its own [Agent](../agent/getting-started.md) section of these docs.

| Name | Purpose |
|------|---------|
| `AitaemAgent` | The agent session: `chat()`, `trace()`, `dump()`/`load()`, `cleanup()` |
| `Response`, `ResponseAttachment`, `Status` | What `chat()` returns |
| `RunTrace`, `ToolCall`, `Usage` | The runs, tool calls, and usage of one turn |
| `ArtifactStore`, `ArtifactRef` | The session's artifacts |
| `SessionDeps`, `ToolResult` | Run dependencies and tool results, for composing the toolsets |
| `stats_toolset`, `data_toolset`, `aitaem_toolset`, `artifact_toolset` | The [tool groups](../agent/tool-groups.md) |

See the [Agent API reference](agent.md) for the full listing.
