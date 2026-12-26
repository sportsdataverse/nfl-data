# Historical NFL play coverage

## 2014 week 16, Philadelphia at Washington

The [site summary](https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event=400554366)
has scores and boxes but lacks the play tree. Use a checkout containing
[sportsdataverse/nfl-raw#9](https://github.com/sportsdataverse/nfl-raw/pull/9).
The recovery is local to event 400554366 when its drive tree is absent.
The captured Core page supplies the plays, including ESPN drive references.
The [NFL gamebook](https://www.nflgsis.com/2014/Reg/16/56396/Gamebook.pdf)
supplies the missing drive facts. The 22 individual drive endpoints returned
404. The original site header is unchanged on disk. The derived summary
identifies the play source as `espn_core_gamebook_v1`.

The reader checks both supplemental JSON digests, the event and score,
the slim archive's ordered IDs and sequences, and all nine scoring plays.
It excludes the coin toss and groups the 188 remaining records by drive
in gamebook order. Sort each group by numeric sequence number. Core arrival
order and numeric play ID each misorder a different Week 16 control game.
There is one verified exception in this game. The gamebook and native
play sequence place Ertz's ten-yard catch (4005543661960) after the offsetting
penalties and before 4005543661908 at 1:28 of the second quarter. Core filed
it after two subsequent completions. The processor sorts by play ID and
uses sequence rank separately for end spots. Give this play a temporary
ordering key in both sorts and in the participant join. Restore both ESPN
identifiers before QA and export. The processor emits 184 plays. The standard box, QA, season coverage and
Paper Index checks still run. A missing recovery input or a changed digest
requires investigation. Do not publish a box-only replacement.

Drive 11 is a kickoff lost before an offensive snap. Drive 15 includes
a four-yard loss on an aborted snap. The chart records net movement of
64 yards including penalties. Do not substitute team rushing yards for
drive movement. The second-quarter kneel is a rush but is excluded from
scrimmage plays by the pinned processor. All rushes reconcile to 31 for
134 yards and 29 for 100. The scrimmage-only comparison warns on that kneel.

The full 2014 cut requires 268 games including the Pro Bowl. The incomplete
NYJ at BUF postponement (400554331) has no team statistics and is excluded
from the completed-game count. No completed 2014 stubs are allowed.

## 2004 week 5, the six games of October 10

ESPN's summaries of 241010006, 241010011, 241010017, 241010018, 241010023 and
241010034 stop after 13 to 20 plays. Its Core play lists are whole, with the
same words and ids. `python/nfl_espn_build/data/core_plays_2004.json.gz` holds
them as served on December 26, 2026, and `core_plays.py` rebuilds the drives.
The Core drive lists are cut off too, so a play's drive comes from its id.

As in every other 2004 summary, the kickoff that starts a half or overtime is
left out. Three places are corrected from the native play-by-play. Two catches
(plays 2410100110808 and 2410100173001) start a yard farther out, because from
ESPN's spot they read as touchdowns. In TB at NO, New Orleans has a first down
at the 3 after a third-quarter penalty, where ESPN has a turnover on downs.
Raise `CORE_REV` with any change here so that the cached finals rebuild.

## 2005 week 2, Giants at New Orleans

Event 250919018 maps to `2005_02_NYG_NO`. Both the archived and live ESPN
summaries lack play rows. The Core collection and all 22 linked play lists
were empty on December 19, 2026. GSIS text fill needs existing ESPN play
records. Keep the boxes and native model data. Exclude the game from both
sides of the Paper Index win calculation. NYG has 10 wins over 15 scored
games and NO has three over 15. Revisit if a verified play feed appears.

## Offline checks

The fixture directory `tests/fixtures/espn_recovery` contains only real files
from nfl-raw at a06f8cc5. The tests run without a sibling checkout. For a
full local replay use a fresh output directory, the complete raw checkout,
and the normal pinned environment. Leave upload flags off. The shell
example sets the import path for one command. In PowerShell set
`$env:PYTHONPATH = (Resolve-Path python).Path` before invoking `uv`.

```sh
uv run --frozen pytest -q tests/test_phi_was.py
PYTHONPATH=python uv run --frozen python -m nfl_espn_build --dataset all -s 2014 --raw-dir ../nfl-raw --cache-dir .cache/phi-was --out out/phi-was --no-careers --gate-season
```

Compare unaffected game rows with the live season, validate league rankings,
rebuild the two affected coach careers from all coach seasons and recompute
rolling windows from 2014 through the latest season. Reconcile the team
summary luck fields against the regular-season Paper Index and the ledger
before any separate approval to publish.
