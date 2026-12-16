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
# Adapt only the direct helper call to the baseline signature. The actual tested
# addCte method and the new regression assertion are unchanged.
old = """builder.buildLeftJoinsForAllValueCtes(
            localCteContext, Set.of(varAlias, psdeAlias1, psdeAlias2, d2FuncAlias));"""
assert source.count(old) == 1
source = source.replace(old, "builder.buildLeftJoinsForAllValueCtes(localCteContext);")
assert 'assertFalse(mainPiSql.contains("left join " + unrelatedAlias + " "));' in source
path.write_text(source)
