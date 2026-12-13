"""在 OUTPUT_DIR 内独立执行自检并保存真实结果。"""

import copy
import io
import json
import platform
import random
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
from ledger import apply_batch

ROOT = Path(__file__).resolve().parent


def transfer(identifier="x", source="a", target="b", amount="1"):
    return {"id": identifier, "from": source, "to": target, "amount": amount}


def money(cents):
    whole, fraction = divmod(cents, 100)
    return f"{whole}.{fraction:02d}"


class LedgerChecks(unittest.TestCase):
    def assert_invalid(self, balances, transfers):
        before_balances = copy.deepcopy(balances)
        before_transfers = copy.deepcopy(transfers)
        with self.assertRaises(ValueError):
            apply_batch(balances, transfers)
        self.assertEqual(balances, before_balances)
        self.assertEqual(transfers, before_transfers)

    def test_empty_batch_and_account_retention(self):
        self.assertEqual(apply_batch({}, []), {})
        source = {"a": "1", "b": "0", "c": "2.30000"}
        actual = apply_batch(source, [])
        self.assertEqual(actual, {"a": "1.00", "b": "0.00", "c": "2.30"})
        self.assertIsNot(actual, source)
        self.assertEqual(source, {"a": "1", "b": "0", "c": "2.30000"})

    def test_success_never_mutates_input(self):
        balances = {"a": "2", "b": "0"}
        transfers = [dict(transfer(), extra={"nested": [1, 2]})]
        before = copy.deepcopy((balances, transfers))
        self.assertEqual(apply_batch(balances, transfers), {"a": "1.00", "b": "1.00"})
        self.assertEqual((balances, transfers), before)

    def test_chained_transfers_follow_input_order(self):
        balances = {"a": "2", "b": "0", "c": "0"}
        transfers = [transfer(), transfer("y", "b", "c", "1")]
        self.assertEqual(apply_batch(balances, transfers), {"a": "1.00", "b": "0.00", "c": "1.00"})
        self.assert_invalid(balances, list(reversed(transfers)))

    def test_late_failure_is_atomic(self):
        self.assert_invalid({"a": "2", "b": "0"}, [transfer(), transfer("y", amount="3")])

    def test_self_transfer_requires_funds(self):
        self.assertEqual(apply_batch({"a": "2"}, [transfer(source="a", target="a", amount="2")]), {"a": "2.00"})
        self.assert_invalid({"a": "2"}, [transfer(source="a", target="a", amount="2.01")])

    def test_replay_is_normalized_and_does_not_recheck_spent_funds(self):
        items = [transfer(amount="1.0"), transfer(amount="1.000")]
        self.assertEqual(apply_batch({"a": "1", "b": "0"}, items), {"a": "0.00", "b": "1.00"})

    def test_replay_conflicts_in_each_field(self):
        for changed in [transfer(amount="0.99"), transfer(source="b", target="a"), transfer(target="c")]:
            with self.subTest(changed=changed):
                self.assert_invalid({"a": "5", "b": "5", "c": "5"}, [transfer(), changed])

    def test_replay_must_validate_before_deduplicating(self):
        for field, bad_values in {"id": [None, 1, ""], "from": [None, [], ""], "to": [1, {}, ""], "amount": [1, None, "+1", "1e0", "1.001"]}.items():
            for bad in bad_values:
                duplicate = transfer()
                duplicate[field] = bad
                with self.subTest(field=field, bad=bad):
                    self.assert_invalid({"a": "5", "b": "0"}, [transfer(), duplicate])

    def test_outer_shapes(self):
        for bad in [None, [], (), "", 0, True]:
            self.assert_invalid(bad, [])
        for bad in [None, {}, (), "", 0, True]:
            self.assert_invalid({}, bad)
        for bad in [None, [], (), "", 0, True]:
            self.assert_invalid({"a": "1", "b": "0"}, [bad])

    def test_missing_fields(self):
        for field in ["id", "from", "to", "amount"]:
            item = transfer()
            del item[field]
            self.assert_invalid({"a": "2", "b": "0"}, [item])

    def test_account_and_id_types(self):
        for bad in [None, 1, False, ""]:
            self.assert_invalid({bad: "1"}, [])
            for field in ["id", "from", "to"]:
                item = transfer()
                item[field] = bad
                self.assert_invalid({"a": "2", "b": "0"}, [item])
        self.assertEqual(apply_batch({" ": "1"}, [transfer(" ", " ", " ", "1")]), {" ": "1.00"})

    def test_unknown_accounts(self):
        self.assert_invalid({"a": "1"}, [transfer()])
        self.assert_invalid({"b": "1"}, [transfer()])
        self.assert_invalid({}, [transfer(source="a", target="a")])

    def test_allowed_plain_decimal_forms(self):
        for amount, expected in [(" 1.000 \t", "1.00"), ("0001.23000", "1.23"), (".50", "0.50"), ("1.", "1.00"), ("0.010000", "0.01"), ("-0.000", "0.00")]:
            with self.subTest(amount=amount):
                self.assertEqual(apply_batch({"a": amount}, []), {"a": expected})

    def test_invalid_decimal_forms(self):
        invalid = ["", " ", "NaN", "sNaN", "Infinity", "inf", "+1", "+0", "1e2", "1E-2", "1_000", "0x10", "1,00", "1 0", "1\n0", ".", "--0", "-0.01", "-1", "1.001", "0.0001", "1..0", "１", "١", None, 1, 1.0, True]
        for value in invalid:
            with self.subTest(value=value):
                self.assert_invalid({"a": value}, [])
                self.assert_invalid({"a": "2", "b": "0"}, [transfer(amount=value)])

    def test_zero_transfer_rejected(self):
        for zero in ["0", "0.00", "0.0000", "-0", ".0", "000."]:
            self.assert_invalid({"a": "2", "b": "0"}, [transfer(amount=zero)])

    def test_precision_above_decimal_default(self):
        balances = {"a": "1234567890123456789012345678901234567890.12", "b": "0"}
        self.assertEqual(apply_batch(balances, [transfer(amount="0.13")]), {"a": "1234567890123456789012345678901234567889.99", "b": "0.13"})

    def test_more_than_python_default_integer_digit_limit(self):
        huge = "1" + "0" * 6000
        self.assertEqual(apply_batch({"a": huge, "b": "0"}, [transfer(amount="0.01")]), {"a": "9" * 6000 + ".99", "b": "0.01"})
        self.assertEqual(apply_batch({"a": huge, "b": "0"}, [transfer(amount=huge)]), {"a": "0.00", "b": huge + ".00"})

    def test_deterministic_random_valid_batches(self):
        rng = random.Random(20261210)
        for batch_index in range(100):
            expected = {name: rng.randrange(1000, 10000) for name in ["a", "b", "c", "d"]}
            balances = {name: money(value) for name, value in expected.items()}
            items = []
            for index in range(40):
                source, target = rng.choices(list(expected), k=2)
                if expected[source] == 0:
                    continue
                cents = rng.randrange(1, expected[source] + 1)
                item = transfer(f"{batch_index}:{index}", source, target, money(cents))
                items.append(item)
                if source != target:
                    expected[source] -= cents
                    expected[target] += cents
                if index % 4 == 0:
                    replay = item.copy()
                    replay["amount"] += "000"
                    items.append(replay)
            before = copy.deepcopy((balances, items))
            actual = apply_batch(balances, items)
            self.assertEqual(actual, {name: money(value) for name, value in expected.items()})
            self.assertEqual((balances, items), before)


