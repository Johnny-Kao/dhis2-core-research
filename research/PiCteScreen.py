"""Isolated PostgreSQL model of the cumulative value-CTE join pattern.
No production data; no DHIS2 HTTP/SQL-generator benchmark.
"""
import json
import subprocess
import time
import uuid

name = "dhis2-pi-screen-" + uuid.uuid4().hex[:10]

def run(*args, input=None, timeout=20):
    return subprocess.run(args, input=input, text=True, capture_output=True, check=True, timeout=timeout).stdout

def sql(query):
    return run("docker", "exec", "-i", name, "psql", "-X", "-Atq", "-U", "postgres",
               "-v", "ON_ERROR_STOP=1", input="SET jit=off; SET statement_timeout='5s';\n"+query)

def query(m, cumulative):
    defs = []
    for i in range(m):
        for k in range(2):
            a = f"v{i}_{k}"
            defs.append(f"{a} AS (SELECT enrollment, val+{i+k} AS value, "
                        "row_number() over(partition by enrollment order by occurred desc) rn "
                        f"FROM event WHERE stage={k+1})")
        ids = range(i+1) if cumulative else [i]
        joins = " ".join(f"LEFT JOIN v{j}_{k} ON v{j}_{k}.enrollment=e.id AND v{j}_{k}.rn=1"
                         for j in ids for k in range(2))
        defs.append(f"pi{i} AS (SELECT e.id, sum(coalesce(v{i}_0.value,0)+coalesce(v{i}_1.value,0)) value "
                    f"FROM enrollment e {joins} GROUP BY e.id)")
    # Aggregate independent PI outputs; tests the cumulative joins and result equivalence.
    body = " UNION ALL ".join(f"SELECT {i} pi,id,value FROM pi{i}" for i in range(m))
    return "WITH "+", ".join(defs)+" SELECT md5(string_agg(pi||':'||id||':'||value,',' ORDER BY pi,id)) FROM ("+body+") x"

started = False
try:
    run("docker", "run", "--rm", "--network", "none", "-d", "--name", name,
        "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "postgres:16")
    started = True
    for _ in range(30):
        try:
            run("docker", "exec", name, "pg_isready", "-U", "postgres", timeout=2)
            break
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            time.sleep(.5)
    else:
        raise RuntimeError("PostgreSQL not ready")
    sql("""CREATE TABLE enrollment(id int primary key);
CREATE TABLE event(enrollment int, stage int, occurred int, val int);
INSERT INTO enrollment SELECT generate_series(1,1000);
INSERT INTO event SELECT id,s,t,(id+s+t)%23 FROM enrollment CROSS JOIN generate_series(1,2)s CROSS JOIN generate_series(1,3)t WHERE (id+s)%7<>0;
CREATE INDEX ON event(stage,enrollment,occurred);
ANALYZE;
""")
    for m in [1,5,10,20]:
        result={}
        for mode in [True,False]:
            q=query(m,mode)
            try:
                plan=json.loads(sql("EXPLAIN (ANALYZE,FORMAT JSON) "+q+";"))[0]
                checksum=sql(q+";").strip()
                result["baseline" if mode else "candidate"]=[round(plan["Planning Time"],3),round(plan["Execution Time"],3),checksum]
            except subprocess.CalledProcessError as e:
                result["baseline" if mode else "candidate"]={"error":e.stderr.strip()[:200]}
        a,b=result["baseline"],result["candidate"]
        eq=isinstance(a,list) and isinstance(b,list) and a[2]==b[2]
        print(json.dumps({"PI":m,"baseline":a,"candidate":b,"checksum_match":eq}),flush=True)
finally:
    if started:
        subprocess.run(["docker","stop","-t","0",name],capture_output=True,text=True,timeout=10)
