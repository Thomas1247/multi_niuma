"""跨阶段回归，使用真实临时数据库、模拟宿主回执和可重放的状态变化。"""
import json
import subprocess
import sys
import unittest

import test_acceptance as fixtures


def production(*keys):
    return [dict(object=key, purpose="production") for key in keys]


class LongTasks(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.AcceptanceTests()
        self.addCleanup(self.c.doCleanups)
        self.c.setUp()
        self.state = self.c.state
        self.commit = self.c.commit
        self.error = self.c.module.StateError

    def accepted(self, task, name, refs=(), **fields):
        run = self.c.contract(task, inputs=production(*refs), **fields)
        target, _ = self.c.submit(run, name, dependencies=list(refs))
        self.c.accept(run, target, self.c.checked(target, name=name + "-proof"))
        return target

    def dispatch(self, run):
        return self.commit("dispatch", run=run, operation="next", capacity=2, granted_tools=[])

    def test_deep_graph_does_not_depend_on_python_recursion_limit(self):
        graph = {str(i): [str(i - 1)] for i in range(1500, 0, -1)}
        graph["0"] = []
        graph["other"] = []
        self.state._acyclic(graph)
        snap = self.state.snapshot()
        snap["objects"] = {key: dict(dependencies=refs, must_read=[], applicability="applicable")
                           for key, refs in graph.items()}
        self.state._impact(snap, ["0"], "输入更正")
        self.assertEqual(snap["objects"]["1500"]["applicability"], "pending")
        self.assertEqual(snap["objects"]["other"]["applicability"], "applicable")
        graph["0"] = ["1500"]
        with self.assertRaises(self.error):
            self.state._acyclic(graph)

    def test_withdraw_review_and_recover_blocks_whole_chain_only(self):
        run, target, _ = self.c.target(independent=True)
        proof, reviewer = self.c.review(target)
        self.c.accept(run, target, proof, reviewer)
        chain = [target]
        for i in range(6):
            chain.append(self.accepted(f"D{i}", f"result{i}", [chain[-1]]))
        unrelated = self.c.contract("Other")
        downstream = self.c.contract("Next", inputs=production(chain[-1]))
        self.commit("reject", run="R/A1", defects=["唯一报告被撤回"], evidence=[self.c.proof("withdraw")])
        self.state = self.c.state = self.c.module.TeamState(self.c.base / "state")
        self.commit("recover", new_coordinator="next", old_stopped=True, evidence=["模拟接手"])
        snap = self.state.snapshot()
        self.assertTrue(all(snap["objects"][k]["applicability"] == "pending" for k in chain))
        self.assertEqual(snap["runs"][unrelated]["applicability"], "applicable")
        with self.assertRaises(self.error):
            self.dispatch(downstream)

    def test_review_without_precommit_is_not_independent(self):
        run, target, _ = self.c.target(independent=True)
        proof, reviewer = self.c.review(target, freeze=False)
        with self.assertRaisesRegex(self.error, "独立预期"):
            self.c.accept(run, target, proof, reviewer)

    def test_changed_expected_rejected(self):
        run, target, _ = self.c.target(independent=True)
        proof, reviewer = self.c.review(target, findings=[dict(condition="满足字段语义",
            targets=[target], expected="看到答案后才改写", passed=True, method="比较", observed="一致")])
        with self.assertRaisesRegex(self.error, "独立预期"):
            self.c.accept(run, target, proof, reviewer)

    def test_reused_self_check_for_another_attempt_fails(self):
        run, target, _ = self.c.target()
        proof = self.c.checked(target)
        self.c.accept(run, target, proof)
        new = self.commit("run", task="P", contract="C1", attempt="A2")["run"]
        other, _ = self.c.submit(new, "other")
        with self.assertRaisesRegex(self.error, "本轮受检版本"):
            self.c.accept(new, other, proof)

    def test_tampered_extra_dependency_blocks_acceptance(self):
        extra = self.c.proof("extra", content="独立附加依据")
        run = self.c.contract("P")
        obj, _ = self.c.submit(run, "target", dependencies=[extra])
        proof = self.c.checked(obj)
        meta = self.state.snapshot()["objects"][extra]
        # 夹具中默认正文相同，先确认此处损坏的仅是附加依据。
        self.assertNotEqual(meta["path"], self.state.snapshot()["objects"][obj]["path"])
        (self.state.project / meta["path"]).write_bytes(b"damaged")
        with self.assertRaises(self.error):
            self.c.accept(run, obj, proof)

    def test_ancestor_change_invalidates_grandchild(self):
        rule = self.c.proof("rule", kind="core")
        self.c.contract("Root")
        self.c.contract("Child", parent=dict(task="Root", version="C1"))
        output = self.accepted("Leaf", "leaf", parent=dict(task="Child", version="C1"))
        root = self.state.snapshot()["contracts"]["Root@C1"]
        self.commit("contract", contract=dict(root, version="C2",
                    constraints=[dict(object=rule, clauses=["new"])]))
        self.assertEqual(self.state.snapshot()["objects"][output]["applicability"], "pending")
        fresh = self.commit("run", task="Leaf", attempt="A2", contract="C1")["run"]
        with self.assertRaisesRegex(self.error, "父合同"):
            self.dispatch(fresh)

    def test_unchanged_inheritance_retains_child(self):
        self.c.contract("Root")
        child = self.c.contract("Child", parent=dict(task="Root", version="C1"))
        root = self.state.snapshot()["contracts"]["Root@C1"]
        self.commit("contract", contract=dict(root, version="C2", owner="new-owner"))
        self.assertEqual(self.dispatch(child)["initial_permission"], "READ_ONLY_WAIT")

    def test_late_stop_does_not_rewrite_result(self):
        self.accepted("P", "target")
        before = self.state.snapshot()
        with self.assertRaises(self.error):
            self.commit("reconcile", operation="op-target", outcome="stopped", receipt={"fixture": "late"})
        self.assertEqual(before, self.state.snapshot())

    def test_scope_hypotheses_and_conditions(self):
        for i, metadata in enumerate([dict(scope="foreign"), dict(claim_type="hypothesis"),
                                      dict(conditions=["限特定样本"]), dict(authority="external")]):
            source = self.c.proof(f"ref{i}", **metadata)
            r = self.c.contract(f"P{i}", inputs=production(source))
            with self.assertRaises(self.error):
                self.dispatch(r)
        verified = self.c.proof("qualified", conditions=["限样本 A"], qualification="已复核，仅纳入 A")
        self.dispatch(self.c.contract("Allowed", inputs=production(verified)))

    def build_delivery(self, omit=False):
        item = dict(id="R1", output="table", task="Data", condition="满足字段语义")
        final = dict(id="I1", output="report", task="Final", condition="摘要与表格口径一致")
        plan = self.c.prepare("delivery-plan", dict(requirements=[item], integration=final), kind="core")
        self.commit("publish", objects=[plan], evidence=["冻结任务"])
        table = self.accepted("Data", "table")
        refs = [plan["key"]] if omit else [plan["key"], table]
        run = self.c.contract("Final", inputs=production(*refs), acceptance=[final["condition"]])
        permit = self.commit("start_local", run=run, operation="local", granted_tools=[])
        output = self.c.prepare("report", kind="artifact", dependencies=refs)
        self.commit("submit", run=run, operation="local", instance=permit["instance"],
                    token=permit["token"], objects=[output], checks=["核对口径"])
        proof = self.c.checked(output["key"], final["condition"])
        self.commit("accept", run=run, reviewer=permit["instance"], objects=[output["key"]],
                    integrate=True, checks=[dict(condition=final["condition"], passed=True, evidence=[proof])])

    def test_delivery_cli_and_withdrawal(self):
        self.assertFalse(self.state.delivery()["ok"])
        self.build_delivery()
        command = [sys.executable, "-X", "utf8", "-B", str(fixtures.SCRIPT),
                   "delivery", "--project", str(self.state.project)]
        result = subprocess.run(command, capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(json.loads(result.stdout)["integration"]["object"], "report@1")
        self.commit("reject", run="Data/A1", defects=["口径变更"], evidence=["table-proof@1"])
        result = subprocess.run(command, capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(json.loads(result.stdout)["ok"])

    def test_local_acceptances_do_not_replace_integration(self):
        self.build_delivery(omit=True)
        result = self.state.delivery()
        self.assertFalse(result["ok"])
        self.assertIn("table@1", result["issues"][0])

    def test_updated_proof_reopens_delivered_artifacts(self):
        self.build_delivery()
        update = self.c.base / "change.txt"
        update.write_text("先前的检查方法不成立", encoding="utf-8")
        self.commit("publish", objects=[self.state.prepare(update, "table-proof", "2")], evidence=["复核"])
        self.assertFalse(self.state.delivery()["ok"])
