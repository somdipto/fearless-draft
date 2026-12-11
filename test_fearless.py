import json
import os
import tempfile
import unittest

import fearless
from fearless import DraftError, Series, Step, global_bans, remaining_pool, summary, validate


def series(steps_by_game, sides=("Cloud9", "FlyQuest"), pool_size=170):
    raw = {"sides": list(sides), "pool_size": pool_size, "games": [{"steps": g} for g in steps_by_game]}
    return Series.from_raw(raw)


def pick(team, champ, role=None):
    step = {"kind": "pick", "team": team, "champion": champ}
    if role:
        step["role"] = role
    return step


def ban(team, champ):
    return {"kind": "ban", "team": team, "champion": champ}


class ParserTests(unittest.TestCase):
    def test_reads_sides_and_games(self):
        s = series([[pick("Cloud9", "Jett")]])
        self.assertEqual(s.sides, ("Cloud9", "FlyQuest"))
        self.assertEqual(len(s.games), 1)
        self.assertEqual(s.games[0].index, 1)

    def test_rejects_missing_sides(self):
        with self.assertRaises(DraftError):
            Series.from_raw({"games": [{"steps": []}]})

    def test_rejects_three_sides(self):
        with self.assertRaises(DraftError):
            Series.from_raw({"sides": ["a", "b", "c"], "games": [{"steps": []}]})

    def test_rejects_empty_games(self):
        with self.assertRaises(DraftError):
            Series.from_raw({"sides": ["a", "b"], "games": []})

    def test_rejects_bad_step_kind(self):
        with self.assertRaises(DraftError):
            series([[{"kind": "trade", "team": "Cloud9", "champion": "Jett"}]])

    def test_rejects_step_without_champion(self):
        with self.assertRaises(DraftError):
            series([[{"kind": "pick", "team": "Cloud9"}]])

    def test_rejects_small_pool(self):
        with self.assertRaises(DraftError):
            Series.from_raw({"sides": ["a", "b"], "pool_size": 5, "games": [{"steps": []}]})

    def test_role_is_normalised(self):
        s = series([[pick("Cloud9", "Jett", "DUELIST")]])
        self.assertEqual(s.games[0].steps[0].role, "duelist")


class FearlessTests(unittest.TestCase):
    def test_no_findings_on_clean_series(self):
        s = series([
            [pick("Cloud9", "Jett"), pick("FlyQuest", "Rakan")],
            [pick("Cloud9", "Raze"), pick("FlyQuest", "Lulu")],
        ])
        self.assertEqual(validate(s), [])

    def test_reuse_of_earlier_pick_is_an_error(self):
        s = series([
            [pick("Cloud9", "Jett")],
            [pick("FlyQuest", "Jett")],
        ])
        findings = validate(s)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].code, "fearless-violation")
        self.assertEqual(findings[0].game, 2)
        self.assertEqual(findings[0].step, 1)

    def test_global_bans_accumulate(self):
        s = series([
            [pick("Cloud9", "Jett"), pick("FlyQuest", "Rakan")],
            [pick("Cloud9", "Raze")],
            [pick("Cloud9", "Jett")],
        ])
        self.assertEqual(global_bans(s, 1), {})
        self.assertEqual(global_bans(s, 2), {"Jett": 1, "Rakan": 1})
        self.assertEqual(global_bans(s, 3), {"Jett": 1, "Rakan": 1, "Raze": 2})

    def test_duplicate_within_a_game_is_an_error(self):
        s = series([[pick("Cloud9", "Jett"), pick("FlyQuest", "Jett")]])
        codes = [f.code for f in validate(s)]
        self.assertIn("duplicate-in-game", codes)

    def test_ban_of_a_used_champion_warns(self):
        s = series([
            [pick("Cloud9", "Jett")],
            [ban("FlyQuest", "Jett")],
        ])
        findings = validate(s)
        self.assertEqual([f.code for f in findings], ["dead-ban"])
        self.assertEqual(findings[0].severity, "warning")

    def test_unknown_team_is_an_error(self):
        s = series([[pick("T1", "Jett")]])
        self.assertEqual([f.code for f in validate(s)], ["unknown-team"])

    def test_more_than_five_picks_for_one_team(self):
        steps = [pick("Cloud9", c) for c in ("Jett", "Raze", "Sova", "Omen", "Killjoy", "Neon")]
        s = series([steps])
        self.assertIn("too-many-picks", [f.code for f in validate(s)])

    def test_ban_only_game_is_clean(self):
        s = series([[ban("Cloud9", "Jett"), ban("FlyQuest", "Rakan")]])
        self.assertEqual(validate(s), [])


