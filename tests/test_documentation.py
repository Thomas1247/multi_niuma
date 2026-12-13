import hashlib
import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlparse


ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r'(?<!!)\[[^\]]+\]\(([^)]+)\)')
DOCUMENTS = [
    ROOT / 'README.md',
    *sorted((ROOT / 'docs').rglob('*.md')),
    ROOT / 'benchmarks' / 'README.md',
    ROOT / 'benchmarks' / 'REPORT.md',
    ROOT / 'benchmarks' / 'REPAIR.md',
    ROOT / 'benchmarks' / 'AMENDMENTS.md',
    ROOT / 'skills' / 'shared-state-collaboration' / 'references' / 'department-knowledge.md',
]


class DocumentationTests(unittest.TestCase):
    def test_original_design_archive_matches_sha256_manifest(self):
        archive = ROOT / 'docs' / 'original-design'
        manifest = archive / 'SOURCE-MANIFEST.sha256'
        indexed = {}
        for line in manifest.read_text(encoding='utf-8').splitlines():
            digest, relative = line.split('  ', 1)
            self.assertRegex(digest, r'^[0-9a-f]{64}$')
            indexed[relative] = digest
        actual = {
            path.relative_to(archive).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (archive / 'source').rglob('*') if path.is_file()
        }
        expected = indexed
        self.assertEqual(set(actual), set(expected))
        self.assertEqual(actual, expected)
        self.assertFalse(any(path.suffix.lower() in {'.pyc', '.pyo', '.sqlite', '.sqlite3', '.db'}
                             for path in (archive / 'source').rglob('*') if path.is_file()))

    def test_shipped_markdown_local_links_resolve_inside_project(self):
        missing = []
        root = ROOT.resolve()
        for document in DOCUMENTS:
            self.assertTrue(document.is_file(), str(document))
            body = document.read_text(encoding='utf-8')
            for raw in LINK.findall(body):
                target = raw.strip()
                if target.startswith('<') and '>' in target:
                    target = target[1:target.index('>')]
                else:
                    target = target.split()[0]
                parsed = urlparse(target)
                if parsed.scheme or parsed.netloc:
                    continue
                target_path = unquote(parsed.path)
                if not target_path:
                    continue
                resolved = (document.parent / target_path).resolve()
                try:
                    resolved.relative_to(root)
                except ValueError:
                    missing.append(f'{document.relative_to(root)} -> escapes project: {raw}')
                    continue
                if not resolved.exists():
                    missing.append(f'{document.relative_to(root)} -> missing: {raw}')
        self.assertEqual(missing, [], '\n'.join(missing))


if __name__ == '__main__':
    unittest.main()
