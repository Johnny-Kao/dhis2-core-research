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

STAT_COLUMNS = ("avg_middle_value", "percentile_middle_value", "mad", "std_dev")
KEY_COLUMNS = ("dataelementid", "sourceid", "periodid",
               "categoryoptioncomboid", "attributeoptioncomboid")

def quoted(name):
    return '"' + name.replace('"', '""') + '"'

def diff_rows(base, other, columns=None):
    projection = ", ".join(map(quoted, columns)) if columns else "*"
    return sql(f"select (select count(*) from (select {projection} from {base} except all select {projection} from {other}) a), "
               f"(select count(*) from (select {projection} from {other} except all select {projection} from {base}) b);")

def diagnose(base, other):
    columns = json.loads(sql(f"select json_agg(attname order by attnum) from pg_attribute "
                            f"where attrelid = '{base}'::regclass and attnum > 0 and not attisdropped;"))
    stable = [c for c in columns if c not in STAT_COLUMNS]
    details = {"without_statistics": diff_rows(base, other, stable), "statistics": {}}
    for col in STAT_COLUMNS:
        assert col in columns, col
        details["statistics"][col] = {"multiset_with_stable_columns": diff_rows(base, other, stable + [col])}
        # Only compare numeric deltas where the data-value key is unique in both tables.
        # Duplicate keys are still checked by EXCEPT ALL above.
        keys = ", ".join(map(quoted, KEY_COLUMNS))
        c = quoted(col)
        q = f"""
        with a as (select {keys}, min({c}) as v from {base} group by {keys} having count(*) = 1),
             b as (select {keys}, min({c}) as v from {other} group by {keys} having count(*) = 1),
             d as (select a.v as av, b.v as bv from a join b using ({keys}))
        select json_build_object(
          'matched_unique_keys', count(*),
          'unequal', count(*) filter (where av is distinct from bv),
          'null_mismatch', count(*) filter (where (av is null) <> (bv is null)),
          'nonfinite_mismatch', count(*) filter (where av is distinct from bv and
              (av::text in ('NaN','Infinity','-Infinity') or bv::text in ('NaN','Infinity','-Infinity'))),
          'max_absolute_delta', max(abs(av::numeric-bv::numeric)) filter
              (where av::text not in ('NaN','Infinity','-Infinity') and bv::text not in ('NaN','Infinity','-Infinity')),
          'max_relative_delta', max(abs(av::numeric-bv::numeric) /
              greatest(abs(av::numeric),abs(bv::numeric))) filter
              (where av::text not in ('NaN','Infinity','-Infinity') and bv::text not in ('NaN','Infinity','-Infinity')
               and greatest(abs(av),abs(bv)) > 0))
        from d;
        """
        details["statistics"][col]["unique_key_deltas"] = json.loads(sql(q))
    if details["without_statistics"] != "0|0":
        details["nonstat_columns_by_key"] = {
            col: diff_rows(base, other, list(KEY_COLUMNS) + [col])
            for col in stable if col not in KEY_COLUMNS
        }
    return details

# Isolated research schema in a disposable CI fixture only.
# No writes to operational or analytics source tables.
sql("create schema research_export;")
results = {"rounds": [], "failures": []}
failures = results["failures"]
try:
    stats = stats_span(queries[years[0]][0])[1]
    assert all(stats_span(q)[1] == stats for y in years for q in queries[y])
    y = years[0]
    sql(f"create table research_export.plan_probe (like public.analytics_{y} including defaults);")
    plan = sql("explain (analyze, buffers, settings, format json) " + target(queries[y][0], "plan_probe") + ";")
    (out / "native-numeric-plan.json").write_text(plan + "\n")
    sql("drop table research_export.plan_probe;")
    for round_id, order in enumerate((("baseline", "a", "b", "ab"), ("ab", "b", "a", "baseline")), 1):
        run = {"round": round_id, "order": order, "years": {}}
        results["rounds"].append(run)
        # Separate build costs, one fresh materialization per round.
        run["stats_build_seconds"] = timed("create table research_export.stats as " + stats + ";")
        run["stats_index_seconds"] = timed("create unique index on research_export.stats (dataelementid,sourceid,categoryoptioncomboid,attributeoptioncomboid); analyze research_export.stats;")
        for y in (years if round_id == 1 else reversed(years)):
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
            if "baseline" in tables:
                base = tables["baseline"]
                comparisons = [(name, tables[name]) for name in tables if name != "baseline"]
                if round_id == 2:
                    previous = f"research_export.y{y}_baseline_r1"
                    if sql(f"select to_regclass('{previous}') is not null;") == "t":
                        comparisons.append(("baseline_repeat", previous))
                for name, other in comparisons:
                    entry = year_result.setdefault(name, {})
                    try:
                        diff = diff_rows(base, other)
                        entry["multiset_diff"] = diff
                        print(round_id, y, name, "diff", diff, flush=True)
                        if diff != "0|0":
                            failures.append([round_id, y, name, diff])
                            entry["diagnostics"] = diagnose(base, other)
                            print(json.dumps(entry["diagnostics"]), flush=True)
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
    results["warning"] = "Sequential post-suite screening, with fixed and reversed order; materialization warms shared inputs. Not production wall time or snapshot/concurrency equivalence."
finally:
    (out / "replay-results.json").write_text(json.dumps(results, indent=2))
    sql("drop schema research_export cascade;")
print(json.dumps(results, indent=2))
assert not failures, f"{len(failures)} failed checks; see complete replay evidence"
