"""The league's own weekly reports: injuries (stage 15) and game officials (stage 16).

``injuries``   ``nfl_injuries``   one row per player per week on the NFL's injury report, 2009 on
``officials``  ``nfl_officials``  one row per official per game, 1999 on

**injuries** reads NFL.com's feed, which keeps every past week, so a season is one request per
season type and no raw copy is needed. Columns and week numbers are nflverse's (its table comes
from the same feed), plus the status of each practice day, which nflverse leaves out.

**officials** reads the crew from the ESPN game summaries ``nfl-raw`` keeps. ESPN lists the whole
crew from 2014 and only the referee before, and about 590 games have nobody. A crew of ESPN's
that is too short, lists someone or a position twice, or has no single referee gives way to
nflverse's crew for the game; ``source`` says which one a game has. Checked 2027-01-02: every game from 2002 has a crew, and 99.5% of ESPN's officials are
in nflverse's list for the game.

Both are rebuilt daily in season by ``nfl_rosters_players_cron.yml``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import polars as pl

REPO = "sportsdataverse/sportsdataverse-data"
#: The feed answers 20 rows unless ``limit`` is sent, and a season has under 7,000.
FEED_LIMIT = 20000
#: NFL.com's club codes that differ from the ones every other nfl_* table uses.
TEAM_FIX = {"AZ": "ARI"}
#: Playoff week of the feed -> round. nflverse numbers these weeks on from the regular season.
ROUNDS = {1: "WC", 2: "DIV", 3: "CON", 4: "SB"}
PRACTICE = {
    "FULL": "Full Participation in Practice",
    "LIMITED": "Limited Participation in Practice",
    "DIDNOT": "Did Not Participate In Practice",
    "WILLNOT": "Will Not Participate In Practice",
}
PRACTICE_DAYS = 4
#: Seven officials work a game; either source leaves one out now and then.
FULL_CREW = 6

INJURIES_SCHEMA = {
    "season": pl.Int64,
    "game_type": pl.String,
    "week": pl.Int64,
    "team": pl.String,
    "gsis_id": pl.String,
    "position": pl.String,
    "full_name": pl.String,
    "first_name": pl.String,
    "last_name": pl.String,
    "report_primary_injury": pl.String,
    "report_secondary_injury": pl.String,
    "report_status": pl.String,
    "practice_primary_injury": pl.String,
    "practice_secondary_injury": pl.String,
    "practice_status": pl.String,
    **{
        f"practice_{i}_{c}": t
        for i in range(1, PRACTICE_DAYS + 1)
        for c, t in (("date", pl.Date), ("status", pl.String))
    },
}
OFFICIALS_SCHEMA = {
    "season": pl.Int64,
    "season_type": pl.String,
    "week": pl.Int64,
    "game_id": pl.Int64,
    "nflverse_game_id": pl.String,
    "home_team": pl.String,
    "away_team": pl.String,
    "official_name": pl.String,
    "position": pl.String,
    "position_id": pl.Int64,
    "crew_order": pl.Int64,
    "official_id": pl.String,
    "jersey_number": pl.Int64,
    "source": pl.String,
}


def injury_rows(items: list[dict]) -> pl.DataFrame:
    """The feed's records as the published table."""
    rows = []
    for x in items:
        post = x["seasonType"] == "POST"
        last_regular = 18 if x["season"] >= 2021 else 17
        team = x["team"]["currentLogo"].rsplit("/", 1)[-1]
        who, hurt, worked = x["person"], x["injuries"] or [], x["practices"] or []
        days = sorted(x["practiceDays"] or [], key=lambda d: d["date"])
        if len(days) > PRACTICE_DAYS:
            raise ValueError(f"{who['displayName']}, week {x['week']}: {len(days)} practice days")
        row = {
            "season": x["season"],
            "game_type": ROUNDS[x["week"]] if post else "REG",
            "week": x["week"] + (last_regular if post else 0),
            "team": TEAM_FIX.get(team, team),
            "gsis_id": who.get("gsisId"),
            "position": x["position"],
            "full_name": who["displayName"],
            "first_name": who["firstName"],
            "last_name": who["lastName"],
            "report_primary_injury": hurt[0] if hurt else None,
            "report_secondary_injury": hurt[1] if len(hurt) > 1 else None,
            "report_status": x["injuryStatus"].title() if x["injuryStatus"] else None,
            "practice_primary_injury": worked[0] if worked else None,
            "practice_secondary_injury": worked[1] if len(worked) > 1 else None,
            "practice_status": PRACTICE.get(x["practiceStatus"], x["practiceStatus"]),
        }
        for i, day in enumerate(days, start=1):
            row[f"practice_{i}_date"] = dt.date.fromisoformat(day["date"])
            row[f"practice_{i}_status"] = PRACTICE.get(day["status"], day["status"])
        rows.append({c: row.get(c) for c in INJURIES_SCHEMA})
    return pl.DataFrame(rows, schema=INJURIES_SCHEMA).sort("week", "team", "last_name", "gsis_id")


