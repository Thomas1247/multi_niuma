"""Read-only replay of frozen benchmark scores and registered run records."""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path, PureWindowsPath
import sys


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_RELATIVE = Path('benchmarks/frozen-manifest.json')
REGISTRY_RELATIVE = Path('benchmarks/run-registry.json')


class EnvironmentError(RuntimeError):
    """Required replay input is unavailable or invalid."""


class ReplayMismatch(RuntimeError):
    """Frozen content or a stored score differs from the replay."""


def read_json(path, label):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, ValueError) as error:
        raise EnvironmentError(f'cannot read {label}') from error


def safe_path(root, value, label):
    if (not isinstance(value, str) or not value or PureWindowsPath(value).drive
            or PureWindowsPath(value).as_posix() != value):
        raise EnvironmentError(f'invalid {label} path')
    relative = Path(value)
    if relative.is_absolute() or any(part in ('', '.', '..') for part in relative.parts):
        raise EnvironmentError(f'unsafe {label} path')
    resolved_root = root.resolve()
    resolved = (resolved_root / relative).resolve()
    if resolved == resolved_root or resolved_root not in resolved.parents:
        raise EnvironmentError(f'{label} path escapes replay root')
    return resolved


def verify_frozen_files(root):
    manifest_path = root / MANIFEST_RELATIVE
    manifest = read_json(manifest_path, 'frozen manifest')
    if not isinstance(manifest, dict) or manifest.get('version') != 1:
        raise EnvironmentError('unsupported frozen manifest')
    files = manifest.get('files')
    if not isinstance(files, list) or not files:
        raise EnvironmentError('frozen manifest must contain files')
    seen = set()
    for entry in files:
        if not isinstance(entry, dict):
            raise EnvironmentError('invalid frozen manifest entry')
        relative = entry.get('path')
        path = safe_path(root, relative, 'frozen file')
        if path in seen:
            raise EnvironmentError('duplicate frozen manifest path')
        seen.add(path)
        expected = entry.get('sha256')
        if (not isinstance(expected, str) or len(expected) != 64
                or any(character not in '0123456789abcdef' for character in expected)):
            raise EnvironmentError('invalid frozen SHA-256 value')
        try:
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as error:
            raise EnvironmentError('cannot read a frozen file') from error
        if actual != expected:
            raise ReplayMismatch(f'frozen content changed: {relative}')
    return len(files)


def load_scorer(root):
    path = safe_path(root, 'benchmarks/evaluation/score.py', 'scorer')
    spec = importlib.util.spec_from_file_location('gradsect_replay_score', path)
    if spec is None or spec.loader is None:
        raise EnvironmentError('cannot load benchmark scorer')
    module = importlib.util.module_from_spec(spec)
    previous_bytecode_setting = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    except Exception as error:
        raise EnvironmentError('cannot import benchmark scorer') from error
    finally:
        sys.dont_write_bytecode = previous_bytecode_setting
    if not callable(getattr(module, 'score_directory', None)):
        raise EnvironmentError('benchmark scorer has no score_directory function')
    return module


def normalize_checks(report, run_id):
    tasks = report.get('tasks') if isinstance(report, dict) else None
    if not isinstance(tasks, dict) or not tasks:
        raise EnvironmentError(f'{run_id}: score report has no tasks')
    normalized = {}
    for task_name, task in tasks.items():
        checks = task.get('checks') if isinstance(task, dict) else None
        if not isinstance(checks, list):
            raise EnvironmentError(f'{run_id}: invalid task check list')
        by_id = {}
        for check in checks:
            if (not isinstance(check, dict) or not isinstance(check.get('id'), str)
                    or not isinstance(check.get('passed'), bool)):
                raise EnvironmentError(f'{run_id}: invalid check result')
            ident = check['id']
            if ident in by_id:
                raise EnvironmentError(f'{run_id}: duplicate check identifier')
            by_id[ident] = check['passed']
        normalized[task_name] = by_id
    return normalized


def comparable(report, run_id):
    if not isinstance(report, dict) or not isinstance(report.get('overall'), dict):
        raise EnvironmentError(f'{run_id}: score report has no overall summary')
    return report['overall'], normalize_checks(report, run_id)


def replay(root, frozen_root=None):
    root = Path(root).resolve()
    if not root.is_dir():
        raise EnvironmentError('replay root is not a directory')
    frozen_root = root if frozen_root is None else Path(frozen_root).resolve()
    if not frozen_root.is_dir():
        raise EnvironmentError('frozen root is not a directory')
    frozen_count = verify_frozen_files(frozen_root)
    registry_path = root / REGISTRY_RELATIVE
    registry = read_json(registry_path, 'run registry')
    runs = registry.get('runs') if isinstance(registry, dict) else None
    if not isinstance(runs, list) or not runs:
        raise EnvironmentError('run registry must contain runs')
    scorer = load_scorer(frozen_root)
    seen_ids = set()
    for run in runs:
        if not isinstance(run, dict):
            raise EnvironmentError('invalid run registry entry')
        run_id = run.get('id')
        if not isinstance(run_id, str) or not run_id or run_id in seen_ids:
            raise EnvironmentError('invalid or duplicate run identifier')
        seen_ids.add(run_id)
        final_path = safe_path(root, run.get('final'), 'run final')
        score_path = safe_path(root, run.get('score'), 'saved score')
        saved = read_json(score_path, f'{run_id} saved score')
        try:
            current = scorer.score_directory(final_path)
        except Exception as error:
            raise EnvironmentError(f'{run_id}: scorer could not evaluate run') from error
        if comparable(saved, run_id) != comparable(current, run_id):
            raise ReplayMismatch(f'{run_id}: saved score differs from replay')
    return frozen_count, len(runs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT,
                        help='Repository root (defaults to this checkout).')
    parser.add_argument('--frozen-root', type=Path,
                        help='Frozen snapshot root (defaults to --root).')
    arguments = parser.parse_args(argv)
    try:
        frozen_count, run_count = replay(arguments.root, arguments.frozen_root)
    except ReplayMismatch as error:
        print(f'replay mismatch: {error}', file=sys.stderr)
        return 1
    except EnvironmentError as error:
        print(f'environment error: {error}', file=sys.stderr)
        return 2
    print(f'Replayed {run_count} run(s); verified {frozen_count} frozen file(s).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
