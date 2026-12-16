#!/usr/bin/env python3
"""Streaming exact canonical-row comparison of disposable public fixture exports."""
import collections
import decimal
import gzip
import itertools
import json
import pathlib
import sys

STATS = {"avg_middle_value", "percentile_middle_value", "mad", "std_dev"}
LIMIT = 12

def groups(path):
    with gzip.open(path, "rb") as f:
        def split(line):
            key, row = line.rstrip(b"\n").split(b"\t", 1)
            return key, row
        previous = None
        for key, rows in itertools.groupby(map(split, f), lambda pair: pair[0]):
            if previous is not None:
                assert previous < key, "non-monotonic sorted keys"
            previous = key
            yield key, collections.Counter(row for _, row in rows)

def parse(row):
    return json.loads(row, parse_float=decimal.Decimal, parse_int=decimal.Decimal)

def compare(left, right):
    out = {"only_left_rows": 0, "only_right_rows": 0, "equal_rows": 0,
           "changed_unique_keys": 0, "changed_duplicate_keys": 0,
           "missing_keys_left": 0, "missing_keys_right": 0,
           "stats_only_keys": 0, "nonstats_changed_keys": 0,
           "fields_changed": collections.Counter(), "max_abs_delta": {},
           "samples": []}
    a, b = iter(groups(left)), iter(groups(right))
    aa, bb = next(a, None), next(b, None)
    while aa is not None or bb is not None:
        if bb is None or (aa is not None and aa[0] < bb[0]):
            out["missing_keys_right"] += 1
            out["only_left_rows"] += aa[1].total()
            aa = next(a, None)
            continue
        if aa is None or bb[0] < aa[0]:
            out["missing_keys_left"] += 1
            out["only_right_rows"] += bb[1].total()
            bb = next(b, None)
            continue
        ac, bc = aa[1], bb[1]
        out["equal_rows"] += (ac & bc).total()
        al, bl = ac - bc, bc - ac
        out["only_left_rows"] += al.total()
        out["only_right_rows"] += bl.total()
        if al or bl:
            if ac.total() == bc.total() == 1:
                out["changed_unique_keys"] += 1
                x, y = parse(next(iter(ac))), parse(next(iter(bc)))
                fields = sorted(k for k in x.keys() | y.keys()
                                if k not in x or k not in y or x[k] != y[k])
                # Exact bytes remain the gate, even if parsed JSON values compare equal.
                if not fields:
                    fields = ["<serialization>"]
                out["fields_changed"].update(fields)
                if set(fields) <= STATS:
                    out["stats_only_keys"] += 1
                else:
                    out["nonstats_changed_keys"] += 1
                for k in fields:
                    v, w = x.get(k), y.get(k)
                    if isinstance(v, decimal.Decimal) and isinstance(w, decimal.Decimal):
                        delta = abs(v-w)
                        old = decimal.Decimal(out["max_abs_delta"].get(k, "0"))
                        out["max_abs_delta"][k] = str(max(old, delta))
                if len(out["samples"]) < LIMIT:
                    out["samples"].append({"key": aa[0].decode(), "fields":
                        {k: {"left": x.get(k), "right": y.get(k)} for k in fields}})
            else:
                out["changed_duplicate_keys"] += 1
                if len(out["samples"]) < LIMIT:
                    out["samples"].append({"key": aa[0].decode(),
                        "left_unmatched": [(r.decode(), n) for r,n in list(al.items())[:2]],
                        "right_unmatched": [(r.decode(), n) for r,n in list(bl.items())[:2]]})
        aa, bb = next(a, None), next(b, None)
    return out

def main():
    root, evidence, pair = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3].split()
    assert len(pair) == 2
    left, right = pair
    results = {}
    for kind in ("input", "full"):
        cols_a = (evidence / left / f"{kind}-columns.txt").read_text().splitlines()
        cols_b = (evidence / right / f"{kind}-columns.txt").read_text().splitlines()
        results[kind] = compare(root/f"{left}-{kind}.rows.gz", root/f"{right}-{kind}.rows.gz")
        results[kind]["column_order_equal"] = cols_a == cols_b
        results[kind]["column_types_equal"] = sorted(cols_a) == sorted(cols_b)
        results[kind]["exact_rows_equal"] = not (results[kind]["only_left_rows"] or results[kind]["only_right_rows"])
        print(kind, {k:v for k,v in results[kind].items() if k!="samples"}, flush=True)
        (evidence/"diagnosis.json").write_text(json.dumps(results, indent=2, default=str))
    assert all(v["exact_rows_equal"] and v["column_types_equal"] for v in results.values()), "exact input or published row mismatch; inspect diagnosis.json"

if __name__ == "__main__":
    main()
