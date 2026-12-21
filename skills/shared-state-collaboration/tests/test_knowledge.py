"""部门知识库：真实 SQLite、离线检索、候选核查和不可变发布。"""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'knowledge.py'
DEPARTMENTS = ('coordination', 'planning', 'hr', 'archive', 'verification',
               'engineering', 'research', 'writing')


def card(**changes):
    value = dict(schema_version=1, id='test-evidence', version='1.0.0',
                 department='engineering', title='离线证据核对', summary='先查原始证据',
                 content='检查具体版本，保留反例。项目秘密不得跨项目发布。',
                 tags=['证据', 'offline'], applies_to=['本地文件验收'],
                 not_for=['不能证明语义正确'], evidence_type='design',
                 visibility='reusable',
                 sources=[dict(title='SQLite transactions',
                               url='https://www.sqlite.org/lang_transaction.html',
                               locator='Transactions')], downloads=[])
    value.update(changes)
    return value


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.is_file(), '尚未实现部门本地知识库工具')
        spec = importlib.util.spec_from_file_location('knowledge', SCRIPT)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.store = self.module.KnowledgeStore.init(self.base / 'knowledge')
        self.proof = self.base / 'check.txt'
        self.proof.write_text('原文位置、适用范围、反例与脱敏检查的实际观察。', encoding='utf-8')

    def review(self, candidate, **changes):
        proof = dict(path=str(self.proof),
                     sha256=hashlib.sha256(self.proof.read_bytes()).hexdigest())
        record = dict(reviewer='human-or-agent-reviewer', checks=[
            dict(criterion=name, passed=True, summary='已核查具体原文及适用条件', evidence=[proof])
            for name in ('source', 'applicability', 'counterexample', 'sanitization')])
        record.update(changes)
        return self.store.review(candidate, record)

    def published(self, value=None):
        candidate = self.store.propose(value or card())
        review = self.review(candidate)
        return self.store.publish(review, confirmed=True)

    def test_builtin_has_valid_isolated_catalog_for_each_department(self):
        records = self.module.load_bundled()
        self.assertEqual({r['card']['department'] for r in records}, set(DEPARTMENTS))
        for record in records:
            self.assertEqual(record['origin']['kind'], 'bundled')
            self.assertEqual(len(record['origin']['index_sha256']), 64)
            manifest = json.loads((ROOT / 'departments' / record['card']['department'] / 'releases' / '1.0.0' / 'package.json').read_text(encoding='utf-8'))
            self.assertEqual(manifest['knowledge_catalog']['sha256'], record['origin']['index_sha256'])
            self.assertEqual(record['card']['visibility'], 'reusable')
            self.assertIn(record['card']['evidence_type'], ('design', 'literature'))
            self.assertTrue(record['card']['applies_to'])
            self.assertTrue(record['card']['not_for'])
            self.assertEqual(hashlib.sha256((ROOT / record['origin']['path']).read_bytes()).hexdigest(),
                             record['sha256'])

    def _copy_core_without_specialist_material(self, root):
        import shutil
        shutil.copytree(ROOT / 'departments', root / 'departments')
        shutil.copytree(ROOT / 'references', root / 'references')
        for department in DEPARTMENTS:
            directory = root / 'departments' / department
            (directory / 'errata.json').unlink()
            release = directory / 'releases' / '1.0.0'
            (release / 'workflow.md').unlink()
            (release / 'cases.md').unlink()

    def test_core_install_keeps_cards_and_reports_optional_specialist_packs(self):
        root = self.base / 'core-only-skill'
        root.mkdir()
        self._copy_core_without_specialist_material(root)
        original = self.module.SKILL_ROOT
        self.module.SKILL_ROOT = root
        try:
            records = self.module.load_bundled()
            self.assertEqual({record['card']['department'] for record in records}, set(DEPARTMENTS))
            self.assertEqual(self.module.department_package_status(),
                             {'installed': [], 'missing': sorted(DEPARTMENTS)})
            engineering = next(record['card'] for record in records
                               if record['card']['department'] == 'engineering')
            self.assertTrue(self.module.search(engineering['title'], department='engineering'))
        finally:
            self.module.SKILL_ROOT = original

    def test_partial_specialist_packages_are_reported_without_hiding_core_cards(self):
        root = self.base / 'partial-skill'
        root.mkdir()
        self._copy_core_without_specialist_material(root)
        for relative in ('errata.json', 'releases/1.0.0/workflow.md',
                         'releases/1.0.0/cases.md'):
            source = ROOT / 'departments' / 'engineering' / relative
            target = root / 'departments' / 'engineering' / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
        original = self.module.SKILL_ROOT
        self.module.SKILL_ROOT = root
        try:
            status = self.module.department_package_status()
            self.assertEqual(status['installed'], ['engineering'])
            self.assertEqual(status['missing'], sorted(set(DEPARTMENTS) - {'engineering'}))
            self.assertEqual(len(self.module.load_bundled()), len(DEPARTMENTS))
            planning = next(record['card'] for record in self.module.load_bundled()
                            if record['card']['department'] == 'planning')
            self.assertTrue(self.module.search(planning['title'], department='planning'))
        finally:
            self.module.SKILL_ROOT = original

    def test_candidate_and_review_are_not_searchable_until_explicit_publish(self):
        candidate = self.store.propose(card())
        review = self.review(candidate)
        self.assertEqual(self.store.published(), [])
        with self.assertRaises(self.module.KnowledgeError):
            self.store.publish(review)
        self.assertEqual(self.store.published(), [])
        result = self.store.publish(review, confirmed=True)
        self.assertEqual(result['card']['id'], 'test-evidence')
        self.assertEqual(len(self.store.published()), 1)

    def test_candidate_is_content_addressed_and_not_mutated_by_caller(self):
        value = card()
        candidate = self.store.propose(value)
        self.assertEqual(self.store.propose(value), candidate)
        value['content'] = 'changed'
        published = self.store.publish(self.review(candidate), confirmed=True)
        self.assertNotEqual(published['card']['content'], 'changed')

    def test_incomplete_review_is_rejected(self):
        candidate = self.store.propose(card())
        duplicate = [dict(criterion=n, passed=True, summary='ok', evidence=[dict(path=str(self.proof), sha256=hashlib.sha256(self.proof.read_bytes()).hexdigest())])
                    for n in ('source', 'source', 'applicability', 'counterexample')]
        for checks in ([], [dict(criterion='source', passed=True, summary='ok', evidence=[])], duplicate):
            with self.subTest(checks=checks), self.assertRaises(self.module.KnowledgeError):
                self.review(candidate, checks=checks)

    def test_failed_review_is_preserved_but_blocks_publication(self):
        candidate = self.store.propose(card())
        proof = dict(path=str(self.proof), sha256=hashlib.sha256(self.proof.read_bytes()).hexdigest())
        checks = [dict(criterion=n, passed=n != 'source', summary='实际检查结果', evidence=[proof])
                  for n in ('source', 'applicability', 'counterexample', 'sanitization')]
        review = self.review(candidate, checks=checks)
        with self.assertRaises(self.module.KnowledgeError):
            self.store.publish(review, confirmed=True)
        self.assertEqual(self.store.published(), [])

    def test_review_is_bound_to_candidate_hash_and_preserves_proof_bytes(self):
        candidate = self.store.propose(card())
        review = self.review(candidate)
        self.proof.write_text('核查文件后来变了', encoding='utf-8')
        result = self.store.publish(review, confirmed=True)
        self.assertEqual(result['sha256'], candidate)
        self.assertEqual(result['review_sha256'], review)
        self.assertTrue(self.store.check()['ok'])

    def test_proof_mismatch_missing_evidence_and_nonboolean_pass_are_rejected(self):
        candidate = self.store.propose(card())
        for proof, passed in ((dict(path=str(self.proof), sha256='0' * 64), True),
                              (dict(path=str(self.base / 'missing'), sha256='0' * 64), True),
                              (dict(path=str(self.proof), sha256=hashlib.sha256(self.proof.read_bytes()).hexdigest()), 'true')):
            checks = [dict(criterion=n, passed=passed, summary='实际观察', evidence=[proof])
                      for n in ('source', 'applicability', 'counterexample', 'sanitization')]
            with self.subTest(proof=proof, passed=passed), self.assertRaises((self.module.KnowledgeError, OSError)):
                self.review(candidate, checks=checks)
        self.assertEqual(self.store.published(), [])

    def test_private_candidate_cannot_be_released_without_new_sanitized_candidate(self):
        candidate = self.store.propose(card(visibility='project'))
        with self.assertRaises(self.module.KnowledgeError):
            self.store.publish(self.review(candidate), confirmed=True)
        self.assertEqual(self.store.published(), [])
        self.assertTrue(self.published()['card']['visibility'] == 'reusable')

    def test_published_identity_cannot_be_replaced_and_new_version_is_separate(self):
        self.published()
        with self.assertRaises(self.module.KnowledgeError):
            self.published(card(content='悄悄改写同版本'))
        self.published(card(version='1.0.1', content='新版本，有新条件'))
        self.assertEqual([r['card']['version'] for r in self.store.published()], ['1.0.0', '1.0.1'])

    def test_search_is_normalized_literal_all_terms_and_department_scoped(self):
        self.published()
        matches = self.module.search('ｏｆｆｌｉｎｅ 证据', department='engineering', store=self.store)
        self.assertIn('test-evidence', [r['card']['id'] for r in matches])
        self.assertNotIn('test-evidence', [r['card']['id'] for r in self.module.search('证据', department='writing', store=self.store)])
        self.assertEqual(self.module.search('offline 不存在的词', store=self.store), [])
        with self.assertRaises(self.module.KnowledgeError):
            self.module.search('  ', store=self.store)
        with self.assertRaises(self.module.KnowledgeError):
            self.module.search('证据', department='unknown', store=self.store)

    def test_schema_unknown_fields_paths_and_source_credentials_are_rejected(self):
        for changes in (dict(schema_version=999), dict(schema_version=True), dict(id='../escape'),
                        dict(version='latest'), dict(evidence_type='verified'), dict(applies_to=[]),
                        dict(department='unknown'), dict(unexpected=True),
                        dict(sources=[dict(title='bad', url='https://user:secret@example.com', locator='x')]),
                        dict(downloads=[dict(title='bad', url='file:///secret', license='unknown', sha256=None)])):
            with self.subTest(changes=changes), self.assertRaises(self.module.KnowledgeError):
                self.store.propose(card(**changes))

    def test_local_tested_requires_additional_actual_check_evidence(self):
        candidate = self.store.propose(card(evidence_type='local-tested'))
        with self.assertRaises(self.module.KnowledgeError):
            self.review(candidate)
        proof = dict(path=str(self.proof), sha256=hashlib.sha256(self.proof.read_bytes()).hexdigest())
        checks = [dict(criterion=n, passed=True, summary='实际检查', evidence=[proof])
                  for n in ('source', 'applicability', 'counterexample', 'sanitization', 'local_test')]
        review = self.review(candidate, checks=checks)
        self.assertEqual(self.store.publish(review, confirmed=True)['card']['evidence_type'], 'local-tested')

    def test_unknown_database_schema_does_not_mutate_state(self):
        connection = sqlite3.connect(self.store.database)
        try:
            connection.execute('PRAGMA user_version=999')
            connection.commit()
        finally:
            connection.close()
        before = self.store.database.read_bytes()
        with self.assertRaises(self.module.KnowledgeError):
            self.store.propose(card())
        self.assertEqual(self.store.database.read_bytes(), before)

    def test_store_must_be_new_and_outside_installed_skill(self):
        with self.assertRaises(self.module.KnowledgeError):
            self.module.KnowledgeStore.init(self.base / 'knowledge')
        with self.assertRaises(self.module.KnowledgeError):
            self.module.KnowledgeStore.init(ROOT / 'candidate-store-must-not-exist')
        self.assertFalse((ROOT / 'candidate-store-must-not-exist').exists())

    def test_builtin_catalog_hash_tampering_is_detected(self):
        bundle = self.base / 'bundle'
        release = bundle / 'departments' / 'engineering' / 'releases' / '1.0.0' / 'knowledge'
        release.mkdir(parents=True)
        content = json.dumps(card(), ensure_ascii=False).encode('utf-8')
        (release / 'card.json').write_bytes(content + b' ')
        index = dict(schema_version=1, department='engineering', package_version='1.0.0',
                     cards=[dict(id='test-evidence', version='1.0.0', path='card.json',
                                 sha256=hashlib.sha256(content).hexdigest())])
        (release / 'index.json').write_text(json.dumps(index), encoding='utf-8')
        with self.assertRaises(self.module.KnowledgeError):
            self.module.load_catalog(release / 'index.json')
        index['cards'][0]['path'] = '../escape.json'
        (release / 'index.json').write_text(json.dumps(index), encoding='utf-8')
        with self.assertRaises(self.module.KnowledgeError):
            self.module.load_catalog(release / 'index.json')

    def test_database_publication_tampering_is_detected(self):
        self.published()
        connection = sqlite3.connect(self.store.database)
        try:
            connection.execute("UPDATE candidates SET card_json='{}'")
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(self.module.KnowledgeError):
            self.store.published()
        self.assertFalse(self.store.check()['ok'])

    def test_department_card_enters_project_memory_with_a_versioned_read_edge(self):
        record = next(r for r in self.module.load_bundled()
                      if r["card"]["department"] == "engineering")
        team_script = ROOT / "scripts" / "team_state.py"
        spec = importlib.util.spec_from_file_location("team_state_knowledge_test", team_script)
        team_state = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(team_state)
        project = self.base / "project"
        state = team_state.TeamState.init(project, "coordinator")
        card_file = self.base / "knowledge-card.json"
        card_file.write_bytes((ROOT / record["origin"]["path"]).read_bytes())
        digest = record["sha256"]
        index_file = ROOT / record["origin"]["path"]
        index_file = index_file.parent / "index.json"
        index_obj = state.prepare(index_file, "department-engineering-index", "1.0.0",
                                  kind="package", scope="skill-release")
        card_obj = state.prepare(card_file, "department-knowledge-offline-evidence", "1.0.0",
                                 kind="knowledge", authority="engineering@1.0.0",
                                 scope="shared", conditions=record["card"]["applies_to"],
                                 qualification="已核对部门来源，限当前工程证据核查任务",
                                 dependencies=[index_obj["key"]])
        snap = state.snapshot()
        state.apply({"action": "publish", "objects": [index_obj, card_obj],
                     "evidence": ["Skill发布目录索引哈希和卡片SHA-256均已核对"]},
                    snap["coordinator"], snap["epoch"], snap["generation"])
        package_errata = ROOT / "departments" / "engineering" / "errata.json"
        snap = state.snapshot()
        state.apply({"action": "lock_package", "package": "engineering", "version": "1.0.0",
                     "errata_path": str(package_errata), "tools": ["scripts/knowledge.py"]},
                    snap["coordinator"], snap["epoch"], snap["generation"])
        contract = dict(task="T", version="C1", parent=None, constraints=[], goal="依据部门知识交付",
                        boundary="仅本地", inputs=[], packages=[dict(id="engineering", version="1.0.0")],
                        tools=[], writes=[], acceptance=["引用知识卡并核实其适用条件"], owner="worker",
                        stop_conditions=["来源不适用时停止"], must_read=[card_obj["key"]], kind="production")
        snap = state.snapshot()
        state.apply({"action": "contract", "contract": contract}, snap["coordinator"],
                    snap["epoch"], snap["generation"])
        snap = state.snapshot()
        state.apply({"action": "run", "task": "T", "contract": "C1", "attempt": "A1"},
                    snap["coordinator"], snap["epoch"], snap["generation"])
        context = state.context("T/A1")
        self.assertEqual(set(context["objects"]), {index_obj["key"], card_obj["key"]})
        self.assertEqual(context["packages"], contract["packages"])
        self.assertEqual(context["objects"][card_obj["key"]]["dependencies"], [index_obj["key"]])
        self.assertEqual(card_obj["sha256"], digest)
        snap = state.snapshot()
        state.apply(dict(action="start_local", run="T/A1", operation="local",
                         granted_tools=["scripts/knowledge.py"]), snap["coordinator"],
                    snap["epoch"], snap["generation"])

    def test_cli_default_validation_and_search_are_read_only(self):
        for args in (['validate'], ['search', '--query', '证据', '--department', 'archive']):
            result = subprocess.run([sys.executable, '-X', 'utf8', '-B', str(SCRIPT), *args],
                                    capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            value = json.loads(result.stdout)
            self.assertTrue(value.get('ok', 'matches' in value))


if __name__ == '__main__':
    unittest.main()


