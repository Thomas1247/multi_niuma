import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        evaluation = self.root / 'benchmarks' / 'evaluation'
        evaluation.mkdir(parents=True)
        for name in ('score.py', 'oracle.json'):
            shutil.copyfile(ROOT / 'benchmarks' / 'evaluation' / name, evaluation / name)
        frozen = self.root / 'frozen.txt'
        frozen.write_text('frozen input\n', encoding='utf-8')
        paths = ('benchmarks/evaluation/score.py', 'benchmarks/evaluation/oracle.json',
                 'frozen.txt')
        self.manifest = self.root / 'benchmarks' / 'frozen-manifest.json'
        self.write_json(self.manifest, {'version': 1, 'files': [
            {'path': name, 'sha256': hashlib.sha256((self.root / name).read_bytes()).hexdigest()}
            for name in paths]})
        self.final = self.root / 'benchmarks' / 'runs' / 'r01' / 'final'
        self.final.mkdir(parents=True)
        spec = importlib.util.spec_from_file_location('fixture_score', evaluation / 'score.py')
        scorer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(scorer)
        self.scorer = scorer
        self.report = scorer.score_directory(self.final)
        self.saved_score = self.root / 'benchmarks' / 'results' / 'r01.json'
        self.write_json(self.saved_score, self.report)
        self.registry = self.root / 'benchmarks' / 'run-registry.json'
        self.write_json(self.registry, {'runs': [{
            'id': 'r01', 'group': 'arbitrary-label', 'replicate': 1,
            'final': 'benchmarks/runs/r01/final',
            'score': 'benchmarks/results/r01.json',
        }]})

    def write_json(self, path, document):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n',
                        encoding='utf-8')

    def replay(self, frozen_root=None):
        arguments = [] if frozen_root is None else ['--frozen-root', str(frozen_root)]
        return subprocess.run(
            [sys.executable, '-X', 'utf8', str(ROOT / 'scripts' / 'replay.py'),
             '--root', str(self.root), *arguments],
            capture_output=True, text=True, encoding='utf-8',
        )

    def frozen_snapshot(self):
        frozen_root = self.root / 'baseline'
        manifest = json.loads(self.manifest.read_text(encoding='utf-8'))
        for entry in manifest['files']:
            destination = frozen_root / entry['path']
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.root / entry['path'], destination)
        self.write_json(frozen_root / 'benchmarks' / 'frozen-manifest.json', manifest)
        return frozen_root

    def snapshot(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in self.root.rglob('*') if path.is_file()}

    def test_matching_real_scorer_replay_is_read_only_and_ignores_details(self):
        (self.final / 'ledger.py').write_text(
            'def apply_batch(balances, transfers):\n    raise ValueError()\n',
            encoding='utf-8')
        self.report = self.scorer.score_directory(self.final)
        self.report['scored_at_utc'] = 'historical observation'
        self.report['output_directory'] = 'portable-record/final'
        for task in self.report['tasks'].values():
            task['checks'].reverse()
            for check in task['checks']:
                check['detail'] = 'details intentionally omitted'
                check['exception'] = {'type': 'historical', 'message': 'different path'}
        self.write_json(self.saved_score, self.report)
        before = self.snapshot()
        result = self.replay()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('1 run', result.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_changed_frozen_file_fails_before_registry_is_read(self):
        (self.root / 'frozen.txt').write_text('modified\n', encoding='utf-8')
        self.registry.unlink()
        before = self.snapshot()
        result = self.replay()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('frozen.txt', result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_separate_frozen_root_uses_historical_scorer_and_current_runs(self):
        frozen_root = self.frozen_snapshot()
        (self.root / 'frozen.txt').write_text('current skill changed\n', encoding='utf-8')
        (self.root / 'benchmarks' / 'evaluation' / 'score.py').write_text(
            'raise AssertionError("current scorer must not run")\n', encoding='utf-8')
        self.manifest.unlink()
        before = self.snapshot()
        result = self.replay(frozen_root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('1 run(s); verified 3 frozen file(s)', result.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_separate_frozen_root_still_rejects_changed_historical_input(self):
        frozen_root = self.frozen_snapshot()
        (frozen_root / 'frozen.txt').write_text('modified history\n', encoding='utf-8')
        self.registry.unlink()
        before = self.snapshot()
        result = self.replay(frozen_root)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('frozen.txt', result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_missing_frozen_root_is_an_environment_error(self):
        result = self.replay(self.root / 'missing')
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('environment', result.stderr.lower())

    def test_changed_overall_summary_fails_without_rewriting_saved_score(self):
        self.report['overall']['passed_checks'] += 1
        self.write_json(self.saved_score, self.report)
        before = self.snapshot()
        result = self.replay()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('r01', result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_changed_check_result_fails_even_when_summary_is_unchanged(self):
        check = self.report['tasks']['ledger']['checks'][0]
        check['passed'] = not check['passed']
        self.write_json(self.saved_score, self.report)
        result = self.replay()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('r01', result.stderr)

    def test_missing_registry_is_an_environment_error(self):
        self.registry.unlink()
        result = self.replay()
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('environment', result.stderr.lower())

    def test_scorer_environment_error_has_exit_code_two(self):
        self.final.rmdir()
        result = self.replay()
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('environment', result.stderr.lower())

    def test_frozen_paths_must_be_unique_safe_and_nonempty(self):
        original = json.loads(self.manifest.read_text(encoding='utf-8'))
        invalid_entries = ([], [original['files'][0], original['files'][0]],
                           [{'path': '../outside.txt', 'sha256': '0' * 64}],
                           [{'path': 'frozen.txt', 'sha256': 'invalid'}])
        for entries in invalid_entries:
            with self.subTest(entries=entries):
                self.write_json(self.manifest, {'version': 1, 'files': entries})
                result = self.replay()
                self.assertEqual(result.returncode, 2, result.stderr)


if __name__ == '__main__':
    unittest.main()
