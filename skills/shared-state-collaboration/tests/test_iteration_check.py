"""通过真实SQLite、稳定对象和轮次检查迭代决策；夹具不代表真实模型效果。"""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'iteration_check.py'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class IterationChecks(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.is_file(), '迭代比较校验器尚未实现')
        self.guard = load_module('iteration_check_fixture', SCRIPT)
        self.team = load_module('team_state_fixture', ROOT / 'scripts' / 'team_state.py')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.state = self.team.TeamState.init(self.folder / 'project', 'leader')
        self.counter = 0
        self.rubric_value = {'criteria': [
            {'id': 'H1', 'condition': '保留全部硬要求', 'required': True},
            {'id': 'Q1', 'condition': '说明有原文支撑', 'required': False},
            {'id': 'Q2', 'condition': '章节衔接清楚', 'required': False}],
            'selection_rule': 'pareto', 'selection_id': 'selection'}
        self.publish('rubric', self.rubric_value)
        self.contract('T', acceptance=['保留全部硬要求'], must_read=['rubric@1'])
        self.base, self.base_proof = self.create_round('A1', 'base')
        self.select('T/A1', [self.base])
        self.candidate, self.candidate_proof = self.create_round('A2', 'candidate')
        self.report = {
            'schema_version': 1, 'task': 'T', 'contract': 'C1', 'rubric': 'rubric@1',
            'selection': 'selection@1',
            'baseline': {'run': 'T/A1', 'objects': [self.base]},
            'candidate': {'run': 'T/A2', 'objects': [self.candidate]},
            'checks': [{'id': criterion['id'],
                        'baseline': {'outcome': 'pass', 'evidence': [self.base_proof]},
                        'candidate': {'outcome': 'pass', 'evidence': [self.candidate_proof]},
                        'comparison': 'better' if criterion['id'] == 'Q1' else 'same',
                        'rationale': '夹具中的逐项检查，未模拟模型判断'}
                       for criterion in self.rubric_value['criteria']],
            'decision': 'promote', 'selected': 'candidate',
            'reason': 'Q1检查支持改进，冻结条件无退化'}

    def apply(self, action, **fields):
        snapshot = self.state.snapshot()
        return self.state.apply(dict(action=action, **fields), snapshot['coordinator'],
                                snapshot['epoch'], snapshot['generation'])['result']

    def prepare(self, oid, value, **fields):
        self.counter += 1
        source = self.folder / f'source-{self.counter}.json'
        source.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        return self.state.prepare(source, oid, fields.pop('version', '1'), **fields)

    def publish(self, oid, value, **fields):
        obj = self.prepare(oid, value, **fields)
        self.apply('publish', objects=[obj], evidence=['本地测试夹具的实际材料'])
        return obj['key']

    def select(self, rid, objects, version='1', expected_generation=None):
        value = {'task': 'T', 'contract': 'C1', 'rubric': 'rubric@1',
                 'selected_run': rid, 'selected_objects': objects}
        obj = self.prepare('selection', value, version=version, kind='decision',
                           claim_type='decision', dependencies=['rubric@1'] + objects)
        if expected_generation is None:
            self.apply('publish', objects=[obj], evidence=['本地夹具的正式选定记录'])
        else:
            snapshot = self.state.snapshot()
            self.state.apply({'action': 'publish', 'objects': [obj], 'evidence': ['本地夹具正式选择']},
                             snapshot['coordinator'], snapshot['epoch'], expected_generation)
        return obj['key']

    def contract(self, task, **fields):
        contract = dict(task=task, version='C1', parent=None, constraints=[], goal='验证本地迭代',
                        boundary='仅测试临时目录', inputs=[], packages=[], tools=[], writes=[],
                        acceptance=['保留全部硬要求'], owner='fixture-worker',
                        stop_conditions=['证据不足则阻塞'], must_read=[], kind='production')
        contract.update(fields)
        self.apply('contract', contract=contract)

    def start(self, rid):
        operation, instance = 'op-' + rid.replace('/', '-'), 'worker-' + rid
        self.apply('dispatch', run=rid, operation=operation, capacity=4, granted_tools=[], config={})
        self.apply('bind', operation=operation, instance=instance, receipt={'fixture': '模拟宿主回执'})
        permit = self.apply('activate', operation=operation)
        self.apply('start_ack', operation=operation, instance=instance, token=permit['token'])
        return operation, instance, permit['token']

    def create_round(self, attempt, oid, accept=True):
        rid = self.apply('run', task='T', contract='C1', attempt=attempt)['run']
        op, instance, token = self.start(rid)
        obj = self.prepare(oid, {'content': oid}, kind='artifact', dependencies=['rubric@1'])
        self.apply('submit', run=rid, operation=op, instance=instance, token=token,
                   objects=[obj], checks=['真实临时文件已生成并可读'])
        if not accept:
            return obj['key'], None
        initial = self.publish(oid + '-acceptance', {'target': obj['key'], 'check': '实际读回夹具内容'},
                               verification=dict(targets=[obj['key']], condition='保留全部硬要求',
                                                 method='读回夹具', observed='符合', passed=True))
        self.apply('accept', run=rid, objects=[obj['key']], reviewer='fixture-reviewer',
                   checks=[{'condition': '保留全部硬要求', 'passed': True, 'evidence': [initial]}],
                   limitations=['仅确定性本地状态夹具'])
        proof = self.publish(oid + '-proof', {'target': obj['key'], 'check': '已验收对象的比较检查'},
                             dependencies=[obj['key']])
        return obj['key'], proof

    def validate(self, report=None):
        return self.guard.validate_report(self.state, self.report if report is None else report)

    def test_contract_switch_invalidates_selected_earlier_round(self):
        self.contract('D', inputs=[dict(object=k, purpose='production') for k in ['selection@1', self.base]])
        dependent = self.apply('run', task='D', contract='C1', attempt='A1')['run']
        self.contract('T', version='C2', acceptance=['新的强制条件'])
        snap = self.state.snapshot()
        for key in [self.base, self.candidate, 'selection@1']:
            self.assertEqual(snap['objects'][key]['applicability'], 'pending')
        self.assertEqual(snap['runs'][dependent]['applicability'], 'pending')
        with self.assertRaises(self.team.StateError):
            self.start(dependent)

    def assert_invalid(self, report=None):
        result = self.validate(report)
        self.assertFalse(result['ok'], result)
        self.assertTrue(result['issues'])
        return result

    def test_valid_pareto_decision_is_read_only_and_can_keep_older_baseline(self):
        before = self.state.snapshot()
        result = self.validate()
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['validated_generation'], before['generation'])
        retained = copy.deepcopy(self.report)
        retained.update(decision='retain', selected='baseline')
        self.assertTrue(self.validate(retained)['ok'])
        self.assertEqual(self.state.snapshot(), before)

    def test_distinct_unaccepted_candidate_does_not_replace_accepted_baseline(self):
        self.contract('consumer', inputs=[{'object': self.base, 'purpose': 'production'}])
        consumer = self.apply('run', task='consumer', contract='C1', attempt='A1')['run']
        pending, _ = self.create_round('A3', 'pending', accept=False)
        report = copy.deepcopy(self.report)
        report['candidate'] = {'run': 'T/A3', 'objects': [pending]}
        self.assert_invalid(report)
        self.assertEqual(self.state.snapshot()['objects'][self.base]['applicability'], 'applicable')
        self.start(consumer)

    def test_regression_cannot_be_promoted_or_hidden_behind_complete(self):
        check = self.report['checks'][0]
        check['candidate']['outcome'] = 'fail'
        check['comparison'] = 'worse'
        self.assert_invalid()
        self.report['decision'] = 'complete'
        self.assert_invalid()

    def test_unknown_hard_requirement_is_not_completion(self):
        check = self.report['checks'][0]
        check['candidate'] = {'outcome': 'unknown', 'evidence': []}
        check['comparison'] = 'unknown'
        self.report['decision'] = 'complete'
        self.assert_invalid()

    def test_old_version_evidence_cannot_verify_new_candidate(self):
        self.report['checks'][1]['candidate']['evidence'] = [self.base_proof]
        self.assert_invalid()

    def test_tampered_candidate_or_evidence_is_rejected(self):
        path = self.state.project / self.state.snapshot()['objects'][self.candidate_proof]['path']
        path.write_text('tampered', encoding='utf-8')
        self.assert_invalid()

    def test_incomplete_or_duplicate_checks_are_rejected(self):
        self.report['checks'].pop()
        self.assert_invalid()
        self.report['checks'].append(copy.deepcopy(self.report['checks'][0]))
        self.assert_invalid()

    def test_unadopted_rubric_cannot_change_frozen_contract(self):
        other = self.publish('other-rubric', self.rubric_value)
        self.report['rubric'] = other
        self.assert_invalid()

    def test_rubric_cannot_remove_or_add_hard_contract_requirements(self):
        for index, required in enumerate((False, 'yes'), 2):
            bad = copy.deepcopy(self.rubric_value)
            bad['criteria'][0]['required'] = required
            key = self.publish('bad-rubric-' + str(required), bad)
            version = 'C' + str(index)
            contract = dict(self.state.snapshot()['contracts']['T@C1'], version=version, must_read=[key])
            self.apply('contract', contract=contract)
            report = copy.deepcopy(self.report)
            report.update(contract=version, rubric=key)
            self.assert_invalid(report)

    def test_lexicographic_tradeoff_requires_prior_explicit_priority(self):
        rubric = copy.deepcopy(self.rubric_value)
        rubric.update(selection_rule='lexicographic', priority=['H1', 'Q1', 'Q2'])
        self.state = self.team.TeamState.init(self.folder / 'ordered-project', 'leader')
        self.publish('rubric', rubric)
        self.contract('T', must_read=['rubric@1'])
        self.create_round('A1', 'base')
        self.select('T/A1', [self.base])
        self.create_round('A2', 'candidate')
        self.report['checks'][2]['comparison'] = 'worse'
        self.assertTrue(self.validate()['ok'])
        self.report['checks'][1]['comparison'] = 'unknown'
        self.report['checks'][1]['candidate'] = {'outcome': 'unknown', 'evidence': []}
        self.assert_invalid()

    def test_pareto_cannot_use_unstated_priority_to_hide_quality_tradeoff(self):
        self.report['checks'][2]['comparison'] = 'worse'
        self.assert_invalid()

    def test_self_assessment_without_bound_evidence_cannot_promote(self):
        self.report['checks'][1]['candidate']['evidence'] = []
        self.assert_invalid()

    def test_hypothesis_is_not_observation_even_if_accepted(self):
        hypothesis = self.publish('unverified-improvement', {'confidence': 0.99},
                                  dependencies=[self.candidate], claim_type='hypothesis')
        self.report['checks'][1]['candidate']['evidence'] = [hypothesis]
        self.assert_invalid()

    def test_budget_exhaustion_cannot_continue_or_complete_failed_baseline(self):
        self.report.update(decision='continue', selected='baseline', budget_exhausted=True,
                           next_step={'hypothesis': '定位缺口', 'evidence_plan': '执行区分测试',
                                      'expected_observation': '新检查可判别两解释'})
        self.assert_invalid()
        self.report.update(decision='complete', selected='baseline')
        self.report['checks'][0]['baseline']['outcome'] = 'fail'
        self.report['checks'][0]['comparison'] = 'better'
        self.assert_invalid()

    def test_continue_requires_discriminating_evidence_plan(self):
        self.report.update(decision='continue', selected='baseline')
        self.assert_invalid()
        self.report['next_step'] = {'hypothesis': '待检验解释', 'evidence_plan': '读取原文并跑区分测试',
                                    'expected_observation': '两解释得到不同输出'}
        self.assertTrue(self.validate()['ok'])

    def test_latest_candidate_with_no_supported_improvement_is_not_promoted(self):
        for check in self.report['checks']:
            check['comparison'] = 'same'
        self.assert_invalid()

    def test_cli_rejects_bad_report_without_mutating_project(self):
        report_file = self.folder / 'report.json'
        report_file.write_text(json.dumps(dict(self.report, schema_version=9)), encoding='utf-8')
        before = self.state.snapshot()
        completed = subprocess.run([sys.executable, '-X', 'utf8', '-B', str(SCRIPT),
                                    '--project', str(self.state.project), '--report-file', str(report_file)],
                                   capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertFalse(json.loads(completed.stdout)['ok'])
        self.assertEqual(self.state.snapshot(), before)

    def test_weaker_old_baseline_cannot_replace_current_incumbent(self):
        first = self.validate()
        self.assertTrue(first['ok'], first)
        self.select('T/A2', [self.candidate], '2', first['validated_generation'])
        third, third_proof = self.create_round('A3', 'third')
        self.report['selection'] = 'selection@2'
        self.report['candidate'] = {'run': 'T/A3', 'objects': [third]}
        for check in self.report['checks']:
            check['candidate']['evidence'] = [third_proof]
        self.assert_invalid()

    def test_successive_choices_bind_current_selection_and_use_exact_CAS(self):
        first = self.validate()
        self.select('T/A2', [self.candidate], '2', first['validated_generation'])
        third, proof = self.create_round('A3', 'third')
        self.report.update(selection='selection@2',
                           baseline={'run': 'T/A2', 'objects': [self.candidate]},
                           candidate={'run': 'T/A3', 'objects': [third]})
        for check in self.report['checks']:
            check['baseline']['evidence'] = [self.candidate_proof]
            check['candidate']['evidence'] = [proof]
        second = self.validate()
        self.assertTrue(second['ok'], second)
        self.select('T/A3', [third], '3', second['validated_generation'])
        self.assertEqual(self.state.snapshot()['current']['selection'], 'selection@3')
        self.assert_invalid()  # 仍携带selection@2的比较不能重复发布。

    def test_unrelated_state_commit_does_not_allow_reusing_validation_generation(self):
        checked = self.validate()
        self.apply('record', note='校验后另一笔真实状态变更')
        with self.assertRaises(self.team.StateError):
            self.select('T/A2', [self.candidate], '2', checked['validated_generation'])
        self.assertEqual(self.state.snapshot()['current']['selection'], 'selection@1')

    def test_another_selection_object_cannot_fake_current_incumbent(self):
        other = self.publish('another-selection', {
            'task': 'T', 'contract': 'C1', 'rubric': 'rubric@1',
            'selected_run': 'T/A1', 'selected_objects': [self.base]},
            kind='decision', claim_type='decision', dependencies=['rubric@1', self.base])
        self.report['selection'] = other
        self.assert_invalid()

    def test_review_target_cannot_itself_be_the_observation_evidence(self):
        before = self.state.snapshot()
        for check in self.report['checks']:
            check['candidate']['evidence'] = [self.candidate]
        result = self.assert_invalid()
        self.assertTrue(any('自身' in issue for issue in result['issues']))
        self.assertEqual(before, self.state.snapshot())

    def test_unhealthy_baseline_cannot_be_retained_or_used_to_continue(self):
        for outcome in ('fail', 'unknown'):
            report = copy.deepcopy(self.report)
            report.update(decision='retain', selected='baseline')
            report['checks'][0]['baseline']['outcome'] = outcome
            report['checks'][0]['comparison'] = 'better' if outcome == 'fail' else 'unknown'
            self.assert_invalid(report)


if __name__ == '__main__':
    unittest.main()
