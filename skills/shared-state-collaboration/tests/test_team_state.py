"""真实 SQLite、文件与协议行为测试；Nxx 对应最终定稿故障表。"""
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "team_state.py"


class StateTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.is_file(), "尚未实现本地状态工具")
        spec = importlib.util.spec_from_file_location("team_state", SCRIPT)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "project"
        self.state = self.module.TeamState.init(self.root, "leader")
        self.counter = 0

    def apply(self, action, **values):
        snap = self.state.snapshot()
        return self.state.apply(dict(action=action, **values), snap["coordinator"],
                                snap["epoch"], snap["generation"])

    def obj(self, oid, version="1", **values):
        self.counter += 1
        source = Path(self.tmp.name) / f"source-{self.counter}.txt"
        source.write_text(values.pop("text", f"{oid}-{version}"), encoding="utf-8")
        return self.state.prepare(source, oid, version, **values)

    def publish(self, oid, version="1", **values):
        obj = self.obj(oid, version, **values)
        self.apply("publish", objects=[obj], evidence=["用户原始材料或实际检查"])
        return obj["key"]

    def contract(self, task, inputs=None, writes=None, kind="production", **extra):
        contract = dict(task=task, version="C1", parent=None,
                        constraints=[], goal="交付可核查产物", boundary="仅本地文件",
                        inputs=inputs or [], packages=[], tools=[],
                        writes=writes or [], acceptance=["结果满足合同"],
                        owner="worker", stop_conditions=["证据不足则阻塞"],
                        must_read=[], kind=kind)
        contract.update(extra)
        self.apply("contract", contract=contract)

    def new_run(self, task, attempt="A1", **extra):
        return self.apply("run", task=task, contract="C1", attempt=attempt, **extra)["result"]["run"]

    def start(self, run, operation=None, instance=None):
        operation = operation or "op-" + run.replace("/", "-")
        instance = instance or "host-" + run
        self.apply("dispatch", run=run, operation=operation, capacity=4, granted_tools=[], config={})
        self.apply("bind", operation=operation, instance=instance, receipt={"host": "actual-receipt"})
        result = self.apply("activate", operation=operation)["result"]
        self.apply("start_ack", operation=operation, instance=instance, token=result["token"])
        return operation, instance, result["token"]

    def submit(self, run, oid, dependencies=None):
        op, instance, token = self.start(run)
        obj = self.obj(oid, kind="artifact", dependencies=dependencies or [])
        self.apply("submit", run=run, operation=op, instance=instance, token=token,
                   objects=[obj], checks=["实际自检记录"])
        return obj["key"]

    def accept(self, run, obj):
        proof = self.publish("proof-" + obj.replace("@", "-"), verification=dict(
            targets=[obj], condition="结果满足合同", method="读回夹具", observed="符合", passed=True))
        return self.apply("accept", run=run, objects=[obj], reviewer="independent-reviewer",
                          checks=[{"condition": "结果满足合同", "passed": True, "evidence": [proof]}],
                          limitations=[])

    def test_N01_prepared_file_does_not_publish(self):
        first = self.publish("I")
        before = self.state.snapshot()
        self.obj("I", "2")
        self.assertEqual(self.state.snapshot(), before)
        self.assertEqual(self.state.snapshot()["current"]["I"], first)

    def test_N02_transaction_failure_rolls_back_everything(self):
        self.publish("I")
        self.contract("X", inputs=[{"object": "I@1", "purpose": "production"}])
        self.new_run("X")
        prepared = self.obj("I", "2")
        before = self.state.snapshot()
        with self.assertRaises(RuntimeError):
            self.state.apply({"action": "publish", "objects": [prepared], "evidence": ["核查"]},
                             "leader", 1, before["generation"], fault="before_commit")
        self.assertEqual(self.state.snapshot(), before)

    def test_N03_committed_outbox_survives_reopen(self):
        self.publish("I")
        self.contract("X", inputs=[{"object": "I@1", "purpose": "production"}])
        run = self.new_run("X")
        self.start(run)
        self.publish("I", "2")
        reopened = self.module.TeamState(self.root)
        self.assertTrue(reopened.snapshot()["outbox"])
        self.assertEqual(reopened.snapshot()["runs"][run]["applicability"], "pending")

    def test_N04_unknown_spawn_prevents_repeated_dispatch(self):
        self.contract("X")
        run = self.new_run("X")
        self.apply("dispatch", run=run, operation="op1", capacity=4, granted_tools=[], config={})
        self.apply("reconcile", operation="op1", outcome="unknown", receipt={"reason": "宿主无法确认"})
        with self.assertRaises(self.module.StateError):
            self.apply("dispatch", run=run, operation="op2", capacity=4, granted_tools=[], config={})

    def test_N05_takeover_requires_stopped_workers_and_rejects_stale_leader(self):
        self.contract("X", writes=["src"])
        run = self.new_run("X")
        op, _, _ = self.start(run)
        with self.assertRaises(self.module.StateError):
            self.apply("recover", new_coordinator="next", old_stopped=True, evidence=["宿主交接回执"])
        self.apply("reconcile", operation=op, outcome="stopped", receipt={"host": "确认实例及写入已停止"})
        self.apply("recover", new_coordinator="next", old_stopped=True, evidence=["宿主交接回执"])
        with self.assertRaises(self.module.StateError):
            self.state.apply({"action": "record", "note": "迟到写入"}, "leader", 1,
                             self.state.snapshot()["generation"])

    def test_N06_review_feedback_creates_new_run_without_rewriting_old_edges(self):
        self.contract("A")
        a1 = self.new_run("A")
        artifact = self.submit(a1, "implementation")
        self.contract("B", kind="review", inputs=[{"object": artifact, "purpose": "review"}])
        b1 = self.new_run("B", dependencies=[a1])
        feedback = self.submit(b1, "feedback", [artifact])
        self.accept(b1, feedback)
        self.apply("reject", run=a1, defects=["应修正条件"], evidence=[feedback])
        a2 = self.new_run("A", "A2", dependencies=[b1], feedback=[feedback])
        snap = self.state.snapshot()
        self.assertEqual(snap["runs"][a1]["dependencies"], [])
        self.assertEqual(snap["runs"][a2]["dependencies"], [b1])
        self.start(a2)

    def test_N07_unknown_schema_is_read_only_and_does_not_switch_entry(self):
        entry = json.loads((self.root / "project.json").read_text(encoding="utf-8"))
        entry["schema_version"] = 999
        (self.root / "project.json").write_text(json.dumps(entry), encoding="utf-8")
        reopened = self.module.TeamState(self.root)
        self.assertIn("generation", reopened.snapshot())
        with self.assertRaises(self.module.StateError):
            reopened.apply({"action": "record", "note": "write"}, "leader", 1, 0)
        self.assertEqual(json.loads((self.root / "project.json").read_text())["schema_version"], 999)

    def test_N08_tampered_input_blocks_production_and_acceptance(self):
        key = self.publish("source")
        self.contract("X", inputs=[{"object": key, "purpose": "production"}])
        run = self.new_run("X")
        path = self.root / self.state.snapshot()["objects"][key]["path"]
        path.write_text("tampered")
        with self.assertRaises(self.module.StateError):
            self.start(run)
        self.assertFalse(self.state.check()["ok"])

    def test_N09_errata_observation_invalidates_consumers(self):
        status = Path(self.tmp.name) / "errata.json"
        status.write_text(json.dumps({"package": "dev", "version": "1.0.0",
                                      "revision": 1, "status": "valid"}), encoding="utf-8")
        self.apply("lock_package", package="dev", version="1.0.0", errata_path=str(status), tools=[])
        self.contract("X", packages=[{"id": "dev", "version": "1.0.0"}])
        run = self.new_run("X")
        status.write_text(json.dumps({"package": "dev", "version": "1.0.0",
                                      "revision": 2, "status": "invalid", "reason": "已证实错误"}), encoding="utf-8")
        self.apply("observe_errata")
        self.assertEqual(self.state.snapshot()["runs"][run]["applicability"], "pending")
        with self.assertRaises(self.module.StateError):
            self.start(run)

    def test_N10_stale_export_cannot_authorize_write(self):
        view = self.state.export()
        old = view["generation"]
        self.publish("new")
        with self.assertRaises(self.module.StateError):
            self.state.apply({"action": "record", "note": "stale"}, "leader", 1, old)

    def test_N11_review_can_start_on_submitted_artifact_but_production_cannot(self):
        self.contract("A")
        a1 = self.new_run("A")
        obj = self.submit(a1, "artifact")
        self.contract("R", inputs=[{"object": obj, "purpose": "review"}], kind="review")
        review = self.new_run("R")
        self.start(review)
        self.contract("P", inputs=[{"object": obj, "purpose": "production"}])
        prod = self.new_run("P")
        with self.assertRaises(self.module.StateError):
            self.start(prod)

    def test_N12_unbound_or_unstarted_worker_cannot_submit(self):
        self.contract("X")
        run = self.new_run("X")
        obj = self.obj("result", kind="artifact")
        self.apply("dispatch", run=run, operation="op", capacity=4, granted_tools=[], config={})
        with self.assertRaises(self.module.StateError):
            self.apply("submit", run=run, operation="op", instance="worker", token="fake", objects=[obj], checks=[])
        self.apply("bind", operation="op", instance="worker", receipt={"host": "actual"})
        token = self.apply("activate", operation="op")["result"]["token"]
        with self.assertRaises(self.module.StateError):
            self.apply("submit", run=run, operation="op", instance="worker", token=token, objects=[obj], checks=[])
        self.apply("start_ack", operation="op", instance="worker", token=token)
        self.apply("submit", run=run, operation="op", instance="worker", token=token, objects=[obj], checks=["self check"])

    def test_file_conflict_capacity_and_tool_checks(self):
        self.contract("X", writes=["src"], tools=["python"])
        x = self.new_run("X")
        with self.assertRaises(self.module.StateError):
            self.apply("dispatch", run=x, operation="no-tool", capacity=1, granted_tools=[], config={})
        self.apply("dispatch", run=x, operation="x", capacity=1, granted_tools=["python"], config={})
        self.contract("Y", writes=["src/module.py"])
        y = self.new_run("Y")
        with self.assertRaises(self.module.StateError):
            self.apply("dispatch", run=y, operation="y", capacity=4, granted_tools=[], config={})
        self.contract("Z", writes=["docs"])
        z = self.new_run("Z")
        with self.assertRaises(self.module.StateError):
            self.apply("dispatch", run=z, operation="z", capacity=1, granted_tools=[], config={})

    def test_ack_checks_full_tuple_and_is_idempotent(self):
        self.publish("I")
        self.contract("X", inputs=[{"object": "I@1", "purpose": "production"}])
        run = self.new_run("X")
        _, instance, _ = self.start(run)
        self.publish("I", "2")
        event = next(iter(self.state.snapshot()["outbox"].values()))
        self.assertEqual(event["versions"], ["I@2"])
        ack = dict(event=event["id"], task="X", attempt="A1", instance=instance,
                   versions=event["versions"])
        with self.assertRaises(self.module.StateError):
            self.apply("ack", **dict(ack, instance="wrong"))
        self.apply("ack", **ack)
        self.apply("ack", **ack)
        self.assertEqual(self.state.snapshot()["outbox"][event["id"]]["status"], "acknowledged")
        self.assertEqual(self.state.snapshot()["runs"][run]["applicability"], "pending")

    def test_transitive_impact_leaves_unrelated_task_running(self):
        source = self.publish("source")
        self.contract("X", inputs=[{"object": source, "purpose": "production"}])
        x = self.new_run("X")
        output = self.submit(x, "derived", [source])
        self.accept(x, output)
        self.contract("Y", inputs=[{"object": output, "purpose": "production"}])
        y = self.new_run("Y")
        self.contract("Z")
        z = self.new_run("Z")
        self.publish("source", "2")
        snap = self.state.snapshot()
        self.assertEqual(snap["runs"][x]["applicability"], "pending")
        self.assertEqual(snap["runs"][y]["applicability"], "pending")
        self.assertEqual(snap["runs"][z]["applicability"], "applicable")
        self.assertEqual(snap["objects"][output]["applicability"], "pending")

    def test_context_keeps_must_read_closure_and_all_constraints(self):
        a = self.obj("A", must_read=["B@1"])
        b = self.obj("B", must_read=["A@1"])
        self.apply("publish", objects=[a, b], evidence=["材料"])
        self.contract("X", must_read=["A@1"], constraints=[{"object": "B@1", "clauses": ["REQ-1"]}])
        run = self.new_run("X")
        context = self.state.context(run)
        self.assertEqual(set(context["objects"]), {"A@1", "B@1"})
        self.assertEqual(context["constraints"][0]["clauses"], ["REQ-1"])

    def test_backup_restore_preserves_committed_metadata_and_bytes(self):
        self.publish("source")
        destination = Path(self.tmp.name) / "backup"
        self.state.backup(destination)
        restored = self.module.TeamState.restore(destination, Path(self.tmp.name) / "restored")
        self.assertEqual(restored.snapshot(), self.state.snapshot())
        self.assertTrue(restored.check()["ok"])

    def test_contract_and_round_history_are_immutable(self):
        self.contract("X")
        run = self.new_run("X")
        with self.assertRaises(self.module.StateError):
            self.contract("X", goal="changed")
        with self.assertRaises(self.module.StateError):
            self.new_run("X", dependencies=[run])

    def test_late_submit_and_missing_acceptance_evidence_are_rejected(self):
        self.contract("X")
        run = self.new_run("X")
        obj = self.submit(run, "result")
        with self.assertRaises(self.module.StateError):
            self.apply("accept", run=run, objects=[obj], reviewer="reviewer", checks=[], limitations=[])
        self.apply("reject", run=run, defects=["修正"], evidence=[obj])
        self.new_run("X", "A2")
        op = self.state.snapshot()["operations"]["op-" + run.replace("/", "-")]
        with self.assertRaises(self.module.StateError):
            self.apply("submit", run=run, operation=op["id"], instance=op["instance"],
                       token=op["token"], objects=[self.obj("late", kind="artifact")], checks=["check"])

    def test_open_handle_cannot_write_after_schema_entry_switch(self):
        entry = json.loads((self.root / "project.json").read_text())
        entry["schema_version"] = 999
        (self.root / "project.json").write_text(json.dumps(entry))
        with self.assertRaises(self.module.StateError):
            self.apply("record", note="old reader")

    def test_child_inherits_constraints_not_unrelated_parent_inputs(self):
        source = self.publish("parent-input")
        constraint = self.publish("core")
        self.contract("parent", inputs=[{"object": source, "purpose": "production"}],
                      constraints=[{"object": constraint, "clauses": ["REQ-1"]}])
        self.contract("child", parent={"task": "parent", "version": "C1"},
                      constraints=[{"object": constraint, "clauses": ["REQ-1"]}])
        with self.assertRaises(self.module.StateError):
            self.contract("bad", parent={"task": "parent", "version": "C1"})

    def test_additional_undeclared_stale_derivation_cannot_be_published(self):
        old = self.publish("source")
        self.publish("source", "2")
        self.contract("X")
        run = self.new_run("X")
        op, instance, token = self.start(run)
        artifact = self.obj("artifact", kind="artifact", dependencies=[old])
        with self.assertRaises(self.module.StateError):
            self.apply("submit", run=run, operation=op, instance=instance, token=token,
                       objects=[artifact], checks=["self check"])

    def test_rejected_producer_allows_review_of_its_stable_pending_output(self):
        self.contract("A")
        source_run = self.new_run("A")
        artifact = self.submit(source_run, "artifact")
        self.apply("reject", run=source_run, defects=["需要重新审查"], evidence=[artifact])
        before = self.state.snapshot()
        self.assertEqual(before["runs"][source_run]["status"], "rejected")
        self.assertEqual(before["objects"][artifact]["status"], "submitted")
        self.assertEqual(before["objects"][artifact]["applicability"], "pending")
        self.contract("R", kind="review", inputs=[{"object": artifact, "purpose": "review"}])
        review = self.new_run("R", dependencies=[source_run])
        feedback = self.submit(review, "feedback", [artifact])
        after = self.state.snapshot()
        self.assertEqual(after["runs"][review]["status"], "submitted")
        self.assertEqual(after["objects"][feedback]["review_dependencies"], [artifact])
        self.assertEqual(after["objects"][artifact], before["objects"][artifact])

    def test_rejected_output_still_blocks_production(self):
        self.contract("A")
        source_run = self.new_run("A")
        artifact = self.submit(source_run, "artifact")
        self.apply("reject", run=source_run, defects=["不得生产"], evidence=[artifact])
        self.contract("P", inputs=[{"object": artifact, "purpose": "production"}])
        production = self.new_run("P", dependencies=[source_run])
        with self.assertRaises(self.module.StateError):
            self.start(production)

    def test_review_does_not_bypass_unrelated_rejected_execution_dependency(self):
        self.contract("A")
        source_run = self.new_run("A")
        artifact = self.submit(source_run, "artifact")
        self.apply("reject", run=source_run, defects=["未完成依赖"], evidence=[artifact])
        other = self.publish("other")
        self.contract("R", kind="review", inputs=[{"object": other, "purpose": "review"}])
        review = self.new_run("R", dependencies=[source_run])
        with self.assertRaises(self.module.StateError):
            self.start(review)

    def test_missing_review_target_can_produce_defect_report(self):
        self.contract("A")
        source_run = self.new_run("A")
        artifact = self.submit(source_run, "artifact")
        self.contract("R", kind="review", inputs=[{"object": artifact, "purpose": "review"}])
        review = self.new_run("R")
        (self.root / self.state.snapshot()["objects"][artifact]["path"]).unlink()
        feedback = self.submit(review, "defect", [artifact])
        self.accept(review, feedback)

    def test_old_contract_cannot_be_accepted_after_current_contract_switch(self):
        self.contract("X")
        run = self.new_run("X")
        artifact = self.submit(run, "artifact")
        old = dict(self.state.snapshot()["contracts"]["X@C1"], version="C2", goal="新目标")
        self.apply("contract", contract=old)
        with self.assertRaises(self.module.StateError):
            self.accept(run, artifact)

    def test_contract_upgrade_invalidates_previous_outputs_and_actual_consumers(self):
        self.contract("X")
        x = self.new_run("X")
        artifact = self.submit(x, "artifact")
        self.accept(x, artifact)
        self.contract("Y", inputs=[{"object": artifact, "purpose": "production"}])
        y = self.new_run("Y")
        old = dict(self.state.snapshot()["contracts"]["X@C1"], version="C2", goal="新语义")
        self.apply("contract", contract=old)
        snapshot = self.state.snapshot()
        self.assertEqual(snapshot["runs"][x]["status"], "accepted")
        self.assertEqual(snapshot["runs"][x]["applicability"], "pending")
        self.assertEqual(snapshot["objects"][artifact]["applicability"], "pending")
        self.assertEqual(snapshot["runs"][y]["applicability"], "pending")
        self.assertTrue(snapshot["outbox"])
        with self.assertRaises(self.module.StateError):
            self.start(y)

    def test_stopped_instance_needs_new_attempt(self):
        self.contract("X")
        run = self.new_run("X")
        op, _, _ = self.start(run)
        self.apply("reconcile", operation=op, outcome="stopped", receipt={"host": "已停止"})
        with self.assertRaises(self.module.StateError):
            self.apply("dispatch", run=run, operation="replacement", capacity=4, granted_tools=[], config={})
        fresh = self.new_run("X", "A2")
        self.start(fresh)

    def test_invalid_package_does_not_block_unrelated_recovery_or_restore(self):
        status = Path(self.tmp.name) / "errata.json"
        status.write_text(json.dumps({"package": "dev", "version": "1", "revision": 1, "status": "valid"}))
        self.apply("lock_package", package="dev", version="1", errata_path=str(status), tools=[])
        self.contract("uses-package", packages=[{"id": "dev", "version": "1"}])
        affected = self.new_run("uses-package")
        self.contract("unrelated")
        unrelated = self.new_run("unrelated")
        status.write_text(json.dumps({"package": "dev", "version": "1", "revision": 2, "status": "invalid"}))
        self.apply("recover", new_coordinator="next", old_stopped=True, evidence=["宿主确认"])
        self.assertEqual(self.state.snapshot()["runs"][affected]["applicability"], "pending")
        self.start(unrelated)
        op = "op-" + unrelated.replace("/", "-")
        self.apply("reconcile", operation=op, outcome="stopped", receipt={"host": "已停止"})
        backup = Path(self.tmp.name) / "backup-invalid-package"
        self.state.backup(backup)
        status.unlink()
        restored = self.module.TeamState.restore(backup, Path(self.tmp.name) / "restored-invalid-package")
        self.assertEqual(restored.snapshot()["coordinator"], "next")
        self.assertFalse(restored.check()["ok"])

    def test_unreadable_errata_marks_only_consumers_pending(self):
        status = Path(self.tmp.name) / "errata.json"
        status.write_text(json.dumps({"package": "dev", "version": "1", "revision": 1, "status": "valid"}))
        self.apply("lock_package", package="dev", version="1", errata_path=str(status), tools=[])
        self.contract("consumer", packages=[{"id": "dev", "version": "1"}])
        consumer = self.new_run("consumer")
        self.contract("independent")
        other = self.new_run("independent")
        status.unlink()
        result = self.apply("observe_errata")["result"]
        self.assertTrue(result["issues"])
        self.assertEqual(self.state.snapshot()["runs"][consumer]["applicability"], "pending")
        self.start(other)


    def test_publish_cannot_invalidate_its_own_production_basis(self):
        selection = self.publish("selection", kind="decision")
        comparison = self.publish("comparison", kind="decision", dependencies=[selection])
        replacement = self.obj("selection", "2", kind="decision", dependencies=[comparison])
        before = self.state.snapshot()
        with self.assertRaises(self.module.StateError):
            self.apply("publish", objects=[replacement], evidence=["拟发布选择"])
        self.assertEqual(self.state.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