def build_injuries(season: int) -> pl.DataFrame:
    from sportsdataverse.nfl import nfl_headers_gen, nfl_injuries

    headers, items = nfl_headers_gen(), []
    for season_type in ("REG", "POST"):
        raw = nfl_injuries(
            season=season,
            season_type=season_type,
            week=None,
            headers=headers,
            return_parsed=False,
            params={"limit": FEED_LIMIT},
        )
        if (raw.get("pagination") or {}).get("token"):
            raise ValueError(f"{season} {season_type}: more than {FEED_LIMIT} rows, read the rest")
        items += raw["injuries"]
    return injury_rows(items)


def game_columns(game: dict) -> dict:
    """The game's own columns, from its row of nfl-raw's crosswalk."""
    return {
        "season": game["season"],
        "season_type": "POST" if game["season_type"] == 3 else "REG",
        "week": int(game["game_id"].split("_")[1]),
        "game_id": game["espn_event_id"],
        "nflverse_game_id": game["game_id"],
        "home_team": game["home_nflverse"],
        "away_team": game["away_nflverse"],
    }


def official_rows(game: dict, summary: dict | None) -> list[dict]:
    """One game's crew; ``game`` is its row of nfl-raw's crosswalk."""
    crew = ((summary or {}).get("gameInfo") or {}).get("officials") or []
    return [
        {
            **game_columns(game),
            "official_name": o["fullName"],
            "position": (o.get("position") or {}).get("name"),
            "position_id": int(o["position"]["id"]) if o.get("position") else None,
            "crew_order": o.get("order"),
            "official_id": None,
            "jersey_number": None,
            "source": "espn",
        }
        for o in crew
    ]


def fill_crews(espn: pl.DataFrame, games: pl.DataFrame, nflverse: pl.DataFrame) -> pl.DataFrame:
    """ESPN's crews with the short or wrong ones replaced by nflverse's, and its ids on the rest.

    ``games`` has one row per game played (the game columns of the table); ``nflverse`` is
    ``load_nfl_officials`` for the season.
    """
    nv = nflverse.select(
        pl.col("game_id").alias("nflverse_game_id"),
        "official_name",
        "position",
        "official_id",
        pl.col("jersey_number").cast(pl.Int64),
    ).unique(["nflverse_game_id", "official_name"], keep="first", maintain_order=True)
    full = nv.group_by("nflverse_game_id").agg(
        ((pl.len() >= FULL_CREW) & ((pl.col("position") == "Referee").sum() == 1)).alias("full"),
        pl.len().alias("size"),
    )
    good = espn.group_by("nflverse_game_id").agg(
        (
            (pl.len() >= FULL_CREW)
            & ((pl.col("position") == "Referee").sum() == 1)
            & (pl.col("position").n_unique() == pl.len())
            & (pl.col("official_name").n_unique() == pl.len())
        ).alias("good"),
        pl.len().alias("espn_size"),
    )
    short = (
        games.select("nflverse_game_id")
        .join(good, on="nflverse_game_id", how="left")
        .join(full, on="nflverse_game_id", how="inner")
        .filter(
            ~pl.col("good").fill_null(False),
            pl.col("full") | (pl.col("size") > pl.col("espn_size").fill_null(0)),
        )
    )
    filled = (
        games.join(short, on="nflverse_game_id", how="semi")
        .join(nv, on="nflverse_game_id", how="inner")
        .with_columns(
            pl.lit(None, pl.Int64).alias("position_id"),
            pl.lit(None, pl.Int64).alias("crew_order"),
            pl.lit("nflverse").alias("source"),
        )
        .select(list(OFFICIALS_SCHEMA))
    )
    ids = nv.select(
        "nflverse_game_id",
        pl.col("official_name").str.to_lowercase().alias("name"),
        "official_id",
        "jersey_number",
    ).unique(["nflverse_game_id", "name"], keep="none")
    kept = (
        espn.join(short, on="nflverse_game_id", how="anti")
        .drop("official_id", "jersey_number")
        .with_columns(pl.col("official_name").str.to_lowercase().alias("name"))
        .join(ids, on=["nflverse_game_id", "name"], how="left")
        .select(list(OFFICIALS_SCHEMA))
    )
    return pl.concat([kept, filled])