class PoolTests(unittest.TestCase):
    def test_pool_shrinks_by_picks_only(self):
        s = series([
            [pick("Cloud9", "Jett"), pick("FlyQuest", "Rakan"), ban("Cloud9", "Sova")],
            [pick("Cloud9", "Raze")],
        ], pool_size=20)
        data = remaining_pool(s, 2)
        self.assertEqual(data["unavailable_count"], 2)
        self.assertEqual(data["available"], 18)

    def test_pool_before_first_game_is_full(self):
        s = series([[pick("Cloud9", "Jett")]], pool_size=20)
        self.assertEqual(remaining_pool(s, 1)["available"], 20)

    def test_role_coverage_and_thin_roles(self):
        s = series([[pick("Cloud9", "Jett")]], pool_size=20)
        roles = {"duelist": ["Jett", "Raze", "Neon", "Yoru", "Phoenix", "Iso"],
                 "controller": ["Omen", "Brimstone"]}
        data = remaining_pool(s, 2, roles)
        self.assertEqual(data["available_by_role"]["duelist"], 5)
        self.assertEqual(data["available_by_role"]["controller"], 2)
        self.assertEqual(data["thin_roles"], ["controller"])


class SummaryAndCliTests(unittest.TestCase):
    def test_score_counts_winners(self):
        raw = {"sides": ["Cloud9", "FlyQuest"], "games": [
            {"winner": "Cloud9", "steps": [pick("Cloud9", "Jett")]},
            {"winner": "Cloud9", "steps": [pick("Cloud9", "Raze")]},
            {"winner": "FlyQuest", "steps": [pick("FlyQuest", "Lulu")]},
        ]}
        data = summary(Series.from_raw(raw))
        self.assertEqual(data["score"], {"Cloud9": 2, "FlyQuest": 1})

    def test_summary_lists_picks_per_team(self):
        s = series([[pick("Cloud9", "Jett"), pick("FlyQuest", "Rakan")]])
        data = summary(s)
        self.assertEqual(data["games"][0]["picks"]["Cloud9"], ["Jett"])
        self.assertEqual(data["games"][0]["picks"]["FlyQuest"], ["Rakan"])

    def test_cli_check_exit_codes(self):
        clean = {"sides": ["Cloud9", "FlyQuest"], "games": [{"steps": [pick("Cloud9", "Jett")]}]}
        bad = {"sides": ["Cloud9", "FlyQuest"], "games": [
            {"steps": [pick("Cloud9", "Jett")]}, {"steps": [pick("FlyQuest", "Jett")]}]}
        for payload, expected in ((clean, 0), (bad, 1)):
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
                json.dump(payload, fh)
                path = fh.name
            try:
                self.assertEqual(fearless.main(["check", path]), expected)
            finally:
                os.unlink(path)

    def test_cli_reports_unreadable_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            fh.write("{not json")
            path = fh.name
        try:
            self.assertEqual(fearless.main(["check", path]), 2)
        finally:
            os.unlink(path)

    def test_cli_pool_json(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump({"sides": ["Cloud9", "FlyQuest"], "pool_size": 20,
                       "games": [{"steps": [pick("Cloud9", "Jett")]}]}, fh)
            path = fh.name
        try:
            self.assertEqual(fearless.main(["pool", path, "--json"]), 0)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
