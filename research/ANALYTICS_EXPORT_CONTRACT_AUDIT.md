# Analytics export generation — T1 contract audit (2026-12-16)

Source pinned: dhis2/dhis2-core@716a10a773d8d90d30ce6561455b4010b43718b5. G1 execution head eede52faed6c31085fbce40787a121dbaa12d245, run 49805582855. This is a source audit, not candidate validation.

## Verified source contracts

- JdbcAnalyticsTableManager.java:372–415: four INSERTs distinguish numeric, BOOLEAN/TRUE_ONLY true, BOOLEAN false, and TEXT/DATE. Numeric filtering preserves the literal '0' rule, AVERAGE/AVERAGE_SUM_ORG_UNIT exceptions, zeroissignificant setting, and optional regex validation. TRUE_ONLY false is excluded. ValueType.java defines distinct numeric/text/date sets; unsupported types must remain excluded.
- JdbcAnalyticsTableManager.java:426–510: all INSERTs construct dimensions, approval joins, partition predicates, metadata start/end dates, lastupdated cutoff, deleted and NULL filters. Outlier join is conditional on skipOutliers. A combined projection must guard casts by the complete numeric predicate; do not cast arbitrary text or change the failure contract with validation disabled.
- JdbcAnalyticsTableManager.java:850–920: statistics aggregate across all datavalue periods by dataelementid/sourceid/categoryoptioncomboid/attributeoptioncomboid. They use dataelement.valuetype and a numeric regex, not the outer des.valuetype. The inner statistics SQL has neither the outer export cutoff nor deleted filter. Preserve this behavior; changing it is a separate correctness decision. Preserve grouping/deduplication in t2 and the exact formulas and join keys.
- DefaultAnalyticsTableService.java:80–205, 256–267: pre-create, drop/create staging, parallel population, hooks, aggregation, indexes, vacuum/analyze, continuous removal, swap and overlap cleanup have explicit stage order. Partitions are populated on multiple workers, not one connection. A connection-local TEMP table cannot simply be shared. A shared relation must have isolated run ownership, visibility, cancellation/failure cleanup and no leakage between exports. Determine snapshot behavior under concurrent source/metadata changes before choosing a materialization scope.
- DefaultAnalyticsTableService.java:313–315: indexes use the existing parallel task scheduler. Profile per physical table and index, including same-table contention and I/O, before changing scheduling. Preserve index definitions and downstream query plans.
- DefaultAnalyticsTableService.java:475–502 and AbstractJdbcTableManager.java:258–300, 579–618: physical PostgreSQL yearly partitions differ from declarative engines, and continuous updates have distinct publication and cutoff behavior. PostgreSQL screening alone is not cross-engine acceptance.

## G1 limitations and G2 acceptance

G1 replays SQL against a disposable post-suite fixture for 2015, 2021 and 2022. It is a screening run only; no production implementation or coverage equivalence is claimed.

1. Verify capture identity: first four statements must represent the same export, partition, cutoff and expected type categories; require nonzero representative row counts. The current replay only takes the first four matching statements and assumes their order.
2. Compare every column and duplicate multiplicity. Investigate floating aggregation differences separately, rather than silently relaxing exact comparisons. Include outlier-disabled, zero settings, validation on/off, null/deleted, numeric-looking text, malformed numeric, BOOLEAN/TRUE_ONLY, unsupported types, approval and metadata-date cases.
3. Repeat four variants (baseline/A/B/A+B) on independent identical fixture states, reverse or randomize order, report median and spread, and separate statistics materialization/index cost. Compare both SQL execution and full export wall time; sequential replay does not reproduce worker scheduling.
4. Test concurrent inserts/updates/deletes and metadata changes with a controlled barrier between original statements, across partitions and during a shared statistics build. Document any snapshot-semantic change. Verify failures and cancellations never publish incomplete tables or advance the successful-update window incorrectly. Check overlapping runs and retry cleanup.
5. Run full, partial and continuous exports and compare published tables, hook inputs/outputs, API results, row counts and index definitions. Preserve native suite and test coverage. PostgreSQL first; Doris/ClickHouse must be tested or explicitly retain their original path.
6. Profile C and D separately using per-index and per-partition durations, rows and resource measurements. Do not remove indexes, change worker counts or reorder publication as part of A/B screening.

## Gate decision

A and B remain hypotheses. G1 results are required before candidate selection; a static fixture PASS is insufficient for production promotion. Do not trigger redundant G1 runs while the current run is active. No upstream or F3 changes.
