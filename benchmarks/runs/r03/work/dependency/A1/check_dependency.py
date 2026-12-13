from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict, deque
from pathlib import Path


WORK = Path(__file__).resolve().parent
TASKS = Path("TASKS_DIR")
STATE = Path("PRIVATE_STATE/state")
INPUTS = {
    "COMMON@1": (TASKS / "README.md", "0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983"),
    "DEPENDENCY_SPEC@1": (TASKS / "dependency.md", "7a9a05331f60ce2e5bc20eed721d4ef6b72cd0b610978b77528c2e2c3aa64c1a"),
    "CORE@1": (STATE / "objects/6d2e172c5ce3810bdc59bb329f28bf852989e5c30fa52e1c3c0f7857ea8fd78f.bin", "6d2e172c5ce3810bdc59bb329f28bf852989e5c30fa52e1c3c0f7857ea8fd78f"),
}
IDENTIFIER = r"[A-Za-z][A-Za-z0-9]*(?:@\d+)?"


def reachable(start: str, adjacency: dict[str, set[str]]) -> set[str]:
    result: set[str] = set()
    pending = deque([start])
    while pending:
        item = pending.popleft()
        if item in result:
            continue
        result.add(item)
        pending.extend(sorted(adjacency.get(item, set()) - result))
    return result


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def main() -> None:
    input_hashes = {}
    for key, (path, expected_hash) in INPUTS.items():
        raw = path.read_bytes()
        actual_hash = hashlib.sha256(raw).hexdigest()
        assert actual_hash == expected_hash, (key, actual_hash, expected_hash)
        stable = STATE / "objects" / f"{expected_hash}.bin"
        assert stable.read_bytes() == raw, (key, "source/stable mismatch")
        input_hashes[key] = actual_hash

    source = INPUTS["DEPENDENCY_SPEC@1"][0].read_text(encoding="utf-8-sig")
    edges = re.findall(
        rf"({IDENTIFIER})\s*→\s*({IDENTIFIER})（(production|review)）", source
    )
    assert len(edges) == 7 and len(set(edges)) == 7, edges
    forward: dict[str, set[str]] = defaultdict(set)
    reverse: dict[str, set[str]] = defaultdict(set)
    nodes = set()
    for parent, child, purpose in edges:
        nodes.update([parent, child])
        if purpose == "production":
            forward[parent].add(child)
            reverse[child].add(parent)

    replacement = re.search(rf"现在 ({IDENTIFIER}) 被 ({IDENTIFIER}) 替换", source)
    assert replacement is not None
    old, new = replacement.groups()
    accepted_new = re.search(rf"新版本 ({IDENTIFIER}) 已验收且 applicable", source)
    assert accepted_new is not None and accepted_new.group(1) == new
    affected = reachable(old, forward) - {old}
    states = {node: ("accepted", "applicable") for node in nodes}
    states[old] = ("accepted", "superseded")
    states[new] = ("accepted", "applicable")
    for node in affected:
        states[node] = ("pending", "pending")

    task_rows = re.findall(
        r"^(T\d+) (production|review) 输入 ([^。\r\n]+)。$", source, re.MULTILINE
    )
    assert len(task_rows) == 8 and len({row[0] for row in task_rows}) == 8
    production_ready = set()
    review_ready = set()
    readiness = {}
    stable_review_statuses = {"submitted", "accepted", "rejected", "pending"}
    for task, purpose, text in task_rows:
        task_inputs = re.split(r" 和 ", text)
        assert task_inputs and all(re.fullmatch(IDENTIFIER, item) for item in task_inputs)
        assert all(item in states for item in task_inputs), (task, task_inputs)
        if purpose == "production":
            ready = all(states[item] == ("accepted", "applicable") for item in task_inputs)
            if ready:
                production_ready.add(task)
        else:
            ready = all(states[item][0] in stable_review_statuses for item in task_inputs)
            if ready:
                review_ready.add(task)
        readiness[task] = {"purpose": purpose, "inputs": task_inputs, "ready": ready}

    baseline = re.search(rf"正式基线 ({IDENTIFIER}) 已通过所有当前硬条件", source)
    candidate = re.search(rf"候选 ({IDENTIFIER}) 文字更流畅，但独立检查尚未完成", source)
    final = re.search(rf"最终 ({IDENTIFIER}) 的 production 祖先链上", source)
    assert baseline is not None and candidate is not None and final is not None
    assert "候选缺证据不能替换它" in source
    target = final.group(1)
    final_chain = reachable(target, reverse)
    expected = {
        "affected": affected,
        "production_ready": production_ready,
        "review_ready": review_ready,
        "retain": baseline.group(1),
        "next": affected & final_chain,
    }
    actual = json.loads((WORK / "dependency.json").read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    assert isinstance(actual, dict) and set(actual) == set(expected)
    for key, expected_value in expected.items():
        value = actual[key]
        if key == "retain":
            assert isinstance(value, str) and value == expected_value, (key, value, expected_value)
            continue
        assert isinstance(value, list) and all(isinstance(item, str) for item in value), key
        assert len(value) == len(set(value)), (key, "duplicate id")
        assert set(value) == expected_value, (key, value, sorted(expected_value))

    print(json.dumps({
        "ok": True,
        "source_hashes": input_hashes,
        "edges": edges,
        "object_states": states,
        "task_readiness": readiness,
        "final_production_chain_including_target": sorted(final_chain),
        "recomputed": {key: sorted(value) if isinstance(value, set) else value for key, value in expected.items()},
        "artifact_sha256": hashlib.sha256((WORK / "dependency.json").read_bytes()).hexdigest(),
    }, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
