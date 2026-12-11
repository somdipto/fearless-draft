"""fearless-draft: a fearless-draft series tracker and validator for League of Legends.

Fearless draft changes the coaching problem: every champion picked in an earlier
game of the series is gone for the rest of it. A coach keeping that in a
spreadsheet loses track of the pool by game three. This module reads a series
log, enforces the rule, and reports what is actually left.

No third-party dependencies. Python 3.9+.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

DEFAULT_POOL_SIZE = 170


class DraftError(ValueError):
    """Raised when a series log cannot be read at all."""


@dataclass
class Step:
    kind: str          # "ban" or "pick"
    team: str          # side name
    champion: str
    role: Optional[str] = None

    @staticmethod
    def from_raw(raw: dict, where: str) -> "Step":
        if not isinstance(raw, dict):
            raise DraftError(f"{where}: each step must be an object")
        kind = str(raw.get("kind", "")).strip().lower()
        if kind not in ("ban", "pick"):
            raise DraftError(f"{where}: kind must be 'ban' or 'pick', got {kind!r}")
        team = raw.get("team")
        if not isinstance(team, str) or not team.strip():
            raise DraftError(f"{where}: missing team")
        champion = raw.get("champion")
        if not isinstance(champion, str) or not champion.strip():
            raise DraftError(f"{where}: missing champion")
        role = raw.get("role")
        if role is not None:
            role = str(role).strip().lower() or None
        return Step(kind=kind, team=team.strip(), champion=champion.strip(), role=role)


@dataclass
class Game:
    index: int
    steps: List[Step] = field(default_factory=list)
    winner: Optional[str] = None
    blue: Optional[str] = None

    def picks(self) -> List[Step]:
        return [s for s in self.steps if s.kind == "pick"]

    def picks_for(self, team: str) -> List[Step]:
        return [s for s in self.picks() if s.team == team]


@dataclass
class Series:
    sides: Tuple[str, str]
    games: List[Game]
    pool_size: int = DEFAULT_POOL_SIZE

    @staticmethod
    def from_raw(raw: dict) -> "Series":
        if not isinstance(raw, dict):
            raise DraftError("series must be a JSON object")
        sides = raw.get("sides")
        if not isinstance(sides, list) or len(sides) != 2 or not all(isinstance(s, str) and s.strip() for s in sides):
            raise DraftError("series.sides must be a list of two team names")
        games_raw = raw.get("games")
        if not isinstance(games_raw, list) or not games_raw:
            raise DraftError("series.games must be a non-empty list")
        games: List[Game] = []
        for i, graw in enumerate(games_raw, start=1):
            if not isinstance(graw, dict):
                raise DraftError(f"game {i}: must be an object")
            steps_raw = graw.get("steps")
            if not isinstance(steps_raw, list):
                raise DraftError(f"game {i}: steps must be a list")
            game = Game(index=i, winner=graw.get("winner"), blue=graw.get("blue"))
            for j, sraw in enumerate(steps_raw, start=1):
                game.steps.append(Step.from_raw(sraw, f"game {i} step {j}"))
            games.append(game)
        pool_size = raw.get("pool_size", DEFAULT_POOL_SIZE)
        if not isinstance(pool_size, int) or pool_size < 10:
            raise DraftError("series.pool_size must be an integer of at least 10")
        return Series(sides=(sides[0].strip(), sides[1].strip()), games=games, pool_size=pool_size)


@dataclass
class Finding:
    severity: str      # "error" or "warning"
    code: str
    message: str
    game: int
    step: int

    def render(self) -> str:
        return f"game {self.game} step {self.step}: {self.severity}: {self.code}: {self.message}"


def global_bans(series: Series, upto_game: int) -> Dict[str, int]:
    """Champions unavailable in game `upto_game` (1-based) because an earlier game picked them."""
    used: Dict[str, int] = {}
    for game in series.games[: max(0, upto_game - 1)]:
        for step in game.picks():
            used.setdefault(step.champion, game.index)
    return used


def validate(series: Series) -> List[Finding]:
    findings: List[Finding] = []
    for game in series.games:
        used = global_bans(series, game.index)
        seen_in_game: Dict[str, Step] = {}
        for pos, step in enumerate(game.steps, start=1):
            champ = step.champion
            if step.kind == "pick" and champ in seen_in_game:
                findings.append(Finding(
                    "error", "duplicate-in-game",
                    f"{champ} appears twice in game {game.index}",
                    game.index, pos,
                ))
            elif step.kind == "pick" and champ in used:
                findings.append(Finding(
                    "error", "fearless-violation",
                    f"{step.team} used {champ}, already picked in game {used[champ]}",
                    game.index, pos,
                ))
            else:
                seen_in_game.setdefault(champ, step)
            if step.kind == "ban" and champ in used:
                findings.append(Finding(
                    "warning", "dead-ban",
                    f"{step.team} banned {champ}, which was already unavailable from game {used[champ]}",
                    game.index, pos,
                ))
            if step.team not in series.sides:
                findings.append(Finding(
                    "error", "unknown-team",
                    f"{step.team} is not one of {series.sides[0]} / {series.sides[1]}",
                    game.index, pos,
                ))
        for team in series.sides:
            picks = game.picks_for(team)
            if len(picks) > 5:
                findings.append(Finding(
                    "error", "too-many-picks",
                    f"{team} has {len(picks)} picks in game {game.index}",
                    game.index, len(game.steps),
                ))
        if len(game.picks()) > 10:
            findings.append(Finding(
                "error", "too-many-picks",
                f"game {game.index} has {len(game.picks())} picks in total",
                game.index, len(game.steps),
            ))
    return findings


def remaining_pool(series: Series, before_game: int, roles: Optional[Dict[str, Sequence[str]]] = None) -> Dict[str, object]:
    used = global_bans(series, before_game)
    available = max(0, series.pool_size - len(used))
    out: Dict[str, object] = {
        "game": before_game,
        "unavailable": sorted(used.keys()),
        "unavailable_count": len(used),
        "pool_size": series.pool_size,
        "available": available,
    }
    if roles:
        taken = set(used.keys())
        by_role: Dict[str, int] = {}
        for role, champs in roles.items():
            by_role[role] = sum(1 for c in champs if c not in taken)
        out["available_by_role"] = by_role
        out["thin_roles"] = sorted(r for r, n in by_role.items() if n < 5)
    return out


def summary(series: Series, roles: Optional[Dict[str, Sequence[str]]] = None) -> Dict[str, object]:
    games = []
    for game in series.games:
        used = global_bans(series, game.index)
        games.append({
            "game": game.index,
            "winner": game.winner,
            "picks": {team: [s.champion for s in game.picks_for(team)] for team in series.sides},
            "bans": {team: [s.champion for s in game.steps if s.kind == "ban" and s.team == team] for team in series.sides},
            "global_bans_entering": sorted(used.keys()),
        })
    findings = validate(series)
    return {
        "sides": list(series.sides),
        "games": games,
        "score": score(series),
        "next_game_pool": remaining_pool(series, len(series.games) + 1, roles),
        "findings": [
            {"severity": f.severity, "code": f.code, "game": f.game, "step": f.step, "message": f.message}
            for f in findings
        ],
    }


def score(series: Series) -> Dict[str, int]:
    tally = {team: 0 for team in series.sides}
    for game in series.games:
        if game.winner in tally:
            tally[game.winner] += 1
    return tally


def load_roles(path: str) -> Dict[str, List[str]]:
    with open(path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise DraftError("roles file must map role name to a list of champions")
    roles: Dict[str, List[str]] = {}
    for role, champs in raw.items():
        if not isinstance(champs, list) or not all(isinstance(c, str) for c in champs):
            raise DraftError(f"roles[{role!r}] must be a list of champion names")
        roles[str(role).lower()] = champs
    return roles


def load_series(path: str) -> Series:
    with open(path, "r", encoding="utf-8") as fh:
        try:
            raw = json.load(fh)
        except json.JSONDecodeError as exc:
            raise DraftError(f"{path}: invalid JSON ({exc})") from exc
    return Series.from_raw(raw)


def _cmd_check(args: argparse.Namespace) -> int:
    series = load_series(args.series)
    findings = validate(series)
    errors = [f for f in findings if f.severity == "error"]
    if args.json:
        print(json.dumps({"errors": len(errors), "findings": [
            {"severity": f.severity, "code": f.code, "game": f.game, "step": f.step, "message": f.message}
            for f in findings
        ]}, indent=2))
    else:
        for f in findings:
            print(f.render())
        print(f"\n{len(errors)} error(s), {len(findings) - len(errors)} warning(s) across {len(series.games)} game(s)")
    return 1 if errors else 0


def _cmd_summary(args: argparse.Namespace) -> int:
    series = load_series(args.series)
    roles = load_roles(args.roles) if args.roles else None
    data = summary(series, roles)
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    tally = data["score"]
    print(f"series: {series.sides[0]} vs {series.sides[1]}  ({tally[series.sides[0]]}-{tally[series.sides[1]]})")
    for game in data["games"]:
        print(f"\ngame {game['game']}" + (f"  winner: {game['winner']}" if game["winner"] else ""))
        for team in series.sides:
            print(f"  {team} picks: {', '.join(game['picks'][team]) or '-'}")
            print(f"  {team} bans : {', '.join(game['bans'][team]) or '-'}")
        if game["global_bans_entering"]:
            print(f"  unavailable entering: {', '.join(game['global_bans_entering'])}")
    pool = data["next_game_pool"]
    print(f"\nnext game pool: {pool['available']} of {pool['pool_size']} available, {pool['unavailable_count']} gone")
    if "thin_roles" in pool and pool["thin_roles"]:
        print(f"thin roles (fewer than 5 left): {', '.join(pool['thin_roles'])}")
    findings = data["findings"]
    if findings:
        print(f"\n{len([f for f in findings if f['severity'] == 'error'])} error(s), "
              f"{len([f for f in findings if f['severity'] == 'warning'])} warning(s)")
    return 0


def _cmd_pool(args: argparse.Namespace) -> int:
    series = load_series(args.series)
    roles = load_roles(args.roles) if args.roles else None
    data = remaining_pool(series, args.before_game or len(series.games) + 1, roles)
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    print(f"entering game {data['game']}: {data['available']} of {data['pool_size']} champions available")
    if data["unavailable"]:
        print("unavailable: " + ", ".join(data["unavailable"]))
    if "available_by_role" in data:
        for role, count in sorted(data["available_by_role"].items()):
            print(f"  {role}: {count}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fearless-draft", description="Fearless draft series tracker and validator")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="validate a series log against fearless rules")
    check.add_argument("series")
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=_cmd_check)

    summ = sub.add_parser("summary", help="per-game picks, bans and the pool entering the next game")
    summ.add_argument("series")
    summ.add_argument("--roles", help="JSON file mapping role to champions, for role coverage")
    summ.add_argument("--json", action="store_true")
    summ.set_defaults(func=_cmd_summary)

    pool = sub.add_parser("pool", help="what is left entering a given game")
    pool.add_argument("series")
    pool.add_argument("--before-game", type=int, default=None)
    pool.add_argument("--roles", help="JSON file mapping role to champions")
    pool.add_argument("--json", action="store_true")
    pool.set_defaults(func=_cmd_pool)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except DraftError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
