import copy
from decimal import localcontext
import importlib.util
from pathlib import Path
import random
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("ledger_under_test", ROOT / "ledger.py")
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)
apply_batch = ledger.apply_batch


def transfer(identifier="t1", source="a", destination="b", amount="1", **extra):
    return {"id": identifier, "from": source, "to": destination, "amount": amount, **extra}


class LedgerChecks(unittest.TestCase):
    def unchanged_error(self, balances, transfers):
        before_balances = copy.deepcopy(balances)
        before_transfers = copy.deepcopy(transfers)
        with self.assertRaises(ValueError):
            apply_batch(balances, transfers)
        self.assertEqual(balances, before_balances)
        self.assertEqual(transfers, before_transfers)

    def test_empty_and_all_accounts_retained(self):
        self.assertEqual(apply_batch({}, []), {})
        balances = {"a": "1", "b": "0.000", "unmoved": "007.8"}
        result = apply_batch(balances, [])
        self.assertEqual(result, {"a": "1.00", "b": "0.00", "unmoved": "7.80"})
        self.assertIsNot(result, balances)

    def test_decimal_spellings_and_whitespace(self):
        cases = {
            "1": "1.00", "1.0": "1.00", "1.000": "1.00",
            "0001.02000": "1.02", "0.0100": "0.01",
            "  12.3 \t": "12.30", "\n0.00\r": "0.00",
            ".5": "0.50", "1.": "1.00", "0": "0.00",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(apply_batch({"a": raw}, []), {"a": expected})

    def test_invalid_amounts_in_both_positions(self):
        invalid = [
            "", " ", ".", "1e0", "1E2", "NaN", "sNaN",
            "Infinity", "inf", "+1", " +1.00 ", "-1", "-0",
            "1.001", "0.0001", "1_000", "1,000", "0x10",
            "1.2.3", "1 0", "1\n.00", None, 1, 1.0, True, [], {},
        ]
        for raw in invalid:
            with self.subTest(raw=raw, position="balance"):
                self.unchanged_error({"a": raw}, [])
            with self.subTest(raw=raw, position="transfer"):
                self.unchanged_error({"a": "100", "b": "0"}, [transfer(amount=raw)])

    def test_transfer_must_be_strictly_positive(self):
        for raw in ["0", "0.0", "0.00000", "000.000", " .00 "]:
            with self.subTest(raw=raw):
                self.unchanged_error({"a": "5", "b": "0"}, [transfer(amount=raw)])

    def test_invalid_outer_shapes(self):
        for balances in [None, [], (), "a", 1, False, set()]:
            with self.subTest(balances=repr(balances)):
                self.unchanged_error(balances, [])
        for transfers in [None, {}, (), "", 1, False, set()]:
            with self.subTest(transfers=repr(transfers)):
                self.unchanged_error({}, transfers)
        with self.assertRaises(ValueError):
            apply_batch({}, iter([]))
        for item in [None, [], (), "", 1, False]:
            with self.subTest(item=repr(item)):
                self.unchanged_error({"a": "1", "b": "0"}, [item])

    def test_missing_and_invalid_fields(self):
        for field in ["id", "from", "to", "amount"]:
            item = transfer()
            del item[field]
            with self.subTest(missing=field):
                self.unchanged_error({"a": "1", "b": "0"}, [item])
        for field in ["id", "from", "to"]:
            for raw in ["", None, 1, True, [], {}]:
                item = transfer()
                item[field] = raw
                with self.subTest(field=field, raw=raw):
                    self.unchanged_error({"a": "1", "b": "0"}, [item])
        for key in ["", None, 1, False, ()]:
            with self.subTest(account=key):
                self.unchanged_error({key: "1"}, [])

    def test_nonempty_names_and_extra_fields(self):
        balances = {" ": "2", "b": "0"}
        transactions = [transfer(identifier=" ", source=" ", amount=".5", ignored={"x": [1]})]
        before = copy.deepcopy((balances, transactions))
        self.assertEqual(apply_batch(balances, transactions), {" ": "1.50", "b": "0.50"})
        self.assertEqual((balances, transactions), before)

    def test_ordered_funding_and_late_failure(self):
        balances = {"a": "1", "b": "0", "c": "0"}
        transactions = [transfer(), transfer("t2", "b", "c", "1")]
        before = copy.deepcopy((balances, transactions))
        self.assertEqual(apply_batch(balances, transactions), {"a": "0.00", "b": "0.00", "c": "1.00"})
        self.assertEqual((balances, transactions), before)
        self.unchanged_error(balances, list(reversed(transactions)))
        self.unchanged_error(balances, transactions + [transfer("t3", "a", "b", ".01")])

    def test_unknown_accounts(self):
        for source, destination in [("missing", "b"), ("a", "missing"), ("missing", "missing")]:
            with self.subTest(source=source, destination=destination):
                self.unchanged_error({"a": "1", "b": "0"}, [transfer(source=source, destination=destination)])

    def test_self_transfers_require_funds(self):
        balances = {"a": "1.02"}
        self.assertEqual(apply_batch(balances, [transfer(destination="a", amount="1.02")]), balances)
        self.unchanged_error(balances, [transfer(destination="a", amount="1.03")])
        self.unchanged_error({"a": "0"}, [transfer(destination="a", amount=".01")])

    def test_normalized_replay_once_without_rechecking_spent_funds(self):
        balances = {"a": "1", "b": "0"}
        transactions = [transfer(amount="1.0"), transfer(amount="01.000", ignored="anything")]
        self.assertEqual(apply_batch(balances, transactions), {"a": "0.00", "b": "1.00"})
        item = transfer(amount=".25")
        self.assertEqual(apply_batch(balances, [item, item]), {"a": "0.75", "b": "0.25"})

    def test_conflicting_replay(self):
        balances = {"a": "5", "b": "5", "c": "5"}
        conflicts = [transfer(source="b"), transfer(destination="c"), transfer(amount="1.01")]
        for item in conflicts:
            with self.subTest(item=item):
                self.unchanged_error(balances, [transfer(), item])

    def test_replay_fields_validated_before_deduplication(self):
        balances = {"a": "5", "b": "0"}
        for field, bad_values in {
            "amount": ["1e0", "+1", "1.001", "0", 1, None],
            "from": [None, 1, ""],
            "to": [None, 1, ""],
        }.items():
            for raw in bad_values:
                duplicate = transfer()
                duplicate[field] = raw
                with self.subTest(field=field, raw=raw):
                    self.unchanged_error(balances, [transfer(), duplicate])
        duplicate = transfer()
        del duplicate["amount"]
        self.unchanged_error(balances, [transfer(), duplicate])

    def test_huge_integers_exact_cents_and_context_independence(self):
        digits = "9" * 100
        balances = {"a": digits + ".99", "b": "0.01", "c": "0"}
        with localcontext() as context:
            context.prec = 1
            result = apply_batch(balances, [transfer(amount=".01"), transfer("t2", "b", "c", ".02")])
        self.assertEqual(result, {"a": digits + ".98", "b": "0.00", "c": "0.02"})
        self.assertEqual(apply_batch({"a": digits + ".99", "b": ".01"}, [transfer("t", "b", "a", ".01")]),
                         {"a": "1" + "0" * 100 + ".00", "b": "0.00"})

    def test_more_than_interpreter_decimal_conversion_limit(self):
        zeros = "0" * 5000
        balances = {"a": "1" + zeros + ".01", "b": "0"}
        self.assertEqual(apply_batch(balances, [transfer(amount=".01")]),
                         {"a": "1" + zeros + ".00", "b": "0.01"})
        self.assertEqual(apply_batch({"a": "9" * 5001 + ".99", "b": ".01"},
                                     [transfer("t", "b", "a", ".01")]),
                         {"a": "1" + "0" * 5001 + ".00", "b": "0.00"})

    def test_seeded_conservation_and_replay_sequences(self):
        rng = random.Random(20261210)
        names = ["a", "b", "c", "d"]
        for batch in range(100):
            initial = {name: rng.randrange(0, 100000) for name in names}
            reference = initial.copy()
            transactions = []
            for index in range(50):
                source = rng.choice(names)
                destination = rng.choice(names)
                if reference[source] == 0:
                    continue
                amount = rng.randrange(1, reference[source] + 1)
                text = f"{amount // 100}.{amount % 100:02d}"
                item = transfer(f"{batch}-{index}", source, destination, text)
                transactions.append(item)
                if source != destination:
                    reference[source] -= amount
                    reference[destination] += amount
                if rng.randrange(3) == 0:
                    transactions.append({**item, "amount": " " + text + "000 "})
            balances = {name: f"{value // 100}.{value % 100:02d}" for name, value in initial.items()}
            expected = {name: f"{value // 100}.{value % 100:02d}" for name, value in reference.items()}
            before = copy.deepcopy((balances, transactions))
            with self.subTest(batch=batch):
                self.assertEqual(apply_batch(balances, transactions), expected)
                self.assertEqual(sum(reference.values()), sum(initial.values()))
                self.assertEqual((balances, transactions), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
