# DHIS2 performance research screening — 2026-12-16

Upstream baseline: `422a46fa9c4c6f56e54c33f37198d00daa322aa0`. Branch: `research/f2-grid-metadata`. All fixtures synthetic, all results screening models rather than DHIS2 end-to-end benchmarks.

## F2 — TrackedEntityListGrid column metadata

Production candidate in TrackedEntityListGrid.java; request-local array, lazily resolved once per column, preserving the existing three lookups, first match, legend suffix, rounding policy and zero-row behavior. Regression test added but not executed. Independent Java 17 model (GridMetadataScreen.java), 3 warmups and median of 5 alternating measurements; checksum matched.

| rows x columns x dimensions | baseline ms | candidate ms |
|---|---:|---:|
| 100 x 10 x 20 | 2.467 | 0.072 |
| 1000 x 30 x 40 | 34.060 | 0.133 |
| 5000 x 60 x 80 | 522.206 | 0.396 |
| 10000 x 100 x 120 | 2410.874 | 1.202 |

## F3 — cumulative PI value CTE joins

Static source confirmed complex enrollment PI path joins all eligible definitions in shared context; event PI path is separate. PiCteScreen.py models two ranked value CTEs per PI, 1000 synthetic enrollments, real PostgreSQL 16, single EXPLAIN ANALYZE per variant. Checksums matched in all four model cases.

| PI count | planning baseline/candidate ms | execution baseline/candidate ms |
|---|---:|---:|
| 1 | 0.276 / 0.279 | 2.290 / 2.263 |
| 5 | 1.958 / 0.677 | 18.969 / 11.726 |
| 10 | 10.339 / 1.213 | 72.431 / 22.906 |
| 20 | 146.888 / 2.619 | 247.279 / 45.660 |

No production candidate yet. Must track actual referenced aliases, shared relationship-count CTEs, filters, event/enrollment grain, rank and uniqueness. Never assume removal of an unused join is semantically safe.

## F1 — relationship batch

PR #26186 already replaced the expensive event-item scan; remaining N+1 confirmed in source. JDBC model of indexed relationship lookup, PostgreSQL 16, 70,000 synthetic relationships, 2 warmups and median of 5 alternating measurements. Sorted outputs match in all cases.

| requested UIDs | baseline ms | batch ms | SQL statements |
|---|---:|---:|---:|
| 10 | 2.605 | 0.412 | 10 / 1 |
| 50 | 11.874 | 0.487 | 50 / 1 |
| 100 | 21.222 | 0.643 | 100 / 1 |
| 500 | 103.910 | 2.017 | 500 / 1 |
| 1000 | 202.062 | 3.742 | 1000 / 1 |

No production candidate yet. Actual Hibernate, mapping, access control, deadline, deleted and bidirectional behavior, note loading, pagination, and event subtype semantics not measured.

## F2b — additional candidate

SqlRowSetJsonExtractorDelegator.getObject and getRowContextItem repeatedly resolve and sort enrollment/event candidates for identical program/stage/offset combinations. OffsetHelper sorts streams; existing #24786 caches JSON parsing only. Historical upstream profiling reported 46.8% CPU in repeated JSON parsing before that fix. Need profile post-fix, preserve comparator/tie order, offsets, null and row-context states; no candidate or measurement yet.

## Gate

Maven offline failed missing AWS SDK BOM 2.56.0; online got through POM resolution and enforcer but timed out during dependency resolution in module 2/24. No full build, unit test, application profile, actual API or production correctness result. No upstream PR or push. Repeat with complete build and official datasets before staging; no promotion on model data alone.
