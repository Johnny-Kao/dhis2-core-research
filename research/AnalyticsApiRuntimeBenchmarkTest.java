package org.hisp.dhis.analytics;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HexFormat;
import java.util.List;
import java.util.Locale;
import java.util.TreeMap;
import java.util.function.Supplier;
import org.hisp.dhis.AnalyticsApiTest;
import org.hisp.dhis.test.e2e.actions.RestApiActions;
import org.hisp.dhis.test.e2e.actions.analytics.AnalyticsEnrollmentsActions;
import org.hisp.dhis.test.e2e.actions.analytics.AnalyticsTrackedEntityActions;
import org.hisp.dhis.test.e2e.dto.ApiResponse;
import org.hisp.dhis.test.e2e.helpers.QueryParamsBuilder;
import org.junit.jupiter.api.Test;

/** Research-only HTTP benchmarks on the upstream Sierra Leone analytics E2E fixture. */
class AnalyticsApiRuntimeBenchmarkTest extends AnalyticsApiTest {
  private static final String PROGRAM = "IpHINAT79UW";
  private static final String TYPE = "nEenWmSyUEp";
  private static final String BIRTH = "A03MvHHogjR";
  private static final String WEIGHT = "UXz7xuGCEhU";
  private static final String APGAR = "a3kGcGDCuk6";

  @Test
  void trackedEntityGrid() throws Exception {
    var actions = new AnalyticsTrackedEntityActions().query();
    String weight = PROGRAM + "." + BIRTH + "." + WEIGHT;
    String apgar = PROGRAM + "." + BIRTH + "." + APGAR;
    String bcg = PROGRAM + "." + BIRTH + ".bx6fsa0t90x";
    // Reuse supported dimensions and sorting from the existing E2E suite.
    // Keep paging and row context enabled, including missing and offset values.
    for (int size : new int[] {10, 100, 1000}) {
      var params = new QueryParamsBuilder()
          .add("program=" + PROGRAM)
          .add("dimension=" + String.join(",", weight, apgar, bcg,
              PROGRAM + "." + BIRTH + "[1].bx6fsa0t90x",
              PROGRAM + "." + BIRTH + "[2].bx6fsa0t90x"))
          .add("desc=" + weight + "," + apgar + ",lastupdated")
          .add("rowContext=true")
          .add("totalPages=false")
          .add("pageSize=" + size)
          .add("page=1");
      measure("grid-" + size, () -> actions.get(TYPE, JSON, JSON, params));
    }
  }

  @Test
  void programIndicatorQueries() throws Exception {
    var actions = new AnalyticsEnrollmentsActions().query();
    var metadata = new RestApiActions("/programIndicators");
    List<String> created = new ArrayList<>();
    try {
      // Synthetic, deterministic PI definitions, created only on this disposable test database.
      // They use actual numeric data elements and are parsed by the real API.
      for (int i = 0; i < 10; i++) {
        String id = String.format(Locale.ROOT, "BenchPi%04d", i);
        JsonObject pi = new JsonObject();
        pi.addProperty("id", id);
        pi.addProperty("name", "Research PI " + i);
        pi.addProperty("shortName", "Research PI " + i);
        pi.addProperty("code", "RESEARCH_PI_" + i);
        pi.addProperty("analyticsType", "ENROLLMENT");
        pi.addProperty("aggregationType", "AVERAGE");
        pi.addProperty("expression",
            "(#{" + BIRTH + "." + WEIGHT + "} + #{" + BIRTH + "." + APGAR + "}) / " + (i + 1));
        JsonObject program = new JsonObject();
        program.addProperty("id", PROGRAM);
        pi.add("program", program);
        pi.add("analyticsPeriodBoundaries", new JsonArray());
        pi.add("legendSets", new JsonArray());
        ApiResponse response = metadata.post(pi);
        assertTrue(response.statusCode() >= 200 && response.statusCode() < 300,
            "Synthetic indicator creation: " + response.statusCode());
        metadata.get(id).validateStatus(200);
        created.add(id);
      }
      for (int count : new int[] {1, 5, 10}) {
        String ids = String.join(",", created.subList(0, count));
        var params = new QueryParamsBuilder()
            .add("dimension=ou:USER_ORGUNIT," + ids)
            .add("headers=ouname,enrollmentdate," + ids)
            .add("asc=enrollmentdate,ouname")
            .add("relativePeriodDate=2019-02-01")
            .add("lastUpdated=LAST_10_YEARS")
            .add("displayProperty=NAME")
            .add("rowContext=true")
            .add("totalPages=false")
            .add("outputType=ENROLLMENT")
            .add("pageSize=1000")
            .add("page=1");
        measure("pi-" + count, () -> actions.get(PROGRAM, JSON, JSON, params));
      }
    } finally {
      for (String id : created) {
        metadata.delete(id);
      }
    }
  }

  private static void measure(String name, Supplier<ApiResponse> request) throws Exception {
    double[] times = new double[21];
    String expected = null;
    int rows = 0, columns = 0;
    for (int i = 0; i < times.length + 4; i++) {
      long start = System.nanoTime();
      ApiResponse response = request.get();
      double elapsed = (System.nanoTime() - start) / 1_000_000.0;
      response.validateStatus(200);
      JsonObject body = response.getBody();
      rows = body.getAsJsonArray("rows").size();
      columns = body.getAsJsonArray("headers").size();
      assertTrue(rows > 0 && columns > 0, "Empty workload: " + name);
      JsonObject checked = new JsonObject();
      for (String key : List.of("headers", "rows", "rowContext", "width", "height", "headerWidth")) {
        checked.add(key, body.has(key) ? body.get(key) : JsonNull.INSTANCE);
      }
      if (body.has("metaData") && body.getAsJsonObject("metaData").has("pager")) {
        checked.add("pager", body.getAsJsonObject("metaData").get("pager"));
      }
      String checksum = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
          .digest(canonical(checked).toString().getBytes(StandardCharsets.UTF_8)));
      if (expected == null) expected = checksum;
      else assertEquals(expected, checksum, "Unstable response: " + name);
      if (i >= 4) times[i - 4] = elapsed;
    }
    Arrays.sort(times);
    System.out.printf(Locale.ROOT,
        "API_RUNTIME name=%s rows=%d cols=%d median_ms=%.3f p95_ms=%.3f checksum=%s samples=%s%n",
        name, rows, columns, times[10], times[19], expected, Arrays.toString(times));
  }

  private static JsonElement canonical(JsonElement element) {
    if (element.isJsonObject()) {
      var sorted = new TreeMap<String, JsonElement>();
      element.getAsJsonObject().entrySet().forEach(e -> sorted.put(e.getKey(), e.getValue()));
      JsonObject result = new JsonObject();
      sorted.forEach((k,v) -> result.add(k, canonical(v)));
      return result;
    }
    if (element.isJsonArray()) {
      JsonArray result = new JsonArray();
      element.getAsJsonArray().forEach(v -> result.add(canonical(v)));
      return result;
    }
    return element;
  }
}
