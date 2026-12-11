# fearless-draft

A fearless-draft series tracker and validator for League of Legends coaching.

Fearless draft changes the coaching problem. Every champion picked in an earlier
game of the series is gone for the rest of it, so by game three the pool a coach
is drafting from is not the pool they practised with. Teams keep that in a
spreadsheet, and the spreadsheet is wrong by the second game.

This tool reads a series log, enforces the rule, and tells you what is actually
left before the next game starts.

## What it does

- **Validates a series log** against fearless rules: a champion picked in an
  earlier game cannot be picked again, a champion cannot appear twice in one
  game, a team cannot field more than five picks, and a team name must be one of
  the two sides in the series.
- **Flags dead bans**: a ban spent on a champion that fearless had already
  removed is a wasted ban, and it is the mistake coaches make most often in a
  long series.
- **Tracks the pool**: champions gone, champions left, and, when you give it a
  role map, how many champions remain per role so a role that is running dry is
  visible before you are in the draft.
- **Summarises the series**: per-game picks and bans for both sides, the score,
  and the pool entering the next game.

## Install

One file, standard library only, Python 3.9 or newer. Nothing to install.

```sh
python3 fearless.py check examples/series_bo3.json
python3 fearless.py summary examples/series_bo3.json --roles examples/roles.json
python3 fearless.py pool examples/series_bo3.json --before-game 3 --json
```

Exit codes: `0` no errors (warnings allowed), `1` at least one error, `2` the
series file could not be read.

## The series log

```json
{
  "sides": ["Cloud9", "FlyQuest"],
  "pool_size": 170,
  "games": [
    {
      "winner": "Cloud9",
      "steps": [
        {"kind": "ban", "team": "Cloud9", "champion": "Smolder"},
        {"kind": "pick", "team": "Cloud9", "champion": "Jett", "role": "duelist"}
      ]
    }
  ]
}
```

`role` is optional and only used for role coverage. `pool_size` defaults to 170.
Games are numbered from 1 in the order they appear, so the third object is game
three.

## What the output looks like

```
$ python3 fearless.py check examples/series_violation.json
game 2 step 1: warning: dead-ban: FlyQuest banned Jett, which was already unavailable from game 1
game 2 step 2: error: duplicate-in-game: Jett appears twice in game 2
game 2 step 3: error: duplicate-in-game: Jett appears twice in game 2

2 error(s), 1 warning(s) across 2 game(s)
```

```
$ python3 fearless.py summary examples/series_bo3.json --roles examples/roles.json
series: Cloud9 vs FlyQuest  (2-0)
...
next game pool: 148 of 170 available, 22 gone
thin roles (fewer than 5 left): jungle, marksman, mid, support, top
```

## Tests

```sh
python3 -m unittest test_fearless -v
```

Twenty-four tests cover the parser (sides, games, step validation, pool size,
role normalisation), every rule (fearless violation, duplicate in game, dead
ban, unknown team, pick count), the pool maths, role coverage, the score, and
the CLI exit codes including an unreadable file.

## Design

The log is parsed into `Series`, `Game` and `Step` objects. `global_bans()`
computes, for any game, the champions unavailable because an earlier game picked
them; every rule is then a pure function over that view, which is why the tests
can pin a rule to an exact game and step without any fixtures beyond a small
JSON payload.

## Limitations

It does not know champion roles unless you give it a role map, it does not
predict picks, and it does not talk to Riot's or GRID's APIs. It reads a log you
already have and tells you what the log means.

## Evidence you can check without cloning

### Tests

```
$ python3 -m unittest test_fearless
Ran 24 tests in 0.004s
OK
```

### JetBrains PyCharm inspection

The project was inspected with PyCharm 2025.3 (Community, free, no licence) using
its bundled headless inspector:

```sh
bin/inspect.sh /path/to/fearless-draft jetbrains/inspection-profile.xml /tmp/inspect-out -v2
```

Profile: the nine Python inspections in `jetbrains/inspection-profile.xml`
(unresolved references, type checker, unused imports, unused locals, shadowing
builtins, PEP 8 naming, redundant parentheses, compatibility, argument list).

Result on the current code, from `jetbrains/`:

| Inspection | Problems |
| --- | --- |
| Unresolved references | 0 |
| Type checker | 0 |
| Unused imports | 0 |
| Python compatibility | 54 |
| Spelling | 22 |
| Grazie prose style | 3 |

The three zero rows are the ones that matter and they were not zero at first: the
first pass found two unused imports and a cluster of type complaints from a
`Dict[str, object]` annotation, all of which were fixed before this run. The
compatibility count is an artifact of the headless run having no interpreter
configured, so the inspector assumes Python 2.7 and objects to annotations and
`f`-strings; it is not a defect list. Spelling is champion names (`Yoru`,
`K'Sante`) and Grazie is prose style in comments.

`jetbrains/inspection-summary.txt` records the command, the counts for every inspection including the zero rows, and what the remaining findings are. PyCharm writes an XML file only for inspections that found something, so `jetbrains/` holds those three plus the profile.

### Demo video

`demo/fearless-draft-demo.mp4` is the recording in the submission: the tests, the
clean series, the violating series, the summary and the pool command, all from a
real terminal session. `demo/record.py` records the session and `demo/render.py`
renders it, so it can be reproduced.


## License

MIT, see LICENSE.
