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
    assert common.startswith("and "), common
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
    for native, (nw, nv) in zip(qs, parts):
        assert native[:nv.start()] == q[:v.start()], "projection prefix differs"
        assert native[nv.end():nw.start()] == q[v.end():w.start()], "join clauses differ"
    value = "(case " + " ".join("when " + pred + " then " + p[1][2].strip()
                               for pred, p in zip(predicates[:3], parts[:3])) + " else null end)"
    txt = "(case when " + predicates[3] + " then dv.value else null end)"
    replacement = ", " + value + " * ps.daysno as daysxvalue, ps.daysno as daysno, " + value + " as value, " + txt + " as textvalue from"
    return q[:v.start()] + replacement + q[v.end():w.start()] + "where " + common[4:] + " and (" + " or ".join(predicates) + ")"

def target(q, name):
    q, n = re.subn(r'(?i)^insert into "?analytics_\d{4}_temp"?', "insert into research_export." + name, q, count=1)
    assert n == 1
    return q

def timed(query):
    t = time.monotonic()
    sql(query)
    return time.monotonic() - t

STAT_COLUMNS = ("avg_middle_value", "percentile_middle_value", "mad", "std_dev")
KEY_COLUMNS = ("dataelementid", "sourceid", "periodid",
               "categoryoptioncomboid", "attributeoptioncomboid")

def quoted(name):
    return '"' + name.replace('"', '""') + '"'

def diff_rows(base, other, columns=None):
    projection = ", ".join(map(quoted, columns)) if columns else "*"
    return sql(f"select (select count(*) from (select {projection} from {base} except all select {projection} from {other}) a), "
               f"(select count(*) from (select {projection} from {other} except all select {projection} from {base}) b);")

def unique_key(table):
    keys = ", ".join(map(quoted, KEY_COLUMNS))
    nulls = " or ".join(quoted(k) + " is null" for k in KEY_COLUMNS)
    if sql(f"select exists(select 1 from {table} where {nulls});") == "t":
        return False
    try:
        sql(f"create unique index on {table} ({keys});")
    except RuntimeError as exc:
        if "could not create unique index" not in str(exc):
            raise
        return False
    sql(f"analyze {table};")
    return True

def compare(base, other, key_ok):
    # Full join on a proven non-null unique key preserves exact row equality.
    # Fall back to EXCEPT ALL when keys are not unique.
    if not (key_ok[base] and key_ok[other]):
        return {"method": "except_all", "multiset_diff": diff_rows(base, other)}
    columns = json.loads(sql(f"select json_agg(attname order by attnum) from pg_attribute "
                            f"where attrelid = '{base}'::regclass and attnum > 0 and not attisdropped;"))
    stable = [c for c in columns if c not in STAT_COLUMNS and c not in KEY_COLUMNS]
    keys = ", ".join(map(quoted, KEY_COLUMNS))
    stable_diff = "row(" + ",".join("a."+quoted(c) for c in stable) + ") is distinct from row(" + ",".join("b."+quoted(c) for c in stable) + ")"
    present = "a.dataelementid is not null and b.dataelementid is not null"
    stat_diff = " or ".join(f"a.{quoted(c)} is distinct from b.{quoted(c)}" for c in STAT_COLUMNS)
    fields = [
        "'only_baseline', count(*) filter (where b.dataelementid is null)",
        "'only_candidate', count(*) filter (where a.dataelementid is null)",
        f"'changed', count(*) filter (where {present} and ({stable_diff} or {stat_diff}))",
        f"'nonstat_changed', count(*) filter (where {present} and ({stable_diff}))",
    ]
    for col in STAT_COLUMNS:
        av, bv = "a."+quoted(col), "b."+quoted(col)
        neq = f"{av} is distinct from {bv}"
        finite = f"{av}::text not in ('NaN','Infinity','-Infinity') and {bv}::text not in ('NaN','Infinity','-Infinity')"
        delta = f"abs({av}::text::numeric-{bv}::text::numeric)"
        den = f"greatest(abs({av}::text::numeric),abs({bv}::text::numeric))"
        fields.append(f"""'{col}', json_build_object(
            'unequal', count(*) filter (where {present} and {neq}),
            'null_mismatch', count(*) filter (where {present} and (({av} is null) <> ({bv} is null))),
            'nonfinite_mismatch', count(*) filter (where {present} and ({neq}) and
              ({av}::text in ('NaN','Infinity','-Infinity') or {bv}::text in ('NaN','Infinity','-Infinity'))),
            'max_absolute_delta', max(case when {present} and ({neq}) and {finite} then {delta} end),
            'max_relative_delta', max(case when {present} and ({neq}) and {finite} then {delta}/nullif({den},0) end))""")
    d = json.loads(sql("set extra_float_digits=3; select json_build_object(" + ", ".join(fields) +
                       f") from {base} a full join {other} b using ({keys});"))
    d["method"] = "verified_unique_key_full_join"
    d["multiset_diff"] = f"{d['only_baseline']+d['changed']}|{d['only_candidate']+d['changed']}"
    return d

