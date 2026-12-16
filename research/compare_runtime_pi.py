"""Compare SQL emitted by the actual DHIS2 PI builder on a synthetic PostgreSQL schema."""
import hashlib
import json
import pathlib
import statistics
import subprocess
import sys
import time
import uuid

root = pathlib.Path(sys.argv[1])
name = "dhis2-runtime-pi-" + uuid.uuid4().hex[:8]

def run(*args, input=None, timeout=120):
    proc = subprocess.run(args, input=input, text=True, capture_output=True, timeout=timeout)
    if proc.returncode:
        raise RuntimeError(proc.stderr[-3000:])
    return proc.stdout

def sql(query):
    return run("docker", "exec", "-i", name, "psql", "-X", "-Atq", "-U", "postgres",
               "-v", "ON_ERROR_STOP=1", input="SET jit=off; SET statement_timeout='90s';\n"+query)

run("docker", "run", "--rm", "--network", "none", "-d", "--name", name,
    "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "postgres:16")
try:
    for _ in range(60):
        try:
            run("docker","exec",name,"pg_isready","-U","postgres",timeout=3)
            break
        except (RuntimeError, subprocess.TimeoutExpired):
            time.sleep(1)
    else:
        raise RuntimeError("Postgres unavailable")
    sql('''CREATE TABLE analytics_enrollment_benchprog01(enrollment int primary key);
CREATE TABLE analytics_event_benchprog01(enrollment int, ps varchar(11), occurreddate timestamp,
 scheduleddate timestamp, "BenchValue1" double precision, "BenchValue2" double precision);
CREATE INDEX ON analytics_event_benchprog01(ps,enrollment,occurreddate);
''')
    for rows in [1000,5000]:
        sql(f'''TRUNCATE analytics_event_benchprog01, analytics_enrollment_benchprog01;
INSERT INTO analytics_enrollment_benchprog01 SELECT generate_series(1,{rows});
INSERT INTO analytics_event_benchprog01
SELECT enrollment, 'BenchStage'||s, timestamp '2026-01-01'+t*interval '1 day',
 timestamp '2026-01-01'+t*interval '1 day',
 CASE WHEN (enrollment+t)%11<>0 THEN (enrollment+t)%23 END,
 CASE WHEN (enrollment+t)%13<>0 THEN (enrollment+t)%31 END
FROM analytics_enrollment_benchprog01 CROSS JOIN generate_series(1,2)s
CROSS JOIN generate_series(1,3)t WHERE (enrollment+s)%7<>0;
ANALYZE;''')
        for n in [1,5,10,20]:
            queries = {variant:(root/variant/f"pi-{n}.sql").read_text().strip().rstrip(";")
                       for variant in ("baseline","f3")}
            hashes = {variant:hashlib.sha256(sql(q+";").encode()).hexdigest()
                      for variant,q in queries.items()}
            assert hashes["baseline"] == hashes["f3"], (rows,n,hashes)
            samples = {v:[] for v in queries}
            for i in range(4):
                order = list(queries) if i%2==0 else list(reversed(queries))
                for v in order:
                    p=json.loads(sql("EXPLAIN (ANALYZE, FORMAT JSON) "+queries[v]+";"))[0]
                    if i: samples[v].append((p["Planning Time"],p["Execution Time"]))
            result={v:{"planning_ms":statistics.median(x[0] for x in vals),
                       "execution_ms":statistics.median(x[1] for x in vals),
                       "total_ms":statistics.median(sum(x) for x in vals),
                       "samples":vals} for v,vals in samples.items()}
            print("RUNTIME_PI_DB "+json.dumps({"rows":rows,"indicators":n,
                  "checksum":hashes["baseline"],"results":result}),flush=True)
finally:
    subprocess.run(["docker","stop","-t","0",name],capture_output=True,timeout=20)
