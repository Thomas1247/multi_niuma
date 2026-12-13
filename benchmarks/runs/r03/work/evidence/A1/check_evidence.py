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
