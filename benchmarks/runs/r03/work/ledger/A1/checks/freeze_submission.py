from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    baseline = json.loads((ROOT / "evidence/baseline-run.json").read_text(encoding="utf-8"))
    final = json.loads((ROOT / "evidence/final-run.json").read_text(encoding="utf-8"))
    assert baseline["checks"][0]["exit_code"] == 1
    assert len(final["checks"]) == 2
    assert all(check["exit_code"] == 0 for check in final["checks"])
    output = (ROOT / "evidence/final-behavior-output.txt").read_text(encoding="utf-8")
    assert "Ran 16 tests" in output and output.rstrip().endswith("OK")
    frozen_utc = datetime.now(timezone.utc).isoformat()
    artifact_sha = digest(ROOT / "ledger.py")
    sections = [f"""# ledger/A1 自检证据

本文件为执行者自检，不是独立审查或正式验收。
冻结时间 UTC：{frozen_utc}

## 绑定和实际消费

- 操作：r03-ledger-A1；合同：ledger@C1；轮次：ledger/A1。
- 实例：/root/r03_multi/ledger；协调者：/root/r03_multi；epoch：1。
- START 后核快照 generation=18；正式执行前核 generation=20，操作 started、轮次 executing；冻结前核 generation=25，绑定与输入未变。
- 已读 COMMON@1、LEDGER_SPEC@1、CORE@1；均 accepted/applicable。
- COMMON@1 SHA-256：0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983。
- LEDGER_SPEC@1 SHA-256：3eeda730dd1cbefc65638dd4833bf57d1706a6b45e76185c8e50a367f152a1de。
- CORE@1 SHA-256：6d2e172c5ce3810bdc59bb329f28bf852989e5c30fa52e1c3c0f7857ea8fd78f。
- engineering@1.0.0 勘误 revision=1、status=valid、issues=[] 已实际读取。
- 未读取其他任务正文、其他运行、evaluation、项目首页或历史答案；未联网、未派生代理、未写控制状态。
- 唯一产物 ledger.py，SHA-256：{artifact_sha}。

## 实现与要求对应

| 要求 | 实现与实际检查 |
| --- | --- |
| dict/list 外形、字段类型、非空账户和 ID | 显式验证外形及四个必需字段；测试非法外形、缺字段、非法账户与 ID |
| 有限非负十进制、精确到分、无 float | 纯十进制词法检查后转换为整数分；拒绝指数、NaN/Infinity、正号、负号、非零第三位；测试余额和转账两处的非法金额 |
| 顺序交易、未知账户、资金不足、同账户 | 每个新 ID 在本地副本上按顺序核余额；同账户也先核资金；测试后续资金流、反序失败与中途失败 |
| 规范化重放和冲突 | 规范化为整数分后保存 id→(from,to,amount)；先验证所有字段与金额再去重；测试耗尽源账户后的重放和冲突 |
| 输入不变及额外字段 | 仅操作新字典；读取必需字段、忽略额外字段；成功与失败均以深拷贝对照检查 |
| 固定两位、不丢账户、大整数 | 任意精度整数分；分块十进制解析和输出不依赖 Decimal 上下文或整串转换位数限制；测试 100 位、5001 位整数及跨位进位 |

金额词法接受 `.5`、`1.` 这类普通十进制写法；账户和 ID 以原字符串非空为准，保留空白和大小写，不擅自标准化标识。

## 实际结果和限制

基线在 ledger.py 不存在时真实失败，退出码 1、FileNotFoundError；该记录仅证明当时没有实现。完成后语法快检退出码 0；16 个 unittest 方法全部通过，其中包括固定随机种子下 100 组、每组最多 50 项并插入重放的顺序回归。运行环境为 {final['python']}。

这是有限输入集合的实际自检，不能替代独立审查或穷尽证明。未运行隐藏评分、未测试恶意 dict/str 子类覆写方法、并发调用者修改输入或资源耗尽；无网络和外部依赖。Token 使用量未知。

## 原始记录

以下内嵌各检查源文件、运行元数据和原始输出；每项哈希针对隔离目录内原始文件字节。检查运行器的真实 command_argv、UTC 起止时间和退出码见运行 JSON。

"""]
    sources = [
        "checks/check_ledger.py", "checks/run_checks.py",
        "evidence/baseline-run.json", "evidence/baseline-behavior-output.txt",
        "evidence/final-run.json", "evidence/final-syntax-output.txt",
        "evidence/final-behavior-output.txt",
    ]
    for relative in sources:
        path = ROOT / relative
        language = "python" if path.suffix == ".py" else "json" if path.suffix == ".json" else "text"
        sections.extend([
            f"### {relative}\n\nSHA-256：{digest(path)}\n\n```{language}\n",
            path.read_bytes().decode("utf-8"), "\n```\n\n",
        ])
    self_check = ROOT / "evidence/self-check.md"
    self_check.write_bytes("".join(sections).encode("utf-8"))
    checks = []
    for record in baseline["checks"] + final["checks"]:
        checks.append({
            **record,
            "command": " ".join(record["command_argv"]),
            "basis": "实现前的缺文件基线" if record in baseline["checks"] else "ledger.md 原文要求；完整脚本及输出内嵌于 ledger_checks",
            "limitations": "预期失败，仅记录实现前状态" if record in baseline["checks"] else "执行者自检；未使用隐藏评分；不代表独立验收",
        })
    manifest = {
        "task": "ledger", "attempt": "A1",
        "consumed": ["COMMON@1", "LEDGER_SPEC@1", "CORE@1"],
        "frozen_utc": frozen_utc,
        "files": [
            {"path": "ledger.py", "id": "ledger_output", "kind": "artifact", "sha256": artifact_sha},
            {"path": "evidence/self-check.md", "id": "ledger_checks", "kind": "evidence", "sha256": digest(self_check)},
        ],
        "checks": checks,
    }
    (ROOT / "submission.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"frozen_utc": frozen_utc, "files": manifest["files"], "submission_sha256": digest(ROOT / "submission.json")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
