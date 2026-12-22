# 1999 Shield identities

The six affected games have 431 missing identities and 13 placeholder rusher IDs. The committed CSV supplies the game-specific evidence that is absent from the nightly raw-only cache. It is an extract for these 366 plays. Never apply it as a roster for other plays.

## Reproduce the ledger

From the repository root with the locked environment, set PYTHONPATH to python and run

    python scripts/capture_1999_identities.py /path/to/nfl-raw/nfl /tmp/shield_1999.csv
    git diff --no-index python/native_pbp/shield_1999.csv /tmp/shield_1999.csv

Use [nfl-raw at e771dc54](https://github.com/sportsdataverse/nfl-raw/tree/e771dc54ad975511db29771e592f8181865baa65/nfl). The generator uses the final role-specific stat and a unique exact game, team and jersey match in the corresponding Shield box. Only pass attempts, rush attempts, completions and touchdowns qualify. The context digest covers the two original text fields and the scramble flag so a changed description requires review. The nightly build applies the extract after the team-season lookup and before enrichment. That keeps the recovery local while letting the usual derived player fields and roster numbers follow the recovered IDs.

The freshness gate and the direct pbp and seasons upload paths check the actual 1999 parquet before release. All 366 reviewed plays must occur exactly once with all 444 expected identities, role aliases and name mentions. Partial local builds remain available without upload flags.

## Captured regression sample

The 372 rows in shield_1999.parquet are keyed on game_id and integral play_id. Start with the 366 distinct ledger keys. Add the five M.Faulk runs (1999_03_ATL_STL 2187, 1999_06_STL_ATL 686 and 1999_10_CAR_STL 983, 1098 and 1143) and 1999_10_DET_ARI 787. These are the six plays that would change indirectly if the new identities entered season-wide resolution.

- Original columns come from [model_pbp_1999.parquet at 8d08cfc4](https://github.com/sportsdataverse/nfl-data/blob/8d08cfc41830f051b469480ff1a01a7918c17b34/nfl/model_pbp/model_pbp_1999.parquet), SHA-256 694119d8cf48b83e6c39c2ca3ad938b669037021a28c6293e3f009e8df817703. Retain both description fields, qb_scramble, the four role identity pairs and the three alias pairs.
- The _nv fields are the description and four role pairs from [nflverse play_by_play_1999.parquet](https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_1999.parquet), SHA-256 dcf640fd18e4cdea03dba14c733bbcbd89796f100c509249b6ba5e3cff9e904c. These independently verify every recovered GSIS ID and name.
- The _r fields capture the three alias pairs from R nflfastR 6.0.0. Run clean_pbp on the entire 44,330-row rebuilt season with corrected stat identities and desc set to coalesce(desc_with_jersey_numbers, desc), then join the results by play key. The R oracle checks alias assignment on the repaired inputs. The six charted Banks and Brunell scrambles use the [nflfastR #536](https://github.com/nflverse/nflfastR/pull/536) passer convention. The archived nflverse file still puts them in the rusher alias. The official rusher stats agree in both paths.

For a new capture, compare the real ID pairs and both text fields at every changed key. Check for same-number defenders, repeated mentions on reversals and touchdown plays where the passer and scorer differ. Compare a complete season built from the same raw, schedule and roster inputs on both revisions. Reject any change outside the reviewed plays.
