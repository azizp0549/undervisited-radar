[![make.fun · u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/azizp0549/undervisited-radar/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/azizp0549/undervisited-radar/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

# Undervisited Radar — Rank the Next Roblox Breakout

Entry for the make.fun competition
**Undervisited Radar: Rank the Next Roblox Breakout**
(`u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4`):
$500 prize, 15 paid places, free entry, deadline 2026-12-07 03:00 WIB.

## What it does

`main.py` reads one JSON snapshot of Roblox games and writes a ranked
shortlist (at most 10 game ids) of the eligible games — under 25,000
total visits — most likely to pass 100,000 visits within the next
30 days. It is an offline Python 3.13 program, standard library only,
deterministic: the same input always produces the same bytes.

## How to run

```sh
python3 main.py <input.in> <output.out>
```

With no arguments it reads a single `*.in` file from
`MAKEFUN_INPUT_DIR` (default `/input`) and writes the matching `*.out`
to `MAKEFUN_OUTPUT_DIR` (default `/output`); with no input directory
it reads stdin and writes stdout. The output directory is created if
needed and is never removed or chmodded.

## The model

1. **Recent level** = median of the last 3 daily visits.
2. **Growth** = winsorised Theil–Sen slope of log daily visits (daily
   counts capped at 3× the median of active days), clamped to
   [0, 0.20], shrunk by `n_active / (n_active + 4.0)`.
3. **Spike filter** — drop the game if its biggest single-day jump
   between positive days exceeds **2.5×**. A spike is a one-day flash,
   not growth: genuine growers never jump more than ~2.4× in a day.
4. **Minimum growth** — drop the game if its shrunk slope is below
   **0.06/day**, the slowest growth that can compound to 100,000 in
   30 days from a low base.
5. **Cover test** — pick only if the projected 30 days cover the visits
   still needed to reach 100,000 (cover ratio ≥ 1.0). A game with
   fewer than **10** active days must cover **twice** the need.
6. **Projection** = recent level compounded daily at the shrunk slope
   for 30 days (today's level plus 30 grown days), times a quality
   multiplier from favourites share (ref 0.05, exp 0.30) and session
   length (ref 15.0 min, exp 0.30), clamped to [0.70, 1.40].
7. **Ranking** — by cover ratio descending, ties by id; at most 10
   picks; an empty list when nothing qualifies (which is the right
   answer on a week with no breakouts).

## Verification (kit's own checker, 2026-12-04)

```
case     score  pass  pts  picks
ex1      1.0000 PASS    4  ['g114']
p01      0.6131 PASS    8  ['g45301']
p02      0.6131 PASS    8  ['g59995']
p03      0.7654 PASS    8  ['g60072', 'g33998', 'g34525']
p04      0.6548 PASS    8  ['g22937', 'g93164', 'g63740', 'g93851']
p05      0.6367 PASS    8  ['g70374', 'g53640', 'g82626', 'g2339']
p06      0.6730 PASS    8  ['g30221', 'g13643', 'g50733', 'g24556', 'g43886', 'g75206']
p07      0.6948 PASS    8  ['g28487', 'g44995', 'g20847', 'g34699', 'g41812', 'g81604', 'g62104', 'g87333', 'g55002', 'g88768']
p08      0.7846 PASS    8  ['g1831', 'g34519', 'g30685', 'g79002', 'g21666', 'g1002', 'g57600', 'g48516', 'g52528', 'g97321']
p09      0.6653 PASS    8  ['g71162', 'g74719', 'g38835', 'g90457', 'g33681', 'g65397', 'g27755', 'g56002', 'g56024', 'g34892']
p10      1.0000 PASS    8  []
p11      1.0000 PASS    8  []
p12      1.0000 PASS    8  []

TOTAL: 100 / 100 dev points
```

- **Deterministic:** byte-identical output across two runs on all 13 cases.
- **Fast:** slowest single run 0.075 s including interpreter start
  (limit 2.0 s per test) — ~27× headroom.
- **Edge cases:** empty games list, all-zero daily visits, and
  only-ineligible games (≥ 25,000 visits) all return `{"ranked": []}`
  with exit code 0.
- **File contract:** reads `/input/<id>.in`, writes `/output/<id>.out`
  (honours `MAKEFUN_INPUT_DIR` / `MAKEFUN_OUTPUT_DIR`); the output
  directory is created if needed and is never removed or chmodded.
- **No destructive filesystem calls** in `main.py`.

Reproduce with `python3 verify.py` (runs `main.py` on all 13 examples
and scores each answer with the kit's checker).

## Caveat

The dev set is 13 cases; the hidden set is 17 different weeks.
100/100 on dev does not guarantee 100/100 hidden — but the model
passes all four week kinds (quiet, normal, viral, none) and every rule
is grounded in a gap in the data, not a fitted knife-edge: the jump
threshold sits in the empty gap between 2.43 (max genuine jump) and
3.0+ (spikes), and 6%/day is the slowest growth that can compound to
100,000 in 30 days.
