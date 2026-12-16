#!/usr/bin/env python3
"""Research-only PostgreSQL replay of the native DATA_VALUE export SQL."""
import base64
import collections
import json
import os
import pathlib
import re
import statistics
import subprocess
import time

out = pathlib.Path(os.environ["EVIDENCE"]).resolve()
out.mkdir(parents=True, exist_ok=True)
log = pathlib.Path(os.environ["SERVER_LOG"]).read_text(errors="replace")
db = os.environ["DB_CONTAINER"]
def sql(query):
    p = subprocess.run(["docker", "exec", "-i", db, "psql", "-X", "-qAt",
                        "-v", "ON_ERROR_STOP=1", "-U", "dhis", "-d", "dhis"],
                       input=query, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError(p.stderr + "\nSQL: " + query[:1500])
    return p.stdout.strip()

def norm(q):
    # Native query literals contain no whitespace-sensitive regex or strings
    # changed by this normalization: only line endings are removed.
    return q.replace("\r", "").replace("\n", " ").strip().rstrip(";")

queries = collections.defaultdict(list)
for s in re.findall(r"RESEARCH_EXPORT_SQL ([A-Za-z0-9+/=]+)", log):
    q = norm(base64.b64decode(s).decode())
    m = re.match(r'insert into "?analytics_(\d{4})_temp"?\s*\(', q, re.I)
    if m:
        queries[m.group(1)].append(q)
# Only the first full DATA_VALUE generation is used; reject ambiguous captures.
years = ["2015", "2021", "2022"]
assert all(len(queries[y]) >= 4 for y in years), {k: len(v) for k, v in queries.items()}
for y in years:
    queries[y] = queries[y][:4]
    (out / f"{y}-native.sql").write_text(";\n".join(queries[y]) + ";\n")

def stats_span(q):
    m = re.search(r"left join \((select t3\.dataelementid,.*?group by t3\.dataelementid, t3\.sourceid, t3\.categoryoptioncomboid, t3\.attributeoptioncomboid)\) as stats\b", q, re.S)
    assert m, "native statistics subquery not found"
    return m

def shared(q):
    m = stats_span(q)
    return q[:m.start()] + "left join research_export.stats as stats" + q[m.end():]

def split(q):
    w = re.search(r"where des\.valuetype in \(([^)]*)\)\s+(.*)$", q, re.S)
    v = re.search(r",\s*([^,]+?)\s*\*\s*ps\.daysno as daysxvalue,\s*ps\.daysno as daysno,\s*([^,]+?) as value,\s*([^,]+?) as textvalue\s+from\b", q, re.S)
    assert w and v, "cannot parse native value projection or predicate"
    assert v[1].strip() == v[2].strip(), v.groups()
    return w, v

def merged(qs):
    parts = [split(q) for q in qs]
    # The text/date INSERT has no additional value predicate.
    assert parts[3][1][3].strip() == "dv.value"
    common = parts[3][0][2].strip()
    predicates = []
    for w, v in parts:
        tail = w[2].strip()
        assert tail.startswith(common), "native common predicates differ"
        extra = tail[len(common):].strip()
        assert not extra or extra.startswith("and "), extra
        predicates.append("(des.valuetype in (" + w[1] + ")" +
                          (" and (" + extra[4:] + ")" if extra else "") + ")")
    q = qs[0]
    w, v = parts[0]
    value = "(case " + " ".join("when " + pred + " then " + p[1][2].strip()
                               for pred, p in zip(predicates[:3], parts[:3])) + " else null end)"
    txt = "(case when " + predicates[3] + " then dv.value else null end)"
    replacement = ", " + value + " * ps.daysno as daysxvalue, ps.daysno as daysno, " + value + " as value, " + txt + " as textvalue from"
    return q[:v.start()] + replacement + q[v.end():w.start()] + "where " + common + " and (" + " or ".join(predicates) + ")"

def target(q, name):
    q, n = re.subn(r'(?i)^insert into "?analytics_\d{4}_temp"?', "insert into research_export." + name, q, count=1)
    assert n == 1
    return q

def timed(query):
    t = time.monotonic()
    sql(query)
    return time.monotonic() - t

# Isolated research schema in a disposable CI fixture only.
# No writes to operational or analytics source tables.
sql("create schema research_export;")
stats = stats_span(queries[years[0]][0])[1]
assert all(stats_span(q)[1] == stats for y in years for q in queries[y])
results = {}
try:
    # Reproduce native SQL with EXPLAIN ANALYZE on scratch output, not just an estimated plan.
    y = years[0]
    sql(f"create table research_export.plan_probe (like public.analytics_{y} including defaults);")
    plan = sql("explain (analyze, buffers, settings, format json) " + target(queries[y][0], "plan_probe") + ";")
    (out / "native-numeric-plan.json").write_text(plan + "\n")
    sql("drop table research_export.plan_probe;")
    # Materialize the exact original aggregate, not a rewritten statistical formula.
    results["stats_build_seconds"] = timed("create table research_export.stats as " + stats + ";")
    results["stats_index_seconds"] = timed("create unique index on research_export.stats (dataelementid,sourceid,categoryoptioncomboid,attributeoptioncomboid); analyze research_export.stats;")
    for y in years:
        native = queries[y]
        variants = {"baseline": native, "a": [shared(q) for q in native],
                    "b": [merged(native)], "ab": [shared(merged(native))]}
        results[y] = {}
        for name, qs in variants.items():
            tbl = f"y{y}_{name}"
            sql(f"create table research_export.{tbl} (like public.analytics_{y} including defaults);")
            statements = ";\n".join(target(q, tbl) for q in qs) + ";"
            (out / f"{y}-{name}.sql").write_text(statements)
            seconds = timed(statements)
            count = int(sql(f"select count(*) from research_export.{tbl};"))
            results[y][name] = {"seconds": seconds, "rows": count}
            if name != "baseline":
                base = f"research_export.y{y}_baseline"
                other = f"research_export.{tbl}"
                diff = sql(f"select (select count(*) from (select * from {base} except all select * from {other}) a), (select count(*) from (select * from {other} except all select * from {base}) b);")
                results[y][name]["multiset_diff"] = diff
                print(y, name, "seconds", seconds, "rows", count, "diff", diff, flush=True)
                assert diff == "0|0", (y, name, diff)
                sql(f"drop table {other};")
        sql(f"drop table research_export.y{y}_baseline;")
    results["warning"] = "Sequential exploratory replay; excludes original 3-worker scheduling and uses post-suite fixture state. No production lifecycle or concurrency equivalence claimed."
finally:
    (out / "replay-results.json").write_text(json.dumps(results, indent=2))
    sql("drop schema research_export cascade;")
print(json.dumps(results, indent=2))
