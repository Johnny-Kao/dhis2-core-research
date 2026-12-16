#!/usr/bin/env bash
set -euo pipefail
root="$GITHUB_WORKSPACE"
export DHIS2_E2E_TEST_DUMP_PATH="$RUNNER_TEMP/sierra-leone"
mkdir -p "$DHIS2_E2E_TEST_DUMP_PATH" "$root/evidence"
dump="$DHIS2_E2E_TEST_DUMP_PATH/dhis2-db-sierra-leone.sql.gz"
if [ ! -s "$dump" ]; then
  curl --fail --location --retry 4 --output "$dump.part" https://databases.dhis2.org/sierra-leone/2.39.6/analytics_be/dhis2-db-sierra-leone.sql.gz
  mv "$dump.part" "$dump"
fi
gzip -t "$dump"
sha256sum "$dump" > "$root/evidence/fixture.sha256"
test "$(git -C source rev-parse HEAD)" = "$BASE_SHA"
java=dhis-2/dhis-services/dhis-service-analytics/src/main/java/org/hisp/dhis/analytics/table/JdbcAnalyticsTableManager.java
extension=dhis-2/dhis-test-e2e/src/test/java/org/hisp/dhis/helpers/extensions/AnalyticsSetupExtension.java

# Add identical measurement instrumentation to both versions; no application behavior changes.
# Snapshot the published full-export aggregate data before the suite mutates it.
if [ "$ENGINE" = postgres ]; then
  python3 - <<'PY'
