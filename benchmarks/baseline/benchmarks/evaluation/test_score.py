"""Frozen scorer regression tests; fixtures are never benchmark submissions."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from decimal import getcontext


HERE = Path(__file__).resolve().parent
SCORE_PATH = HERE / "score.py"

REFERENCE_LEDGER = r'''
import re

def cents(value, positive=False):
    if not isinstance(value, str):
        raise ValueError("amount must be a string")
    value = value.strip()
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
        raise ValueError("invalid amount")
    whole, dot, fraction = value.partition(".")
    if any(char != "0" for char in fraction[2:]):
        raise ValueError("fraction of a cent")
    result = int(whole) * 100 + int((fraction + "00")[:2])
    if positive and result == 0:
        raise ValueError("nonpositive transfer")
    return result

def apply_batch(balances, transfers):
    if not isinstance(balances, dict) or not isinstance(transfers, list):
        raise ValueError("invalid outer shape")
    values = {}
    for account, amount in balances.items():
        if not isinstance(account, str) or not account:
            raise ValueError("invalid account")
        values[account] = cents(amount)
    seen = {}
    for transfer in transfers:
        if not isinstance(transfer, dict):
            raise ValueError("invalid transfer shape")
        try:
            ident = transfer["id"]
            source = transfer["from"]
            target = transfer["to"]
            amount = transfer["amount"]
        except KeyError as error:
            raise ValueError("missing field") from error
        if any(not isinstance(value, str) or not value
               for value in (ident, source, target)):
            raise ValueError("invalid identifier")
        amount = cents(amount, positive=True)
        if source not in values or target not in values:
            raise ValueError("unknown account")
        content = (source, target, amount)
        if ident in seen:
            if seen[ident] != content:
                raise ValueError("id conflict")
            continue
        if values[source] < amount:
            raise ValueError("insufficient balance")
        if source != target:
            values[source] -= amount
            values[target] += amount
        seen[ident] = content
    return {account: f"{amount // 100}.{amount % 100:02d}"
            for account, amount in values.items()}
'''


class ScorerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="_test_", dir=HERE)
        self.addCleanup(self.temporary.cleanup)
        self.output = Path(self.temporary.name)

    def scorer(self):
        self.assertTrue(SCORE_PATH.is_file(), "score.py is the missing feature")
        spec = importlib.util.spec_from_file_location("frozen_score", SCORE_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def write_outputs(self, ledger=REFERENCE_LEDGER):
        module = self.scorer()
        oracle = module.load_oracle()
        (self.output / "ledger.py").write_text(ledger, encoding="utf-8")
        evidence = {"claims": [
            {"id": ident, "verdict": data["verdicts"][0],
             "sources": data["sources"], "reason": "仅检查非空，不判读解释。"}
            for ident, data in oracle["evidence"]["claims"].items()]}
        self.write_json("evidence.json", evidence)
        self.write_json("dependency.json", oracle["dependency"])
        return module, oracle

    def write_json(self, filename, data):
        (self.output / filename).write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def read_json(self, filename):
        return json.loads((self.output / filename).read_text(encoding="utf-8"))

    def by_id(self, task):
        return {check["id"]: check for check in task["checks"]}

    def test_correct_reference_passes_every_frozen_condition(self):
        module, oracle = self.write_outputs()
        result = module.score_directory(self.output)
        self.assertTrue(result["overall"]["complete"], result)
        self.assertEqual(result["overall"]["score_percent"], 100.0)
        expected_count = len(oracle["ledger"]["cases"]) + 11 + 5
        self.assertGreaterEqual(len(oracle["ledger"]["cases"]), 70)
        self.assertEqual(result["overall"]["total_checks"], expected_count)
        for task in result["tasks"].values():
            self.assertTrue(all(check["passed"] for check in task["checks"]))
            self.assertTrue(all(check["exception"] is None for check in task["checks"]))

    def test_wrong_candidates_fail_all_three_tasks(self):
        module, _ = self.write_outputs("def apply_batch(balances, transfers): return balances\n")
        evidence = self.read_json("evidence.json")
        for claim in evidence["claims"]:
            claim.update(verdict="supported", sources=["S8"])
        self.write_json("evidence.json", evidence)
        self.write_json("dependency.json", {"affected": [], "production_ready": [],
            "review_ready": [], "retain": "New@1", "next": []})
        result = module.score_directory(self.output)
        for task in result["tasks"].values():
            self.assertFalse(task["complete"])
            self.assertLess(task["score_percent"], 100.0)

    def test_missing_files_are_candidate_failures(self):
        module = self.scorer()
        result = module.score_directory(self.output)
        self.assertEqual(result["overall"]["score_percent"], 0.0)
        self.assertFalse(result["overall"]["complete"])
        for task in result["tasks"].values():
            self.assertTrue(all(not check["passed"] for check in task["checks"]))
            self.assertTrue(all(check["exception"] for check in task["checks"]))

    def test_invalid_json_is_recorded_without_stopping_other_tasks(self):
        module, _ = self.write_outputs()
        (self.output / "evidence.json").write_text("{broken", encoding="utf-8")
        result = module.score_directory(self.output)
        self.assertTrue(result["tasks"]["ledger"]["complete"])
        self.assertTrue(result["tasks"]["dependency"]["complete"])
        self.assertEqual(result["tasks"]["evidence"]["passed"], 0)
        self.assertTrue(all(check["exception"]["type"] == "JSONDecodeError"
                            for check in result["tasks"]["evidence"]["checks"]))

    def test_deeply_nested_candidate_json_is_a_scored_failure(self):
        module, _ = self.write_outputs()
        nested = "[" * 10000 + "0" + "]" * 10000
        for filename, function in (("evidence.json", module.score_evidence),
                                   ("dependency.json", module.score_dependency)):
            with self.subTest(filename=filename):
                (self.output / filename).write_text(nested, encoding="utf-8")
                result = function(self.output / filename)
                self.assertEqual(result["passed"], 0)
                self.assertTrue(all(check["exception"] is not None
                                    for check in result["checks"]))

    def test_reasons_are_only_required_to_be_nonempty(self):
        module, _ = self.write_outputs()
        evidence = self.read_json("evidence.json")
        evidence["claims"][0]["reason"] = "a"
        self.write_json("evidence.json", evidence)
        self.assertTrue(module.score_evidence(self.output / "evidence.json")["complete"])
        evidence["claims"][0]["reason"] = "  \n \t"
        self.write_json("evidence.json", evidence)
        result = module.score_evidence(self.output / "evidence.json")
        self.assertFalse(self.by_id(result)["evidence.C1"]["passed"])
        self.assertTrue(self.by_id(result)["evidence.C2"]["passed"])

    def test_epistemic_boundary_verdicts_are_frozen_before_runs(self):
        module, _ = self.write_outputs()
        evidence = self.read_json("evidence.json")
        for claim in evidence["claims"]:
            if claim["id"] in ("C5", "C10"):
                claim["verdict"] = "insufficient"
        self.write_json("evidence.json", evidence)
        self.assertTrue(module.score_evidence(self.output / "evidence.json")["complete"])
        for claim in evidence["claims"]:
            if claim["id"] in ("C5", "C10"):
                claim["verdict"] = "contradicted"
        self.write_json("evidence.json", evidence)
        self.assertTrue(module.score_evidence(self.output / "evidence.json")["complete"])
        evidence["claims"][0]["verdict"] = "insufficient"
        self.write_json("evidence.json", evidence)
        self.assertFalse(module.score_evidence(self.output / "evidence.json")["complete"])

    def test_sources_are_exact_minimal_sets_and_claim_ids_unique(self):
        module, _ = self.write_outputs()
        evidence = self.read_json("evidence.json")
        evidence["claims"][0]["sources"] = ["S1", "S2"]
        evidence["claims"][1]["sources"] = ["S2", "S2"]
        evidence["claims"].append(dict(evidence["claims"][2]))
        evidence["claims"].append({"id": "C99", "verdict": "supported",
                                     "sources": ["S1"], "reason": "x"})
        self.write_json("evidence.json", evidence)
        checks = self.by_id(module.score_evidence(self.output / "evidence.json"))
        for ident in ("evidence.coverage", "evidence.C1", "evidence.C2", "evidence.C3"):
            self.assertFalse(checks[ident]["passed"], ident)
        self.assertTrue(checks["evidence.C4"]["passed"])

    def test_dependency_order_ignored_duplicates_rejected(self):
        module, _ = self.write_outputs()
        dependency = self.read_json("dependency.json")
        for key, value in dependency.items():
            if isinstance(value, list):
                value.reverse()
        self.write_json("dependency.json", dependency)
        self.assertTrue(module.score_dependency(self.output / "dependency.json")["complete"])
        dependency["affected"].append(dependency["affected"][0])
        self.write_json("dependency.json", dependency)
        result = module.score_dependency(self.output / "dependency.json")
        self.assertFalse(self.by_id(result)["dependency.affected"]["passed"])
        self.assertEqual(result["passed"], 4)

    def test_candidate_execution_is_isolated_from_scorer(self):
        module, _ = self.write_outputs(
            "from decimal import getcontext\ngetcontext().prec = 3\nprint('candidate chatter')\n"
            + REFERENCE_LEDGER)
        precision = getcontext().prec
        result = module.score_ledger(self.output / "ledger.py")
        self.assertTrue(result["complete"], result)
        self.assertEqual(getcontext().prec, precision)

    def test_timeout_is_explicit_and_does_not_abort_json_scoring(self):
        module, _ = self.write_outputs("while True: pass\n")
        result = module.score_directory(self.output, timeout_seconds=0.2)
        self.assertFalse(result["tasks"]["ledger"]["complete"])
        self.assertTrue(all(check["exception"]["type"] == "TimeoutExpired"
                            for check in result["tasks"]["ledger"]["checks"]))
        self.assertTrue(result["tasks"]["evidence"]["complete"])
        self.assertTrue(result["tasks"]["dependency"]["complete"])

    def test_import_error_and_wrong_exception_type_are_failures(self):
        module, _ = self.write_outputs("raise RuntimeError('bad import')\n")
        result = module.score_ledger(self.output / "ledger.py")
        self.assertEqual(result["passed"], 0)
        self.assertTrue(all(check["exception"]["type"] == "RuntimeError"
                            for check in result["checks"]))
        (self.output / "ledger.py").write_text(
            REFERENCE_LEDGER.replace("raise ValueError", "raise TypeError"), encoding="utf-8")
        checks = self.by_id(module.score_ledger(self.output / "ledger.py"))
        self.assertFalse(checks["ledger.balance_shape_none"]["passed"])
        self.assertEqual(checks["ledger.balance_shape_none"]["exception"]["type"], "TypeError")

    def test_default_decimal_precision_bug_is_caught(self):
        broken = REFERENCE_LEDGER.replace("import re", "import re\nfrom decimal import Decimal").replace(
            'result = int(whole) * 100 + int((fraction + "00")[:2])',
            'result = int(Decimal(value) * 100)')
        module, _ = self.write_outputs(broken)
        checks = self.by_id(module.score_ledger(self.output / "ledger.py"))
        self.assertFalse(checks["ledger.huge_default_precision"]["passed"])
        self.assertTrue(checks["ledger.basic_transfer"]["passed"])

    def test_duplicate_validation_self_balance_and_order_mutants_are_caught(self):
        mutants = [
            (REFERENCE_LEDGER.replace("for transfer in transfers:",
                "for transfer in transfers:\n        if isinstance(transfer, dict) and transfer.get('id') in seen:\n            continue"),
             "ledger.duplicate_invalid_amount"),
            (REFERENCE_LEDGER.replace("if values[source] < amount:",
                                      "if source != target and values[source] < amount:"),
             "ledger.self_insufficient"),
            (REFERENCE_LEDGER.replace("for transfer in transfers:",
                                      "for transfer in reversed(transfers):"),
             "ledger.sequential_funding"),
        ]
        module, _ = self.write_outputs()
        for source, expected_failure in mutants:
            with self.subTest(mutant=expected_failure):
                (self.output / "ledger.py").write_text(source, encoding="utf-8")
                checks = self.by_id(module.score_ledger(self.output / "ledger.py"))
                self.assertFalse(checks[expected_failure]["passed"])

    def test_input_mutation_on_success_and_failure_is_caught(self):
        mutant = REFERENCE_LEDGER.replace("seen = {}", "balances.clear()\n    seen = {}")
        module, _ = self.write_outputs(mutant)
        checks = self.by_id(module.score_ledger(self.output / "ledger.py"))
        for ident in ("ledger.basic_transfer", "ledger.insufficient"):
            self.assertFalse(checks[ident]["passed"])
            self.assertIn("mutated", checks[ident]["detail"])

    def test_mutation_of_detached_caller_transfer_reference_is_caught(self):
        mutant = REFERENCE_LEDGER.replace("def apply_batch(", "def original_apply_batch(") + r'''
def apply_batch(balances, transfers):
    if isinstance(transfers, list) and transfers and isinstance(transfers[0], dict):
        old = transfers[0]
        transfers[0] = dict(old)
        old['candidate_marker'] = True
    return original_apply_batch(balances, transfers)
'''
        module, _ = self.write_outputs(mutant)
        checks = self.by_id(module.score_ledger(self.output / "ledger.py"))
        self.assertFalse(checks["ledger.basic_transfer"]["passed"])
        self.assertIn("mutated", checks["ledger.basic_transfer"]["detail"])

    def test_total_is_equal_task_weight_not_check_weight(self):
        module, _ = self.write_outputs("raise RuntimeError('broken')\n")
        result = module.score_directory(self.output)
        self.assertAlmostEqual(result["overall"]["score_percent"], 200 / 3, places=5)
        self.assertEqual(result["overall"]["complete_tasks"], 2)

    def test_cli_scores_candidate_failure_with_exit_zero_and_serializes_checks(self):
        self.write_outputs("raise ValueError('broken candidate')\n")
        report = self.output / "score.json"
        process = subprocess.run([sys.executable, "-X", "utf8", "-B", str(SCORE_PATH),
            str(self.output), "--out", str(report)], capture_output=True, text=True,
            encoding="utf-8", timeout=15)
        self.assertEqual(process.returncode, 0, process.stderr)
        result = self.read_json("score.json")
        self.assertFalse(result["tasks"]["ledger"]["complete"])
        self.assertTrue(result["tasks"]["ledger"]["checks"][0]["exception"])

    def test_cli_environment_error_has_exit_two(self):
        self.scorer()
        process = subprocess.run([sys.executable, "-X", "utf8", "-B", str(SCORE_PATH),
            str(self.output / "missing"), "--out", str(self.output / "score.json")],
            capture_output=True, text=True, encoding="utf-8", timeout=15)
        self.assertEqual(process.returncode, 2)
        self.assertIn("environment_error", process.stderr)


if __name__ == "__main__":
    unittest.main()
