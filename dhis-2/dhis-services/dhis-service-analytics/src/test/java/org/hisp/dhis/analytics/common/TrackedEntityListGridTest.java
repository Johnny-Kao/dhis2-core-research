/*
 * Copyright (c) 2004-2022, University of Oslo
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions are met:
 *
 * 1. Redistributions of source code must retain the above copyright notice, this
 * list of conditions and the following disclaimer.
 *
 * 2. Redistributions in binary form must reproduce the above copyright notice,
 * this list of conditions and the following disclaimer in the documentation
 * and/or other materials provided with the distribution.
 *
 * 3. Neither the name of the copyright holder nor the names of its contributors
 * may be used to endorse or promote products derived from this software without
 * specific prior written permission.
 *
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
 * ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
 * WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
 * DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR
 * ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
 * (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
 * LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
 * ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
 * (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
 * SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
 */
package org.hisp.dhis.analytics.common;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.spy;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.Arrays;
import java.util.List;
import java.util.Map;
import org.hisp.dhis.analytics.common.params.CommonParsedParams;
import org.hisp.dhis.analytics.common.params.dimension.DimensionIdentifier;
import org.hisp.dhis.analytics.common.params.dimension.DimensionParam;
import org.hisp.dhis.analytics.common.query.jsonextractor.SqlRowSetJsonExtractorDelegator;
import org.hisp.dhis.analytics.trackedentity.TrackedEntityQueryParams;
import org.hisp.dhis.analytics.trackedentity.TrackedEntityRequestParams;
import org.hisp.dhis.common.GridHeader;
import org.hisp.dhis.common.ValueType;
import org.junit.jupiter.api.Test;

class TrackedEntityListGridTest {
  @Test
  void resolvesMetadataOncePerColumnWithoutChangingValues() {
    var parsed = spy(CommonParsedParams.builder()
        .dimensionIdentifiers(List.of(
            dimension("number", ValueType.NUMBER, false, false),
            dimension("number", ValueType.TEXT, false, false),
            dimension("legend", ValueType.NUMBER, true, false),
            dimension("option", ValueType.NUMBER, false, true)))
        .build());
    var grid = grid(parsed);
    for (String name : List.of("number", "legend", "option", "unknown")) {
      grid.addHeader(new GridHeader(name));
    }
    var rs = mock(SqlRowSetJsonExtractorDelegator.class);
    when(rs.next()).thenReturn(true, true, false);
    when(rs.getObject("number")).thenReturn("1.234", null);
    when(rs.getObject("legend.legend")).thenReturn("L1", "L2");
    when(rs.getObject("option")).thenReturn("2.345", "3.456");
    when(rs.getObject("unknown")).thenReturn("4.567", "5.678");
    when(rs.getRowContextItem("number", 0)).thenReturn(Map.of("0", "SET"), Map.of("0", "NOT_SET"));

    grid.addNamedRows(rs);

    assertEquals(List.of(1.23, "L1", "2.345", "4.567"), grid.getRows().get(0));
    assertEquals(Arrays.asList(null, "L2", "3.456", "5.678"), grid.getRows().get(1));
    assertEquals(Map.of(0, Map.of("0", "SET"), 1, Map.of("0", "NOT_SET")), grid.getRowContext());
    verify(parsed, times(12)).streamDimensions();
  }

  @Test
  void emptyResultDoesNotResolveColumnMetadata() {
    var parsed = spy(CommonParsedParams.builder().build());
    var grid = grid(parsed);
    grid.addHeader(new GridHeader("number"));
    var rs = mock(SqlRowSetJsonExtractorDelegator.class);
    when(rs.next()).thenReturn(false);

    grid.addNamedRows(rs);

    assertEquals(0, grid.getRows().size());
    verify(parsed, times(0)).streamDimensions();
  }

  private TrackedEntityListGrid grid(CommonParsedParams parsed) {
    return new TrackedEntityListGrid(
        ContextParams.<TrackedEntityRequestParams, TrackedEntityQueryParams>builder()
            .commonParsed(parsed)
            .commonRaw(new CommonRequestParams())
            .build());
  }

  @SuppressWarnings("unchecked")
  private DimensionIdentifier<DimensionParam> dimension(
      String key, ValueType type, boolean legend, boolean option) {
    DimensionIdentifier<DimensionParam> identifier = mock(DimensionIdentifier.class);
    DimensionParam dimension = mock(DimensionParam.class);
    when(identifier.getKey()).thenReturn(key);
    when(identifier.toString()).thenReturn(key);
    when(identifier.hasLegendSet()).thenReturn(legend);
    when(identifier.hasOptionSet()).thenReturn(option);
    when(identifier.getDimension()).thenReturn(dimension);
    when(dimension.getValueType()).thenReturn(type);
    return identifier;
  }
}
