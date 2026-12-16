# Analytics export generation research (G1)

Upstream pinned: dhis2/dhis2-core@716a10a773d8d90d30ce6561455b4010b43718b5. Existing F3 and upstream PR #26715 untouched.

Evidence: upstream PostgreSQL Analytics job 153392810663, 22m33s total; full export 8m28s; DATA_VALUE 400s (251s population, 143.5s indexes). 48 SQL operations across 12 yearly partitions. Related upstream PRs #17043, #17033, #23665, #24688, #25437 checked. No index removal in scope.

GC1: native PostgreSQL E2E fixture and suite, instrument actual native INSERT SQL, capture EXPLAIN ANALYZE and replay on isolated scratch tables for 2015/2021/2022. Compare exact row multisets for baseline, A (shared statistics), B (one typed INSERT), A+B. Include materialization and indexing costs separately. The replay is sequential and post-suite; it is a screen, not a production speedup or transaction-equivalence claim. A/B fail closed on mismatch.

Next gate: snapshot semantics, seed state, hooks, full/partial/continuous export, cancellation/failure cleanup, independent repeated A/B timings with order reversal, full native suite on candidate, Doris and ClickHouse compatibility, index schedule profiling. Never skip tests or change upstream without further authorization.
