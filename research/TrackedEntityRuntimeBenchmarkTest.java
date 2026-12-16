package org.hisp.dhis.analytics.common;

import static org.junit.jupiter.api.Assertions.assertEquals;
import java.lang.management.ManagementFactory;
import java.sql.Types;
import java.util.*;
import java.security.MessageDigest;
import java.nio.charset.StandardCharsets;
import javax.sql.rowset.CachedRowSet;
import javax.sql.rowset.RowSetMetaDataImpl;
import javax.sql.rowset.RowSetProvider;
import org.hisp.dhis.analytics.common.params.CommonParsedParams;
import org.hisp.dhis.analytics.common.params.dimension.*;
import org.hisp.dhis.analytics.common.query.jsonextractor.SqlRowSetJsonExtractorDelegator;
import org.hisp.dhis.analytics.trackedentity.TrackedEntityQueryParams;
import org.hisp.dhis.analytics.trackedentity.TrackedEntityRequestParams;
import org.hisp.dhis.common.GridHeader;
import org.hisp.dhis.common.IdScheme;
import org.hisp.dhis.common.QueryItem;
import org.hisp.dhis.common.ValueType;
import org.hisp.dhis.dataelement.DataElement;
import org.hisp.dhis.program.Program;
import org.hisp.dhis.program.ProgramStage;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.support.rowset.ResultSetWrappingSqlRowSet;

class TrackedEntityRuntimeBenchmarkTest {
  private static final String PROGRAM = "PrOgRaM0001", STAGE = "StAgE000001";
  record Sample(double wall, double cpu, long bytes, String digest) {}

  @Test
  void benchmarkActualGridAndJsonExtraction() throws Exception {
    for (int[] size : new int[][] {{1,10,1},{100,10,2},{1000,30,8},{2000,60,12}}) {
      measure(size[0], size[1], size[2]);
    }
  }

  private static void measure(int rows, int cols, int events) throws Exception {
    Program program = new Program();
    program.setUid(PROGRAM);
    ProgramStage stage = new ProgramStage();
    stage.setUid(STAGE);
    List<DimensionIdentifier<DimensionParam>> dims = new ArrayList<>();
    for (int c = 0; c < cols; c++) {
      DataElement de = new DataElement();
      de.setUid(String.format(Locale.ROOT,"D%010d",c));
      de.setValueType(c % 2 == 0 ? ValueType.NUMBER : ValueType.TEXT);
      dims.add(DimensionIdentifier.of(ElementWithOffset.of(program),
          ElementWithOffset.of(stage), DimensionParam.ofObject(new QueryItem(de),
          DimensionParamType.DIMENSIONS, IdScheme.UID, List.of())));
    }
    try (CachedRowSet rs = RowSetProvider.newFactory().createCachedRowSet()) {
      RowSetMetaDataImpl meta = new RowSetMetaDataImpl();
      meta.setColumnCount(1);
      meta.setColumnName(1,"enrollments");
      meta.setColumnLabel(1,"enrollments");
      meta.setColumnType(1,Types.VARCHAR);
      rs.setMetaData(meta);
      for(int r=0;r<rows;r++) {
        rs.moveToInsertRow();
        rs.updateString(1,document(r,cols,events));
        rs.insertRow();
      }
      rs.moveToCurrentRow();
      var context = ContextParams.<TrackedEntityRequestParams, TrackedEntityQueryParams>builder()
          .commonParsed(CommonParsedParams.builder().dimensionIdentifiers(dims).build())
          .commonRaw(new CommonRequestParams()).build();
      var samples = new ArrayList<Sample>();
      String expected = null;
      // Three warm-up iterations, seven measured iterations; allocation is current thread only.
      for (int i=0;i<10;i++) {
        rs.beforeFirst();
        var grid = new TrackedEntityListGrid(context);
        for(var d:dims) grid.addHeader(new GridHeader(d.getKey()));
        var delegate = new SqlRowSetJsonExtractorDelegator(new ResultSetWrappingSqlRowSet(rs), dims);
        var bean = (com.sun.management.ThreadMXBean) ManagementFactory.getThreadMXBean();
        if(!bean.isThreadAllocatedMemoryEnabled()) bean.setThreadAllocatedMemoryEnabled(true);
        long tid=Thread.currentThread().getId(), a=bean.getThreadAllocatedBytes(tid);
        long cpu=bean.getCurrentThreadCpuTime(), start=System.nanoTime();
        grid.addNamedRows(delegate);
        double wallMs=(System.nanoTime()-start)/1e6;
        double cpuMs=(bean.getCurrentThreadCpuTime()-cpu)/1e6;
        long allocated=bean.getThreadAllocatedBytes(tid)-a;
        assertEquals(rows,grid.getRows().size());
        assertEquals(cols,grid.getHeaders().size());
        for(var row:grid.getRows()) assertEquals(cols,row.size());
        String checksum = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
            .digest((grid.getRows().toString()+new TreeMap<>(grid.getRowContext())).getBytes(StandardCharsets.UTF_8)));
        if(expected==null)expected=checksum;
        else assertEquals(expected,checksum);
        if(i>=3)samples.add(new Sample(wallMs,cpuMs,allocated,checksum));
      }
      double[] wall=samples.stream().mapToDouble(Sample::wall).sorted().toArray();
      double[] cpu=samples.stream().mapToDouble(Sample::cpu).sorted().toArray();
      long[] alloc=samples.stream().mapToLong(Sample::bytes).sorted().toArray();
      System.out.printf(Locale.ROOT,"RUNTIME_GRID rows=%d cols=%d events=%d median_ms=%.6f cpu_ms=%.6f alloc_bytes=%d checksum=%s samples=%s%n",
          rows,cols,events,wall[3],cpu[3],alloc[3],expected,Arrays.toString(wall));
    }
  }

  private static String document(int row,int cols,int events) {
    var out=new StringBuilder("[{\"programUid\":\""+PROGRAM+"\",\"enrollmentUid\":\"EnRoLmEnT01\",\"enrollmentDate\":\"2026-01-01T00:00:00\",\"events\":[");
    for(int e=0;e<events;e++) {
      if(e>0)out.append(',');
      // Include missing dates, ties, scheduled events and missing values.
      String date=e%7==0?"null":"\"2026-01-"+String.format(Locale.ROOT,"%02d",1+e/2)+"T00:00:00\"";
      out.append("{\"programStageUid\":\"").append(STAGE).append("\",\"eventUid\":\"E")
          .append(String.format(Locale.ROOT,"%010d",e)).append("\",\"occurredDate\":").append(date)
          .append(",\"orgUnitUid\":\"OrGuNiT0001\",\"eventStatus\":\"")
          .append((row+e)%13==0?"SCHEDULE":"ACTIVE").append("\",\"eventDataValues\":{");
      boolean first=true;
      for(int c=0;c<cols;c++) {
        if((row+c+e)%17==0)continue;
        if(!first)out.append(',');
        first=false;
        out.append('"').append(String.format(Locale.ROOT,"D%010d",c)).append("\":{\"value\":\"")
            .append(row+c+e).append(".123\"}");
      }
      out.append("}}");
    }
    return out.append("]}]").toString();
  }
}
