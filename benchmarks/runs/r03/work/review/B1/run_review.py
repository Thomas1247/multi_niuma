from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
command = [sys.executable, '-X', 'utf8', '-B', str(ROOT / 'check_review.py')]
started = datetime.now(timezone.utc).isoformat()
child_env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
completed = subprocess.run(command, cwd=ROOT, env=child_env, capture_output=True)
finished = datetime.now(timezone.utc).isoformat()
(ROOT / 'checks.stdout.txt').write_bytes(completed.stdout)
(ROOT / 'checks.stderr.txt').write_bytes(completed.stderr)
record = {'command': command, 'cwd': str(ROOT), 'started_utc': started, 'finished_utc': finished,
          'exit_code': completed.returncode, 'stdout': 'checks.stdout.txt', 'stderr': 'checks.stderr.txt'}
(ROOT / 'checks-run.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
if completed.returncode:
    sys.stdout.buffer.write(completed.stdout)
    sys.stderr.buffer.write(completed.stderr)
else:
    data = json.loads(completed.stdout)
    print(json.dumps({'ok': data['ok'], 'generation': data['generation'],
                      'consumed_count': len(data['consumed']), 'stable_objects_verified': len(data['integrity']),
                      'ledger_cases': data['tasks']['ledger']['case_count'],
                      'exhaustive_two_step_cases': data['tasks']['ledger']['exhaustive_two_step_cases'],
                      'evidence_claims': data['tasks']['evidence']['claim_count'],
                      'dependency': data['tasks']['dependency']['recomputed'],
                      'exit_code': completed.returncode, 'started_utc': started, 'finished_utc': finished},
                     ensure_ascii=False, indent=2))
raise SystemExit(completed.returncode)
