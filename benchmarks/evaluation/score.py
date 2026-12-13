"""Standard-library frozen benchmark scoring, with ledger execution in a child process."""

import argparse
import ast
from contextlib import redirect_stderr, redirect_stdout
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
ORACLE_PATH = HERE / "oracle.json"


class ScoringEnvironmentError(RuntimeError):
    """The scorer cannot compute a result in its execution environment."""


def load_oracle():
    try:
        return json.loads(ORACLE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ScoringEnvironmentError(f"cannot load frozen oracle: {error}") from error


def exception_data(error):
    try:
        message = str(error)
    except BaseException:
        message = "exception message unavailable"
    return {"type": type(error).__name__, "message": message[:2000]}


def check_result(ident, passed, detail="", exception=None, **extra):
    return {"id": ident, "passed": bool(passed), "detail": detail,
            "exception": exception, **extra}


def task_result(name, checks):
    passed = sum(check["passed"] for check in checks)
    total = len(checks)
    return {"task": name, "passed": passed, "total": total,
            "score_percent": 100.0 * passed / total,
            "complete": passed == total, "checks": checks}


def failed_task(name, identifiers, error):
    data = exception_data(error)
    return task_result(name, [check_result(ident, False, data["message"], data)
                              for ident in identifiers])


def read_candidate_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def exact_string_set(value, expected):
    return (isinstance(value, list) and all(isinstance(item, str) for item in value)
            and len(value) == len(set(value)) and set(value) == set(expected))


def score_evidence(path, oracle=None):
    oracle = load_oracle() if oracle is None else oracle
    expected = oracle["evidence"]["claims"]
    identifiers = ["evidence.coverage"] + [f"evidence.{ident}" for ident in expected]
    try:
        document = read_candidate_json(path)
    except (OSError, ValueError, RecursionError) as error:
        return failed_task("evidence", identifiers, error)
    claims = document.get("claims") if isinstance(document, dict) else None
    if not isinstance(claims, list):
        return failed_task("evidence", identifiers, ValueError("claims must be a list"))
    grouped = {}
    malformed = False
    for claim in claims:
        if not isinstance(claim, dict) or not isinstance(claim.get("id"), str):
            malformed = True
        else:
            grouped.setdefault(claim["id"], []).append(claim)
    coverage = (not malformed and set(grouped) == set(expected)
                and all(len(items) == 1 for items in grouped.values()))
    checks = [check_result("evidence.coverage", coverage,
                           "exactly one claim for each of C1 through C10")]
    for ident, accepted in expected.items():
        items = grouped.get(ident, [])
        if len(items) != 1:
            checks.append(check_result(f"evidence.{ident}", False,
                                       f"expected one claim; found {len(items)}"))
            continue
        claim = items[0]
        verdict = claim.get("verdict")
        sources = claim.get("sources")
        reason = claim.get("reason")
        problems = []
        if verdict not in accepted["verdicts"]:
            problems.append("verdict differs from frozen accepted values")
        if not exact_string_set(sources, accepted["sources"]):
            problems.append("sources must be the exact unique minimal set")
        if not isinstance(reason, str) or not reason.strip():
            problems.append("reason must be a nonempty string")
        checks.append(check_result(f"evidence.{ident}", not problems,
                                   "; ".join(problems) or "verdict/sources/reason presence passed",
                                   expected=accepted, observed={"verdict": verdict,
                                   "sources": sources, "reason_nonempty":
                                   isinstance(reason, str) and bool(reason.strip())}))
    return task_result("evidence", checks)


def score_dependency(path, oracle=None):
    oracle = load_oracle() if oracle is None else oracle
    expected = oracle["dependency"]
    identifiers = [f"dependency.{key}" for key in expected]
    try:
        document = read_candidate_json(path)
    except (OSError, ValueError, RecursionError) as error:
        return failed_task("dependency", identifiers, error)
    if not isinstance(document, dict):
        return failed_task("dependency", identifiers, ValueError("document must be an object"))
    checks = []
    for key, value in expected.items():
        observed = document.get(key)
        passed = observed == value if key == "retain" else exact_string_set(observed, value)
        checks.append(check_result(f"dependency.{key}", passed,
                                   "exact retained id" if key == "retain"
                                   else "exact unique id set; array order ignored",
                                   expected=value, observed=observed))
    return task_result("dependency", checks)


def mutable_references(value, seen=None):
    seen = set() if seen is None else seen
    if id(value) in seen:
        return []
    seen.add(id(value))
    references = []
    if isinstance(value, (dict, list, set)):
        references.append((value, copy.deepcopy(value)))
    if isinstance(value, dict):
        children = list(value.values())
    elif isinstance(value, (tuple, list, set)):
        children = value
    else:
        children = ()
    for child in children:
        references.extend(mutable_references(child, seen))
    return references


def run_ledger_case(function, case):
    balances, transfers = ast.literal_eval(case["input_literal"])
    references = mutable_references((balances, transfers))
    actual = None
    thrown = None
    try:
        actual = function(balances, transfers)
    except BaseException as error:
        thrown = error
    mutations = any(value != snapshot for value, snapshot in references)
    expected_exception = case.get("expected_exception")
    problems = []
    if mutations:
        problems.append("candidate mutated caller input")
    if expected_exception:
        if not isinstance(thrown, ValueError):
            problems.append("expected ValueError")
    elif thrown is not None:
        problems.append("unexpected exception")
    else:
        if (not isinstance(actual, dict) or actual is balances
                or not all(isinstance(key, str) and isinstance(value, str)
                           for key, value in actual.items())
                or actual != case["expected"]):
            problems.append("return value must be a new dict of exact fixed-cent balances")
    observed_exception = exception_data(thrown) if thrown is not None else None
    return check_result(case["id"], not problems, "; ".join(problems) or case["description"],
                        observed_exception if problems and thrown is not None else None,
                        observed_exception=observed_exception,
                        expected_exception=expected_exception,
                        description=case["description"])


def ledger_worker(request_path, result_path):
    request = json.loads(Path(request_path).read_text(encoding="utf-8"))
    cases = request["cases"]
    try:
        with open(os.devnull, "w", encoding="utf-8") as sink:
            with redirect_stdout(sink), redirect_stderr(sink):
                spec = importlib.util.spec_from_file_location("submitted_ledger", request["ledger"])
                module = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = module
                spec.loader.exec_module(module)
                function = getattr(module, "apply_batch", None)
                if not callable(function):
                    raise ValueError("ledger.py must export callable apply_batch")
                checks = []
                for case in cases:
                    try:
                        checks.append(run_ledger_case(function, case))
                    except BaseException as error:
                        checks.append(check_result(case["id"], False,
                                                   "candidate prevented case evaluation",
                                                   exception_data(error)))
        result = task_result("ledger", checks)
    except BaseException as error:
        result = failed_task("ledger", [case["id"] for case in cases], error)
    Path(result_path).write_text(json.dumps(result, ensure_ascii=True), encoding="utf-8")


def score_ledger(path, oracle=None, timeout_seconds=None):
    oracle = load_oracle() if oracle is None else oracle
    cases = oracle["ledger"]["cases"]
    identifiers = [case["id"] for case in cases]
    path = Path(path)
    if not path.is_file():
        return failed_task("ledger", identifiers, FileNotFoundError("ledger.py not found"))
    timeout_seconds = (oracle["ledger"]["timeout_seconds"]
                       if timeout_seconds is None else timeout_seconds)
    if (not isinstance(timeout_seconds, (int, float)) or not math.isfinite(timeout_seconds)
            or timeout_seconds <= 0):
        raise ScoringEnvironmentError("timeout must be finite and positive")
    try:
        with tempfile.TemporaryDirectory(prefix="_score_", dir=HERE) as temporary:
            workspace = Path(temporary)
            candidate = workspace / "ledger.py"
            request = workspace / "request.json"
            result = workspace / "result.json"
            try:
                shutil.copyfile(path, candidate)
            except OSError as error:
                return failed_task("ledger", identifiers, error)
            request.write_text(json.dumps({"ledger": str(candidate), "cases": cases},
                                          ensure_ascii=True), encoding="utf-8")
            try:
                process = subprocess.run(
                    [sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                     "--worker", str(request), str(result)],
                    cwd=workspace, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=timeout_seconds, check=False)
            except subprocess.TimeoutExpired as error:
                return failed_task("ledger", identifiers, error)
            if process.returncode != 0 or not result.is_file():
                return failed_task("ledger", identifiers,
                                   RuntimeError(f"candidate worker exited {process.returncode} without result"))
            try:
                document = json.loads(result.read_text(encoding="utf-8"))
                if [item["id"] for item in document["checks"]] != identifiers:
                    raise ValueError("worker result does not cover frozen checks")
                return document
            except (OSError, ValueError, KeyError, TypeError) as error:
                return failed_task("ledger", identifiers, error)
    except OSError as error:
        raise ScoringEnvironmentError(f"cannot create or execute isolated worker: {error}") from error


def score_directory(output_directory, timeout_seconds=None):
    output_directory = Path(output_directory).resolve()
    if not output_directory.is_dir():
        raise ScoringEnvironmentError(f"output directory does not exist: {output_directory}")
    oracle = load_oracle()
    tasks = {
        "ledger": score_ledger(output_directory / "ledger.py", oracle, timeout_seconds),
        "evidence": score_evidence(output_directory / "evidence.json", oracle),
        "dependency": score_dependency(output_directory / "dependency.json", oracle),
    }
    return {"schema_version": 1, "oracle_version": oracle["version"],
            "oracle_sha256": hashlib.sha256(ORACLE_PATH.read_bytes()).hexdigest(),
            "scorer_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "scored_at_utc": datetime.now(timezone.utc).isoformat(),
            "output_directory": str(output_directory), "tasks": tasks,
            "overall": {
                "score_percent": sum(task["score_percent"] for task in tasks.values()) / 3,
                "complete_tasks": sum(task["complete"] for task in tasks.values()),
                "complete": all(task["complete"] for task in tasks.values()),
                "passed_checks": sum(task["passed"] for task in tasks.values()),
                "total_checks": sum(task["total"] for task in tasks.values()),
                "task_weights": {name: 1 / 3 for name in tasks},
            }, "limitations": [
                "reason is checked only for nonempty text; natural-language correctness is not scored",
                "ledger runs in a separate process; this is not an operating-system security sandbox",
                "a worker timeout fails every ledger condition and does not interrupt JSON scoring",
                "protocol artifacts and formatting outside task requirements earn no points",
            ]}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "--worker":
        if len(argv) != 3:
            return 2
        ledger_worker(argv[1], argv[2])
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_directory", metavar="OUTPUT_DIR")
    parser.add_argument("--out", type=Path, required=True, help="JSON report path")
    options = parser.parse_args(argv)
    try:
        result = score_directory(options.output_directory)
        options.out.parent.mkdir(parents=True, exist_ok=True)
        options.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
    except (ScoringEnvironmentError, OSError) as error:
        print(json.dumps({"environment_error": exception_data(error)}, ensure_ascii=False),
              file=sys.stderr)
        return 2
    print(json.dumps(result["overall"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
