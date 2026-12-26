# PostgreSQL analytics export B — local differential results

The exact full-export comparison failed in all three runs, including the baseline repeat. Each pair matched all 4,933,886 input rows and had 4,902,934 full-export rows per side. No keys were missing, no duplicate keys changed, and column order and types matched. The differences were limited to statistics. The baseline repeat shows that an exact mismatch can occur without the candidate. These runs do not establish candidate equivalence.

- DHIS2 source: `716a10a773d8d90d30ce6561455b4010b43718b5`
- Research revision: `55873eee8136d66e49167bebca15e05a8f37325a`
- Fixture: Sierra Leone 2.39.6 analytics benchmark, SHA-256 `96b1d935e6d93306f176f5587fe02bda236618a83bf6a7b10cc24f8919c0f883`
- Method: local PostgreSQL runs using the [comparison script](analytics-export-b-diagnose.py) and [candidate patch](analytics-export-b-apply.py). Each variant used a fresh copy of the seed database. The local launcher reused build artifacts. These are archived results, not a new run.

| Run | Pair | Equal full rows | Changed keys | std_dev | avg_middle_value |
| --- | --- | ---: | ---: | ---: | ---: |
| 20261216234258-99216 | baseline vs candidate | 2950649 | 1952285 | 1952212 | 208 |
| 20261217001154-26269 | baseline vs baseline2 | 2940728 | 1962206 | 1962119 | 213 |
| 20261217011408-80579 | baseline vs candidate | 3023765 | 1879169 | 1879070 | 168 |

The maximum absolute differences were 2e-12 for `std_dev` and 1e-13 for `avg_middle_value` in each run. Field counts can overlap. Input hashes match within each pair, but the third run has a different input hash from the first two. Compare variants within runs.

## Recorded SHA-256 checksums

These checksums cover the uncompressed sorted exports. The record excludes row data, samples and logs.

| Run | Variant | Input | Full export |
| --- | --- | --- | --- |
| 20261216234258-99216 | baseline | `af6e4cfa22902c8592bb1d77ad80ae878897a5a25d7f4d2376d82b291bd59168` | `044f53b6123b7b7651197832931d36e609a0845d7474b332ef1bd909934fc62c` |
| 20261216234258-99216 | candidate | `af6e4cfa22902c8592bb1d77ad80ae878897a5a25d7f4d2376d82b291bd59168` | `2d70441d118a4867720da234dc33f2c2212a611bcd89e0ce5f7c292c80a180d9` |
| 20261217001154-26269 | baseline | `af6e4cfa22902c8592bb1d77ad80ae878897a5a25d7f4d2376d82b291bd59168` | `349d2ccc228bfbdd9322a5c057e48df027ec3dbb3e09fa5e4f0eb027e0aee865` |
| 20261217001154-26269 | baseline2 | `af6e4cfa22902c8592bb1d77ad80ae878897a5a25d7f4d2376d82b291bd59168` | `25cb63860a1ebbf5663ac5ece753a46bd26461449dc90fc4b74891cb4b56998c` |
| 20261217011408-80579 | baseline | `327a38666295fa4da7333635516c523b07c6493e77f6ad894d4489a3c43063c8` | `180998f8aceccc6c14b4a11969fabf702904feccea37e1dcf8b94bbcccfa4671` |
| 20261217011408-80579 | candidate | `327a38666295fa4da7333635516c523b07c6493e77f6ad894d4489a3c43063c8` | `ea506711ec353af15143d66c5b4d23d2dc7441596033450d85bbb509772058bf` |
