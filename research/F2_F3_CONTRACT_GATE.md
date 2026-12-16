# F2 / F3 contract and HTTP gate

Status: static review completed; extended automated gate required before promotion.
Base: upstream source tree 422a46fa9c4c6f56e54c33f37198d00daa322aa0.

## Contract review

| Area | Invariant | Evidence / validation |
| --- | --- | --- |
| F2 metadata lifetime | Column metadata is scoped to a single addNamedRows call, lazily evaluated only for existing headers; no shared or persistent cache | Local ColumnMetadata array; GridAdaptor creates the grid per query; empty-result regression |
| F2 value type | Original first matching dimension, fallback TEXT, legend suffix lookup | Original getValueType implementation unchanged; duplicate/type/unknown tests |
| F2 rounding | Same skipRounding flag, legend/option exemption, null and invalid-number handling | resolveColumn performs original three lookups; rounding function unchanged; upstream analytics E2E suite |
| F2 ordering | Header existence, header/column repositioning, values and row context preserve original order and indexes | Original row loop structure and getRowContextItem call unchanged; runtime SHA-256 parity; full query E2E |
| F3 alias ownership | All variable, program-stage/data-element and D2-function aliases referenced by the current expression AND complex filter must remain joined | Both passes populate the same local maps; map values are actual resolved aliases, including reused CTEs; targeted 61-test regression and extended module suite |
| F3 cardinality | Removing an unreferenced LEFT JOIN cannot remove a left-side row or multiply it | Variable CTE row_number partitioned by enrollment, rn=1; PSDE row_number with target rank; D2 function GROUP BY enrollment. These join predicates remain unchanged. |
| F3 relationship count | Shared count aliases can be used across indicators | All D2_RELATIONSHIP_COUNT joins preserved; event-specific path unchanged except carrying an empty alias set |
| F3 filtering / boundaries | Preserve simple-filter inner joins, expression/filter expansion, null replacement, rank/direction, period boundaries and grouping | Factories, filters and SQL formatting unchanged. Existing tests and enrollment/event query suite required. |
| F3 dialect coverage | Alias-selection logic is dialect-neutral, but generated SQL behavior must be validated on supported dialects | PostgreSQL is the present runtime gate; Doris/ClickHouse not yet executed. No cross-dialect PASS claim. |

Remaining risk: unusual expressions, multiple programs, mixed expression/filter dependencies, and tied ordering under pagination. Static analysis is not a substitute for the regression suite. F2 assumes request metadata remains fixed while the row set is consumed, consistent with the observed request-scoped caller.

## HTTP comparison

Use the official public Sierra Leone 2.39.6 analytics E2E fixture and upstream compose setup (not Perf Land MNCH). One downloaded dump, its SHA-256 recorded, fresh database for each variant. Build actual server artifacts using upstream embedded image build. Compose ports are not published. External reporting disabled. Existing E2E setup populates analytics tables.

Same-runner baseline, F2 and F3 comparisons. F2 runs tracked entity query workload at page sizes 10, 100, 1000; F3 creates ten synthetic PI definitions in the disposable database, then queries 1, 5, 10 indicators with actual expression parsing and SQL generation. All requests are authenticated against the local test container. Four warmups, 21 measured requests, median and empirical p95; exact canonical checksum of headers, rows, rowContext and pager. Actual result cardinality is reported, not assumed equal to requested page size. Upstream relevant query E2E cases run as an independent behavior check. The small sample p95 is a screening metric, not a production capacity estimate.

Do not promote a candidate with failing tests or mismatched output. Treat an underpowered or empty workload as inconclusive. Require meaningful end-to-end savings for SS, and verify normal small requests do not regress. If a baseline fixture or existing test fails, diagnose it separately; do not suppress failures to promote.

## Scope decisions

F1 parked (14.2% large service time reduction); F2b parked for separate evaluation (11.7% large grid time reduction, small-case variability). F2 and F3 stay independent. No upstream PR. No changes to the production candidate commits during this review. Extended test infrastructure lives on gc/control only.