def build_officials(season: int, raw_dir: str | None = None) -> pl.DataFrame:
    from nfl_espn_build.ingest import EspnStore, resolve_raw_root
    from sportsdataverse.nfl import load_nfl_officials

    store = EspnStore(resolve_raw_root(raw_dir))
    if not store.crosswalk_games():
        raise FileNotFoundError(f"no crosswalk/games.json under {store.root}")
    # the crosswalk also lists preseason and Pro Bowl games; only real ones have an nflverse id
    games = [
        g
        for g in store.season_events(season)
        if g.get("game_id") and g["season_type"] in (2, 3) and g["status"] == "STATUS_FINAL"
    ]
    with ThreadPoolExecutor(max_workers=8) as pool:
        bodies = list(
            pool.map(lambda g: store._read(f"raw/{season}/{g['espn_event_id']}.json.gz"), games)
        )
    crews = [official_rows(g, body) for g, body in zip(games, bodies)]
    espn = pl.DataFrame([r for crew in crews for r in crew], schema=OFFICIALS_SCHEMA).unique()
    played = pl.DataFrame([game_columns(g) for g in games])
    nflverse = load_nfl_officials().filter(pl.col("season") == season)
    df = fill_crews(espn, played, nflverse) if games else espn
    logging.info(
        "season %s: %d games, %d without a crew in ESPN, %d in the table",
        season,
        len(games),
        crews.count([]),
        df["game_id"].n_unique(),
    )
    return df.sort("week", "game_id", "crew_order", "official_name")


#: table -> (release tag, file stem, first season, row key)
TABLES = {
    "injuries": ("nfl_injuries", "injuries", 2009, ("week", "gsis_id", "team")),
    "officials": (
        "nfl_officials",
        "officials",
        1999,
        ("game_id", "official_name", "position"),
    ),
}


def main(table: str, argv: list[str] | None = None) -> int:
    tag, stem, floor, key = TABLES[table]
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--seasons", required=True, help="Single year (2026) or range (2009:2026).")
    p.add_argument("--out", default=f"out/{tag}")
    p.add_argument("--raw-dir", default=None, help="officials: nfl-raw checkout or URL.")
    p.add_argument("--publish", action="store_true", help=f"Upload to {REPO}@{tag}.")
    p.add_argument("--dry-run", action="store_true", help="With --publish: plan only.")
    p.add_argument("--repo", default=REPO)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    from importlib.metadata import version

    from nfl_espn_build.config import processing_version
    from nfl_team_summaries.team_boards import Board, _publish

    from .seasons import write_formats

    stamp = {
        "processing_version": processing_version(),
        "sportsdataverse_version": version("sportsdataverse"),
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    start, _, end = args.seasons.partition(":")
    sets, failed = [], []
    for season in range(max(floor, int(start)), int(end or start) + 1):
        try:
            df = (
                build_injuries(season)
                if table == "injuries"
                else build_officials(season, args.raw_dir)
            )
            if df.is_empty():
                logging.warning("season %s: no rows yet; nothing written", season)
                continue
            if df.select(key).is_duplicated().any():
                raise ValueError(f"season {season}: repeated {key}")
            meta = {**stamp, "season": str(season)}
            sets.append(write_formats(df, Path(args.out), f"{stem}_{season}", metadata=meta))
            logging.info("season %s: %s %d rows", season, tag, df.height)
        except Exception:
            logging.exception("season %s: %s NOT written", season, tag)
            failed.append(season)
    if args.publish and sets:
        _publish(Board(stage="", tag=tag, fn="", season_types=()), sets, args.repo, args.dry_run)
    return 1 if failed else 0
