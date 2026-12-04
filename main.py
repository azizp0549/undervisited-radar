#!/usr/bin/env python3
"""Undervisited Radar — rank the Roblox games most likely to break out.

Reads one snapshot of Roblox game records and writes a ranked shortlist
of the eligible games (under 25,000 total visits) most likely to pass
100,000 visits within the following 30 days.

Input:  {"snapshot_date": "YYYY-MM-DD", "games": [...]}
         each game: id, name, creator, visits, favorites,
         avg_session_min, days_since_release,
         daily_visits (oldest first, most recent last).
Output: {"ranked": ["g123", "g45", ...]} — at most 10 ids, strongest first;
         an empty list when nothing qualifies.

The model, in one paragraph: a game is a candidate only if it is growing
steadily (a winsorised Theil-Sen slope of log daily visits of at least
6%/day, shrunk when its history is short) and has never jumped more than
2.5x in a single day (a spike is a one-day flash, not growth). A candidate
is picked only when its 30-day projection — recent level compounded at its
slope, times a quality multiplier from favourites share and session
length — covers the visits still needed to reach 100,000; young games
(fewer than 10 active days) must cover twice. Picks are ranked by that
cover ratio, so the surest pick comes first.

Offline, standard library only, deterministic: the same input always
produces the same bytes. The output directory is only ever created, never
removed or chmodded.
"""

import json
import math
import os
import sys

# --- competition constants -------------------------------------------------
TARGET_VISITS = 100_000          # a breakout passes this many visits
ELIGIBLE_MAX = 25_000            # only games below this may be picked
MAX_PICKS = 10
HORIZON_DAYS = 30                # projection horizon, in days

# --- model parameters ------------------------------------------------------
MIN_SLOPE = 0.06                 # slowest growth that can compound to target
MAX_SLOPE = 0.20                 # cap: faster is not more believable
SHRINK_PRIOR = 4.0               # slope shrinks by n_active / (n_active + 4)
SPIKE_MAX_JUMP = 2.5             # a genuine grower never jumps more in a day
WINSOR_MULT = 3.0                # daily counts are capped at 3x the median
YOUNG_ACTIVE = 10                # fewer active days than this = a young game
YOUNG_COVER = 2.0                # ... which must cover twice the need
BASE_COVER = 1.0                 # ... while an established game covers once
FAV_REF = 0.05                   # reference favourites share
FAV_EXP = 0.30                   # its exponent in the quality multiplier
SESSION_REF = 15.0               # reference average session length, minutes
SESSION_EXP = 0.30               # its exponent in the quality multiplier
MULT_MIN = 0.70                  # quality multiplier is clamped to [0.70, 1.40]
MULT_MAX = 1.40


def median(values):
    """Median of a non-empty list of numbers."""
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2:
        return float(ordered[mid])
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def theil_sen_slope(days):
    """Median pairwise slope of log visits over day gaps.

    `days` is the capped daily-visits list. Only pairs of days with a
    positive count contribute (log 0 is undefined); the slope between two
    such days is (log v_j - log v_i) / (j - i). Returns 0.0 when fewer
    than two positive days exist.
    """
    points = [(i, math.log(v)) for i, v in enumerate(days) if v > 0]
    if len(points) < 2:
        return 0.0
    slopes = []
    for a in range(len(points)):
        ia, la = points[a]
        for b in range(a + 1, len(points)):
            ib, lb = points[b]
            slopes.append((lb - la) / (ib - ia))
    return median(slopes)


def max_single_day_jump(days):
    """Largest ratio between one positive day and the next positive day.

    Zero days are skipped (a jump from nothing is not a jump). Returns
    1.0 when fewer than two positive days exist.
    """
    positives = [v for v in days if v > 0]
    if len(positives) < 2:
        return 1.0
    return max(b / a for a, b in zip(positives, positives[1:]))


def quality_multiplier(game):
    """Quality multiplier from favourites share and session length.

    Each factor is a power law against a reference value; the product is
    clamped so a game with no favourites or no session data is penalised
    but not erased.
    """
    visits = game.get("visits") or 0
    fav_share = (game.get("favorites") or 0) / visits if visits > 0 else 0.0
    session = game.get("avg_session_min") or 0.0
    factor = ((fav_share / FAV_REF) ** FAV_EXP) * (
        (session / SESSION_REF) ** SESSION_EXP
    )
    return min(MULT_MAX, max(MULT_MIN, factor))


