"""真实单人本地演练。仅写入临时项目，合成数据不代表真实研究。"""
from fractions import Fraction
import json
from pathlib import Path
import tempfile

from team_state import TeamState


def demonstrate(root):
    state = TeamState.init(root / "project", "author")

    def commit(action, **fields):
        snap = state.snapshot()
        return state.apply(dict(action=action, **fields), snap["coordinator"],
                           snap["epoch"], snap["generation"])["result"]

    def prepare(key, data, **metadata):
        path = root / (key + ".json")
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return state.prepare(path, key, "1", **metadata)

    def read(key):
        obj = state.snapshot()["objects"][key]
        return json.loads((state.project / obj["path"]).read_text(encoding="utf-8"))

    def produce(item, inputs, build, check, *, integrate=False):
        task, name, condition = item["task"], item["output"], item["condition"]
        contract = dict(task=task, version="C1", parent=None, kind="production",
                        goal=condition, acceptance=[condition], owner="author",
                        tools=[], packages=[], boundary="临时项目", writes=[name + ".json"],
                        constraints=[], must_read=[], stop_conditions=["任一口径缺证据"],
                        inputs=[dict(object=key, purpose="production") for key in inputs])
        commit("contract", contract=contract)
        run = commit("run", task=task, attempt="A1", contract="C1")["run"]
        permit = commit("start_local", run=run, operation=task, granted_tools=[])
        obj = prepare(name, build(), kind="artifact", dependencies=inputs)
        commit("submit", run=run, operation=task, instance=permit["instance"], token=permit["token"],
               objects=[obj], checks=["已核输入版本并完成口径计算或整合"])
        observed = check(read(obj["key"]))
        proof = prepare(name + "-proof", observed, verification=dict(
            condition=condition, targets=[obj["key"]], passed=True,
            method=check.__name__, observed=observed))
        commit("publish", objects=[proof], evidence=[observed])
        commit("accept", run=run, objects=[obj["key"]], reviewer="author", integrate=integrate,
               checks=[dict(condition=condition, passed=True, evidence=[proof["key"]])],
               limitations=["仅合成数据的确定性演练"])
        return obj["key"]

    plan = json.loads((Path(__file__).resolve().parents[1] / "assets" / "delivery-plan.json")
                      .read_text(encoding="utf-8"))
    rows = [[100, 60, 48], [100, 90, 63]]
    commit("publish", objects=[prepare("delivery-plan", plan, kind="core"),
                               prepare("samples", rows)], evidence=["冻结演练清单、分母与分子"])

    def calculate():
        return [[100 * hit / followed, 100 * hit / total] for total, followed, hit in read("samples@1")]

    def check_table(table):
        expected = [[float(Fraction(100 * hit, denom)) for denom in (followed, total)]
                    for total, followed, hit in rows]
        if table != expected:
            raise ValueError("两种口径与逐组复算不符")
        return f"按完成随访和登记人数分别复算为 {table}"

    table = produce(plan["requirements"][0], ["samples@1"], calculate, check_table)
    state = TeamState(root / "project")
    commit("recover", old_stopped=True, new_coordinator="author",
           evidence=["同一进程顺序交接，前一步已结束，未派工"])

    def compose():
        a, b = read(table)
        return {"完成随访差值": a[0] - b[0], "登记人群已确认差值": a[1] - b[1],
                "限制": "失访结果未知，无法确定全体真实排序"}

    def check_summary(summary):
        if summary != {"完成随访差值": 10, "登记人群已确认差值": -15,
                       "限制": "失访结果未知，无法确定全体真实排序"}:
            raise ValueError("摘要扩大了结论或混淆了分母")
        return "两个差值为 +10 和 -15 个百分点，已保留失访限制"

    produce(plan["integration"], ["delivery-plan@1", table], compose, check_summary, integrate=True)
    before = state.delivery()
    change = root / "withdrawal.txt"
    change.write_text("演练事件，撤回原始检查记录，等待重新验证", encoding="utf-8")
    commit("publish", objects=[state.prepare(change, "table-proof", "2")], evidence=["演练撤回通知"])
    after = state.delivery()
    if not before["ok"] or after["ok"]:
        raise RuntimeError("交付检查未按预期响应证据撤回")
    return {"summary": read("report@1"), "before": before, "after": after}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        print(json.dumps(demonstrate(Path(directory)), ensure_ascii=False, indent=2))
