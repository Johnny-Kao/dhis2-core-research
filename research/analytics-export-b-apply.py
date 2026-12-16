#!/usr/bin/env python3
"""Apply the G2 PostgreSQL-only candidate to the pinned upstream checkout."""
from pathlib import Path
p = Path("source/dhis-2/dhis-services/dhis-service-analytics/src/main/java/org/hisp/dhis/analytics/table/JdbcAnalyticsTableManager.java")
s = p.read_text()
replacements = [
  [
    "import org.hisp.dhis.db.sql.SqlBuilder;",
    "import org.hisp.dhis.db.sql.PostgreSqlBuilder;\nimport org.hisp.dhis.db.sql.SqlBuilder;"
  ],
  [
    "    String intClause = zeroValueClause + numericClause;\n\n    populateTable(",
    "    String intClause = zeroValueClause + numericClause;\n\n    if (sqlBuilder instanceof PostgreSqlBuilder) {\n      populateCombinedTable(params, partition, doubleDataType, intClause);\n      return;\n    }\n\n    populateTable("
  ],
  [
    "  /**\n   * Populates the given analytics table.\n",
    "  /**\n   * Populates PostgreSQL partitions with a single scan. CASE guards numeric conversion\n   * using exactly the same predicates as the four original inserts.\n   */\n  private void populateCombinedTable(\n      AnalyticsTableUpdateParams params,\n      AnalyticsTablePartition partition,\n      String doubleDataType,\n      String numericClause) {\n    String numeric = valueTypePredicate(ValueType.NUMERIC_TYPES) + \" and (\" + numericClause + \")\";\n    String trueValue =\n        valueTypePredicate(Set.of(ValueType.BOOLEAN, ValueType.TRUE_ONLY)) + \" and dv.value = 'true'\";\n    String falseValue = valueTypePredicate(Set.of(ValueType.BOOLEAN)) + \" and dv.value = 'false'\";\n    String text = valueTypePredicate(Sets.union(ValueType.TEXT_TYPES, ValueType.DATE_TYPES));\n\n    String value =\n        \"(case when \" + numeric + \" then cast(dv.value as \" + doubleDataType + \")\"\n            + \" when \" + trueValue + \" then 1\"\n            + \" when \" + falseValue + \" then 0 else null end)\";\n    String textValue = \"(case when \" + text + \" then dv.value else null end)\";\n    String predicate = \"((\" + numeric + \") or (\" + trueValue + \") or (\" + falseValue + \") or (\" + text + \"))\";\n\n    populateTable(params, partition, value, textValue, predicate, null, \"combined\");\n  }\n\n  private String valueTypePredicate(Set<ValueType> valueTypes) {\n    return \"des.valuetype in (\"\n        + quotedCommaDelimitedString(ObjectUtils.asStringList(valueTypes))\n        + \")\";\n  }\n\n  /**\n   * Populates the given analytics table.\n"
  ],
  [
    "    String tableName = partition.getName();\n    String valTypes = quotedCommaDelimitedString(ObjectUtils.asStringList(valueTypes));",
    "    populateTable(\n        params, partition, valueExpression, textValueExpression,\n        valueTypePredicate(valueTypes), whereClause, valueTypes);\n  }\n\n  private void populateTable(\n      AnalyticsTableUpdateParams params,\n      AnalyticsTablePartition partition,\n      String valueExpression,\n      String textValueExpression,\n      String valueTypeCondition,\n      String whereClause,\n      Object valueTypes) {\n    String tableName = partition.getName();"
  ],
  [
    "where des.valuetype in (${valTypes})",
    "where ${valueTypeCondition}"
  ],
  [
    "\"valTypes\", valTypes,",
    "\"valueTypeCondition\", valueTypeCondition,"
  ]
]
for before, after in replacements:
    assert s.count(before) == 1, before
    s = s.replace(before, after)
p.write_text(s)
