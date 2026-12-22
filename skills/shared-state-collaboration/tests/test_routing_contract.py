import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'routing.py'
BASE_REQUEST = {
    'goal': '完成目标任务',
    'deliverables': ['result.json'],
    'requires_cross_task_production_dependency': False,
    'needs_persistence': False,
    'needs_recovery': False,
    'needs_independent_review': False,
    'parallel_execution_required': False,
    'single_agent_coverage': True,
    'structured_acceptance': False,
}


class RoutingContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('routing', SCRIPT)
        cls.routing = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.routing)

    def test_small_sequential_task_uses_direct_route(self):
        self.assertEqual(self.routing.choose_route(**BASE_REQUEST), 'direct')

    def test_ordinary_same_task_dependency_does_not_trigger_collaboration(self):
        request = dict(BASE_REQUEST, goal='实现函数并让测试依赖该函数')
        self.assertEqual(self.routing.choose_route(**request), 'direct')

    def test_structured_result_uses_self_check_without_team_state(self):
        request = dict(BASE_REQUEST, structured_acceptance=True,
                       goal='生成多字段 JSON 并逐项核对')
        self.assertEqual(self.routing.choose_route(**request), 'structured_self_check')

    def test_state_and_hiring_are_separate(self):
        for flag in ('requires_cross_task_production_dependency', 'needs_persistence', 'needs_recovery'):
            request = dict(BASE_REQUEST, **{flag: True})
            self.assertEqual(self.routing.choose_route(**request), 'persistent_solo')
            request.update(needs_independent_review=True)
            self.assertEqual(self.routing.choose_route(**request), 'collaborative')
            request.update(missing_prerequisites=True)
            self.assertEqual(self.routing.choose_route(**request), 'blocked')

    def test_explicit_parallel_requirement_uses_collaboration(self):
        request = dict(BASE_REQUEST, parallel_execution_required=True)
        self.assertEqual(self.routing.choose_route(**request), 'collaborative')

    def test_complex_wording_alone_does_not_trigger_collaboration(self):
        request = dict(BASE_REQUEST,
                       goal='研究一个复杂的多智能体架构并写一份短说明')
        self.assertEqual(self.routing.choose_route(**request), 'direct')

    def test_trigger_flags_require_booleans(self):
        request = dict(BASE_REQUEST, parallel_execution_required='maybe')
        with self.assertRaises(ValueError):
            self.routing.choose_route(**request)

    def test_cli_reads_strict_json_and_returns_route(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT)],
            input=json.dumps(BASE_REQUEST),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {'route': 'direct'})

    def test_cli_rejects_ambiguous_generic_dependency_field(self):
        request = dict(BASE_REQUEST, dependencies=['source -> output'])
        result = subprocess.run(
            [sys.executable, str(SCRIPT)],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn('unknown fields', result.stderr)

    def test_cli_rejects_duplicate_flag_instead_of_last_value_winning(self):
        raw = json.dumps(BASE_REQUEST)[:-1] + ', "single_agent_coverage": false}'
        result = subprocess.run([sys.executable, str(SCRIPT)], input=raw,
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn('duplicate field', result.stderr)

    def test_cli_rejects_missing_routing_facts(self):
        request = dict(BASE_REQUEST)
        del request['requires_cross_task_production_dependency']
        result = subprocess.run(
            [sys.executable, str(SCRIPT)],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn('missing fields', result.stderr)


if __name__ == '__main__':
    unittest.main()