from pathlib import Path
p=Path("source/dhis-2/dhis-test-e2e/src/test/java/org/hisp/dhis/helpers/extensions/AnalyticsSetupExtension.java")
s=p.read_text()
key='    watcher.stop();'
assert s.count(key)==1
s=s.replace(key, key+'''
    logger.info("RESEARCH_FULL_EXPORT_MS {}", watcher.getTime(java.util.concurrent.TimeUnit.MILLISECONDS));
    try (var connection = java.sql.DriverManager.getConnection(
        TestConfiguration.get().databaseUrl(), TestConfiguration.get().databaseUsername(),
        TestConfiguration.get().databasePassword());
        var statement = connection.createStatement()) {
      statement.setQueryTimeout(600);
      statement.execute("create schema research_export_check");
      statement.execute("create table research_export_check.full_snapshot as select * from public.analytics");
      statement.execute("create table research_export_check.input_snapshot as select dataelementid, sourceid, periodid, categoryoptioncomboid, attributeoptioncomboid, value, deleted, lastupdated from public.datavalue");
    } catch (java.sql.SQLException e) {
      throw new IllegalStateException("Failed to snapshot completed full export", e);
    }
''')
p.write_text(s)
PY
fi
for variant in $RUN_ORDER; do
  cd "$root"
  dir="$root/evidence/$variant"
  mkdir -p "$dir"
  # Restore just the candidate source file, retaining identical test instrumentation.
  git -C source restore -- "$java"
  if [ "$variant" = candidate ]; then
    python3 research/analytics-export-b-apply.py
  fi
  git -C source diff --check
  git -C source diff > "$dir/source.diff"
  # Fresh application build for each variant, not timed as export.
  mvn -B -ntp -T 2C -f source/dhis-2/pom.xml -Pembedded -pl dhis-web-server -am -DskipTests -Dmaven.test.skip=true clean package | tee "$dir/build.log"
  export DHIS2_IMAGE="dhis2-research:export-$variant"
  mvn -B -ntp -f source/docker/image/pom.xml antrun:run@prepare jib:dockerBuild -Djib.to.image="$DHIS2_IMAGE"
  cd source/dhis-2/dhis-test-e2e
  export COMPOSE_PROJECT_NAME="research-b-$ENGINE-$ROUND-$variant"
  compose=(docker compose -f docker-compose.yml)
  if [ "$ENGINE" = doris ]; then
    source setup_doris_links
    export DORIS_VERSION=3.0.7
    compose+=(-f docker-compose.doris.yml)
  elif [ "$ENGINE" = clickhouse ]; then
    source setup_clickhouse_links
    export CLICKHOUSE_VERSION=24.8
    compose+=(-f docker-compose.clickhouse.yml)
  fi
  compose+=(-f docker-compose.e2e.yml -f docker-compose.e2e-analytics.yml)
  if [ "$ENGINE" != postgres ]; then
    compose+=(-f "docker-compose.$ENGINE-analytics.yml")
  fi
  cleanup() {
    "${compose[@]}" logs --no-color web > "$dir/server.log" 2>&1 || true
    if [ "$ENGINE" = doris ]; then
      "${compose[@]}" logs --no-color doris-fe doris-be > "$dir/doris.log" 2>&1 || true
    fi
    "${compose[@]}" down --volumes --remove-orphans || true
  }
  trap cleanup EXIT
  if [ "$ENGINE" = doris ]; then
    df -h
  fi
  "${compose[@]}" up --build --remove-orphans --exit-code-from test | tee "$dir/tests.log"
  grep -E 'Tests run: [0-9]+, Failures: 0, Errors: 0' "$dir/tests.log"
  "${compose[@]}" logs --no-color web > "$dir/server.log"
  if [ "$ENGINE" = postgres ]; then
    grep -E 'RESEARCH_FULL_EXPORT_MS [0-9]+' "$dir/tests.log" > "$dir/export-time.log"
    test "$(wc -l < "$dir/export-time.log")" -eq 1
    "${compose[@]}" start db
    db=$("${compose[@]}" ps -q db)
    for n in $(seq 1 90); do
      if docker exec "$db" pg_isready -U dhis -d dhis >/dev/null 2>&1; then break; fi
      sleep 2
    done
    docker exec "$db" pg_isready -U dhis -d dhis
    # Preserve the physical column order separately; canonical JSONB sorts field names.
    # Group on the five actual data-value keys, preserving duplicates.
    for kind in full input; do
      table="research_export_check.${kind}_snapshot"
      docker exec "$db" psql -X -qAt -v ON_ERROR_STOP=1 -U dhis -d dhis -c "select attname || ':' || format_type(atttypid,atttypmod) from pg_attribute where attrelid='$table'::regclass and attnum>0 and not attisdropped order by attnum" > "$dir/$kind-columns.txt"
      docker exec "$db" psql -X -qAt -v ON_ERROR_STOP=1 -U dhis -d dhis -c "set extra_float_digits=3; set timezone='UTC'; select k || chr(9) || j from (select jsonb_build_array(t.dataelementid,t.sourceid,t.periodid,t.categoryoptioncomboid,t.attributeoptioncomboid)::text collate \"C\" as k,to_jsonb(t)::text collate \"C\" as j from $table t) q order by k,j" | gzip -1 > "$RUNNER_TEMP/$variant-$kind.rows.gz"
      gzip -dc "$RUNNER_TEMP/$variant-$kind.rows.gz" | sha256sum > "$dir/$kind.sha256"
    done
    docker exec "$db" psql -X -qAt -v ON_ERROR_STOP=1 -U dhis -d dhis -c "select count(*) from research_export_check.full_snapshot" > "$dir/full-count.txt"
    test "$(cat "$dir/full-count.txt")" -gt 0
    if [ "$variant" = candidate ]; then
      grep -F 'combined' "$dir/server.log" | grep -F 'Populating table:' > "$dir/combined-population.log"
      test -s "$dir/combined-population.log"
    fi
  else
    # Existing non-PostgreSQL path must be exercised and no combined path may run.
    grep -F 'Populating table:' "$dir/server.log" > "$dir/population.log"
    test -s "$dir/population.log"
    if grep -F 'combined' "$dir/population.log"; then
      echo "Unexpected PostgreSQL-only branch on $ENGINE" >&2
      exit 1
    fi
  fi
  cleanup
  trap - EXIT
  docker image rm "$DHIS2_IMAGE" >/dev/null 2>&1 || true
done
if [ "$ENGINE" = postgres ]; then
  cd "$root"
  python3 research/analytics-export-b-diagnose.py "$RUNNER_TEMP" "$root/evidence" "$CONTROL_PAIR"
fi
