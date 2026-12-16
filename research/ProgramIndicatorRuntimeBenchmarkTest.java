package org.hisp.dhis.analytics.event.data.programindicator;

import static org.mockito.Mockito.*;
import static org.hisp.dhis.analytics.DataType.NUMERIC;
import static org.junit.jupiter.api.Assertions.assertEquals;
import java.nio.file.*;
import java.util.*;
import java.util.stream.Collectors;
import org.hisp.dhis.analytics.AggregationType;
import org.hisp.dhis.analytics.common.CteContext;
import org.hisp.dhis.analytics.common.EndpointItem;
import org.hisp.dhis.dataelement.DataElementService;
import org.hisp.dhis.db.sql.PostgreSqlBuilder;
import org.hisp.dhis.program.*;
import org.hisp.dhis.setting.SystemSettingsService;
import org.junit.jupiter.api.Test;

/** Executes the production CTE builder with deterministic pre-parsed expression SQL. */
class ProgramIndicatorRuntimeBenchmarkTest {
  @Test
  void generateActualProgramIndicatorSql() throws Exception {
    var service = mock(ProgramIndicatorService.class);
    var builder = new DefaultProgramIndicatorSubqueryBuilder(
        service, mock(SystemSettingsService.class), new PostgreSqlBuilder(),
        mock(DataElementService.class));
    builder.init();
    Program program = new Program();
    program.setUid("BenchProg01");
    Date start = new Date(0), end = new Date(1767225600000L);
    Path out = Path.of(System.getProperty("benchmark.sql.dir"));
    Files.createDirectories(out);
    for(int n : new int[]{1,5,10,20}) {
      var ctx = new CteContext(EndpointItem.ENROLLMENT);
      var ids = new ArrayList<String>();
      for(int i=0;i<n;i++){
        ProgramIndicator pi = new ProgramIndicator();
        String id = String.format(Locale.ROOT,"Pi%09d",i);
        ids.add(id);
        pi.setUid(id);
        pi.setProgram(program);
        pi.setAnalyticsType(AnalyticsType.ENROLLMENT);
        pi.setAggregationType(AggregationType.SUM);
        pi.setAnalyticsPeriodBoundaries(Collections.emptySet());
        String expression = "#{BenchStage1.BenchValue1} + #{BenchStage2.BenchValue2}";
        pi.setExpression(expression);
        String raw = placeholder(id,"BenchStage1","BenchValue1") + " + "
            + placeholder(id,"BenchStage2","BenchValue2");
        when(service.getAnalyticsSqlDeferRelationshipCount(eq(expression),eq(NUMERIC),eq(pi),any(),any(),any()))
            .thenReturn(raw);
        builder.addCte(pi,null,AnalyticsType.ENROLLMENT,start,end,ctx);
      }
      assertEquals(n*3,ctx.getCteKeys().size());
      String defs = ctx.getAliasAndDefinitionSqlMap().entrySet().stream()
          .map(e->e.getKey()+" AS ("+e.getValue().cteDefinitionSql()+")")
          .collect(Collectors.joining(",\n"));
      String output = ids.stream().map(id -> "SELECT '"+id+"' pi, enrollment, value FROM "+id)
          .collect(Collectors.joining(" UNION ALL "));
      String sql = "WITH "+defs+" SELECT pi,enrollment,value FROM ("+output+") results ORDER BY pi,enrollment";
      Files.writeString(out.resolve("pi-"+n+".sql"),sql);
      long joins = ctx.getCteDefinitions().values().stream()
          .mapToLong(s->(s.length()-s.replace("left join","").length())/"left join".length()).sum();
      System.out.printf("RUNTIME_PI indicators=%d joins=%d sql_bytes=%d%n",n,joins,sql.length());
    }
  }
  private String placeholder(String pi,String stage,String de) {
    return "__PSDE_CTE_PLACEHOLDER__(psUid='"+stage+"', deUid='"+de+
        "', offset='0', boundaryHash='noboundaries', piUid='"+pi+"', replaceNulls='true')";
  }
}
