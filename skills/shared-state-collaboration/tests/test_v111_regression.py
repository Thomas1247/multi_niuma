"""Regression tests for whole-round gates, historical review and compact status."""
import json
import subprocess
import sys
import unittest
from unittest.mock import patch
import test_team_state as fixtures


class V111Regression(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.StateTests()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        self.state = self.c.state
        self.apply = self.c.apply
        self.error = self.c.module.StateError

    def accepted(self, name, deps=()):
        self.c.contract(name)
        run = self.c.new_run(name, dependencies=list(deps))
        artifact = self.c.submit(run, name.lower())
        self.c.accept(run, artifact)
        return run, artifact

    def test_contract_upgrade_propagates_through_execution_only_chain(self):
        a, _ = self.accepted("A")
        b, bo = self.accepted("B", [a])
        self.c.contract("C")
        c = self.c.new_run("C", dependencies=[b])
        independent, io = self.accepted("Other")
        old = self.state.snapshot()["contracts"]["A@C1"]
        self.apply("contract", contract=dict(old, version="C2", goal="changed"))
        s = self.state.snapshot()
        self.assertEqual(s["runs"][c]["applicability"], "pending")
        self.assertEqual(s["objects"][bo]["applicability"], "pending")
        self.assertEqual(s["objects"][io]["applicability"], "applicable")
        self.assertEqual(s["runs"][independent]["applicability"], "applicable")
        self.assertIn(c, {f'{n["task"]}/{n["attempt"]}' for n in s["outbox"].values()})
        with self.assertRaises(self.error):
            self.c.start(c)

    def test_legacy_snapshots_are_blocked_even_without_propagation(self):
        a, _ = self.accepted("A")
        self.c.contract("B")
        b = self.c.new_run("B", dependencies=[a])
        # Emulate a pre-upgrade database: old code did not mark the
        # execution-only downstream pending upon a contract update.
        old = self.state.snapshot()["contracts"]["A@C1"]
        with patch.object(self.state, "_impact", return_value=[]):
            self.apply("contract", contract=dict(old, version="C2", goal="changed"))
        self.assertEqual(self.state.snapshot()["runs"][b]["applicability"], "applicable")
        with self.assertRaisesRegex(self.error, "执行依赖"):
            self.c.start(b)

    def test_upstream_proof_withdrawal_reaches_execution_only_consumer(self):
        a, _ = self.accepted("A")
        b, bo = self.accepted("B", [a])
        self.c.publish("proof-a-1", "2", text="withdraw old proof")
        snap = self.state.snapshot()
        self.assertEqual(snap["runs"][b]["applicability"], "pending")
        self.assertEqual(snap["objects"][bo]["applicability"], "pending")

    def test_tampered_prerequisite_blocks_acceptance_after_submission(self):
        a, ao = self.accepted("A")
        self.c.contract("B")
        b = self.c.new_run("B", dependencies=[a])
        bo = self.c.submit(b, "b")
        self.c.publish("checked-b", verification=dict(
            targets=[bo], condition="结果满足合同", method="read", observed="matches", passed=True))
        old = self.state.snapshot()["objects"][ao]
        (self.state.project / old["path"]).write_bytes(b"tampered")
        before = self.state.snapshot()
        with self.assertRaises(self.error):
            self.apply("accept", run=b, objects=[bo], reviewer="r", checks=[
                dict(condition="结果满足合同", passed=True, evidence=["checked-b@1"])])
        self.assertEqual(self.state.snapshot(), before)

    def test_already_accepted_consumer_not_usable_after_prerequisite_corruption(self):
        a, ao = self.accepted("A")
        b, bo = self.accepted("B", [a])
        old = self.state.snapshot()["objects"][ao]
        (self.state.project / old["path"]).write_bytes(b"tampered")
        self.c.contract("C", inputs=[{"object": bo, "purpose": "production"}])
        c = self.c.new_run("C")
        with self.assertRaises(self.error):
            self.c.start(c)

    def test_final_delivery_cannot_ignore_corrupted_execution_prerequisite(self):
        a, ao = self.accepted("A")
        b, bo = self.accepted("B", [a])
        plan = {"requirements":[{"id":"R1","task":"B","output":"b","condition":"结果满足合同"}],
                "integration":{"id":"I1","task":"Final","output":"final","condition":"结果满足合同"}}
        pk = self.c.publish("delivery-plan", kind="core", text=json.dumps(plan, ensure_ascii=False))
        refs = [pk, bo]
        self.c.contract("Final", inputs=[{"object":key,"purpose":"production"} for key in refs])
        f = self.c.new_run("Final")
        fo = self.c.submit(f, "final", refs)
        proof = self.c.publish("final-proof", verification=dict(
            targets=[fo], condition="结果满足合同", method="read", observed="matches", passed=True))
        self.apply("accept", run=f, objects=[fo], reviewer="r", integrate=True,
                   checks=[dict(condition="结果满足合同", passed=True, evidence=[proof])])
        self.assertTrue(self.state.delivery()["ok"])
        meta = self.state.snapshot()["objects"][ao]
        (self.state.project / meta["path"]).write_bytes(b"tampered")
        report = self.state.delivery()
        self.assertFalse(report["ok"])
        self.assertTrue(report["issues"])

    def test_duplicate_execution_dependencies_rejected_atomically(self):
        a, _ = self.accepted("A")
        self.c.contract("B")
        before = self.state.snapshot()
        with self.assertRaises(self.error):
            self.c.new_run("B", dependencies=[a, a])
        self.assertEqual(self.state.snapshot(), before)

    def test_historical_review_survives_producer_rejection(self):
        a, ao = self.accepted("A")
        self.c.contract("Review", kind="review", inputs=[{"object":ao,"purpose":"review"}])
        r = self.c.new_run("Review", dependencies=[a])
        ro = self.c.submit(r, "review", [ao])
        self.c.accept(r, ro)
        self.apply("reject", run=a, defects=["correction required"], evidence=[ro])
        self.assertEqual(self.state.snapshot()["objects"][ro]["applicability"], "applicable")
        self.c.contract("Fix", inputs=[{"object":ro,"purpose":"production"}])
        f = self.c.new_run("Fix", dependencies=[r])
        self.c.start(f)

    def test_status_reports_current_outputs_without_invalidating_siblings(self):
        self.c.contract("A")
        run = self.c.new_run("A")
        op, instance, permit = self.c.start(run)
        outputs = [self.c.obj(name, kind="artifact") for name in ("a", "b", "c")]
        self.apply("submit", run=run, operation=op, instance=instance, token=permit,
                   objects=outputs, checks=["checked individually"])
        for obj in outputs:
            self.c.accept(run, obj["key"])
        self.c.contract("Whole")
        whole = self.c.new_run("Whole", dependencies=[run])
        self.c.contract("Part", inputs=[dict(object="c@1", purpose="production")])
        part = self.c.new_run("Part")
        for proof in ("proof-a-1", "proof-b-1"):
            self.c.publish(proof, "2", text="withdrawn")
        summary = self.state.status(limit=1)
        self.assertEqual(summary["counts"]["pending_current_outputs"], 2)
        self.assertEqual(summary["pending_outputs"], ["a@1"])
        self.assertTrue(summary["truncated"]["pending_outputs"])
        self.assertEqual(self.state.snapshot()["runs"][whole]["applicability"], "pending")
        self.c.start(part)

    def test_compact_status_is_read_only_bounded_and_has_authoritative_header(self):
        for i in range(3):
            self.c.contract(f"T{i}")
            self.c.new_run(f"T{i}")
            self.apply("dispatch", run=f"T{i}/A1", operation=f"O{i}", capacity=3, granted_tools=[])
        for i in range(50):
            self.c.publish(f"src{i}", text=f"unique record {i}")
        snap = self.state.snapshot()
        report = self.state.status("T0/A1", limit=2)
        self.assertEqual(report["generation"], snap["generation"])
        self.assertEqual(report["epoch"], snap["epoch"])
        self.assertEqual(report["coordinator"], snap["coordinator"])
        self.assertEqual(report["counts"]["active_operations"], 3)
        self.assertTrue(report["truncated"]["active_operations"])
        self.assertEqual(len(report["active_operations"]), 2)
        self.assertEqual(report["focus"]["id"], "T0/A1")
        self.assertNotIn("objects", report)
        self.assertLess(len(json.dumps(report)), len(json.dumps(snap)) / 5)
        self.assertEqual(self.state.snapshot(), snap)
        command = [sys.executable, "-X", "utf8", "-B", str(fixtures.SCRIPT),
                   "status", "--project", str(self.state.project), "--run", "T0/A1", "--limit", "2"]
        result = subprocess.run(command, capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(json.loads(result.stdout), report)
        bad = subprocess.run(command[:-1]+["0"], capture_output=True, encoding="utf-8")
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(self.state.snapshot(), snap)


if __name__ == "__main__":
    unittest.main()
