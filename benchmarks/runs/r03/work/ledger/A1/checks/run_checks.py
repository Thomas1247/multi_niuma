import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["baseline", "final"], required=True)
    phase = parser.parse_args().phase
    evidence = ROOT / "evidence"
    evidence.mkdir(exist_ok=True)
    commands = []
    if phase == "final":
        commands.append(("syntax", [
            sys.executable, "-B", "-c",
            "from pathlib import Path; import sys; p=Path(sys.argv[1]); compile(p.read_text(encoding='utf-8'), str(p), 'exec'); print('ledger.py syntax: PASS')",
            str(ROOT / "ledger.py"),
        ]))
    commands.append(("behavior", [sys.executable, "-B", str(ROOT / "checks" / "check_ledger.py")]))
    records = []
    child_env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    for name, command in commands:
        started = datetime.now(timezone.utc).isoformat()
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=child_env)
        finished = datetime.now(timezone.utc).isoformat()
        output = evidence / f"{phase}-{name}-output.txt"
        output.write_bytes(completed.stdout)
        records.append({
            "name": name, "command_argv": command,
            "started_utc": started, "finished_utc": finished,
            "exit_code": completed.returncode, "output": output.relative_to(ROOT).as_posix(),
        })
        sys.stdout.buffer.write(completed.stdout)
        sys.stdout.flush()
        if completed.returncode:
            break
    (evidence / f"{phase}-run.json").write_text(json.dumps({
        "phase": phase, "python": sys.version, "checks": records,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return records[-1]["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
