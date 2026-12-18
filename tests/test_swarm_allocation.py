from collections import Counter
import itertools
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from allocation import allocate
sys.path.pop(0)


def rank(agent, slots):
    return ({"claude": 100, "codex": 5, "extra": 1}[agent] - slots,)


class Allocation(unittest.TestCase):
    def test_shared_budgets_and_diversity(self):
        providers = {"codex": {}, "claude": {}}
        candidates = {"local": providers, "paired": providers}
        budgets = {"claude": 3, "codex": 1}
        free = {"local": 2, "paired": 3}
        tasks = list("abcdef")
        wave = allocate(tasks, {}, candidates, free, budgets, rank, True, 3)
        self.assertEqual(wave, [("a", "claude", "local"), ("b", "codex", "local"),
                                ("c", "claude", "paired")])
        self.assertEqual(len(allocate(tasks, {}, candidates, free, budgets, rank, False, 6)), 4)
        self.assertEqual(budgets, {"claude": 3, "codex": 1})
        self.assertEqual(free, {"local": 2, "paired": 3})

    def test_local_first_then_new_providers_before_repeats(self):
        candidates = {"local": {"extra": {}}, "one": {"codex": {}}, "two": {"claude": {}}}
        budgets = dict.fromkeys(rank_ids(candidates), 5)
        first = allocate(list("abc"), {}, candidates, dict.fromkeys(candidates, 4), budgets, rank, True, 1)
        self.assertEqual(first, [("a", "extra", "local")])
        for diversify, expected in ((True, ["extra", "codex", "claude"]), (False, ["extra"] * 3)):
            wave = allocate(list("abc"), {}, candidates, dict.fromkeys(candidates, 4),
                            budgets, rank, diversify, 3)
            self.assertEqual([w[1] for w in wave], expected)

    def test_three_providers_need_their_only_compatible_slots(self):
        candidates = {"local": {"claude": {}, "codex": {}},
                      "second": {"claude": {}, "extra": {}}, "third": {"claude": {}}}
        wave = allocate(list("abc"), {}, candidates, dict.fromkeys(candidates, 1),
                        dict.fromkeys(rank_ids(candidates), 1), rank, True, 3)
        self.assertEqual(wave, [("a", "codex", "local"), ("b", "extra", "second"),
                                ("c", "claude", "third")])

    def test_pins_can_move_earlier_assignments_but_never_change_provider(self):
        candidates = {"local": {"claude": {}}, "other": {"codex": {}}}
        pins = {"missing": "extra", "fixed": "claude", "repeat": "claude"}
        wave = allocate(["missing", "flex", "fixed", "repeat", "late"], pins, candidates,
                        {"local": 1, "other": 2}, {"claude": 1, "codex": 2}, rank, True, 3)
        self.assertEqual(wave, [("flex", "codex", "other"), ("fixed", "claude", "local"),
                                ("late", "codex", "other")])

    def test_first_choice_must_leave_room_for_diversity_and_pins(self):
        hosts = {"local": {"claude": {}, "codex": {}}, "remote": {"claude": {}}}
        for pins in ({}, {"b": "claude"}):
            wave = allocate(list("ab"), pins, hosts, {"local": 1, "remote": 2},
                            {"claude": 3, "codex": 1}, rank, True, 2)
            self.assertEqual(wave, [("a", "codex", "local"), ("b", "claude", "remote")])

    def test_rank_receives_slots_already_assigned_in_this_wave(self):
        agents = {"x": {}, "y": {}}
        wave = allocate(list("abcd"), {}, {"host": agents}, {"host": 4}, {"x": 4, "y": 4},
                        lambda p, n: (-n, p), False, 4)
        self.assertEqual([w[1] for w in wave], list("yxyx"))

    def test_upcoming_pin_keeps_first_two_slots_diverse(self):
        hosts = {"local": {"claude": {}}, "remote": {"codex": {}}}
        wave = allocate(list("abc"), {"b": "claude"}, hosts, {"local": 3, "remote": 1},
                        {"claude": 3, "codex": 1}, rank, True, 3)
        self.assertEqual([w[1] for w in wave], ["codex", "claude", "claude"])

    def test_random_small_graphs_against_all_feasible_assignments(self):
        rng = random.Random(72)
        tasks = list("1234")
        for _ in range(120):
            hosts = {h: {p: {} for p in "abc" if rng.randrange(2)} for h in "xyz"}
            free = {h: rng.randrange(3) for h in hosts}
            budgets = {p: rng.randrange(3) for p in "abc"}
            pins = {t: rng.choice("abcd") for t in tasks if rng.randrange(2)}
            limit = rng.randrange(5)
            diversify = bool(rng.randrange(2))
            options = [[None] + [(t, p, h) for h in hosts for p in hosts[h] if pins.get(t, p) == p]
                       for t in tasks]

            def feasible(ws):
                providers = Counter(w[1] for w in ws)
                assigned = Counter(w[2] for w in ws)
                return (len(ws) <= limit and all(providers[p] <= budgets[p] for p in providers)
                        and all(assigned[h] <= free[h] for h in assigned))

            def score(ws):
                chosen = {w[0] for w in ws}
                return len(ws), [t in chosen for t in tasks], len({w[1] for w in ws}) if diversify else 0

            variants = ([w for w in choice if w] for choice in itertools.product(*options))
            best = max(score(ws) for ws in variants if feasible(ws))
            result = allocate(tasks, pins, hosts, free, budgets, lambda p, n: (-n,), diversify, limit)
            self.assertTrue(feasible(result))
            self.assertTrue(all(w in options[tasks.index(w[0])] for w in result))
            self.assertEqual(result, sorted(result))
            self.assertEqual(score(result), best)


def rank_ids(candidates):
    return {agent for host in candidates.values() for agent in host}


if __name__ == "__main__":
    unittest.main()
