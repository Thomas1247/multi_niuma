import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPARTMENTS = ('coordination', 'planning', 'hr', 'archive', 'verification',
               'engineering', 'research', 'writing')


class SkillLayoutTests(unittest.TestCase):
    def test_entrypoint_and_routed_resources_exist(self):
        entry = ROOT / 'SKILL.md'
        self.assertTrue(entry.is_file(), '缺少技能入口')
        body = entry.read_text(encoding='utf-8')
        self.assertLessEqual(len(body.splitlines()), 120, '入口应保持简短')
        self.assertEqual(body.splitlines()[:2], ['---', 'name: shared-state-collaboration'])
        self.assertTrue((ROOT / 'agents/openai.yaml').is_file())
        for folder in ('references', 'assets', 'scripts'):
            self.assertTrue((ROOT / folder).is_dir())
        self.assertTrue((ROOT / 'scripts/routing.py').is_file())
        self.assertIn('references/routing.md', body)
        self.assertIn('scripts/routing.py', body)
        self.assertIn('运行 `scripts/routing.py`', body)

    def test_department_manifests_can_resolve_required_material(self):
        for department in DEPARTMENTS:
            with self.subTest(department=department):
                release = ROOT / 'departments' / department / 'releases' / '1.0.0'
                manifest = json.loads((release / 'package.json').read_text(encoding='utf-8'))
                self.assertEqual(manifest['department'], department)
                self.assertEqual(manifest['schema_version'], 1)
                self.assertEqual(manifest['package_version'], '1.0.0')
                catalog = manifest['knowledge_catalog']
                release_root = ROOT / 'departments' / department / 'releases' / '1.0.0'
                index = release_root / catalog['path']
                self.assertEqual(hashlib.sha256(index.read_bytes()).hexdigest(), catalog['sha256'])
                self.assertEqual(len(json.loads(index.read_text(encoding='utf-8'))['cards']), catalog['cards'])
                self.assertIn('knowledge/index.json', manifest['references'])
                self.assertIn('knowledge/core.json', manifest['references'])
                self.assertTrue(manifest['must_read'])
                self.assertTrue(manifest['representative_checks'])
                for reference in manifest['must_read'] + manifest['references']:
                    self.assertTrue((release / reference).resolve().is_file(), reference)
                self.assertTrue((release / 'cases.md').is_file())

    def test_markdown_local_references_are_portable(self):
        broken = []
        for document in ROOT.rglob('*.md'):
            for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)', document.read_text(encoding='utf-8')):
                target = target.split('#', 1)[0].strip('<>')
                if not target or '://' in target or target.startswith('mailto:'):
                    continue
                if not (document.parent / target).resolve().exists():
                    broken.append(f'{document.relative_to(ROOT)} -> {target}')
        self.assertEqual(broken, [])


if __name__ == '__main__':
    unittest.main()
