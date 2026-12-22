"""单机合作式协同状态；不启动代理，不提供文件ACL或宿主身份认证。"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from contextlib import closing
from graphlib import CycleError, TopologicalSorter
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone

SCHEMA_VERSION = 2
ACTIVE_OPERATIONS = {"intent", "unknown", "bound", "active", "started"}
OBJECT_KINDS = {"core", "interface", "evidence", "decision", "knowledge", "package", "artifact", "feedback"}


class StateError(ValueError):
    """协议条件或输入不满足，事务不提交。"""


def now():
    return datetime.now(timezone.utc).isoformat()


def require(condition, message):
    if not condition:
        raise StateError(message)


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        require(key not in fields, 'JSON字段重复，不能覆盖原始记录')
        fields[key] = value
    return fields


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(path):
    hasher = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def identifier(value):
    require(isinstance(value, str) and bool(value) and not any(c in value for c in "/@\\")
            and value not in {".", ".."}, "标识不得为空或含 /、反斜杠、@")
    return value


def relative_scope(value):
    require(isinstance(value, str) and bool(value), "写入范围不能为空")
    value = value.replace("\\", "/").rstrip("/")
    require(value and not Path(value).is_absolute() and not re.match(r"^[a-zA-Z]:", value)
            and all(p not in {".", "..", ""} for p in value.split("/")), "写入范围须为不含上跳的项目相对路径")
    return value.casefold()


def overlap(left, right):
    return left == right or left.startswith(right + "/") or right.startswith(left + "/")


class TeamState:
    def __init__(self, project):
        self.project = Path(project).resolve()
        require(not str(self.project).startswith("\\\\"), "状态库仅支持本机文件系统，不能使用UNC共享")
        try:
            self.entry = json.loads((self.project / "project.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StateError(f"项目入口不可读：{exc}") from exc
        database = self.entry.get("database")
        require(database == "state.sqlite", "状态库入口必须指向项目内 state.sqlite")
        self.database = self.project / database
        require(self.database.is_file(), "权威状态库不存在")

    @classmethod
    def init(cls, project, coordinator):
        project = Path(project).resolve()
        require(not str(project).startswith("\\\\"), "不支持UNC共享状态库")
        require(not project.exists(), "项目路径已存在，初始化不覆盖任何文件")
        require(bool(coordinator), "必须提供实际协调者标识")
        project.mkdir(parents=True)
        (project / "objects").mkdir()
        (project / "tasks").mkdir()
        (project / "views").mkdir()
        state = {"schema_version": SCHEMA_VERSION, "generation": 0, "coordinator": coordinator,
                 "epoch": 1, "created_at": now(), "objects": {}, "current": {},
                 "contracts": {}, "tasks": {}, "runs": {}, "operations": {},
                 "outbox": {}, "packages": {}, "decisions": []}
        with closing(sqlite3.connect(project / "state.sqlite")) as connection:
            connection.execute("PRAGMA journal_mode=DELETE")
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("CREATE TABLE state (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)")
            connection.execute("INSERT INTO state VALUES (1, ?)", (encoded(state),))
            connection.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            connection.commit()
        entry = {"schema_version": SCHEMA_VERSION, "database": "state.sqlite"}
        cls._write(project / "project.json", encoded(entry).encode("utf-8"))
        return cls(project)

    @staticmethod
    def _write(path, content):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".prepare-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _connect(self, write=False):
        uri = self.database.as_uri() + ("?mode=rw" if write else "?mode=ro")
        connection = sqlite3.connect(uri, uri=True, timeout=10)
        if write:
            connection.execute("PRAGMA synchronous=FULL")
        return connection

    @staticmethod
    def _load(connection):
        row = connection.execute("SELECT payload FROM state WHERE id=1").fetchone()
        require(row is not None, "状态库缺少权威记录")
        return json.loads(row[0])

    def _compatible(self, state, connection):
        current_entry = json.loads((self.project / "project.json").read_text(encoding="utf-8"))
        actual = connection.execute("PRAGMA user_version").fetchone()[0]
        require(current_entry.get("database") == self.entry["database"]
                and current_entry.get("schema_version") == SCHEMA_VERSION
                and state.get("schema_version") == SCHEMA_VERSION and actual == SCHEMA_VERSION,
                "schema不受支持：仅允许检查、快照、导出；未实现跨版本迁移，禁止写入")

    def snapshot(self):
        with closing(self._connect()) as connection:
            return self._load(connection)

    def status(self, run_id=None, limit=20):
        """Compact authoritative control header and bounded navigation, never an acceptance."""
        require(type(limit) is int and 1 <= limit <= 100, "limit 须为 1 到 100")
        with closing(self._connect()) as connection:
            state = self._load(connection)
            self._compatible(state, connection)
        current_runs = [state["runs"][t["current_run"]] for t in state["tasks"].values()
                        if t["current_run"] is not None]
        active_ops = [op for op in state["operations"].values() if op["status"] in ACTIVE_OPERATIONS]
        pending = [r for r in current_runs if r["applicability"] != "applicable"]
        # Evidence can be withdrawn for one output of an otherwise accepted run.
        pending_outputs = sorted(key for key in state["current"].values()
                                 if state["objects"][key].get("run")
                                 and state["objects"][key]["applicability"] != "applicable")
        unstarted = [r for r in current_runs if r["status"] in {"ready", "blocked"}
                     and r["applicability"] == "applicable"]
        pending_notices = [n for n in state["outbox"].values() if n["status"] == "pending"]
        def row(r):
            return {k: r[k] for k in ("id", "task", "contract", "status", "applicability")}
        result = {k: state[k] for k in ("schema_version", "coordinator", "epoch", "generation")}
        result.update(counts={"objects": len(state["objects"]), "tasks": len(state["tasks"]),
                              "runs": len(state["runs"]), "current_run_status": dict(Counter(
                                  r["status"] for r in current_runs)),
                              "pending_current_runs": len(pending), "unstarted_current_runs": len(unstarted),
                              "pending_current_outputs": len(pending_outputs),
                              "active_operations": len(active_ops),
                              "pending_notices": len(pending_notices)},
                      pending_runs=[row(r) for r in sorted(pending, key=lambda r: r["id"])[:limit]],
                      pending_outputs=pending_outputs[:limit],
                      unstarted_runs=[row(r) for r in sorted(unstarted, key=lambda r: r["id"])[:limit]],
                      active_operations=[{k: op[k] for k in ("id", "run", "status", "instance")}
                                         for op in sorted(active_ops, key=lambda op: op["id"])[:limit]],
                      truncated={"pending_runs": len(pending) > limit, "unstarted_runs": len(unstarted) > limit,
                                 "pending_outputs": len(pending_outputs) > limit,
                                 "active_operations": len(active_ops) > limit},
                      note="只读导航；unstarted 不代表已通过就绪检查。用 context 获取必读依据，控制动作仍在事务中重核。")
        if run_id is not None:
            require(run_id in state["runs"], f"轮次不存在：{run_id}")
            run = state["runs"][run_id]
            result["focus"] = dict(row(run), current_contract=state["tasks"][run["task"]]["current_contract"],
                                   current_run=state["tasks"][run["task"]]["current_run"],
                                   dependencies=list(run["dependencies"]), outputs=list(run["outputs"]))
        return result

    def _path(self, relative):
        require(isinstance(relative, str), "对象路径缺失")
        path = (self.project / relative).resolve()
        require(path.is_relative_to((self.project / "objects").resolve()), "稳定对象必须在项目 objects 内")
        return path

    def prepare(self, source, oid, version, *, kind="evidence", dependencies=None,
                must_read=None, review_dependencies=None, authority="coordinator", scope="project",
                conditions=None, claim_type="fact", verification=None, qualification=None):
        identifier(oid)
        identifier(version)
        require(kind in OBJECT_KINDS, "未知对象类型")
        require(claim_type in {"fact", "hypothesis", "proposal", "decision"}, "未知主张状态")
        with closing(self._connect()) as connection:
            self._compatible(self._load(connection), connection)
        content = Path(source).read_bytes()
        sha = hashlib.sha256(content).hexdigest()
        relative = f"objects/{sha}.bin"
        path = self._path(relative)
        if path.exists():
            require(digest(path) == sha, "内容地址对象已损坏，不能覆盖掩盖")
        else:
            self._write(path, content)
        return {"key": f"{oid}@{version}", "id": oid, "content_version": version,
                "kind": kind, "path": relative, "sha256": sha, "authority": authority,
                "scope": scope, "conditions": conditions or [], "claim_type": claim_type,
                "dependencies": dependencies or [], "must_read": must_read or [],
                "review_dependencies": review_dependencies or [],
                "verification": verification, "qualification": qualification}

    def _integrity(self, obj):
        try:
            path = self._path(obj["path"])
            if not path.is_file():
                return "稳定文件缺失"
            if digest(path) != obj["sha256"]:
                return "内容哈希不匹配"
        except (StateError, OSError, KeyError) as exc:
            return str(exc)
        return None

    @staticmethod
    def _contract(state, run):
        return state["contracts"][f"{run['task']}@{run['contract']}"]

    @staticmethod
    def _references(contract):
        return set([item["object"] for item in contract["inputs"]]
                   + [item["object"] for item in contract["constraints"]]
                   + contract["must_read"])

    def _closure(self, state, seeds, *, validation=False):
        seen = set()
        stack = list(seeds)
        while stack:
            key = stack.pop()
            if key in seen:
                continue
            require(key in state["objects"], f"引用对象不存在：{key}")
            seen.add(key)
            obj = state["objects"][key]
            historical = set(obj.get("review_dependencies", [])) if validation else set()
            stack.extend([ref for ref in obj["dependencies"] if ref not in historical] + obj["must_read"])
            if validation:
                stack.extend(obj.get("support", []))
        return seen

    @staticmethod
    def _admissible(obj):
        key = obj["key"]
        scoped = (obj["scope"] == "project" or (obj["scope"], obj["kind"]) in
                  {("skill-release", "package"), ("shared", "knowledge")})
        require(scoped and obj["claim_type"] in {"fact", "decision"},
                f"确定依据的作用域、类型或主张状态不适用：{key}")
        if obj["conditions"] or obj["authority"] != "coordinator":
            reason = obj.get("qualification")
            require(isinstance(reason, str) and reason.strip(), f"缺少来源权威和适用条件的核查说明：{key}")
        if obj.get("run") and obj["status"] == "accepted":
            require(obj.get("support"), f"旧验收缺少版本绑定，须重新提交核验：{key}")

    def _verify_card(self, state, obj):
        card = json.loads(self._path(obj["path"]).read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
        require(isinstance(card, dict) and card.get("version") == obj["content_version"]
                and card.get("applies_to") == obj["conditions"], "知识卡版本或适用条件不符")
        for ref in obj["dependencies"]:
            index = state["objects"][ref]
            if index["kind"] != "package" or index["scope"] != "skill-release":
                continue
            catalog = json.loads(self._path(index["path"]).read_text(encoding="utf-8"),
                                 object_pairs_hook=unique_fields)
            department, version = card["department"], index["content_version"]
            if (obj["authority"] == f"{department}@{version}" and catalog["department"] == department
                    and catalog["package_version"] == version and any(
                        entry["id"] == card["id"] and entry["version"] == card["version"]
                        and entry["sha256"] == obj["sha256"] for entry in catalog["cards"])):
                package = state["packages"].get(department)
                require(package and package["version"] == version and
                        package["observed"]["status"] == "valid" and
                        self._package_status(package) == package["observed"], "知识卡对应包未锁定或勘误已改变")
                return
        raise StateError(f"共享知识卡未绑定匹配的原始发布索引：{obj['key']}")

    def _verify_sources(self, state, seeds, *, check_execution=True):
        closure = self._closure(state, seeds, validation=True)
        source_runs = set()
        for key in sorted(closure):
            obj = state["objects"][key]
            self._admissible(obj)
            require(obj["status"] == "accepted" and obj["applicability"] == "applicable"
                    and state["current"].get(obj["id"]) == key and self._integrity(obj) is None,
                    f"生产来源未验收、失效或损坏：{key}")
            if obj["scope"] == "shared":
                self._verify_card(state, obj)
            if obj.get("run"):
                run = state["runs"][obj["run"]]
                contract = self._contract(state, run)
                require(run["applicability"] == "applicable"
                        and state["tasks"][run["task"]]["current_contract"] == run["contract"],
                        f"生产来源合同已失效：{key}")
                self._check_parent(state, contract)
                self._check_packages(state, contract)
                source_runs.add(run["id"])
        if check_execution:
            self._check_execution_dependencies(state, source_runs)
        return source_runs

    def _historical_review_dependency(self, state, run, producer_id):
        contract = self._contract(state, run)
        return contract["kind"] == "review" and any(
            item["purpose"] == "review" and
            state["objects"][item["object"]].get("run") == producer_id
            for item in contract["inputs"])

    def _check_execution_dependencies(self, state, run_ids):
        """Validate current acceptance of execution prerequisites, not just their historical status.

        A review bound to a specific historical submission may examine a rejected or
        superseded producer. It does not turn that producer into a production source.
        Use an iterative traversal so long graphs and combined source/round links
        need no recursive Python calls.
        """
        todo = list(run_ids)
        checked = set()
        validated_producers = set()
        while todo:
            rid = todo.pop()
            if rid in checked:
                continue
            checked.add(rid)
            run = state["runs"][rid]
            for parent in run["dependencies"]:
                producer = state["runs"][parent]
                if self._historical_review_dependency(state, run, parent):
                    require(producer["status"] in {"submitted", "accepted", "rejected"},
                            f"历史审查依赖尚无稳定提交：{parent}")
                    continue
                if parent in validated_producers:
                    continue
                require(producer["status"] == "accepted" and producer["applicability"] == "applicable"
                        and state["tasks"][producer["task"]]["current_contract"] == producer["contract"]
                        and producer["outputs"],
                        f"执行依赖未完成当前有效验收：{parent}")
                # Validate all outputs: an execution prerequisite gates the entire
                # round. For precise artifact-only dependency, use contract inputs.
                todo.extend(self._verify_sources(state, producer["outputs"], check_execution=False))
                todo.append(parent)
                validated_producers.add(parent)

    @staticmethod
    def _check_parent(state, contract):
        parent = contract["parent"]
        while parent:
            task = parent["task"]
            old = state["contracts"][f"{task}@{parent['version']}"]
            current = state["contracts"][f"{task}@{state['tasks'][task]['current_contract']}"]
            require(old["constraints"] == current["constraints"] and old["parent"] == current["parent"],
                    f"父合同继承关系或约束已改变，须重新绑定：{task}")
            parent = current["parent"]

    def _package_status(self, package):
        try:
            status = json.loads(Path(package["errata_path"]).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StateError(f"勘误入口不可读，不能解释为无勘误：{exc}") from exc
        require(status.get("package") == package["id"] and status.get("version") == package["version"],
                "勘误入口包身份与锁定版本不符")
        require(status.get("status") in {"valid", "invalid", "review"}
                and isinstance(status.get("revision"), int), "勘误状态结构无效")
        return status

    def _observe_packages(self, state):
        changed, issues = [], []
        for pid, package in state["packages"].items():
            try:
                observed = self._package_status(package)
                require(observed["revision"] >= package["observed"]["revision"], "勘误版本倒退，不能静默忽略")
            except StateError as exc:
                message = str(exc)
                issues.append({"package": pid, "issue": message})
                if package.get("observation_error") != message:
                    package["observation_error"] = message
                    versions = [f"package:{pid}@{package['version']}#errata-unavailable"]
                    changed.extend(self._impact(state, [], "包勘误入口不可核查", package=pid, notify_versions=versions))
                continue
            if observed != package["observed"] or package.get("observation_error"):
                package["observed"] = observed
                package.pop("observation_error", None)
                package["checked_at"] = now()
                versions = [f"package:{pid}@{package['version']}#errata-{observed['revision']}"]
                changed.extend(self._impact(state, [], "观察到部门包勘误变化", package=pid, notify_versions=versions))
        return {"affected_runs": sorted(set(changed)), "issues": issues}

    def _ready(self, state, run, *, granted_tools=None):
        require(state["tasks"][run["task"]]["current_run"] == run["id"], "迟到轮次不能作为当前执行者")
        require(state["tasks"][run["task"]]["current_contract"] == run["contract"], "轮次依据的合同已被替代，须建立新轮次")
        require(run["applicability"] == "applicable", "轮次输入受影响，须新轮次重新判定")
        contract = self._contract(state, run)
        if granted_tools is not None:
            require(set(contract["tools"]) <= set(granted_tools), "实际工具或权限不满足合同")
        warnings = []
        direct_review = {i["object"] for i in contract["inputs"] if i["purpose"] == "review"}
        seeds = self._references(contract) | set(run["feedback"])
        production_seeds = seeds - direct_review
        self._check_parent(state, contract)
        self._verify_sources(state, production_seeds)
        locked = {f"{p['id']}@{p['version']}" for p in contract["packages"]}
        for key in production_seeds:
            obj = state["objects"][key]
            if obj["scope"] == "shared":
                require(obj["authority"] in locked, "合同须锁定直接采用的共享知识包")
        for key in direct_review:
            obj = state["objects"][key]
            problem = self._integrity(obj)
            applicable = obj["applicability"] == "applicable" and state["current"].get(obj["id"]) == key
            require(obj["status"] in {"submitted", "accepted"}, "审查对象必须是稳定提交")
            if problem or not applicable:
                warnings.append({"object": key, "issue": problem or "版本或适用性有问题，可形成缺陷"})
        self._check_packages(state, contract, granted_tools)
        self._check_execution_dependencies(state, [run["id"]])
        return warnings

    def _check_packages(self, state, contract, granted_tools=None):
        for locked in contract["packages"]:
            package = state["packages"].get(locked["id"])
            require(package is not None and package["version"] == locked["version"], "部门包未锁定或版本不符")
            require(not package.get("observation_error"), "存在未解除的勘误核查错误，先 observe_errata")
            status = self._package_status(package)
            require(status == package["observed"], "勘误状态已变化，先 observe_errata 发布影响")
            require(status["status"] == "valid", "采用的部门包存在有效勘误或待核状态")
            if granted_tools is not None:
                require(set(package["tools"]) <= set(granted_tools), "不满足部门包工具条件")

    def _notify(self, state, run, versions, reason):
        if state["tasks"][run["task"]]["current_run"] != run["id"]:
            return
        event_id = hashlib.sha256(encoded([state["generation"] + 1, run["id"], versions, reason]).encode()).hexdigest()[:24]
        state["outbox"][event_id] = {"id": event_id, "task": run["task"], "attempt": run["attempt"],
                                             "instance": run.get("instance"), "versions": sorted(versions),
                                             "reason": reason, "status": "pending",
                                             "generation": state["generation"] + 1}

    def _impact(self, state, changed, reason, package=None, notify_versions=None, invalid_runs=()):
        # 反向索引只针对本次事务快照。历史受审版本不传递生产失效。
        products, consumers = defaultdict(set), defaultdict(set)
        for key, obj in state["objects"].items():
            derivation = set(obj["dependencies"]) - set(obj.get("review_dependencies", []))
            for ref in derivation | set(obj["must_read"]) | set(obj.get("support", [])):
                products[ref].add(key)
        affected_runs = set()
        queue = deque(changed)
        run_queue = deque(invalid_runs)
        run_consumers = defaultdict(set)
        for rid, run in state["runs"].items():
            contract = self._contract(state, run)
            refs = {i["object"] for i in contract["inputs"] if i["purpose"] == "production"}
            refs.update(c["object"] for c in contract["constraints"])
            for ref in refs | set(contract["must_read"]) | set(run["feedback"]):
                consumers[ref].add(rid)
            for parent in run["dependencies"]:
                if not self._historical_review_dependency(state, run, parent):
                    run_consumers[parent].add(rid)
            if package is not None and any(p["id"] == package for p in contract["packages"]):
                run_queue.append(rid)
        affected_objects = set()
        while queue or run_queue:
            if queue:
                key = queue.popleft()
                if key in affected_objects:
                    continue
                affected_objects.add(key)
                queue.extend(products[key])
                run_queue.extend(consumers[key])
                # An execution prerequisite explicitly consumes the whole
                # producer round. Do not invalidate unrelated sibling objects
                # just because one of the producer's outputs was superseded.
                producer = state["objects"].get(key, {}).get("run")
                if producer:
                    run_queue.extend(run_consumers[producer])
            else:
                rid = run_queue.popleft()
                if rid in affected_runs:
                    continue
                affected_runs.add(rid)
                queue.extend(state["runs"][rid]["outputs"])
                run_queue.extend(run_consumers[rid])
        for key in affected_objects:
            if key in state["objects"]:
                state["objects"][key]["applicability"] = "pending"
        for rid in affected_runs:
            run = state["runs"][rid]
            run["applicability"] = "pending"
            self._notify(state, run, changed if notify_versions is None else notify_versions, reason)
        return sorted(affected_runs)

    def _publish(self, state, objects, status, run=None):
        require(objects and isinstance(objects, list), "需要至少一个准备好的对象")
        keys = {obj["key"] for obj in objects}
        require(len(keys) == len(objects), "一次发布含重复对象版本")
        ids = {obj["id"] for obj in objects}
        require(len(ids) == len(objects), "一次发布不能同时使同一对象的两个版本生效")
        for obj in objects:
            require(obj["key"] == f"{identifier(obj['id'])}@{identifier(obj['content_version'])}", "对象键与版本不符")
            require(obj["key"] not in state["objects"], "已发布对象不可覆盖，请准备新版本")
            require(obj["kind"] in OBJECT_KINDS, "未知对象类型")
            require("support" not in obj, "验收依据只能由验收动作登记")
            require(obj["claim_type"] in {"fact", "decision", "hypothesis", "proposal"},
                    "未知主张类型")
            require(self._integrity(obj) is None, f"准备对象完整性失败：{obj['key']}")
            require(set(obj["dependencies"] + obj["must_read"]) <= set(state["objects"]) | keys, "对象存在未登记依赖")
            require(set(obj.get("review_dependencies", [])) <= set(obj["dependencies"]), "历史受审对象必须同时列入来源依赖")
            validation_seeds = (set(obj["dependencies"]) - set(obj.get("review_dependencies", []))) | set(obj["must_read"])
            self._verify_sources(state, validation_seeds - keys)
            if run is None:
                require(obj["kind"] not in {"artifact", "feedback"}, "执行产物必须经绑定轮次提交")
                require(not obj.get("review_dependencies"), "历史审查依赖只能由审查合同的正式提交产生")
        replaced = [state["current"][oid] for oid in ids if oid in state["current"]]
        affected = self._impact(state, replaced, "对象版本被替代", notify_versions=sorted(keys)) if replaced else []
        for obj in objects:
            key = obj["key"]
            state["objects"][key] = dict(obj, status=status, applicability="applicable",
                                               run=run["id"] if run else None, integrated=False)
            state["current"][obj["id"]] = key
        for obj in objects:
            validation_seeds = (set(obj["dependencies"]) - set(obj.get("review_dependencies", []))) | set(obj["must_read"])
            self._verify_sources(state, validation_seeds)
        return affected

    @staticmethod
    def _acyclic(graph):
        try:
            TopologicalSorter(graph).prepare()
        except CycleError as exc:
            raise StateError("执行轮次或委派链存在循环") from exc

    def _review_finding(self, state, obj, reviewer, condition):
        review = state['runs'].get(obj.get('run'))
        require(review is not None and review['status'] == 'accepted'
                and review['applicability'] == 'applicable'
                and review['instance'] == reviewer
                and self._contract(state, review)['kind'] == 'review',
                '独立验收证据须来自该审查实例已验收的审查轮次')
        try:
            report = json.loads(self._path(obj['path']).read_text(encoding='utf-8'),
                                object_pairs_hook=unique_fields)
        except (OSError, UnicodeError, ValueError, RecursionError) as exc:
            raise StateError('独立审查报告必须是可读JSON') from exc
        findings = report.get('findings') if isinstance(report, dict) else None
        require(isinstance(findings, list) and bool(findings), '独立审查报告缺少逐条件findings')
        seen, covered = set(), set()
        for finding in findings:
            require(isinstance(finding, dict), '审查条目须为对象')
            label, targets = finding.get('condition'), finding.get('targets')
            require(isinstance(label, str) and label.strip() and label not in seen,
                    '审查条件须非空且不可重复')
            seen.add(label)
            require(isinstance(targets, list) and bool(targets)
                    and all(isinstance(key, str) and key for key in targets)
                    and len(targets) == len(set(targets))
                    and set(targets) <= set(obj.get('review_dependencies', [])),
                    '审查条目必须精确绑定本轮受审对象版本')
            require(type(finding.get('passed')) is bool
                    and all(isinstance(finding.get(field), str) and finding[field].strip()
                            for field in ('expected', 'method', 'observed')),
                    '审查条目须记录独立预期、实际方法、观察结果和布尔结论')
            if label == condition:
                require(review.get("expectations", {}).get(label) == finding["expected"],
                        "独立预期须在审查启动前由已绑定审查者登记，且与报告一致")
                require(finding['passed'] is True, '独立审查未通过该验收条件')
                covered.update(targets)
        require(bool(covered), '独立审查未检查该验收条件')
        return covered

    def apply(self, command, coordinator, epoch, expected_generation, *, fault=None):
        require(isinstance(command, dict), "命令必须为JSON对象")
        with closing(self._connect(write=True)) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                state = self._load(connection)
                self._compatible(state, connection)
                require(coordinator == state["coordinator"] and epoch == state["epoch"], "协调者绑定或代次陈旧")
                require(expected_generation == state["generation"], "发布基线已变化，请读取当前快照后重新核查")
                result = self._execute(state, command)
                state["generation"] += 1
                connection.execute("UPDATE state SET payload=? WHERE id=1", (encoded(state),))
                if fault == "before_commit":
                    raise RuntimeError("测试注入：事务提交前中断")
                connection.commit()
                return {"generation": state["generation"], "epoch": state["epoch"], "result": result}
            except BaseException:
                connection.rollback()
                raise

    def _execute(self, state, cmd):
        action = cmd.get("action")
        if action == "record":
            require(bool(cmd.get("note")), "记录不能为空")
            state["decisions"].append({"note": cmd["note"], "at": now(), "generation": state["generation"] + 1})
            return {}
        if action == "publish":
            require(bool(cmd.get("evidence")), "正式发布需要依据或检查记录")
            affected = self._publish(state, cmd["objects"], "accepted")
            state["decisions"].append({"action": action, "objects": [o["key"] for o in cmd["objects"]],
                                          "evidence": cmd["evidence"], "generation": state["generation"] + 1})
            return {"affected_runs": affected}
        if action == "contract":
            contract = json.loads(encoded(cmd["contract"]))
            required = {"task", "version", "parent", "constraints", "goal", "boundary", "inputs", "packages",
                        "tools", "writes", "acceptance", "owner", "stop_conditions", "must_read", "kind"}
            require(required <= set(contract), f"合同缺少字段：{sorted(required - set(contract))}")
            task, version = identifier(contract["task"]), identifier(contract["version"])
            key = f"{task}@{version}"
            require(key not in state["contracts"], "合同版本不可覆盖")
            require(contract["goal"] and contract["boundary"] and contract["owner"]
                    and contract["acceptance"] and contract["stop_conditions"], "合同目标、边界、验收、负责人和结束条件不得为空")
            conditions = contract['acceptance']
            require(isinstance(conditions, list)
                    and all(isinstance(value, str) and value.strip() for value in conditions)
                    and len(conditions) == len(set(conditions)), '合同验收条件须为非空且唯一的字符串数组')
            require(contract["kind"] in {"production", "review"}, "合同kind须为production或review")
            for item in contract["inputs"]:
                require(item.get("purpose") in {"production", "review"}, "每个输入须明确消费用途")
                require(item["purpose"] != "review" or contract["kind"] == "review", "生产任务不能用审查用途绕过验收")
            for constraint in contract["constraints"]:
                require(bool(constraint.get("clauses")), "继承约束须定位具体条目")
            self._closure(state, self._references(contract))
            contract["writes"] = [relative_scope(p) for p in contract["writes"]]
            parent = contract["parent"]
            if parent is not None:
                parent_key = f"{parent['task']}@{parent['version']}"
                require(parent_key in state["contracts"] and parent["task"] != task, "父合同不存在或直接自循环")
                require(state["tasks"][parent["task"]]["current_contract"] == parent["version"],
                        "新合同须引用当前父合同")
                self._check_parent(state, contract)
                parent_contract = state["contracts"][parent_key]
                for constraint in parent_contract["constraints"]:
                    matches = [c for c in contract["constraints"] if c["object"] == constraint["object"]]
                    inherited_clauses = set().union(*(set(c["clauses"]) for c in matches)) if matches else set()
                    require(set(constraint["clauses"]) <= inherited_clauses, "子合同缺少父合同约束条目及来源")
            graph = {k: ([f"{c['parent']['task']}@{c['parent']['version']}"] if c["parent"] else [])
                     for k, c in state["contracts"].items()}
            graph[key] = [f"{parent['task']}@{parent['version']}"] if parent else []
            self._acyclic(graph)
            current_contracts = {tid: state["contracts"][f"{tid}@{value['current_contract']}"]
                                 for tid, value in state["tasks"].items()}
            current_contracts[task] = contract
            self._acyclic({tid: [value["parent"]["task"]] if value["parent"] else []
                           for tid, value in current_contracts.items()})
            if task in state["tasks"]:
                prior = state["tasks"][task]["current_contract"]
                old = state["contracts"][f"{task}@{prior}"]
                require(not any(state["runs"][op["run"]]["task"] == task and op["status"] in ACTIVE_OPERATIONS
                                for op in state["operations"].values()), "活动轮次未停止，不能切换合同")
                affected = {task}
                if old["constraints"] != contract["constraints"] or old["parent"] != parent:
                    while True:
                        children = {tid for tid, item in current_contracts.items()
                                    if item["parent"] and item["parent"]["task"] in affected}
                        if children <= affected:
                            break
                        affected.update(children)
                invalid_runs = [r["id"] for r in state["runs"].values()
                                if r["task"] in affected and r["applicability"] == "applicable"]
                self._impact(state, [], "上游任务合同已升级",
                             notify_versions=[f"contract:{key}"], invalid_runs=invalid_runs)
            state["contracts"][key] = contract
            state["tasks"].setdefault(task, {"current_run": None})["current_contract"] = version
            return {"contract": key}
        if action == "run":
            task, attempt = identifier(cmd["task"]), identifier(cmd["attempt"])
            rid = f"{task}/{attempt}"
            key = f"{task}@{cmd['contract']}"
            require(key in state["contracts"], "合同不存在")
            require(state["tasks"][task]["current_contract"] == cmd["contract"], "只能启动当前合同版本")
            require(rid not in state["runs"], "执行轮次不可覆盖")
            old = state["tasks"][task]["current_run"]
            if old:
                require(not any(op["run"] == old and op["status"] in ACTIVE_OPERATIONS
                                for op in state["operations"].values()), "旧实例或未决写入未确认停止，不能新建同任务轮次")
            deps, feedback = cmd.get("dependencies", []), cmd.get("feedback", [])
            require(isinstance(deps, list) and all(isinstance(d, str) for d in deps)
                    and len(deps) == len(set(deps))
                    and all(d in state["runs"] for d in deps), "执行依赖须为唯一的已有具体轮次ID数组")
            self._closure(state, feedback)
            graph = {k: r["dependencies"] for k, r in state["runs"].items()}
            graph[rid] = deps
            self._acyclic(graph)
            state["runs"][rid] = {"id": rid, "task": task, "attempt": attempt, "contract": cmd["contract"],
                                      "dependencies": deps, "feedback": feedback, "status": "ready",
                                      "applicability": "applicable", "instance": None, "outputs": [], "acceptances": []}
            state["tasks"][task]["current_run"] = rid
            return {"run": rid}
        if action == "start_local":
            rid, oid = cmd["run"], identifier(cmd["operation"])
            run = state["runs"][rid]
            require(self._contract(state, run)["kind"] == "production", "单人执行不能冒充独立审查")
            self._execute(state, dict(action="dispatch", run=rid, operation=oid, capacity=1,
                                      granted_tools=cmd["granted_tools"], config={"local": True}))
            op = state["operations"][oid]
            op.update(status="bound", instance=state["coordinator"])
            run.update(status="bound", instance=state["coordinator"])
            permit = self._execute(state, dict(action="activate", operation=oid))
            self._execute(state, dict(action="start_ack", operation=oid, instance=run["instance"],
                                      token=permit["token"]))
            return permit
        if action == "dispatch":
            rid, oid = cmd["run"], identifier(cmd["operation"])
            require(oid not in state["operations"], "操作ID已存在；先对账，不重复创建")
            run = state["runs"][rid]
            require(run["status"] in {"ready", "blocked"}, "轮次状态不允许派工")
            require(run["instance"] is None, "已绑定过实际实例的轮次不能换人，交接必须建立新轮次")
            require(not any(op["run"] == rid and op["status"] in ACTIVE_OPERATIONS
                            for op in state["operations"].values()), "同一轮次存在未决派工，必须先对账")
            warnings = self._ready(state, run, granted_tools=cmd["granted_tools"])
            active = [op for op in state["operations"].values() if op["status"] in ACTIVE_OPERATIONS]
            capacity = cmd.get("capacity")
            require(type(capacity) is int and capacity > len(active), "宿主真实可用容量不足或未提供")
            writes = self._contract(state, run)["writes"]
            for operation in active:
                other = self._contract(state, state["runs"][operation["run"]])["writes"]
                require(not any(overlap(a, b) for a in writes for b in other), "写入范围与活动或结果未知实例冲突")
            state["operations"][oid] = {"id": oid, "run": rid, "status": "intent", "instance": None,
                                            "coordinator": state["coordinator"], "epoch": state["epoch"],
                                            "config": cmd.get("config", {}), "granted_tools": cmd["granted_tools"],
                                            "receipt": None, "token": None, "created_at": now()}
            run["status"] = "dispatching"
            return {"operation": oid, "warnings": warnings, "initial_permission": "READ_ONLY_WAIT"}
        if action in {"bind", "reconcile"}:
            operation = state["operations"][cmd["operation"]]
            run = state["runs"][operation["run"]]
            outcome = "bound" if action == "bind" else cmd["outcome"]
            require(bool(cmd.get("receipt")), "必须记录真实宿主回执或对账依据")
            require(outcome in {"bound", "unknown", "not_created", "stopped"}, "未知对账结果")
            require(operation["status"] in ACTIVE_OPERATIONS, "已结束操作不能由迟到回执改写")
            if outcome == "bound":
                require(operation["status"] in {"intent", "unknown", "bound"}, "已执行或终止操作不能重新绑定")
                instance = cmd.get("instance")
                require(bool(instance), "实际实例ID缺失")
                require(not operation["instance"] or operation["instance"] == instance, "不能覆盖已有实例绑定")
                operation["instance"] = instance
                run["instance"] = instance
                run["status"] = "bound"
            elif outcome == "unknown":
                require(operation["status"] in {"intent", "unknown"}, "已知实例不可改成未知创建结果")
                run["status"] = "blocked"
            else:
                if outcome == "not_created":
                    require(operation["status"] in {"intent", "unknown"}, "已有实例不能宣称未创建")
                run["status"] = "blocked"
            operation["status"] = outcome
            operation["receipt"] = cmd["receipt"]
            return {"operation": operation["id"], "status": outcome}
        if action == "expect":
            operation = state["operations"][cmd["operation"]]
            run = state["runs"][operation["run"]]
            require(operation["status"] == "bound" and operation["instance"] == cmd["instance"]
                    and self._contract(state, run)["kind"] == "review" and "expectations" not in run,
                    "须在绑定审查者后、启动前一次性登记独立预期")
            expectations = cmd.get("expectations")
            require(isinstance(expectations, dict) and expectations
                    and all(isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip()
                            for k, v in expectations.items()), "须逐条件给出独立预期")
            run["expectations"] = dict(expectations)
            run["expectation_generation"] = state["generation"] + 1
            return {"run": run["id"]}
        if action == "activate":
            operation = state["operations"][cmd["operation"]]
            require(operation["status"] in {"bound", "active", "started"}, "实例未完成实际绑定")
            require(operation["epoch"] == state["epoch"], "旧协调者的START须重新对账")
            run = state["runs"][operation["run"]]
            warnings = self._ready(state, run, granted_tools=operation["granted_tools"])
            permit = {"type": "START", "operation": operation["id"], "task": run["task"],
                      "attempt": run["attempt"], "instance": operation["instance"],
                      "coordinator": state["coordinator"], "epoch": state["epoch"]}
            token = hashlib.sha256(encoded(permit).encode()).hexdigest()
            operation["token"] = token
            if operation["status"] == "bound":
                operation["status"] = "active"
            return dict(permit, token=token, warnings=warnings)
        if action in {"start_ack", "submit"}:
            operation = state["operations"][cmd["operation"]]
            run = state["runs"][operation["run"]]
            require(operation["instance"] == cmd.get("instance") and operation["token"]
                    and operation["token"] == cmd.get("token") and operation["epoch"] == state["epoch"], "START绑定或许可无效")
            self._ready(state, run, granted_tools=operation["granted_tools"])
            if action == "start_ack":
                require(operation["status"] in {"active", "started"}, "尚未激活或操作已结束")
                operation["status"] = "started"
                run["status"] = "executing"
                return {"permission": "START_CONFIRMED"}
            require(cmd["run"] == run["id"] and operation["status"] == "started", "实例尚未确认START或本轮已结束")
            require(bool(cmd.get("checks")), "提交需要真实自检记录")
            contract = self._contract(state, run)
            consumed = self._references(contract) | set(run["feedback"])
            for obj in cmd["objects"]:
                require(consumed <= set(obj["dependencies"]), "产物必须登记合同实际消费与反馈依赖")
                reviews = {item["object"] for item in contract["inputs"] if item["purpose"] == "review"}
                require(set(obj.get("review_dependencies", [])) <= reviews, "历史审查依赖必须来自合同明确受审对象")
                obj["review_dependencies"] = sorted(reviews)
            affected = self._publish(state, cmd["objects"], "submitted", run)
            run["outputs"] = [obj["key"] for obj in cmd["objects"]]
            run["self_checks"] = cmd["checks"]
            run["status"] = "submitted"
            operation["status"] = "completed"
            return {"objects": run["outputs"], "affected_runs": affected}
        if action in {"accept", "reject"}:
            run = state["runs"][cmd["run"]]
            require(run["status"] in {"submitted", "accepted"}, "只有稳定提交可以验收或拒收")
            if action == "reject":
                require(cmd.get("defects") and cmd.get("evidence"), "拒收须给明确缺陷、修正条件与证据")
                self._closure(state, cmd["evidence"])
                run["status"] = "rejected"
                run["defects"] = {"conditions": cmd["defects"], "evidence": cmd["evidence"]}
                self._impact(state, run["outputs"], "提交被拒收", invalid_runs=[run["id"]])
                return {}
            self._ready(state, run)
            objects = cmd.get("objects", [])
            require(isinstance(objects, list) and objects and len(set(objects)) == len(objects)
                    and set(objects) <= set(run["outputs"]), "验收必须精确绑定本轮产物版本")
            require(type(cmd.get('integrate', False)) is bool, "integrate 必须是布尔值")
            contract = self._contract(state, run)
            checks = cmd.get("checks", [])
            require(isinstance(checks, list) and len(checks) == len(contract['acceptance'])
                    and all(isinstance(check, dict) and isinstance(check.get('condition'), str)
                            for check in checks)
                    and {check['condition'] for check in checks} == set(contract['acceptance']),
                    '验收条件须逐项覆盖且不可重复')
            require(bool(cmd.get("reviewer")), "验收负责人缺失")
            if contract.get("independent_review"):
                require(cmd["reviewer"] != run["instance"], "要求独立审查时不能将执行者自评算独立")
            for check in checks:
                require(check.get("passed") is True and check.get("evidence"), "验收未通过或缺少证据")
                evidence = check['evidence']
                require(isinstance(evidence, list)
                        and all(isinstance(key, str) for key in evidence)
                        and len(evidence) == len(set(evidence)), '验收证据须为唯一对象键数组')
                covered = set()
                for key in evidence:
                    require(key in state['objects'] and key not in run['outputs'],
                            '不能用被验轮次的产物自身充当验收证据')
                    obj = state['objects'][key]
                    require(obj['status'] == 'accepted' and obj['claim_type'] == 'fact',
                            '直接验收证据必须是已验收的事实记录')
                    if contract.get('independent_review'):
                        covered.update(self._review_finding(state, obj, cmd['reviewer'], check['condition']))
                    else:
                        proof = obj.get("verification")
                        require(obj["kind"] == "evidence" and isinstance(proof, dict)
                                and proof.get("condition") == check["condition"] and proof.get("passed") is True
                                and all(isinstance(proof.get(k), str) and proof[k].strip()
                                        for k in ("method", "observed"))
                                and isinstance(proof.get("targets"), list) and proof["targets"]
                                and set(proof["targets"]) <= set(run["outputs"]),
                                "普通检查须绑定本轮受检版本、验收条件、方法、观察和通过结论")
                        covered.update(proof["targets"])
                require(set(objects) <= covered, '证据未覆盖全部被验收对象版本')
                self._verify_sources(state, evidence)
                require(not set(objects) & self._closure(state, evidence, validation=True),
                        "验收证据不能循环依赖被验产物")
            for key in objects:
                output = state["objects"][key]
                sources = (set(output["dependencies"]) - set(output["review_dependencies"])) | set(output["must_read"])
                self._verify_sources(state, sources)
                require(self._integrity(state["objects"][key]) is None, "待验收产物完整性失败")
                require(state["objects"][key]["applicability"] == "applicable"
                        and state["current"].get(state["objects"][key]["id"]) == key, "待验收产物已失效")
                state["objects"][key]["status"] = "accepted"
                state["objects"][key]["support"] = sorted({e for check in checks for e in check["evidence"]})
                state["objects"][key]["integrated"] = bool(cmd.get("integrate", False))
            run["acceptances"].append({"objects": objects, "checks": checks, "reviewer": cmd["reviewer"],
                                           "limitations": cmd.get("limitations", []), "generation": state["generation"] + 1})
            if all(state["objects"][key]["status"] == "accepted" for key in run["outputs"]):
                run["status"] = "accepted"
            return {"accepted": objects}
        if action == "ack":
            event = state["outbox"][cmd["event"]]
            require(event["task"] == cmd.get("task") and event["attempt"] == cmd.get("attempt")
                    and event["instance"] is not None and event["instance"] == cmd.get("instance")
                    and event["versions"] == sorted(cmd.get("versions", [])), "ACK须绑定事件、任务、轮次、实际实例和全部版本")
            event["status"] = "acknowledged"
            return {"event": event["id"], "status": event["status"]}
        if action in {"lock_package", "upgrade_package"}:
            pid = identifier(cmd["package"])
            version = identifier(cmd["version"])
            if pid in state["packages"]:
                require(action == "upgrade_package" and cmd.get("reason") and cmd.get("evidence"), "包已锁定，变更须显式upgrade_package及迁移证据")
                require(not any(op["status"] in ACTIVE_OPERATIONS and
                                any(p["id"] == pid for p in self._contract(state, state["runs"][op["run"]])["packages"])
                                for op in state["operations"].values()), "采用该包的活动实例未停止")
            package = {"id": pid, "version": version, "errata_path": str(Path(cmd["errata_path"]).resolve()),
                       "tools": cmd.get("tools", []), "checked_at": now()}
            package["observed"] = self._package_status(package)
            state["packages"][pid] = package
            versions = [f"package:{pid}@{version}#errata-{package['observed']['revision']}"]
            affected = self._impact(state, [], "部门包版本迁移", package=pid, notify_versions=versions) if action == "upgrade_package" else []
            return {"package": pid, "affected_runs": affected}
        if action == "observe_errata":
            return self._observe_packages(state)
        if action == "recover":
            require(cmd.get("old_stopped") is True and cmd.get("evidence"), "接手须有旧协调者停止或交接的真实依据")
            require(not any(op["status"] in ACTIVE_OPERATIONS for op in state["operations"].values()),
                    "仍有未决创建或未确认停止的活动实例，先同宿主对账")
            require(cmd.get("new_coordinator"), "新协调者身份缺失")
            problems = self._check_state(state, include_packages=False)
            require(not problems, f"恢复完整性检查失败：{problems}")
            observation = self._observe_packages(state)
            state["coordinator"] = cmd["new_coordinator"]
            state["epoch"] += 1
            state["decisions"].append({"action": action, "evidence": cmd["evidence"], "at": now()})
            return {"coordinator": state["coordinator"], "epoch": state["epoch"], **observation}
        raise StateError(f"不支持的动作：{action}")

    def _check_state(self, state, *, include_packages=True):
        problems = []
        for key, obj in state.get("objects", {}).items():
            problem = self._integrity(obj)
            if problem:
                problems.append({"object": key, "issue": problem})
            for ref in obj.get("dependencies", []) + obj.get("must_read", []) + obj.get("support", []):
                if ref not in state["objects"]:
                    problems.append({"object": key, "issue": f"引用缺失：{ref}"})
        for pid, package in state.get("packages", {}).items() if include_packages else []:
            try:
                status = self._package_status(package)
                if status != package["observed"] or status["status"] != "valid":
                    problems.append({"package": pid, "issue": "勘误变化或包不适用，须观察并处理"})
            except StateError as exc:
                problems.append({"package": pid, "issue": str(exc)})
        return problems

    def check(self, *, include_packages=True):
        with closing(self._connect()) as connection:
            integrity = connection.execute("PRAGMA integrity_check").fetchall()
            state = self._load(connection)
            problems = self._check_state(state, include_packages=include_packages)
            try:
                self._compatible(state, connection)
            except StateError as exc:
                problems.append({"schema": str(exc)})
        if integrity != [("ok",)]:
            problems.append({"database": integrity})
        return {"ok": not problems, "generation": state["generation"], "issues": problems}

    def context(self, run_id):
        state = self.snapshot()
        run = state["runs"][run_id]
        contract = self._contract(state, run)
        seeds = self._references(contract) | set(run["feedback"])
        closure = self._closure(state, seeds)
        closure.update(self._closure(state, seeds, validation=True))
        return {"generation": state["generation"], "run": run_id, "contract": contract,
                "constraints": contract["constraints"], "packages": contract["packages"],
                "objects": {key: state["objects"][key] for key in sorted(closure)},
                "note": "此清单不证明已读原文；执行者须实际读取约束、原始证据并定位主张。"}

    def delivery(self):
        """核对冻结清单、实际版本和整合结果，返回同一代次的交付视图。"""
        with closing(self._connect()) as connection:
            state = self._load(connection)
            self._compatible(state, connection)
        report = {"generation": state["generation"], "ok": False, "issues": [], "coverage": []}
        try:
            plan_key = state["current"].get("delivery-plan")
            require(plan_key, "尚未发布 delivery-plan 项目验收清单")
            self._verify_sources(state, [plan_key])
            plan_obj = state["objects"][plan_key]
            require(plan_obj["kind"] == "core", "项目验收清单须为 core")
            plan = json.loads(self._path(plan_obj["path"]).read_text(encoding="utf-8"),
                              object_pairs_hook=unique_fields)
            require(isinstance(plan, dict) and set(plan) == {"requirements", "integration"}
                    and isinstance(plan["requirements"], list) and plan["requirements"],
                    "清单须含非空 requirements 和 integration")
            report["plan"] = plan_key
            ids, required = set(), {plan_key}
            for item in plan["requirements"]:
                row = self._delivery_item(state, item)
                require(row["id"] not in ids, "清单要求编号重复")
                ids.add(row["id"])
                required.add(row["object"])
                report["coverage"].append(row)
            final = self._delivery_item(state, plan["integration"])
            require(final["id"] not in ids and final["object"] not in required,
                    "整体验收须使用单独的编号与整合产物")
            output = state["objects"][final["object"]]
            require(output["integrated"], "最终产物尚未明确纳入交付")
            # 证明材料中的间接引用不能代替实际整合时采用的输入。
            inputs = set(output["dependencies"]) - set(output.get("review_dependencies", []))
            require(required <= inputs, f"整合产物缺少直接绑定：{sorted(required - inputs)}")
            active = sorted(k for k, op in state["operations"].items() if op["status"] in ACTIVE_OPERATIONS)
            require(not active, f"尚有未完成或结果未知的操作：{active}")
            report["integration"] = final
            report["ok"] = True
        except (ValueError, OSError, TypeError, KeyError, RecursionError) as exc:
            report["issues"].append(str(exc))
        return report

    def _delivery_item(self, state, item):
        require(isinstance(item, dict) and set(item) == {"id", "task", "output", "condition"}
                and all(isinstance(v, str) and v.strip() for v in item.values()), "交付条目字段无效")
        key = state["current"].get(item["output"])
        require(key, f"缺少当前产物：{item['output']}")
        self._verify_sources(state, [key])
        obj = state["objects"][key]
        run = state["runs"].get(obj["run"])
        require(obj["kind"] == "artifact" and run and run["task"] == item["task"]
                and run["status"] == "accepted" and self._contract(state, run)["kind"] == "production",
                f"未取得指定生产任务的完整验收：{key}")
        record = next((r for r in reversed(run["acceptances"]) if key in r["objects"]), None)
        require(record, f"缺少验收记录：{key}")
        check = next((c for c in record["checks"] if c["condition"] == item["condition"]), None)
        require(check and check["passed"] is True, f"未证明要求：{item['id']}")
        return {"id": item["id"], "condition": item["condition"], "object": key,
                "run": run["id"], "sha256": obj["sha256"], "evidence": check["evidence"],
                "limitations": record["limitations"]}

    def export(self):
        state = self.snapshot()
        view = dict(state, view_only=True)
        self._write(self.project / "views" / f"generation-{state['generation']}.json", encoded(view).encode("utf-8"))
        return view

    def backup(self, destination):
        destination = Path(destination).resolve()
        require(not destination.exists(), "备份目标已存在，不覆盖")
        require(not destination.is_relative_to(self.project), "备份目标不能在源项目内部")
        destination.mkdir(parents=True)
        with closing(self._connect()) as source, closing(sqlite3.connect(destination / "state.sqlite")) as target:
            source.backup(target)
            saved = self._load(target)
        (destination / "objects").mkdir()
        for obj in saved["objects"].values():
            require(self._integrity(obj) is None, "源对象完整性失败，备份未完成")
            output = destination / obj["path"]
            output.parent.mkdir(parents=True, exist_ok=True)
            if not output.exists():
                shutil.copyfile(self._path(obj["path"]), output)
            require(digest(output) == obj["sha256"], "备份对象校验失败，备份未完成")
        self._write(destination / "project.json", encoded(self.entry).encode("utf-8"))
        self._write(destination / "backup-complete.json", encoded({"generation": saved["generation"], "at": now()}).encode("utf-8"))
        return {"destination": str(destination), "generation": saved["generation"],
                "note": "备份仅含权威状态及已引用稳定对象；不含在途工作目录和外部勘误文件。"}

    @classmethod
    def restore(cls, backup, destination):
        backup, destination = Path(backup).resolve(), Path(destination).resolve()
        require((backup / "backup-complete.json").is_file(), "备份缺少完成标记")
        require(not destination.exists(), "恢复目标已存在，不覆盖")
        source = cls(backup)
        require(source.check(include_packages=False)["ok"], "备份物理完整性或结构检查失败，不恢复")
        shutil.copytree(backup, destination)
        (destination / "tasks").mkdir(exist_ok=True)
        (destination / "views").mkdir(exist_ok=True)
        restored = cls(destination)
        require(restored.check(include_packages=False)["ok"], "恢复后物理完整性或结构检查失败")
        return restored


def main(argv=None):
    parser = argparse.ArgumentParser(description="本地协作状态：SQLite事务、稳定对象、轮次、操作意图与通知待办")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ["init", "prepare", "apply", "snapshot", "status", "check", "delivery", "export", "context", "backup", "restore"]:
        item = sub.add_parser(name)
        item.add_argument("--project", required=True, help="具体项目状态目录，例如 .team/demo")
        if name == "init":
            item.add_argument("--coordinator", required=True)
        elif name == "prepare":
            item.add_argument("--source-file", required=True)
            item.add_argument("--id", required=True)
            item.add_argument("--version", required=True)
            item.add_argument("--metadata-file", help="可选：kind/dependencies/must_read/authority/scope/conditions/claim_type/verification/qualification JSON")
        elif name == "apply":
            item.add_argument("--coordinator", required=True)
            item.add_argument("--epoch", type=int, required=True)
            item.add_argument("--expected-generation", type=int, required=True)
            item.add_argument("--command-file", required=True)
        elif name == "context":
            item.add_argument("--run", required=True)
        elif name == "status":
            item.add_argument("--run")
            item.add_argument("--limit", type=int, default=20)
        elif name in {"backup", "restore"}:
            item.add_argument("--destination", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            result = TeamState.init(args.project, args.coordinator).snapshot()
        elif args.command == "restore":
            result = TeamState.restore(args.project, args.destination).snapshot()
        else:
            state = TeamState(args.project)
            if args.command == "prepare":
                metadata = json.loads(Path(args.metadata_file).read_text(encoding="utf-8"),
                                      object_pairs_hook=unique_fields) if args.metadata_file else {}
                result = state.prepare(args.source_file, args.id, args.version, **metadata)
            elif args.command == "apply":
                command = json.loads(Path(args.command_file).read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
                result = state.apply(command, args.coordinator, args.epoch, args.expected_generation)
            elif args.command == "context":
                result = state.context(args.run)
            elif args.command == "status":
                result = state.status(args.run, args.limit)
            elif args.command == "backup":
                result = state.backup(args.destination)
            else:
                result = getattr(state, args.command)()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if args.command in {"check", "delivery"} and not result["ok"] else 0
    except (StateError, OSError, sqlite3.Error, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(json.dumps({"error": str(exc), "committed": False}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
