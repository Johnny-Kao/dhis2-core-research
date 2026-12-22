"""Inject the exact Staging regression into the unchanged baseline for a RED proof."""
import pathlib
import subprocess
import sys

root = pathlib.Path(sys.argv[1])
revision = sys.argv[2]
relative = pathlib.Path(
    "dhis-2/dhis-services/dhis-service-analytics/src/test/java/org/hisp/dhis/"
    "analytics/event/data/programindicator/DefaultProgramIndicatorSubqueryBuilderTest.java"
)
path = root / relative
source = subprocess.check_output(
    ["git", "-C", str(root), "show", f"{revision}:{relative.as_posix()}"], text=True
)
# Adapt direct helper tests to the one-argument baseline API. The addCte test
# and its unrelated-join assertion remain unchanged.
old_calls = [
    """builder.buildLeftJoinsForValueCtes(
            localCteContext, Set.of(varAlias, psdeAlias1, psdeAlias2, d2FuncAlias));""",
    "builder.buildLeftJoinsForValueCtes(localCteContext, Set.of(referencedAlias))",
]
new_calls = [
    "builder.buildLeftJoinsForAllValueCtes(localCteContext);",
    "builder.buildLeftJoinsForAllValueCtes(localCteContext)",
]
for old, new in zip(old_calls, new_calls):
    assert source.count(old) == 1
    source = source.replace(old, new)
assert 'assertFalse(mainPiSql.contains("left join " + unrelatedAlias + " "));' in source
path.write_text(source)
