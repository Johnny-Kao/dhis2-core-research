"""Strict endpoint response parity gate; compare only the matching workload families."""
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1])
pattern = re.compile(r"API_RUNTIME name=(\S+) rows=(\d+) cols=(\d+) median_ms=([\d.]+) p95_ms=([\d.]+) checksum=([0-9a-f]{64})")
def load(variant):
    matches = pattern.findall((root / f"{variant}-tests.log").read_text())
    data = {}
    for name, rows, cols, median, p95, checksum in matches:
        assert name not in data, (variant,name)
        data[name]=(int(rows),int(cols),float(median),float(p95),checksum)
    return data
base=load("baseline")
families = [("f2","grid",[10,100,1000]),("f3","pi",[1,5,10])]
selected = set(sys.argv[2:]) or {"f2", "f3"}
assert selected <= {"f2", "f3"}, selected
for candidate,prefix,sizes in families:
    if candidate not in selected:
        continue
    result=load(candidate)
    expected={f"{prefix}-{size}" for size in sizes}
    assert set(result)==expected,(candidate,result.keys())
    for name in sorted(expected):
        a,b=base[name],result[name]
        assert a[:2]==b[:2] and a[-1]==b[-1],(candidate,name,"output mismatch")
        assert min(a[2],a[3],b[2],b[3])>0
        print(f"{candidate} {name}: {a[0]} rows, {a[1]} columns; median {a[2]:.3f} -> {b[2]:.3f} ms ({100*(1-b[2]/a[2]):.1f}% reduction); p95 {a[3]:.3f} -> {b[3]:.3f} ms; exact response checksum PASS")
