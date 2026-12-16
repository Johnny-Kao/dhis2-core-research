# Runtime benchmark gate

All source variants use the same upstream tree (422a46fa9c4c6f56e54c33f37198d00daa322aa0). The first regression gate passed in runs 49711719680 (F2, F2b, independent models) and 49719749125 (baseline, F1, F3). This is a separate runtime gate, not upstream CI or a PR.

| Variant | Source commit |
| --- | --- |
| Baseline | e8689f5e90165ceaa3823f0cfa3d9ec6af062365 |
| F2 | fdcade6482cbc9786acd937b93cff7b9649c20eb |
| F2b | 39a61d644e5a4eb6557636214b9e4651f7eafc29 |
| F2 + F2b | 12350a05bbffbe0a3e5edea57c9602925f50d8e0 |
| F3 | cab907972754e7357bdfcbf433f047294f149989 |
| F1 | c846d3ed03fb671bc87db2667faebc92fa7312b0 |

## Methods

- Grid: actual TrackedEntityListGrid, CommonParsedParams, SqlRowSetJsonExtractorDelegator and JSON deserialization on an in-memory JDBC CachedRowSet. Four scales, three warmups and seven samples per variant, wall/CPU/current-thread allocation. Exact SHA-256 of row values and row context must agree across all variants. Repeated same-stage fields represent a line-list workload, not every dashboard. Fixture includes absent values, scheduled status, null and tied dates.
- PI: actual DefaultProgramIndicatorSubqueryBuilder and CTE factories, with deterministic pre-parsed expression SQL supplied through a mock service. Generated SQL is executed against isolated PostgreSQL 16 analytics-shaped synthetic tables at two enrollment scales. Four PI counts, repeated alternating EXPLAIN ANALYZE, exact ordered result hash, planning/execution times. This tests a subset of PI expressions, not arbitrary expressions/backends or the whole HTTP request.
- Relationship: actual TrackedEntityService integration path, existing upstream test infrastructure and synthetic entities, 50% with one relationship. Four scales including crossing a 500-item batch boundary. Compare every expected relationship UID in both variants, elapsed medians and Hibernate prepared statement counts (not total JDBC query counts). Warm JVM/database, clear persistence context between samples.

Each A/B family is measured on the same hosted runner. No fixed-clock dedicated upstream performance runner or real patient data. No claim of system-wide CPU, peak heap, p95 latency or official Perf Land MNCH results. The official Gatling harness needs a built DHIS2 image and database dump; do not substitute the model or these component benchmarks for HTTP results. Negative results and small-workload regressions are decision inputs, not failures to suppress.
