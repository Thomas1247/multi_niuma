import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL_NAME = 'shared-state-collaboration'
DEPARTMENTS = ('coordination', 'planning', 'hr', 'archive', 'verification',
               'engineering', 'research', 'writing')


class ReleaseToolTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.repository = self.base / 'repository'
        self.source = self.repository / 'skills' / SKILL_NAME
        self.source.mkdir(parents=True)
        (self.source / 'SKILL.md').write_text('Skill fixture\n', encoding='utf-8')
        scripts = self.source / 'scripts'
        scripts.mkdir()
        (scripts / 'tool.py').write_text('print(42)\n', encoding='utf-8')
        (scripts / 'knowledge.py').write_text('# knowledge tool\n', encoding='utf-8')
        (scripts / 'install_knowledge.py').write_text('# pack installer\n', encoding='utf-8')
        references = self.source / 'references'
        references.mkdir()
        (references / 'department-knowledge.md').write_text('Knowledge protocol\n', encoding='utf-8')
        tests = self.source / 'tests'
        tests.mkdir()
        (tests / 'test_knowledge.py').write_text('pass\n', encoding='utf-8')
        department_root = self.source / 'departments'
        department_root.mkdir()
        (department_root / 'errata.json').write_text('{}\n', encoding='utf-8')
        for department in DEPARTMENTS:
            self.make_department(department)
        (self.repository / 'README.md').write_text('NiuMaZong source\n', encoding='utf-8')
        (self.repository / 'LICENSE').write_text('MIT fixture\n', encoding='utf-8')
        (self.repository / '.gitattributes').write_text('* -text\n', encoding='utf-8')
        scripts = self.repository / 'scripts'
        scripts.mkdir()
        for name in ('install.py', 'package.py'):
            shutil.copyfile(ROOT / 'scripts' / name, scripts / name)

    def make_department(self, department):
        root = self.source / 'departments' / department
        root.mkdir(parents=True, exist_ok=True)
        errata = {'schema_version': 1, 'package': department, 'version': '1.0.0',
                  'status': 'valid', 'revision': 1, 'checked_at': '2026-12-01', 'issues': []}
        (root / 'errata.json').write_text(json.dumps(errata), encoding='utf-8')
        release = root / 'releases' / '1.0.0'
        knowledge = release / 'knowledge'
        knowledge.mkdir(parents=True)
        (release / 'workflow.md').write_text(f'{department} workflow\n', encoding='utf-8')
        (release / 'cases.md').write_text(f'{department} cases\n', encoding='utf-8')
        card = {'department': department, 'content': f'{department} expertise'}
        card_bytes = json.dumps(card, sort_keys=True).encode('utf-8')
        (knowledge / 'core.json').write_bytes(card_bytes)
        index = {'schema_version': 1, 'department': department, 'package_version': '1.0.0',
                 'cards': [{'id': f'{department}-core', 'version': '1.0.0',
                            'path': 'core.json', 'sha256': hashlib.sha256(card_bytes).hexdigest()}]}
        index_bytes = json.dumps(index, sort_keys=True).encode('utf-8')
        (knowledge / 'index.json').write_bytes(index_bytes)
        package = {'schema_version': 1, 'department': department, 'package_version': '1.0.0',
                   'references': ['workflow.md', 'cases.md', 'knowledge/index.json'],
                   'knowledge_catalog': {'path': 'knowledge/index.json',
                                         'sha256': hashlib.sha256(index_bytes).hexdigest(),
                                         'cards': 1}}
        (release / 'package.json').write_text(json.dumps(package), encoding='utf-8')

    def tool_source(self, relative):
        candidates = (ROOT / relative, ROOT / 'skills' / SKILL_NAME / 'scripts' / relative)
        for path in candidates:
            if path.is_file():
                return path
        raise FileNotFoundError(relative)

    def run_tool(self, relative, *arguments):
        source = self.tool_source(relative)
        target = self.repository / relative if relative.startswith('scripts/') else self.source / 'scripts' / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return subprocess.run(
            [sys.executable, '-X', 'utf8', str(target), *map(str, arguments)],
            cwd=self.repository, capture_output=True, text=True, encoding='utf-8',
        )

    def make_pack(self, department='engineering'):
        output_dir = self.base / 'pack-output'
        result = self.run_tool('scripts/package.py', '--department', department,
                               '--output-dir', output_dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        return output_dir / f'niuma-department-{department}-1.0.0.zip'

    def prepare_core_skill(self, destination):
        destination.mkdir(parents=True, exist_ok=True)
        (destination / 'SKILL.md').write_text('installed core\n', encoding='utf-8')
        core = destination / 'departments' / 'engineering' / 'releases' / '1.0.0'
        (core / 'knowledge').mkdir(parents=True, exist_ok=True)
        for name in ('package.json', 'knowledge/core.json', 'knowledge/index.json'):
            shutil.copyfile(self.source / 'departments' / 'engineering' / 'releases' / '1.0.0' / name, core / name)

    def rewrite_pack(self, archive, additions):
        prefix = 'niuma-department-engineering-1.0.0/'
        with zipfile.ZipFile(archive) as reader:
            payload = {name[len(prefix):]: reader.read(name)
                       for name in reader.namelist() if not name.endswith('/MANIFEST.sha256')}
        payload.update(additions)
        manifest = ''.join(f'{hashlib.sha256(content).hexdigest()}  {name}\n'
                           for name, content in sorted(payload.items()))
        with zipfile.ZipFile(archive, 'w') as writer:
            for name, content in sorted(payload.items()):
                writer.writestr(prefix + name, content)
            writer.writestr(prefix + 'MANIFEST.sha256', manifest)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n', encoding='utf-8')

    def test_core_install_excludes_specialist_materials_for_every_release(self):
        releases = self.source / 'departments' / 'engineering' / 'releases'
        next_release = releases / '1.0.1'
        shutil.copytree(releases / '1.0.0', next_release)
        (next_release / 'manuals').mkdir()
        (next_release / 'manuals' / 'guide.md').write_text('specialist guide\n', encoding='utf-8')
        destination = self.base / 'installed-skills'
        result = self.run_tool('scripts/install.py', '--destination', destination)
        self.assertEqual(result.returncode, 0, result.stderr)
        installed = destination / SKILL_NAME / 'departments' / 'engineering' / 'releases' / '1.0.1'
        self.assertTrue((installed / 'package.json').is_file())
        self.assertTrue((installed / 'knowledge' / 'index.json').is_file())
        self.assertFalse((installed / 'workflow.md').exists())
        self.assertFalse((installed / 'cases.md').exists())
        self.assertFalse((installed / 'manuals').exists())

    def test_core_install_omits_department_data_but_keeps_core_files(self):
        destination = self.base / 'installed-skills'
        result = self.run_tool('scripts/install.py', '--destination', destination)
        self.assertEqual(result.returncode, 0, result.stderr)
        installed = destination / SKILL_NAME
        self.assertTrue((installed / 'SKILL.md').is_file())
        self.assertTrue((installed / 'scripts' / 'install_knowledge.py').is_file())
        self.assertTrue((installed / 'departments' / 'errata.json').is_file())
        department = installed / 'departments' / 'engineering'
        self.assertTrue((department / 'releases' / '1.0.0' / 'knowledge' / 'core.json').is_file())
        self.assertFalse((department / 'errata.json').exists())
        self.assertFalse((department / 'releases' / '1.0.0' / 'workflow.md').exists())
        self.assertFalse((department / 'releases' / '1.0.0' / 'cases.md').exists())

    def test_department_archive_contains_only_that_package_and_verified_manifest(self):
        output = self.make_pack('engineering')
        with zipfile.ZipFile(output) as archive:
            self.assertIsNone(archive.testzip())
            prefix = 'niuma-department-engineering-1.0.0/'
            names = set(archive.namelist())
            self.assertIn(prefix + 'departments/engineering/errata.json', names)
            self.assertIn(prefix + 'departments/engineering/releases/1.0.0/workflow.md', names)
            self.assertIn(prefix + 'departments/engineering/releases/1.0.0/cases.md', names)
            self.assertNotIn(prefix + 'departments/engineering/releases/1.0.0/package.json', names)
            self.assertNotIn(prefix + 'departments/engineering/releases/1.0.0/knowledge/core.json', names)
            self.assertNotIn(prefix + 'departments/engineering/releases/1.0.0/knowledge/index.json', names)
            self.assertFalse(any('/coordination/' in name for name in names))
            self.assertFalse(any('/scripts/' in name or '/SKILL.md' in name for name in names))
            manifest_name = prefix + 'MANIFEST.sha256'
            entries = {}
            for line in archive.read(manifest_name).decode('utf-8').splitlines():
                digest, name = line.split('  ', 1)
                entries[prefix + name] = digest
            self.assertEqual(set(entries), names - {manifest_name})
            for name, digest in entries.items():
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
        expected = hashlib.sha256(output.read_bytes()).hexdigest()
        self.assertEqual(output.with_suffix('.zip.sha256').read_text(encoding='utf-8'),
                         f'{expected}  {output.name}\n')

    def test_default_build_creates_one_knowledge_archive_per_department(self):
        output_dir = self.base / 'all-packs'
        result = self.run_tool('scripts/package.py', '--output-dir', output_dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        archives = sorted(output_dir.glob('niuma-department-*.zip'))
        self.assertEqual(len(archives), len(DEPARTMENTS))
        self.assertEqual({path.name.split('-')[2] for path in archives}, set(DEPARTMENTS))
        self.assertEqual(len(list(output_dir.glob('*.zip.sha256'))), len(DEPARTMENTS))

    def test_department_package_is_deterministic_and_excludes_local_artifacts(self):
        department_root = self.source / 'departments' / 'engineering'
        (department_root / 'knowledge.sqlite3').write_bytes(b'local database')
        (department_root / '.env').write_text('local only', encoding='utf-8')
        (department_root / '__pycache__').mkdir()
        (department_root / '__pycache__' / 'cache.pyc').write_bytes(b'cache')
        first = self.make_pack('engineering')
        first_bytes = first.read_bytes()
        second_dir = self.base / 'second-output'
        result = self.run_tool('scripts/package.py', '--department', 'engineering',
                               '--output-dir', second_dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        second = second_dir / first.name
        self.assertEqual(second.read_bytes(), first_bytes)
        with zipfile.ZipFile(first) as archive:
            names = archive.namelist()
        self.assertFalse(any(name.endswith(('.sqlite3', '.pyc')) or '.env' in name for name in names))

    def test_package_rejects_output_inside_source_and_existing_artifacts(self):
        source_dir = self.source / 'departments' / 'engineering'
        result = self.run_tool('scripts/package.py', '--department', 'engineering',
                               '--output-dir', source_dir)
        self.assertNotEqual(result.returncode, 0)
        existing = self.base / 'existing'
        existing.mkdir()
        archive = existing / 'niuma-department-engineering-1.0.0.zip'
        archive.write_bytes(b'preserve')
        result = self.run_tool('scripts/package.py', '--department', 'engineering',
                               '--output-dir', existing)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(archive.read_bytes(), b'preserve')

    def test_package_refuses_missing_required_department_files(self):
        required = self.source / 'departments' / 'engineering' / 'releases' / '1.0.0' / 'workflow.md'
        original = required.read_bytes()
        required.unlink()
        output = self.base / 'incomplete'
        try:
            result = self.run_tool('scripts/package.py', '--department', 'engineering',
                                   '--output-dir', output)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('workflow.md', result.stderr)
            self.assertFalse(output.exists())
        finally:
            required.write_bytes(original)

    def test_knowledge_installer_verifies_and_installs_department_zip(self):
        archive = self.make_pack('engineering')
        destination = self.base / 'installed-skill' / SKILL_NAME
        self.prepare_core_skill(destination)
        result = self.run_tool('install_knowledge.py', '--archive', archive,
                               '--skill-directory', destination)
        self.assertEqual(result.returncode, 0, result.stderr)
        source = self.source / 'departments' / 'engineering'
        target = destination / 'departments' / 'engineering'
        self.assertEqual((target / 'errata.json').read_bytes(), (source / 'errata.json').read_bytes())
        self.assertEqual((target / 'releases' / '1.0.0' / 'workflow.md').read_bytes(),
                         (source / 'releases' / '1.0.0' / 'workflow.md').read_bytes())

    def test_knowledge_installer_rejects_wrong_checksum_without_writing(self):
        archive = self.make_pack('engineering')
        archive.with_suffix('.zip.sha256').write_text('0' * 64 + '  ' + archive.name + '\n',
                                                       encoding='utf-8')
        destination = self.base / 'installed-skill' / SKILL_NAME
        self.prepare_core_skill(destination)
        result = self.run_tool('install_knowledge.py', '--archive', archive,
                               '--skill-directory', destination)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('checksum', result.stderr.lower())
        department = destination / 'departments' / 'engineering'
        self.assertFalse((department / 'errata.json').exists())
        self.assertFalse((department / 'releases' / '1.0.0' / 'workflow.md').exists())

    def test_knowledge_installer_rejects_archive_path_traversal(self):
        archive = self.base / 'malicious.zip'
        prefix = 'niuma-department-engineering-1.0.0/'
        with zipfile.ZipFile(archive, 'w') as writer:
            writer.writestr(prefix + 'departments/../../escape.txt', b'escape')
            writer.writestr(prefix + 'MANIFEST.sha256', '0' * 64 + '  departments/../../escape.txt\n')
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n', encoding='utf-8')
        destination = self.base / 'installed-skill' / SKILL_NAME
        self.prepare_core_skill(destination)
        result = self.run_tool('install_knowledge.py', '--archive', archive,
                               '--skill-directory', destination)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((destination.parent / 'escape.txt').exists())

    def test_knowledge_installer_rejects_non_specialist_paths_before_writing(self):
        archive = self.make_pack('engineering')
        original = archive.read_bytes()
        paths = ('departments/engineering/releases/1.0.0',
                 'departments/engineering/errata.json/nested.md',
                 'departments/engineering/releases/1.0.0/Package.json',
                 'departments/engineering/releases/1.0.0/Knowledge/extra.json')
        for number, name in enumerate(paths):
            with self.subTest(path=name):
                archive.write_bytes(original)
                self.rewrite_pack(archive, {name: b'not specialist data'})
                destination = self.base / f'invalid-skill-{number}'
                self.prepare_core_skill(destination)
                result = self.run_tool('install_knowledge.py', '--archive', archive,
                                       '--skill-directory', destination)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('Traceback', result.stderr)
                self.assertIn('non-specialist core data', result.stderr)
                department = destination / 'departments' / 'engineering'
                self.assertFalse((department / 'errata.json').exists())
                self.assertFalse((department / 'releases' / '1.0.0' / 'workflow.md').exists())

    def test_knowledge_installer_rejects_case_aliases(self):
        archive = self.make_pack('engineering')
        self.rewrite_pack(archive, {
            'departments/engineering/releases/1.0.0/Workflow.md': b'case alias'})
        destination = self.base / 'case-alias-skill'
        self.prepare_core_skill(destination)
        result = self.run_tool('install_knowledge.py', '--archive', archive,
                               '--skill-directory', destination)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('case', result.stderr.lower())
        self.assertFalse((destination / 'departments' / 'engineering' / 'errata.json').exists())

    def linked_release_destination(self, name):
        destination = self.base / name
        destination.mkdir()
        (destination / 'SKILL.md').write_text('installed core\n', encoding='utf-8')
        department = destination / 'departments' / 'engineering'
        department.mkdir(parents=True)
        target = self.source / 'departments' / 'engineering' / 'releases'
        return destination, department / 'releases', target

    def test_knowledge_installer_rejects_linked_parent_directory(self):
        archive = self.make_pack('engineering')
        destination, link, target = self.linked_release_destination('linked-skill')
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as error:
            self.skipTest(f'Symbolic links unavailable: {error}')
        result = self.run_tool('install_knowledge.py', '--archive', archive,
                               '--skill-directory', destination)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('link', result.stderr.lower())
        self.assertFalse((destination / 'departments' / 'engineering' / 'errata.json').exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows junction test')
    def test_knowledge_installer_rejects_windows_junction_parent(self):
        archive = self.make_pack('engineering')
        destination, link, target = self.linked_release_destination('junction-skill')
        created = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(target)],
                                 capture_output=True)
        self.assertEqual(created.returncode, 0, repr(created.stderr))
        result = self.run_tool('install_knowledge.py', '--archive', archive,
                               '--skill-directory', destination)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('link', result.stderr.lower())
        self.assertFalse((destination / 'departments' / 'engineering' / 'errata.json').exists())

    def test_knowledge_installer_is_idempotent_but_never_overwrites_different_pack(self):
        archive = self.make_pack('engineering')
        destination = self.base / 'installed-skill' / SKILL_NAME
        self.prepare_core_skill(destination)
        first = self.run_tool('install_knowledge.py', '--archive', archive,
                              '--skill-directory', destination)
        self.assertEqual(first.returncode, 0, first.stderr)
        installed = destination / 'departments' / 'engineering' / 'errata.json'
        original = installed.read_bytes()
        second = self.run_tool('install_knowledge.py', '--archive', archive,
                               '--skill-directory', destination)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(installed.read_bytes(), original)
        installed.write_text('different package\n', encoding='utf-8')
        third = self.run_tool('install_knowledge.py', '--archive', archive,
                              '--skill-directory', destination)
        self.assertNotEqual(third.returncode, 0)
        self.assertEqual(installed.read_text(encoding='utf-8'), 'different package\n')


if __name__ == '__main__':
    unittest.main()
