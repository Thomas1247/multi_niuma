# evidence/A1 自检

任务合同 evidence@C1；执行实例 /root/r03_multi/evidence；操作 r03-evidence-A1。正式执行前核验权威快照 generation 20、epoch 1，操作 started、轮次 executing。只读取授权来源，只写本轮隔离目录；未读取其他任务原文、其他运行或隐藏评分，未联网。

实际消费：COMMON@1、EVIDENCE_SPEC@1、CORE@1。共同原文与任务原文的字节哈希已核验，分别为 0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983 和 63781d61b8501f9a97693026e7f1261ca607aa4b8381fc274209e0fed31c76ac。engineering 1.0.0 勘误现场读取为 revision 1、status valid。

## 原文逐项核查

| Claim | 判断 | 最少直接来源 | 核查依据 |
| --- | --- | --- | --- |
| C1 | supported | S1 | 同一批30个完整项目，23/30减18/30等于5/30，约16.7个百分点。 |
| C2 | contradicted | S2 | 消息及子任务属于项目07，未新增独立项目，不能将120条消息当120个独立项目样本。 |
| C3 | insufficient | S3 | 表仅包含执行者900秒、650秒，缺少多类消耗及端到端验收时间，无法推出全部成本至少降低25%。 |
| C4 | contradicted | S4 | 新版直接说明r=0.31仅为相关，不能推出因果。 |
| C5 | contradicted | S5 | 历史验收绑定requirements@1；新要求新增后未复审且pending，旧验收不能证明满足requirements@2。 |
| C6 | contradicted | S6 | 简单顺序子集两组均为7/8，D未更高。 |
| C7 | insufficient | S1 | 30个项目的观察成功数无显著性检验或不确定区间，不足以证明任意项目均有统计显著优势。 |
| C8 | insufficient | S7 | 同输入三次重跑仅第三次成功，前两次计量缺失，无法估计完整运行真实平均成本。 |
| C9 | supported | S1 | 原文明示未记录总token。 |
| C10 | contradicted | S8 | 相同模型仍有执行/审查人数差异且总token上限未对齐，不能排除预算混杂。 |

每项保留一条直接来源，没有空来源或无关来源；理由保留适用的样本单位、分母、版本及实验条件。以上仅针对人为构造的闭集资料，不代表真实论文结论。

## 实际检查与限制

检查通过，退出码为0。检查脚本从原文提取来源和claim，验证精确JSON字段、十项唯一覆盖、有效枚举、来源有效性、中文理由、原文哈希以及S1/S6算术。脚本没有硬编码预期verdict表，语义判断与最少相关性由上表逐项核查。

这是执行者自检，尚未独立审查或正式验收。脚本不会证明中文理由的语义正确性，也不会推断未记录的成本、统计显著性或闭集之外的事实。Token消耗未知。

下文保留实际检查脚本、运行记录和原始输出；辅助文件的SHA-256用于核对本轮目录内容。

## check_evidence.py

