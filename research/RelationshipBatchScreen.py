"""Starts an ephemeral, loopback-only PostgreSQL 16 for the JDBC screen."""
import os, secrets, subprocess, time, uuid
from pathlib import Path

name="dhis2-relationship-screen-"+uuid.uuid4().hex[:10]
password=secrets.token_hex(20)
root=Path(__file__).resolve().parent
java="/opt/homebrew/opt/openjdk@17/bin/java"
jar=Path.home()/".m2/repository/org/postgresql/postgresql/42.7.15/postgresql-42.7.15.jar"
def run(*args,timeout=20):
    return subprocess.run(args,capture_output=True,text=True,check=True,timeout=timeout).stdout.strip()
started=False
try:
    run("docker","run","--rm","-d","--name",name,"-p","127.0.0.1::5432","-e","POSTGRES_PASSWORD="+password,"postgres:16")
    started=True
    for _ in range(30):
        try:
            run("docker","exec",name,"pg_isready","-h","127.0.0.1","-U","postgres",timeout=2)
            break
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            time.sleep(.5)
    else:
        raise RuntimeError("Postgres not ready")
    port=run("docker","port",name,"5432/tcp").rsplit(":",1)[1]
    # Password remains in this ephemeral process and container, never printed.
    print(run(java,"-cp",str(jar),str(root/"RelationshipBatchScreen.java"),
              f"jdbc:postgresql://127.0.0.1:{port}/postgres",password,timeout=20),flush=True)
finally:
    if started:
        subprocess.run(["docker","stop","-t","0",name],capture_output=True,text=True,timeout=10)
