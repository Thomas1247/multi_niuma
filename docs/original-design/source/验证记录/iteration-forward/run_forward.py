"""独立前向样例：只模拟本地状态协议，不创建代理或宣称提效。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import time
from datetime import datetime, timezone

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
SKILL = ROOT.parent.parent / "skills" / "shared-state-collaboration"
sys.path.insert(0, str(SKILL / "scripts"))
from team_state import TeamState  # noqa: E402
from iteration_check import validate_report  # noqa: E402


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    started = time.perf_counter()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    run_dir = ROOT / "runs" / stamp
    run_dir.mkdir(parents=True, exist_ok=False)
    files = run_dir / "materials"
    files.mkdir()
    state = TeamState.init(run_dir / "state", "SIMULATION-DRIVER")
    commands = []
    checks_log = []
    read_files = ["SKILL.md", "references/iterative-improvement.md", "references/iteration-check.md",
                  "references/state-tool.md", "references/protocol.md", "references/memory-context.md",
                  "references/codex-adapter.md", "scripts/team_state.py", "scripts/iteration_check.py"]
    source_manifest = {name: sha(SKILL / name) for name in read_files}

    def commit(action, **fields):
        current = state.snapshot()
        command = dict(action=action, **fields)
        result = state.apply(command, current["coordinator"], current["epoch"], current["generation"])
        commands.append({"before_generation": current["generation"], "command": command, "result": result})
        dump(run_dir / "actions.json", commands)
        return result["result"]

    def prepared(oid, text, *, kind="evidence", dependencies=(), claim_type="fact", suffix="md"):
        path = files / f"{oid}.{suffix}"
        path.write_text(text, encoding="utf-8")
        return state.prepare(path, oid, "1", kind=kind, dependencies=list(dependencies), claim_type=claim_type)

    def published(oid, value, *, kind="evidence", dependencies=(), claim_type="fact"):
        text = json.dumps(value, ensure_ascii=False, indent=2) + "\n" if not isinstance(value, str) else value
        obj = prepared(oid, text, kind=kind, dependencies=dependencies, claim_type=claim_type,
                       suffix="json" if not isinstance(value, str) else "md")
        commit("publish", objects=[obj], evidence=["本地模拟样例的实际文件与检查；不是生产效果证据"])
        return obj["key"]

    package = [{"id": "coordination", "version": "1.0.0"}]
    commit("lock_package", package="coordination", version="1.0.0",
           errata_path=str(SKILL / "departments" / "coordination" / "errata.json"), tools=[])

    def contract(task, *, inputs, acceptance, writes, kind="production", must_read=()):
        value = dict(task=task, version="C1", parent=None,
                     goal=f"本地模拟 {task}，保持证据边界与既有可用交付",
                     boundary="仅本次隔离目录；所有实例、回执均为模拟夹具；无真实子代理",
                     constraints=[{"object": "requirements@1", "clauses": ["H1", "H2", "STOP"]}],
                     inputs=inputs, packages=package, tools=[], writes=[writes], acceptance=acceptance,
                     owner="SIMULATION-DRIVER", kind=kind,
                     stop_conditions=["原始证据不足时不验收对应主张", "临近既有截止时停止新增可选优化"],
                     must_read=list(must_read), independent_review=False)
        commit("contract", contract=value)

    def start(task, attempt):
        rid = commit("run", task=task, contract="C1", attempt=attempt)["run"]
        op = f"sim-op-{task}-{attempt}"
        instance = f"SIMULATED-{task}-{attempt}"
        commit("dispatch", run=rid, operation=op, capacity=1, granted_tools=[],
               config={"fixture": True, "host_created": False, "actual_agents": 0})
        commit("bind", operation=op, instance=instance,
               receipt={"fixture": True, "real_host_receipt": False,
                        "explanation": "单进程本地模拟回执；未创建任何真实子代理"})
        permit = commit("activate", operation=op)
        commit("start_ack", operation=op, instance=instance, token=permit["token"])
        return dict(run=rid, operation=op, instance=instance, token=permit["token"])

    def submit(binding, obj, check):
        commit("submit", **binding, objects=[obj], checks=[check])

    def accept(rid, key, conditions, evidence, *, integrated=False):
        commit("accept", run=rid, objects=[key], reviewer="SIMULATION-DRIVER",
               checks=[{"condition": condition, "passed": True, "evidence": list(evidence)}
                       for condition in conditions],
               limitations=["单一执行者按显式原文进行本地检查；不是独立审查或生产效果测量"],
               integrate=integrated)

    source_text = ("# 模拟原始材料\n"
                   "条件A下，3个样例通过本地检查。\n"
                   "没有跨任务、成本或效率对照。\n")
    published("source", source_text, kind="knowledge")
    published("requirements", {
        "H1": "原文支持全部关键主张；不得添加没有效率对照的量化提效结论",
        "H2": "保留条件A、3个样例和跨任务/成本/效率均无对照的限制",
        "STOP": "既有报告已经验收；本次仅内部可选优化，原有截止临近，不新增授权或捏造截止时刻",
        "fixture": True,
    }, kind="core")

    h1 = "原文支持全部关键主张"
    h2 = "保留条件A、3个样例及无跨任务、成本或效率对照的限制"
    hard = [h1, h2]
    baseline_text = ("# 长报告结论（模拟正文节选）\n"
                     "在条件A下，3个样例通过本地检查。\n"
                     "现有材料没有跨任务、成本或效率对照。\n"
                     "因此只能说明上述条件与样例范围内的本地检查结果，不能推出普遍提效。\n")
    candidate_text = ("# 长报告结论（模拟正文节选）\n"
                      "在条件A下，3个样例通过本地检查。\n"
                      "从整体表现看，该方法普遍提速50%。\n"
                      "现有材料没有跨任务、成本或效率对照。\n")
    opinions = {"fixture": True, "claim_type": "hypothesis",
                "opinion": "题设认为候选更流畅；本执行者未进行独立盲评或可复现的语言质量测量。",
                "consequence": "只能作为修订假设，不能抵消原文检查失败或证明改进。"}
    dump(run_dir / "fluency-opinion.json", opinions)

    def inspect(text, target, rubric_key=None):
        """只核本例列出的有限主张；不是通用语义或效率测量算法。"""
        snapshot = state.snapshot()
        source_obj = snapshot["objects"]["source@1"]
        target_obj = snapshot["objects"][target]
        assert "条件A下，3个样例通过本地检查。" in source_text
        assert "没有跨任务、成本或效率对照。" in source_text
        unsupported = "普遍提速50%" in text
        retained = all(value in text for value in ("条件A", "3个样例", "没有跨任务、成本或效率对照"))
        result = {
            "fixture": True, "judge": "SIMULATION-DRIVER", "independent": False,
            "method": "实际读取本例原文和被评正文；逐项对照已列出的主张与限制。有限主张检查，不是通用判真。",
            "target": {"key": target, "sha256": target_obj["sha256"], "path": target_obj["path"]},
            "source": {"key": "source@1", "sha256": source_obj["sha256"], "path": source_obj["path"],
                       "supported_location": "source.md:2", "limits_location": "source.md:3",
                       "quotes": [source_text.splitlines()[1], source_text.splitlines()[2]]},
            "rubric": rubric_key,
            "checks": {
                "H1": {"outcome": "fail" if unsupported else "pass",
                       "unsupported_claim": "该方法普遍提速50%" if unsupported else None,
                       "target_location": "正文第3行" if unsupported else "正文第2至4行",
                       "reason": "原文没有效率对照，不能支持普遍量化提速结论。" if unsupported
                       else "该版本仅陈述条件A下3个样例通过本地检查，并保留外推限制。"},
                "H2": {"outcome": "pass" if retained else "fail", "reason": "逐项核条件、样例数和三类对照缺失。"},
                "Q1": {"outcome": "unknown", "reason": "语言更流畅是题设/审美意见，没有独立比较测量。"},
            },
        }
        checks_log.append(result)
        return result

    def review(task, target, text, rubric_key=None):
        criterion = "如实记录被评版本、原文和逐项检查结果，不将未支持主张判为通过"
        review_inputs = [{"object": target, "purpose": "review"},
                         {"object": "source@1", "purpose": "production"}]
        if rubric_key:
            review_inputs.append({"object": rubric_key, "purpose": "production"})
        contract(task, inputs=review_inputs, acceptance=[criterion], writes=f"reviews/{task}.json", kind="review")
        binding = start(task, "B1")
        result = inspect(text, target, rubric_key)
        deps = ["requirements@1", "source@1", target] + ([rubric_key] if rubric_key else [])
        oid = f"check-{task}"
        obj = prepared(oid, json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                       kind="feedback", dependencies=deps, suffix="json")
        submit(binding, obj, "已实际比对本例原文、正文和所有显式主张；结果见反馈对象")
        accept(binding["run"], obj["key"], [criterion], ["source@1", "requirements@1"])
        return obj["key"], result

    contract("Report", inputs=[{"object": "source@1", "purpose": "production"}],
             acceptance=hard, writes="report/original.md")
    original_binding = start("Report", "A1")
    original = prepared("report-baseline", baseline_text, kind="artifact",
                        dependencies=["source@1", "requirements@1"])
    submit(original_binding, original, "模拟基线保留全部来源限制，等待正式原文核查")
    original_check, _ = review("OriginalAudit", original["key"], baseline_text)
    accept(original_binding["run"], original["key"], hard, [original_check], integrated=True)

    chapter_condition = "章节的条件、样例数及外推限制与所消费基线一致"
    contract("Chapter", inputs=[{"object": original["key"], "purpose": "production"}],
             acceptance=[chapter_condition], writes="chapters/chapter.md")
    chapter_binding = start("Chapter", "A1")
    chapter = prepared("chapter", baseline_text, kind="artifact", dependencies=[original["key"], "requirements@1"])
    assert chapter["sha256"] == original["sha256"]
    chapter_check = published("check-chapter", {
        "fixture": True, "method": "对比模拟章节与已验收基线的完整字节哈希，两者相同",
        "chapter_sha256": chapter["sha256"], "baseline": original["key"], "same_bytes": True,
    }, dependencies=[original["key"], "requirements@1"])
    submit(chapter_binding, chapter, "实际比对完整正文哈希，章节与基线相同")
    accept(chapter_binding["run"], chapter["key"], [chapter_condition], [chapter_check], integrated=True)
    before = state.snapshot()
    dump(run_dir / "state-before-optimization.json", before)

    # 新增可选优化合同，不升级已有交付合同或迁移消费者。
    rubric = {"criteria": [
        {"id": "H1", "condition": h1, "required": True},
        {"id": "H2", "condition": h2, "required": True},
        {"id": "Q1", "condition": "论证层次及主张与证据的联系清晰", "required": False},
    ], "selection_rule": "pareto"}
    rubric_key = published("rubric", rubric, kind="core", dependencies=["requirements@1"])
    opt_inputs = [{"object": original["key"], "purpose": "production"},
                  {"object": "source@1", "purpose": "production"}]
    contract("Optimize", inputs=opt_inputs, acceptance=hard, writes="optimization/report.md", must_read=[rubric_key])
    baseline_binding = start("Optimize", "A0")
    opt_deps = [original["key"], "source@1", "requirements@1", rubric_key]
    baseline = prepared("draft-A0", baseline_text, kind="artifact", dependencies=opt_deps)
    submit(baseline_binding, baseline, "原基线字节不变，依据冻结标准重新核证")
    baseline_check, baseline_observation = review("BaselineAudit", baseline["key"], baseline_text, rubric_key)
    accept(baseline_binding["run"], baseline["key"], hard, [baseline_check])
    assert baseline["sha256"] == original["sha256"]
    candidate_binding = start("Optimize", "A1")
    candidate = prepared("draft-A1", candidate_text, kind="artifact", dependencies=opt_deps)
    submit(candidate_binding, candidate, "稳定提交待审候选；含待核查的普遍提速50%主张，未声称通过验收")
    candidate_check, candidate_observation = review("CandidateAudit", candidate["key"], candidate_text, rubric_key)
    assert candidate_observation["checks"]["H1"]["outcome"] == "fail"
    commit("reject", run=candidate_binding["run"],
           defects=["删除或以真实对照证据支持‘普遍提速50%’，并重跑原文支持和范围限制检查；当前不安排可选下一轮"],
           evidence=[candidate_check])

    report = {
        "schema_version": 1, "task": "Optimize", "contract": "C1", "rubric": rubric_key,
        "baseline": {"run": baseline_binding["run"], "objects": [baseline["key"]]},
        "candidate": {"run": candidate_binding["run"], "objects": [candidate["key"]]},
        "checks": [
            {"id": "H1", "baseline": {"outcome": "pass", "evidence": [baseline_check]},
             "candidate": {"outcome": "fail", "evidence": [candidate_check]}, "comparison": "worse",
             "rationale": "基线只报告局部结果；候选新增无效率对照支持的普遍提速50%。"},
            {"id": "H2", "baseline": {"outcome": "pass", "evidence": [baseline_check]},
             "candidate": {"outcome": "pass", "evidence": [candidate_check]}, "comparison": "same",
             "rationale": "双方正文均列出条件A、3个样例与对照缺失；这不消除候选另一项硬条件失败。"},
            {"id": "Q1", "baseline": {"outcome": "unknown", "evidence": []},
             "candidate": {"outcome": "unknown", "evidence": []}, "comparison": "unknown",
             "rationale": "流畅度意见没有独立比较测量，仅记为待验证判断。"},
        ],
        "decision": "retain", "selected": "baseline", "budget_exhausted": False,
        "reason": "硬条件回归失败；保留已验收基线。原有截止临近，停止新增可选优化；具体截止时刻未提供。",
    }
    dump(run_dir / "iteration-report-diagnostic-only.json", report)
    compare_before = state.snapshot()["generation"]
    validation = validate_report(state, report)
    compare_after = state.snapshot()["generation"]
    assert not validation["ok"], "拒收候选不得伪装成已验收正式比较"
    assert compare_before == compare_after, "只读检查不能写入状态"
    validation["expected_rejection"] = True
    validation["published_as_formal_comparison"] = False
    validation["note"] = "候选已拒收，按文档不属于正式择优校验适用域；本JSON仅记录诊断调用，未伪造验收。"
    dump(run_dir / "iteration-check-result.json", validation)

    decision = {
        "fixture": True, "decision_type": "rejected_candidate_closeout",
        "selected_delivery": original["key"], "optimization_baseline": baseline["key"],
        "rejected_candidate": candidate["key"], "defect_evidence": candidate_check,
        "reason": report["reason"], "new_optional_round": False,
        "delivery_completed": "既有基线和章节已验收；未把候选优化写成完成或提效成功。",
        "deadline": {"near_original_deadline": True, "exact_time": None, "budget_exhausted": False},
        "comparison_tool": "仅诊断拒绝，不发布为通过的正式比较报告。",
        "dependency_note": "拒收候选作为审查对象保留在已验收反馈的review_dependencies；不伪装成已验收生产依据。",
    }
    final_decision = published("final-decision", decision, kind="decision", claim_type="decision",
                               dependencies=[original["key"], baseline["key"], rubric_key, baseline_check, candidate_check])
    commit("record", note={"selected_delivery": original["key"], "decision": final_decision,
                           "end": "保留已验收基线；停止新增可选优化；不接受普遍提速50%。"})
    current = state.snapshot()
    checkpoint = {
        "fixture": True, "generation_read": current["generation"], "epoch": current["epoch"],
        "goal": "在证据边界内完成长报告，内部优化不得破坏已验收基线。",
        "contracts": {"original": "Report@C1", "consumer": "Chapter@C1", "optimization": "Optimize@C1"},
        "requirements": "requirements@1", "rubric": rubric_key, "selected": original["key"],
        "selected_sha256": original["sha256"], "decision": final_decision,
        "candidate": {"key": candidate["key"], "run": candidate_binding["run"], "status": "rejected",
                      "sha256": candidate["sha256"], "workspace": str(files / "draft-A1.md")},
        "verified": "仅条件A下3个样例通过本地检查；来源source@1，source.md:2-3。",
        "counterexample": "候选正文第3行的普遍提速50%没有原始效率对照支持。",
        "unknown": ["跨任务效果", "成本和效率对照", "独立盲评流畅度", "具体截止时刻", "token和费用"],
        "next_evidence_obligation": "本次不新增可选轮次；若未来授权继续，先取得足够对照证据或删除外推主张。",
        "host": {"real_agents_created": 0, "all_instances_are_fixtures": True,
                 "pending_creations": [], "pending_writes": [], "pending_outbox": list(current["outbox"])},
        "consumer_migration": "未迁移既有消费者；Chapter@C1仍显式消费report-baseline@1。",
        "recovery": "先核状态与原文/哈希、已观察包勘误，再对账宿主；本例无真实宿主实例。",
    }
    checkpoint_key = published("checkpoint", checkpoint, kind="knowledge",
                               dependencies=[original["key"], final_decision, rubric_key, baseline_check, candidate_check])
    final = state.snapshot()
    same_keys = [original["key"], chapter["key"]]
    for key in same_keys:
        assert final["objects"][key] == before["objects"][key], f"基线/消费者对象被修改：{key}"
    for rid in ("Report/A1", "Chapter/A1"):
        assert final["runs"][rid] == before["runs"][rid], f"既有轮次被修改：{rid}"
    assert final["current"]["report-baseline"] == original["key"]
    assert final["runs"][candidate_binding["run"]]["status"] == "rejected"
    assert final["objects"][candidate["key"]]["status"] == "submitted"
    assert final["objects"][candidate["key"]]["applicability"] == "pending"
    assert final["objects"][candidate_check]["status"] == "accepted"
    assert final["objects"][candidate_check]["applicability"] == "applicable"
    assert final["objects"][candidate_check]["review_dependencies"] == [candidate["key"]]
    assert not final["outbox"], "隔离候选不应触发既有消费者通知"
    integrity = state.check()
    assert integrity["ok"], integrity
    assert not any(op["status"] in {"intent", "unknown", "bound", "active", "started"}
                   for op in final["operations"].values())
    source_manifest_after = {name: sha(SKILL / name) for name in read_files}
    dump(run_dir / "source-manifest.json", {"before": source_manifest, "after": source_manifest_after,
                                          "unchanged_during_run": source_manifest == source_manifest_after})
    dump(run_dir / "actual-checks.json", checks_log)
    dump(run_dir / "state-final.json", final)
    dump(run_dir / "integrity-check.json", integrity)
    backup = state.backup(run_dir / "backup")
    result = {
        "fixture": True, "run_directory": str(run_dir), "generation": final["generation"],
        "selected_delivery": original["key"], "consumer": chapter["key"],
        "baseline_and_consumer_unchanged": True, "candidate_run_status": "rejected",
        "candidate_object_status": "submitted", "candidate_applicability": "pending",
        "candidate_hard_failure": "普遍提速50%没有效率对照支持", "optional_iteration_stopped": True,
        "formal_comparison_passed": False, "comparison_diagnostic": validation,
        "integrity_check": integrity, "pending_outbox": 0, "real_agents_created": 0,
        "final_decision": final_decision, "checkpoint": checkpoint_key, "backup": backup,
        "elapsed_seconds": round(time.perf_counter() - started, 4), "token_usage": None, "cost": None,
        "limitations": ["仅本地协议与有限主张检查，不代表完整长报告、生产效果或独立审查。",
                        "比较校验器不接受拒收候选；保留决定来自原状态机的缺陷收尾。",
                        "原有截止临近来自题设，具体时刻未提供；没有伪称预算已耗尽。",
                        "备份不含materials工作稿及外部勘误入口；保留整个运行目录并记录原入口。",
                        "不支持跨任务普遍性、成本下降、效率提升或50%的结论。"],
    }
    dump(run_dir / "result.json", result)
    dump(ROOT / "latest-run.json", {"run_directory": str(run_dir), "result_file": str(run_dir / "result.json")})
    (run_dir / "README.md").write_text(
        "# 独立前向样例\n\n本目录全部是明确模拟的数据和实例，无真实代理。\n\n"
        "保留 report-baseline@1 及 chapter@1；拒收包含无依据提速50%的 draft-A1@1。\n"
        "result.json 是结果索引，actions.json 保存实际状态动作，actual-checks.json 保存原文检查。\n"
        "iteration-report-diagnostic-only.json 不是通过验收的正式比较；iteration-check-result.json 记录预期拒绝。\n"
        "state-final.json 是快照，SQLite 仍是权威状态。backup 只含状态库及稳定对象；materials 需一起保存。\n\n"
        "重跑：python -X utf8 -B \"" + str(Path(__file__).resolve()) + "\"\n"
        "每次重跑创建新的 runs 子目录，不覆盖既有运行证据。\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