def projected_visits(level, slope, multiplier):
    """Total visits over the next HORIZON_DAYS days.

    The level compounds daily at `slope`: today's level plus each of the
    next 30 days grown from it (a geometric sum of 31 terms), then the
    quality multiplier is applied. With no growth it is the flat
    level * (days + 1).
    """
    if slope <= 0.0:
        total = level * (HORIZON_DAYS + 1)
    else:
        growth = (1.0 + slope) ** (HORIZON_DAYS + 1)
        total = level * (growth - 1.0) / slope
    return total * multiplier


def score_game(game):
    """Return the cover ratio when the game is a pick, else None.

    A game is picked when it clears, in order: the spike filter, the
    minimum-growth filter, and the cover test (twice the cover for a
    young game). The cover ratio is the projected 30-day visits divided
    by the visits still needed to reach the target.
    """
    daily = game.get("daily_visits") or []
    if not daily:
        return None
    active = [v for v in daily if v > 0]
    n_active = len(active)
    if n_active == 0:
        return None

    # Spike filter: a genuine grower never jumps more than 2.5x in a day.
    if max_single_day_jump(daily) > SPIKE_MAX_JUMP:
        return None

    # Recent level: median of the last three days (robust to one odd day).
    level = median(daily[-3:])

    # Growth: winsorised Theil-Sen slope of log daily visits, clamped,
    # then shrunk when the history is short.
    cap = WINSOR_MULT * median(active)
    capped = [min(v, cap) for v in daily]
    slope = theil_sen_slope(capped)
    slope = min(MAX_SLOPE, max(0.0, slope))
    slope *= n_active / (n_active + SHRINK_PRIOR)
    if slope < MIN_SLOPE:
        return None

    # Cover test: does the 30-day projection reach the target?
    multiplier = quality_multiplier(game)
    projection = projected_visits(level, slope, multiplier)
    needed = TARGET_VISITS - (game.get("visits") or 0)
    if needed <= 0:
        return None
    cover = projection / needed
    threshold = YOUNG_COVER if n_active < YOUNG_ACTIVE else BASE_COVER
    if cover < threshold:
        return None
    return cover


def rank_snapshot(snapshot):
    """Rank the snapshot's eligible games, strongest first."""
    scored = []
    for game in snapshot.get("games") or []:
        visits = game.get("visits")
        if visits is None or visits >= ELIGIBLE_MAX:
            continue
        cover = score_game(game)
        if cover is not None:
            scored.append((game["id"], cover))
    scored.sort(key=lambda item: (-item[1], item[0]))
    return [game_id for game_id, _ in scored[:MAX_PICKS]]


def resolve_paths(argv):
    """Work out the input and output paths.

    Explicit paths on the command line win. Otherwise a single *.in file
    in the input directory (MAKEFUN_INPUT_DIR, default /input) is read
    and its answer written beside it in the output directory
    (MAKEFUN_OUTPUT_DIR, default /output). With neither, stdin/stdout
    are used. An output path of None means "write to stdout".
    """
    if len(argv) >= 3:
        return argv[1], argv[2]
    if len(argv) == 2:
        return argv[1], None
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    try:
        inputs = sorted(name for name in os.listdir(in_dir) if name.endswith(".in"))
    except OSError:
        inputs = []
    if inputs:
        name = inputs[0]
        stem = name[: -len(".in")]
        return os.path.join(in_dir, name), os.path.join(out_dir, stem + ".out")
    return None, None


def main(argv):
    in_path, out_path = resolve_paths(argv)
    if in_path is None:
        text = sys.stdin.read()
    else:
        with open(in_path, "r", encoding="utf-8") as handle:
            text = handle.read()
    snapshot = json.loads(text)
    answer = json.dumps({"ranked": rank_snapshot(snapshot)}) + "\n"
    if out_path is None:
        sys.stdout.write(answer)
        return 0
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(answer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
