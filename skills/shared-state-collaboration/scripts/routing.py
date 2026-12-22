"""Deterministic routing contract for choosing the lightest sufficient workflow."""

import argparse
import json
import sys


ROUTES = ('direct', 'structured_self_check', 'persistent_solo', 'collaborative', 'blocked')
REQUIRED_FIELDS = frozenset({
    'goal',
    'deliverables',
    'requires_cross_task_production_dependency',
    'needs_persistence',
    'needs_recovery',
    'needs_independent_review',
    'parallel_execution_required',
    'single_agent_coverage',
})
OPTIONAL_FIELDS = frozenset({'structured_acceptance', 'missing_prerequisites'})


def choose_route(*, goal, deliverables,
                 requires_cross_task_production_dependency,
                 needs_persistence, needs_recovery,
                 needs_independent_review, parallel_execution_required,
                 single_agent_coverage, structured_acceptance=False, missing_prerequisites=False):
    """Return the minimum workflow justified by explicit task conditions."""
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError('goal must be a non-empty string')
    if (not isinstance(deliverables, list) or not deliverables
            or any(not isinstance(item, str) or not item.strip()
                   for item in deliverables)):
        raise ValueError('deliverables must be a non-empty list of non-empty strings')

    flags = (
        requires_cross_task_production_dependency,
        needs_persistence,
        needs_recovery,
        needs_independent_review,
        parallel_execution_required,
        single_agent_coverage,
        structured_acceptance,
        missing_prerequisites,
    )
    if any(type(flag) is not bool for flag in flags):
        raise ValueError('routing conditions must be booleans')

    if missing_prerequisites:
        return 'blocked'
    if needs_independent_review or parallel_execution_required or not single_agent_coverage:
        return 'collaborative'
    if needs_persistence or needs_recovery or requires_cross_task_production_dependency:
        return 'persistent_solo'
    return 'structured_self_check' if structured_acceptance else 'direct'


def route_from_request(request):
    """Validate the JSON request shape and return its route."""
    if not isinstance(request, dict):
        raise ValueError('request must be a JSON object')
    fields = set(request)
    missing = REQUIRED_FIELDS - fields
    unknown = fields - REQUIRED_FIELDS - OPTIONAL_FIELDS
    if missing or unknown:
        details = []
        if missing:
            details.append('missing fields: ' + ', '.join(sorted(missing)))
        if unknown:
            details.append('unknown fields: ' + ', '.join(sorted(unknown)))
        raise ValueError('; '.join(details))
    return choose_route(**request)


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f'duplicate field: {key}')
        fields[key] = value
    return fields


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--input', default='-',
        help='JSON request file; use - to read UTF-8 JSON from stdin (default).')
    arguments = parser.parse_args(argv)

    try:
        if arguments.input == '-':
            request = json.load(sys.stdin, object_pairs_hook=unique_fields)
        else:
            with open(arguments.input, encoding='utf-8') as stream:
                request = json.load(stream, object_pairs_hook=unique_fields)
        route = route_from_request(request)
    except (OSError, ValueError, RecursionError) as error:
        print(f'Routing failed: {error}', file=sys.stderr)
        return 2

    print(json.dumps({'route': route}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
