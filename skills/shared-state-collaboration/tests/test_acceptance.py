"""验收必须来自逐项、已验收的事实证据；独立审查须绑定真实轮次。"""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'team_state.py'


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('acceptance_state', SCRIPT)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.state = self.module.TeamState.init(self.base / 'state', 'coordinator')
        self.serial = 0

    def commit(self, action, **fields):
        snap = self.state.snapshot()
        return self.state.apply(dict(action=action, **fields), snap['coordinator'],
                                snap['epoch'], snap['generation'])['result']

    def prepare(self, name, content=None, **metadata):
        self.serial += 1
        source = self.base / f'input-{self.serial}.json'
        source.write_text(content if isinstance(content, str) else
                          json.dumps(content or {'observed': '实际检查记录'}, ensure_ascii=False),
                          encoding='utf-8')
        return self.state.prepare(source, name, '1', **metadata)

    def proof(self, name='proof', **metadata):
        obj = self.prepare(name, **metadata)
        self.commit('publish', objects=[obj], evidence=['实际检查输出'])
        return obj['key']

    def contract(self, task, **fields):
        value = dict(task=task, version='C1', parent=None, goal='检查交付', boundary='本地临时文件',
                     constraints=[], inputs=[], packages=[], tools=[], writes=[],
                     acceptance=['满足字段语义'], owner='worker', stop_conditions=['证据不足阻塞'],
                     must_read=[], kind='production')
        value.update(fields)
        self.commit('contract', contract=value)
        return self.commit('run', task=task, contract='C1', attempt='A1')['run']

    def submit(self, run, name, content=None, dependencies=None, expectations=None):
        operation, instance = 'op-' + name, 'worker-' + name
        self.commit('dispatch', run=run, operation=operation, capacity=4, granted_tools=[], config={})
        self.commit('bind', operation=operation, instance=instance, receipt={'fixture': '模拟宿主回执'})
        if expectations:
            self.commit('expect', operation=operation, instance=instance, expectations=expectations)
        permit = self.commit('activate', operation=operation)
        self.commit('start_ack', operation=operation, instance=instance, token=permit['token'])
        obj = self.prepare(name, content, kind='artifact', dependencies=dependencies or [])
        self.commit('submit', run=run, operation=operation, instance=instance, token=permit['token'],
                    objects=[obj], checks=['已实际读取输入和输出'])
        return obj['key'], instance

    def target(self, independent=False):
        run = self.contract('P', independent_review=independent)
        target, instance = self.submit(run, 'target')
        return run, target, instance

    def accept(self, run, target, proof, reviewer='coordinator', checks=None):
        return self.commit('accept', run=run, objects=[target], reviewer=reviewer,
                           checks=checks if checks is not None else [
                               {'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}],
                           limitations=['确定性临时目录夹具'])

    def checked(self, target, condition='满足字段语义', name='proof'):
        return self.proof(name, verification=dict(targets=[target], condition=condition,
                                                   method='读回测试文件', observed='夹具匹配', passed=True))

    def review(self, target, *, passed=True, findings=None, accepted=True, raw=None, freeze=True):
        run = self.contract('R', kind='review', inputs=[{'object': target, 'purpose': 'review'}],
                            acceptance=['完成逐条检查'])
        if findings is None:
            findings = [{'condition': '满足字段语义', 'targets': [target], 'passed': passed,
                         'expected': '从原文独立推导出的字段应满足合同条件',
                         'method': '先从原文独立重算，再比较字段',
                         'observed': '实际计算和比较输出'}]
        expected = {'满足字段语义': '从原文独立推导出的字段应满足合同条件'}
        report, instance = self.submit(run, 'review', raw if raw is not None else {'findings': findings},
                                       [target], expectations=expected if freeze else None)
        if accepted:
            self.commit('accept', run=run, objects=[report], reviewer='coordinator',
                        checks=[{'condition': '完成逐条检查', 'passed': True,
                                 'evidence': [self.checked(report, '完成逐条检查', 'review-check')]}], limitations=[])
        return report, instance

    def assert_rejected(self, **command):
        before = self.state.snapshot()
        with self.assertRaises(self.module.StateError):
            self.commit(**command)
        self.assertEqual(self.state.snapshot(), before)

    def test_contract_conditions_must_be_unique_nonempty_strings(self):
        for conditions in (['same', 'same'], [' '], [1], 'condition'):
            with self.subTest(conditions=conditions):
                before = self.state.snapshot()
                with self.assertRaises(self.module.StateError):
                    self.contract('invalid', acceptance=conditions)
                self.assertEqual(self.state.snapshot(), before)

    def test_duplicate_checks_cannot_count_as_full_coverage(self):
        run, target, _ = self.target()
        proof = self.proof()
        check = {'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer='coordinator',
                             checks=[check, check])

    def test_target_cannot_be_its_own_acceptance_evidence(self):
        run, target, _ = self.target()
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer='coordinator',
                             checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [target]}])

    def test_nonfactual_direct_evidence_cannot_prove_acceptance(self):
        run, target, _ = self.target()
        for claim in ('hypothesis', 'proposal', 'decision'):
            proof = self.proof(claim, claim_type=claim)
            with self.subTest(claim=claim):
                self.assert_rejected(action='accept', run=run, objects=[target], reviewer='coordinator',
                                     checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}])

    def test_unaccepted_other_output_cannot_be_acceptance_evidence(self):
        run, target, _ = self.target()
        other = self.contract('other')
        proof, _ = self.submit(other, 'unchecked')
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer='coordinator',
                             checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}])

    def test_same_instance_self_check_needs_no_review_worker(self):
        run, target, instance = self.target()
        self.accept(run, target, self.checked(target), reviewer=instance)
        self.assertEqual(self.state.snapshot()['runs'][run]['status'], 'accepted')
        self.assertEqual(len(self.state.snapshot()['operations']), 1)

    def test_independence_requires_bound_review_evidence(self):
        run, target, _ = self.target(independent=True)
        proof = self.proof()
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer='invented-reviewer',
                             checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}])

    def test_bound_independent_positive_report_can_accept_target(self):
        run, target, _ = self.target(independent=True)
        proof, reviewer = self.review(target)
        self.accept(run, target, proof, reviewer=reviewer)
        self.assertEqual(self.state.snapshot()['runs'][run]['status'], 'accepted')

    def test_negative_report_cannot_be_turned_into_positive_acceptance(self):
        run, target, _ = self.target(independent=True)
        proof, reviewer = self.review(target, passed=False)
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer=reviewer,
                             checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}])

    def test_review_instance_must_match_claimed_reviewer(self):
        run, target, _ = self.target(independent=True)
        proof, _ = self.review(target)
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer='other-instance',
                             checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}])

    def test_review_findings_cannot_substitute_other_object_version(self):
        run, target, _ = self.target(independent=True)
        proof, reviewer = self.review(target, findings=[
            {'condition': '满足字段语义', 'targets': ['target@2'], 'passed': True,
             'method': '检查另一版本', 'observed': '另一版本通过'}])
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer=reviewer,
                             checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}])

    def test_review_findings_need_method_observation_and_unique_conditions(self):
        run, target, _ = self.target(independent=True)
        entry = {'condition': '满足字段语义', 'targets': [target], 'passed': True,
                 'method': ' ', 'observed': '声称通过'}
        proof, reviewer = self.review(target, findings=[entry, entry])
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer=reviewer,
                             checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}])

    def test_review_findings_need_independent_expected_derivation(self):
        run, target, _ = self.target(independent=True)
        finding = {'condition': '满足字段语义', 'targets': [target], 'passed': True,
                   'method': '读取执行结果后复述通过', 'observed': '通过'}
        proof, reviewer = self.review(target, findings=[finding])
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer=reviewer,
                             checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}])

    def test_repeated_result_key_cannot_overwrite_negative_finding(self):
        run, target, _ = self.target(independent=True)
        raw = ('{"findings":[{"condition":"满足字段语义","targets":["target@1"],'
               '"passed":false,"passed":true,"method":"重算","observed":"失败"}]}')
        proof, reviewer = self.review(target, raw=raw)
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer=reviewer,
                             checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}])

    def test_repeated_findings_key_cannot_discard_negative_report(self):
        run, target, _ = self.target(independent=True)
        finding = {'condition': '满足字段语义', 'targets': [target], 'passed': True,
                   'method': '重算', 'observed': '结果'}
        raw = '{"findings":[{"passed":false}],"findings":' + json.dumps([finding]) + '}'
        proof, reviewer = self.review(target, raw=raw)
        self.assert_rejected(action='accept', run=run, objects=[target], reviewer=reviewer,
                             checks=[{'condition': '满足字段语义', 'passed': True, 'evidence': [proof]}])


if __name__ == '__main__':
    unittest.main()