# Isolated research schema in a disposable CI fixture only.
# No writes to operational or analytics source tables.
sql("create schema research_export;")
results = {"rounds": [], "failures": []}
key_ok = {}
failures = results["failures"]
try:
    stats = stats_span(queries[years[0]][0])[1]
    assert all(stats_span(q)[1] == stats for y in years for q in queries[y])
    y = years[0]
    sql(f"create table research_export.plan_probe (like public.analytics_{y} including defaults);")
    plan = sql("explain (analyze, buffers, settings, format json) " + target(queries[y][0], "plan_probe") + ";")
    (out / "native-numeric-plan.json").write_text(plan + "\n")
    sql("drop table research_export.plan_probe;")
    # Preflight all captured variants against the live schema before timed runs.
    sql("create table research_export.stats as " + stats + " with no data;")
    for y in years:
        native = queries[y]
        sql(f"create table research_export.preflight (like public.analytics_{y} including defaults);")
        for q in native + [shared(q) for q in native] + [merged(native), shared(merged(native))]:
            sql("explain " + target(q, "preflight") + ";")
        sql("drop table research_export.preflight;")
    sql("drop table research_export.stats;")
    print("All captured SQL variants passed PostgreSQL EXPLAIN preflight", flush=True)
    orders = (("baseline", "a", "ab", "b"), ("a", "b", "baseline", "ab"),
              ("b", "ab", "a", "baseline"), ("ab", "baseline", "b", "a"))
    for round_id, order in enumerate(orders, 1):
        run = {"round": round_id, "order": order, "years": {}}
        results["rounds"].append(run)
        # Separate build costs, one fresh materialization per round.
        run["stats_build_seconds"] = timed("create table research_export.stats as " + stats + ";")
        run["stats_index_seconds"] = timed("create unique index on research_export.stats (dataelementid,sourceid,categoryoptioncomboid,attributeoptioncomboid); analyze research_export.stats;")
        for y in (years if round_id % 2 else reversed(years)):
            native = queries[y]
            year_result = run["years"][y] = {}
            variants = {
                "baseline": lambda: native,
                "a": lambda: [shared(q) for q in native],
                "b": lambda: [merged(native)],
                "ab": lambda: [shared(merged(native))],
            }
            tables = {}
            for name in order:
                tbl = f"y{y}_{name}_r{round_id}"
                entry = year_result[name] = {}
                try:
                    qs = variants[name]()
                    sql(f"create table research_export.{tbl} (like public.analytics_{y} including defaults);")
                    statements = ";\n".join(target(q, tbl) for q in qs) + ";"
                    (out / f"{y}-{name}-r{round_id}.sql").write_text(statements)
                    entry["seconds"] = timed(statements)
                    entry["rows"] = int(sql(f"select count(*) from research_export.{tbl};"))
                    assert entry["rows"] > 0, "empty result"
                    tables[name] = f"research_export.{tbl}"
                    print(round_id, y, name, "seconds", entry["seconds"], "rows", entry["rows"], flush=True)
                except Exception as exc:
                    entry["error"] = str(exc)
                    failures.append([round_id, y, name, str(exc)])
                    print(round_id, y, name, "ERROR", str(exc)[:500], flush=True)
            # Index after timed inserts, not part of benchmark.
            for table in tables.values():
                key_ok[table] = unique_key(table)
            if "baseline" in tables:
                base = tables["baseline"]
                comparisons = [(name, tables[name]) for name in tables if name != "baseline"]
                if round_id > 1:
                    previous = f"research_export.y{y}_baseline_r1"
                    if sql(f"select to_regclass('{previous}') is not null;") == "t":
                        comparisons.append(("baseline_repeat", previous))
                for name, other in comparisons:
                    entry = year_result.setdefault(name, {})
                    try:
                        details = compare(base, other, key_ok)
                        diff = details["multiset_diff"]
                        entry["multiset_diff"] = diff
                        entry["diagnostics"] = details
                        print(round_id, y, name, "diff", diff, flush=True)
                        if diff != "0|0":
                            failures.append([round_id, y, name, diff])
                            print(json.dumps(details), flush=True)
                    except Exception as exc:
                        entry["comparison_error"] = str(exc)
                        failures.append([round_id, y, name, str(exc)])
            else:
                failures.append([round_id, y, "baseline", "no baseline for comparison"])
            for name, table in tables.items():
                if round_id != 1 or name != "baseline":
                    sql(f"drop table {table};")
            (out / "replay-results.json").write_text(json.dumps(results, indent=2))
        sql("drop table research_export.stats;")
    results["summary"] = {}
    for name in ("baseline", "a", "b", "ab"):
        samples = [sum(r["years"][y][name]["seconds"] for y in years) for r in results["rounds"]
                   if all("seconds" in r["years"][y][name] for y in years)]
        if samples:
            results["summary"][name] = {"samples": samples, "median": statistics.median(samples),
                                        "min": min(samples), "max": max(samples)}
    results["warning"] = "Sequential post-suite screening; four balanced orders, materialization warms shared inputs, indexes and validation excluded from timed inserts. Not production wall time or snapshot/concurrency equivalence."
finally:
    (out / "replay-results.json").write_text(json.dumps(results, indent=2))
    sql("drop schema research_export cascade;")
print(json.dumps(results, indent=2))
assert not failures, f"{len(failures)} failed checks; see complete replay evidence"