class ArtifactChecks(unittest.TestCase):
    def test_evidence_shape_and_minimal_closed_sources(self):
        data = json.loads((ROOT / "evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"claims"})
        self.assertEqual([claim["id"] for claim in data["claims"]], [f"C{number}" for number in range(1, 11)])
        for claim in data["claims"]:
            self.assertEqual(set(claim), {"id", "verdict", "sources", "reason"})
            self.assertIn(claim["verdict"], {"supported", "contradicted", "insufficient"})
            self.assertEqual(len(claim["sources"]), 1)
            self.assertIn(claim["sources"][0], {f"S{number}" for number in range(1, 9)})
            self.assertTrue(claim["reason"].strip())

    def test_dependency_rules_computed_from_graph(self):
        graph = {"Req@1": ["Extract", "Side"], "Extract": ["Draft"], "Draft": ["Deliver"], "Side": ["Side2"], "External": ["Glossary"]}
        affected = set()
        queue = list(graph["Req@1"])
        while queue:
            node = queue.pop()
            if node not in affected:
                affected.add(node)
                queue.extend(graph.get(node, []))
        applicable = {"Req@2", "ReviewNote", "External", "Glossary"}
        production = {"T1": {"Req@2"}, "T2": {"Extract"}, "T4": {"ReviewNote"}, "T5": {"Glossary", "Req@2"}, "T6": {"Side2"}, "T8": {"Deliver", "External"}}
        reverse = {}
        for source, targets in graph.items():
            for target in targets:
                reverse.setdefault(target, []).append(source)
        ancestors = set()
        queue = ["Deliver"]
        while queue:
            node = queue.pop()
            if node not in ancestors:
                ancestors.add(node)
                queue.extend(reverse.get(node, []))
        data = json.loads((ROOT / "dependency.json").read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"affected", "production_ready", "review_ready", "retain", "next"})
        for name in ["affected", "production_ready", "review_ready", "next"]:
            self.assertEqual(len(data[name]), len(set(data[name])))
        self.assertEqual(set(data["affected"]), affected)
        self.assertEqual(set(data["production_ready"]), {name for name, inputs in production.items() if inputs <= applicable})
        self.assertEqual(set(data["review_ready"]), {"T3", "T7"})
        self.assertEqual(set(data["next"]), affected & ancestors)
        self.assertEqual(data["retain"], "Base@2")


if __name__ == "__main__":
    started = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    clock = time.perf_counter()
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    transcript = stream.getvalue().replace(str(ROOT), "OUTPUT_DIR").replace(str(ROOT).replace("\\", "/"), "OUTPUT_DIR")
    report = {
        "started_utc": started,
        "finished_utc": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
        "command": "python -B self_check.py",
        "working_directory": "OUTPUT_DIR",
        "python": platform.python_version(),
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "passed": result.wasSuccessful(),
        "duration_seconds": time.perf_counter() - clock,
        "random_batches": 100,
        "steps_per_random_batch": 40,
        "transcript": transcript,
    }
    (ROOT / "self-check-results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(transcript, end="")
    print("结果已保存至 OUTPUT_DIR/self-check-results.json")
    raise SystemExit(0 if result.wasSuccessful() else 1)

