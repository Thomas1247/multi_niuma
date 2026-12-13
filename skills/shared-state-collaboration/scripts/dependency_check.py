"""Read-only production dependency analysis and exact candidate checks."""

import argparse
from collections import deque
import json
from pathlib import Path


class SpecificationError(ValueError):
    """The graph specification or candidate has an invalid structure."""


def _ids(value: object, label: str, *, nonempty: bool = False) -> set[str]:
    if not isinstance(value, list) or (nonempty and not value):
        raise SpecificationError(f'{label} must be a{" nonempty" if nonempty else ""} array')
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise SpecificationError(f'{label} must contain nonempty string IDs')
    if len(set(value)) != len(value):
        raise SpecificationError(f'{label} contains duplicate IDs')
    return set(value)


def _reachable(graph: dict[str, set[str]], seeds: set[str]) -> set[str]:
    seen = set(seeds)
    pending = list(seeds)
    while pending:
        for target in graph[pending.pop()]:
            if target not in seen:
                seen.add(target)
                pending.append(target)
    return seen


def analyze(specification: object) -> dict[str, list[str]]:
    if not isinstance(specification, dict):
        raise SpecificationError('specification must be an object')
    nodes = _ids(specification.get('nodes'), 'nodes', nonempty=True)
    changed = _ids(specification.get('changed'), 'changed')
    targets = _ids(specification.get('targets'), 'targets')
    if not changed <= nodes or not targets <= nodes:
        raise SpecificationError('changed and targets must reference known nodes')
    edges = specification.get('edges')
    if not isinstance(edges, list):
        raise SpecificationError('edges must be an array')
    forward = {node: set() for node in nodes}
    reverse = {node: set() for node in nodes}
    seen_edges = set()
    for item in edges:
        if not isinstance(item, dict):
            raise SpecificationError('each edge must be an object')
        source, target, purpose = item.get('source'), item.get('target'), item.get('purpose')
        if not isinstance(source, str) or not isinstance(target, str):
            raise SpecificationError('edge source and target must be string IDs')
        if source not in nodes or target not in nodes:
            raise SpecificationError('edge references an unknown node')
        if purpose not in ('production', 'review'):
            raise SpecificationError('edge purpose must be production or review')
        key = (source, target, purpose)
        if key in seen_edges:
            raise SpecificationError('edges contains a duplicate edge')
        seen_edges.add(key)
        if purpose == 'production':
            forward[source].add(target)
            reverse[target].add(source)
    indegrees = {node: len(reverse[node]) for node in nodes}
    pending = deque(node for node in nodes if not indegrees[node])
    visited = 0
    while pending:
        visited += 1
        for target in forward[pending.popleft()]:
            indegrees[target] -= 1
            if not indegrees[target]:
                pending.append(target)
    if visited != len(nodes):
        raise SpecificationError('production graph must be acyclic')
    affected = _reachable(forward, changed) - changed
    repair = affected & _reachable(reverse, targets)
    return {'affected': sorted(affected), 'repair': sorted(repair)}


def _compare_candidate(expected: dict[str, list[str]], candidate: object,
                       repair_field: str) -> dict:
    if not isinstance(candidate, dict):
        raise SpecificationError('candidate must be an object')
    expected = {'affected': expected['affected'], repair_field: expected['repair']}
    observed = {field: sorted(_ids(candidate.get(field), f'candidate.{field}'))
                for field in expected}
    differences = {}
    for field in expected:
        if observed[field] != expected[field]:
            differences[field] = {
                'expected': expected[field], 'observed': observed[field],
                'missing': sorted(set(expected[field]) - set(observed[field])),
                'unexpected': sorted(set(observed[field]) - set(expected[field])),
            }
    return {'passed': not differences, 'expected': expected, 'observed': observed,
            'differences': differences}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--spec', type=Path, required=True)
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--repair-field', default='repair')
    arguments = parser.parse_args(argv)
    try:
        if not arguments.repair_field.strip() or arguments.repair_field == 'affected':
            raise SpecificationError('repair field must be nonempty and different from affected')
        specification = json.loads(arguments.spec.read_text(encoding='utf-8'))
        expected = analyze(specification)
        if arguments.candidate is None:
            report = expected
            result = 0
        else:
            candidate = json.loads(arguments.candidate.read_text(encoding='utf-8'))
            report = _compare_candidate(expected, candidate, arguments.repair_field)
            result = 0 if report['passed'] else 1
    except (SpecificationError, OSError, UnicodeError, json.JSONDecodeError) as error:
        report = {'error': str(error)}
        result = 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return result


if __name__ == '__main__':
    raise SystemExit(main())
