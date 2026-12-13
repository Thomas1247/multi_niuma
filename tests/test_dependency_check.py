import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'skills' / 'shared-state-collaboration' / 'scripts' / 'dependency_check.py'


def edge(source, target, purpose='production'):
    return {'source': source, 'target': target, 'purpose': purpose}


class DependencyCheckTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.is_file(), '缺少确定性依赖校验器')
        spec = importlib.util.spec_from_file_location('dependency_check', SCRIPT)
        self.checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.checker)
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.chain = {
            'nodes': ['Source', 'Parse', 'Write', 'Ship'],
            'edges': [edge('Source', 'Parse'), edge('Parse', 'Write'), edge('Write', 'Ship')],
            'changed': ['Source'], 'targets': ['Ship'],
        }

    def write_json(self, name, document):
        path = self.root / name
        path.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
        return path

    def cli(self, specification=None, candidate=None, repair_field=None):
        arguments = ['--spec', str(self.write_json('spec.json', specification or self.chain))]
        if candidate is not None:
            arguments.extend(['--candidate', str(self.write_json('candidate.json', candidate))])
        if repair_field is not None:
            arguments.extend(['--repair-field', repair_field])
        before = {path.name: path.read_bytes() for path in self.root.iterdir()}
        result = subprocess.run(
            [sys.executable, '-X', 'utf8', '-B', str(SCRIPT), *arguments],
            cwd=self.root, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual({path.name: path.read_bytes() for path in self.root.iterdir()}, before)
        return result

    def test_simple_chain_uses_strict_descendants_and_keeps_input_unchanged(self):
        before = copy.deepcopy(self.chain)
        self.assertEqual(self.checker.analyze(self.chain), {
            'affected': ['Parse', 'Ship', 'Write'], 'repair': ['Parse', 'Ship', 'Write']})
        self.assertEqual(self.chain, before)

    def test_diamond_deduplicates_paths_and_ignores_unrelated_affected_branch(self):
        specification = {
            'nodes': ['Root', 'Left', 'Right', 'Join', 'Leaf', 'Side'],
            'edges': [edge('Root', 'Left'), edge('Root', 'Right'), edge('Left', 'Join'),
                      edge('Right', 'Join'), edge('Join', 'Leaf'), edge('Root', 'Side')],
            'changed': ['Root'], 'targets': ['Leaf'],
        }
        self.assertEqual(self.checker.analyze(specification), {
            'affected': ['Join', 'Leaf', 'Left', 'Right', 'Side'],
            'repair': ['Join', 'Leaf', 'Left', 'Right']})

    def test_review_edges_cut_propagation_and_review_cycles_are_allowed(self):
        specification = {
            'nodes': ['Root', 'Work', 'Review', 'Downstream'],
            'edges': [edge('Root', 'Work'), edge('Work', 'Review', 'review'),
                      edge('Review', 'Work', 'review'), edge('Review', 'Review', 'review'),
                      edge('Review', 'Downstream')],
            'changed': ['Root'], 'targets': ['Downstream'],
        }
        self.assertEqual(self.checker.analyze(specification), {
            'affected': ['Work'], 'repair': []})

    def test_multiple_changed_and_targets_exclude_all_changed_nodes(self):
        specification = {
            'nodes': ['A', 'B', 'C', 'D', 'E', 'F'],
            'edges': [edge('A', 'B'), edge('B', 'C'), edge('C', 'D'), edge('E', 'F')],
            'changed': ['A', 'C', 'E'], 'targets': ['D', 'F'],
        }
        self.assertEqual(self.checker.analyze(specification), {
            'affected': ['B', 'D', 'F'], 'repair': ['B', 'D', 'F']})

    def test_empty_changed_or_targets_and_single_node(self):
        specification = {'nodes': ['Only'], 'edges': [], 'changed': ['Only'], 'targets': ['Only']}
        self.assertEqual(self.checker.analyze(specification), {'affected': [], 'repair': []})
        for field in ('changed', 'targets'):
            specification = copy.deepcopy(self.chain)
            specification[field] = []
            result = self.checker.analyze(specification)
            self.assertEqual(result['repair'], [])
            if field == 'changed':
                self.assertEqual(result['affected'], [])

    def test_ids_are_renamable_case_sensitive_and_order_independent(self):
        mapping = {'Source': '源', 'Parse': 'z', 'Write': 'Z', 'Ship': '终'}
        specification = {
            'nodes': [mapping[value] for value in reversed(self.chain['nodes'])],
            'edges': [edge(mapping[item['source']], mapping[item['target']])
                      for item in reversed(self.chain['edges'])],
            'changed': ['源'], 'targets': ['终'],
        }
        self.assertEqual(self.checker.analyze(specification), {
            'affected': ['Z', 'z', '终'], 'repair': ['Z', 'z', '终']})

    def test_long_chain_does_not_depend_on_python_recursion_limit(self):
        nodes = [f'N{index}' for index in range(1500)]
        specification = {'nodes': nodes, 'edges': [edge(a, b) for a, b in zip(nodes, nodes[1:])],
                         'changed': [nodes[0]], 'targets': [nodes[-1]]}
        result = self.checker.analyze(specification)
        self.assertEqual(set(result['affected']), set(nodes[1:]))
        self.assertEqual(result['repair'], result['affected'])

    def test_invalid_shapes_and_duplicate_ids_are_rejected(self):
        invalid = [None, [], {}, dict(self.chain, nodes=[]),
                   dict(self.chain, nodes=['Source', 'Source']),
                   dict(self.chain, nodes=['']), dict(self.chain, nodes=['  ']),
                   dict(self.chain, nodes=[1]), dict(self.chain, edges={}),
                   dict(self.chain, changed='Source'), dict(self.chain, targets=None),
                   dict(self.chain, changed=['Source', 'Source']),
                   dict(self.chain, targets=['Ship', 'Ship'])]
        for specification in invalid:
            with self.subTest(specification=specification):
                with self.assertRaises(self.checker.SpecificationError):
                    self.checker.analyze(specification)

    def test_unknown_references_and_malformed_or_duplicate_edges_are_rejected(self):
        invalid_edges = [None, {}, edge('Missing', 'Write'), edge('Source', 'Missing'),
                         edge('Source', 'Write', 'Production'), edge('Source', 'Write', None)]
        invalid = [dict(self.chain, edges=[item]) for item in invalid_edges]
        invalid.extend([dict(self.chain, changed=['Missing']), dict(self.chain, targets=['Missing']),
                        dict(self.chain, edges=[self.chain['edges'][0], self.chain['edges'][0]])])
        for specification in invalid:
            with self.subTest(specification=specification):
                with self.assertRaises(self.checker.SpecificationError):
                    self.checker.analyze(specification)

    def test_production_cycles_are_rejected_even_outside_changed_component(self):
        for additional in ([edge('Ship', 'Source')], [edge('Write', 'Write')]):
            with self.subTest(additional=additional):
                with self.assertRaises(self.checker.SpecificationError):
                    self.checker.analyze(dict(self.chain, edges=self.chain['edges'] + additional))
        disconnected = dict(self.chain, nodes=self.chain['nodes'] + ['X', 'Y'],
                            edges=self.chain['edges'] + [edge('X', 'Y'), edge('Y', 'X')])
        with self.assertRaises(self.checker.SpecificationError):
            self.checker.analyze(disconnected)

    def test_cli_analysis_and_candidate_match_are_read_only(self):
        expected = {'affected': ['Parse', 'Ship', 'Write'], 'repair': ['Parse', 'Ship', 'Write']}
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), expected)
        candidate = {'affected': ['Write', 'Parse', 'Ship'], 'repair': ['Ship', 'Write', 'Parse'],
                     'other': 'ignored'}
        result = self.cli(candidate=candidate)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['passed'])

    def test_cli_reports_task_ids_or_wrong_case_as_exact_set_mismatches(self):
        candidate = {'affected': ['Parse', 'Ship', 'Write'], 'next': ['T1', 'T2']}
        result = self.cli(candidate=candidate, repair_field='next')
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report['passed'])
        self.assertEqual(report['differences']['next'], {
            'expected': ['Parse', 'Ship', 'Write'], 'observed': ['T1', 'T2'],
            'missing': ['Parse', 'Ship', 'Write'], 'unexpected': ['T1', 'T2']})
        candidate = {'affected': ['parse', 'Ship', 'Write'], 'repair': ['Parse', 'Ship', 'Write']}
        result = self.cli(candidate=candidate)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)['differences']['affected']['unexpected'], ['parse'])

    def test_cli_rejects_invalid_candidates_and_specification(self):
        candidates = [[], {}, {'affected': ['Parse', 'Parse'], 'repair': []},
                      {'affected': 'Parse', 'repair': []}, {'affected': [], 'repair': [1]}]
        for candidate in candidates:
            with self.subTest(candidate=candidate):
                result = self.cli(candidate=candidate)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('error', json.loads(result.stdout))
        result = self.cli(specification=dict(self.chain, changed=['Missing']))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('error', json.loads(result.stdout))
        for field in ('', '  ', 'affected'):
            with self.subTest(repair_field=field):
                result = self.cli(repair_field=field)
                self.assertEqual(result.returncode, 2, result.stderr)

    def test_cli_unreadable_or_invalid_json_is_an_environment_error(self):
        invalid = self.root / 'invalid.json'
        invalid.write_text('{', encoding='utf-8')
        for path in (self.root / 'missing.json', invalid):
            with self.subTest(path=path):
                result = subprocess.run(
                    [sys.executable, '-X', 'utf8', '-B', str(SCRIPT), '--spec', str(path)],
                    cwd=self.root, capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('error', json.loads(result.stdout))


if __name__ == '__main__':
    unittest.main()