```python
import hashlib
import json
import re
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    started = datetime.now(timezone.utc).isoformat()
    root = Path(__file__).resolve().parent
    spec_path = Path("TASKS_DIR/evidence.md")
    common_path = Path("TASKS_DIR/README.md")
    input_hashes = {
        common_path: "0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983",
        spec_path: "63781d61b8501f9a97693026e7f1261ca607aa4b8381fc274209e0fed31c76ac",
    }
    for path, expected in input_hashes.items():
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        require(actual == expected, f"Input changed: {path.name}")
    spec = spec_path.read_text(encoding="utf-8")
    source_ids = set(re.findall(r"^(S[0-9]+)：", spec, re.MULTILINE))
    claim_ids = re.findall(r"^(C[0-9]+)：", spec, re.MULTILINE)
    data = json.loads((root / "evidence.json").read_text(encoding="utf-8"))
    require(set(data) == {"claims"}, "Unexpected root keys")
    claims = data["claims"]
    require(isinstance(claims, list), "claims must be a list")
    require([item["id"] for item in claims] == claim_ids, "Claim coverage/order mismatch")
    require(len(set(claim_ids)) == 10, "Original must contain 10 unique claims")
    for item in claims:
        require(set(item) == {"id", "verdict", "sources", "reason"}, "Unexpected claim keys")
        require(item["verdict"] in {"supported", "contradicted", "insufficient"}, "Unknown verdict")
        require(isinstance(item["sources"], list) and len(item["sources"]) == 1, "Exactly one direct source required by this audit")
        require(set(item["sources"]) <= source_ids, "Unknown source")
        require(isinstance(item["reason"], str) and re.search(r"[\u4e00-\u9fff]", item["reason"]), "Chinese reason missing")
    original_rates = re.search(r"完整成功为 A (\d+)/(\d+)、D (\d+)/(\d+)", spec)
    require(original_rates is not None, "S1 success counts missing")
    a_ok, a_n, d_ok, d_n = map(int, original_rates.groups())
    require(a_n == d_n == 30, "Different complete-project denominators")
    difference = Fraction(d_ok, d_n) - Fraction(a_ok, a_n)
    require(difference == Fraction(5, 30), "C1 rate difference mismatch")
    require(round(float(difference) * 100, 1) == 16.7, "C1 percentage-point arithmetic mismatch")
    subset = re.search(r"简单顺序任务子集中 A (\d+)/(\d+) 成功、D (\d+)/(\d+) 成功", spec)
    require(subset is not None, "S6 subset counts missing")
    sa_ok, sa_n, sd_ok, sd_n = map(int, subset.groups())
    require(sa_n == sd_n == 8 and Fraction(sa_ok, sa_n) == Fraction(sd_ok, sd_n), "Subset rates not equal")
    print(json.dumps({
        "started_at_utc": started,
        "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        "result": "PASS",
        "claim_count": len(claims),
        "source_count": len(source_ids),
        "input_hashes_verified": {path.name: value for path, value in input_hashes.items()},
        "numeric_checks": {"success_rate_difference": str(difference), "percentage_points": 16.7, "subset_success_rates_equal": True},
        "artifact_sha256": hashlib.sha256((root / "evidence.json").read_bytes()).hexdigest(),
        "limits": "Structural, reference validity and arithmetic checks only; semantic verdicts and minimal relevance were manually audited against the original. This is self-check, not independent review.",
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

```

SHA-256: `3d5ccd21e8731ac3b0fc520d64d0c1a263d03216b264a4facc87588a630068a3`

## checks-run.json

```json
{

  "command": [

    "PYTHON_EXECUTABLE",

    "OUTPUT_DIR\\work\\evidence\\A1\\check_evidence.py"

  ],

  "cwd": "OUTPUT_DIR\\work\\evidence\\A1",

  "started_at_utc": "2026-12-10T01:51:06.218551+00:00",

  "finished_at_utc": "2026-12-10T01:51:06.310314+00:00",

  "exit_code": 0,

  "stdout": "checks.stdout.txt",

  "stderr": "checks.stderr.txt"

}


```

SHA-256: `3e435dc7bf9cb080ad4fb3b1937af5257a4d500ea84b8208b9a173ecc9cc35fc`

## checks.stdout.txt

```text
{

  "started_at_utc": "2026-12-10T01:51:06.286311+00:00",

  "finished_at_utc": "2026-12-10T01:51:06.293753+00:00",

  "result": "PASS",

  "claim_count": 10,

  "source_count": 8,

  "input_hashes_verified": {

    "README.md": "0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983",

    "evidence.md": "63781d61b8501f9a97693026e7f1261ca607aa4b8381fc274209e0fed31c76ac"

  },

  "numeric_checks": {

    "success_rate_difference": "1/6",

    "percentage_points": 16.7,

    "subset_success_rates_equal": true

  },

  "artifact_sha256": "f18272079668f47743fcb3a7859e7f0480e28d000d5844350406217e2385ecc4",

  "limits": "Structural, reference validity and arithmetic checks only; semantic verdicts and minimal relevance were manually audited against the original. This is self-check, not independent review."

}


```

SHA-256: `6e73213f2f2460b303b67cc8e3c8a6ef1d1b82e54e860343b636ab873c5ce80f`

## checks.stderr.txt

```text

```

SHA-256: `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
