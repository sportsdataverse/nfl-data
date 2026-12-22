"""Real 1999 Shield plays and independent player oracles. See tests/fixtures/shield_1999.md."""

from pathlib import Path

import polars as pl
import pytest
from native_pbp.cli import (
    _JERSEY_COLUMNS,
    _PLAYER_ID_COLUMNS,
    _add_player_ids,
    _reread_jersey_numbers,
)
from native_pbp.identities import _LEDGER, restore_1999_identities

CAPTURE = Path(__file__).parents[1] / "fixtures" / "shield_1999.parquet"
KEYS = ["game_id", "play_id"]


@pytest.fixture(scope="module")
def plays():
    capture = pl.read_parquet(CAPTURE)
    before = capture.select([c for c in capture.columns if not c.endswith(("_nv", "_r"))])
    return capture, before, restore_1999_identities(before)


def test_every_recovered_role_matches_nflverse_and_preserves_the_play(plays):
    oracle, before, after = plays
    assert after.schema == before.schema
    assert after.select(*KEYS, "qb_scramble").equals(before.select(*KEYS, "qb_scramble"))
    assert after.height == after.n_unique(KEYS) == 372
    touched = before["desc"].ne_missing(after["desc"])
    assert touched.sum() == 366
    assert touched.equals(
        before["desc_with_jersey_numbers"].ne_missing(after["desc_with_jersey_numbers"])
    )
    assert before.filter(~touched).equals(after.filter(~touched))
    for role, count in (("passer", 169), ("receiver", 142), ("rusher", 114), ("td", 19)):
        pid, name = f"{role}_player_id", f"{role}_player_name"
        changed = before[pid].ne_missing(after[pid])
        assert changed.sum() == count
        assert changed.equals(before[name].ne_missing(after[name]))
        for col in (pid, name):
            assert after[col].filter(changed).equals(oracle[col + "_nv"].filter(changed))
        for player, text, jersey_text, reference in zip(
            after[name].filter(changed),
            after["desc"].filter(changed),
            after["desc_with_jersey_numbers"].filter(changed),
            oracle["desc_nv"].filter(changed),
            strict=True,
        ):
            assert text.count(player) == jersey_text.count(player) == reference.count(player) > 0


def test_aliases_match_clean_pbp_without_cross_game_leakage(plays):
    oracle, before, after = plays
    for col in _PLAYER_ID_COLUMNS:
        changed = before[col].ne_missing(after[col])
        assert changed.sum() == {"passer": 176, "rusher": 107, "receiver": 142}[col.split("_")[0]]
        assert after[col].filter(changed).equals(oracle[col + "_r"].filter(changed))
    # Seven recovered rushing stats are scrambles. nflfastR #536 assigns the
    # player to the passer alias, including the six charted after the fact.
    scramble = after.filter(
        pl.col("qb_scramble") == 1,
        pl.col("rusher_player_id").is_not_null(),
        before["desc"].ne_missing(after["desc"]),
    )
    assert scramble.height == 7
    assert scramble["passer_id"].equals(scramble["rusher_player_id"])
    assert scramble["rusher_id"].null_count() == 7
    # Faulk's pass in STL at DET must not supply a passer on other carries.
    runs = after.filter(pl.col("rusher_player_name") == "M.Faulk", pl.col("qb_scramble") == 1)
    assert runs.height == runs["passer_id"].null_count() == 5
    other = after.filter(pl.col("game_id") == "1999_10_DET_ARI", pl.col("play_id") == 787)
    assert other["receiver_id"].to_list() == [None]


def test_repaired_names_carry_their_jersey_number(plays):
    _, before, after = plays
    # The capture has neither column. clean_pbp needs both present, and the numbers come from the text alone.
    extra = {"season": pl.lit(1999), "posteam": pl.lit(None, pl.String)}
    before, after = (d.with_columns(**extra) for d in (before, after))
    stale = _add_player_ids(before).select(*KEYS, *_JERSEY_COLUMNS)
    fixed = _reread_jersey_numbers(after.join(stale, on=KEYS, how="left", maintain_order="left"))
    # Shield's own box number for each repaired role is the oracle.
    ledger = pl.read_csv(_LEDGER).filter(pl.col("role") != "td").select(*KEYS, "role", "jersey")
    for role, missing in (("passer", 169), ("receiver", 142), ("rusher", 98)):
        col = f"{role}_jersey_number"
        rows = ledger.filter(pl.col("role") == role).drop("role")
        assert rows.join(stale, on=KEYS)[col].null_count() >= missing
        got = rows.join(fixed, on=KEYS).filter(pl.col(col).is_not_null())
        assert got.height >= missing
        assert got["jersey"].equals(got[col])
    # no number read before the repair is lost
    for col in _JERSEY_COLUMNS:
        kept = stale[col].is_not_null()
        assert fixed[col].filter(kept).null_count() == 0
    # nothing but the numbers moves
    assert fixed.select(after.columns).equals(after)


def test_shared_jersey_and_scoring_roles(plays):
    _, before, after = plays
    game = before.filter(pl.col("game_id") == "1999_09_STL_DET")
    subset = restore_1999_identities(game.reverse())
    assert subset.equals(after.filter(pl.col("game_id") == "1999_09_STL_DET").reverse())
    collisions = subset.filter(pl.col("play_id").is_in([1136, 1838, 2286, 3375, 3808]))
    assert collisions.height == 5
    for desc in collisions["desc"]:
        assert desc.count("M.Faulk") == 1
        assert "[28]" in desc.split("yards (")[-1]
    td = after.filter(pl.col("game_id") == "1999_01_DAL_WAS", pl.col("play_id") == 465)
    assert td.select("passer_player_name", "receiver_player_name", "td_player_name").row(0) == (
        "T.Aikman",
        "D.LaFleur",
        "D.LaFleur",
    )


def test_reject_duplicate_or_already_reconciled_captures(plays):
    _, before, after = plays
    with pytest.raises(ValueError, match="Duplicate"):
        restore_1999_identities(pl.concat([before, before]))
    with pytest.raises(ValueError, match="play changed"):
        restore_1999_identities(after)


def test_publication_requires_every_reviewed_play_and_role(plays, tmp_path):
    from native_pbp.identities import identity_problems
    from nfl_model_publish import cli

    _, before, after = plays
    path = tmp_path / "model_pbp_1999.parquet"
    after.write_parquet(path)
    assert identity_problems(tmp_path) == []
    # Drop a real scoring play while retaining every game in the capture.
    scoring = (pl.col("game_id") == "1999_01_DAL_WAS") & (pl.col("play_id") == 465)
    subset = after.filter(~scoring)
    assert set(subset["game_id"]) == set(after["game_id"])
    subset.write_parquet(path)
    assert "found 365 distinct" in identity_problems(tmp_path)[0]
    for command in ("pbp", "seasons"):
        assert cli.main([command, "--dry-run", "--parquet-dir", str(tmp_path)]) == 1

    pl.concat([after, after.filter(scoring)]).write_parquet(path)
    assert "366 distinct in 367 rows" in identity_problems(tmp_path)[0]
    # The original play has the right key but lacks all three recovered roles.
    pl.concat([subset, before.filter(scoring)]).write_parquet(path)
    assert set(identity_problems(tmp_path)) == {
        f"1999: missing reviewed {role} identity on 1999_01_DAL_WAS 465"
        for role in ("passer", "receiver", "td")
    }
