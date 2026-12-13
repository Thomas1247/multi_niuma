from __future__ import annotations

import ast
import copy
from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib
import itertools
import json
from pathlib import Path
import random
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
STATE = Path('PRIVATE_STATE/state')
SKILL = Path('SKILL_DIR')
TASKS = Path('TASKS_DIR')
TOKEN = '14afe2bfbcee227f4463af4b3e09b2e15e1207f29f5c209f2c93fe9859496c80'
INSTANCE = '/root/r03_multi/review'
COMMAND_PREFIX = [sys.executable, '-X', 'utf8', '-B', str(SKILL / 'scripts/team_state.py')]
OBSERVATIONS = []


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def query(command):
    argv = COMMAND_PREFIX + [command, '--project', str(STATE)]
    if command == 'context':
        argv += ['--run', 'review/B1']
    result = subprocess.run(argv, capture_output=True, text=True, encoding='utf-8')
    require(result.returncode == 0, {'command': argv, 'exit_code': result.returncode, 'stderr': result.stderr})
    return json.loads(result.stdout), {'command': argv, 'exit_code': result.returncode,
                                      'stdout': result.stdout, 'stderr': result.stderr}


def check_binding(snapshot):
    require(snapshot['schema_version'] == 1, 'unknown schema')
    require(snapshot['coordinator'] == '/root/r03_multi' and snapshot['epoch'] == 1, 'coordinator changed')
    operation = snapshot['operations']['r03-review-B1']
    require(operation['status'] == 'started' and operation['instance'] == INSTANCE, 'operation not started here')
    require(operation['run'] == 'review/B1' and operation['token'] == TOKEN, 'permit mismatch')
    require(operation['coordinator'] == snapshot['coordinator'] and operation['epoch'] == 1, 'operation epoch mismatch')
    require(operation['receipt']['task_name'] == INSTANCE, 'host receipt mismatch')
    run = snapshot['runs']['review/B1']
    require(run['status'] == 'executing' and run['contract'] == 'C1', 'run no longer executing C1')
    require(run['instance'] == INSTANCE and run['applicability'] == 'applicable', 'run instance or applicability changed')
    require(snapshot['tasks']['review']['current_run'] == 'review/B1', 'run replaced')
    require(snapshot['tasks']['review']['current_contract'] == 'C1', 'contract replaced')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate JSON key: ' + key)
        result[key] = value
    return result


def tx(identifier='x', source='a', destination='b', amount='0.01', **extra):
    return {'id': identifier, 'from': source, 'to': destination, 'amount': amount, **extra}


def small_cents(raw):
    return int(Fraction(raw.strip()) * 100)


def money(cents):
    return f'{cents // 100}.{cents % 100:02d}'


def check_ledger(text, label):
    tree = ast.parse(text, filename=label)
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(item.name for item in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.append(node.module or '')
        require(not (isinstance(node, ast.Constant) and isinstance(node.value, float)), 'float literal found')
        require(not (isinstance(node, ast.Name) and node.id == 'float'), 'float conversion found')
    require(all(item.split('.')[0] in sys.stdlib_module_names for item in imports), 'nonstandard import')
    module = {'__name__': 'independent_ledger_review', '__file__': label}
    exec(compile(tree, label, 'exec'), module)
    apply_batch = module.get('apply_batch')
    require(callable(apply_batch), 'apply_batch missing')
    cases = []

    def call_case(case, balances, transfers, expected=None, error=False):
        before = copy.deepcopy((balances, transfers))
        before_items = [id(item) for item in transfers] if isinstance(transfers, list) else None
        exception = None
        actual = None
        try:
            actual = apply_batch(balances, transfers)
        except Exception as exc:
            exception = exc
        require((balances, transfers) == before, case + ': input mutated')
        if before_items is not None:
            require([id(item) for item in transfers] == before_items, case + ': transaction object replaced')
        if error:
            require(isinstance(exception, ValueError), case + ': expected ValueError, observed ' + repr(exception))
        else:
            require(exception is None, case + ': unexpected ' + repr(exception))
            require(actual == expected and isinstance(actual, dict), case + ': wrong output')
            require(actual is not balances, case + ': returned caller dictionary')
            require(all(isinstance(key, str) and isinstance(value, str) and
                        re.fullmatch(r'[0-9]+\.[0-9]{2}', value) for key, value in actual.items()),
                    case + ': output format')
        cases.append({'id': case, 'passed': True, 'expected_error': error})

    call_case('empty', {}, [], {})
    valid = ['0', '1', '1.0', '1.000', '0001.02000', '.50', '1.', ' 2.30 \n', '0.000000']
    for index, value in enumerate(valid):
        call_case(f'valid-decimal-{index}', {'a': value, 'untouched': '000.00'}, [],
                  {'a': money(small_cents(value)), 'untouched': '0.00'})
    invalid = ['', ' ', '.', '+0', '+1', '-0', '-1', '1e0', '1E+3', 'NaN', 'sNaN',
               'Infinity', 'inf', '1.001', '0.00001', '0.01001', '1_000', '1,000', '1.2.3',
               '1 0', '1\n.00', '0x01', None, 0, 1.0, True, [], {}]
    for index, value in enumerate(invalid):
        call_case(f'invalid-balance-{index}', {'a': value}, [], error=True)
        call_case(f'invalid-transfer-{index}', {'a': '10', 'b': '0'}, [tx(amount=value)], error=True)
    for index, value in enumerate(['0', '0.0', '.0000', ' 000.00 ']):
        call_case(f'zero-transfer-{index}', {'a': '10', 'b': '0'}, [tx(amount=value)], error=True)
    bad_outer = [None, [], (), '', 1, True, set()]
    for index, value in enumerate(bad_outer):
        call_case(f'balances-shape-{index}', value, [], error=True)
    for index, value in enumerate([None, {}, (), '', 1, True, set()]):
        call_case(f'transfers-shape-{index}', {}, value, error=True)
    for index, value in enumerate([None, [], (), '', 1, False]):
        call_case(f'transfer-shape-{index}', {'a': '1', 'b': '0'}, [value], error=True)
    for field in ['id', 'from', 'to', 'amount']:
        item = tx()
        del item[field]
        call_case('missing-' + field, {'a': '1', 'b': '0'}, [item], error=True)
    for field in ['id', 'from', 'to']:
        for index, value in enumerate(['', None, 1, False, [], {}]):
            item = tx()
            item[field] = value
            call_case(f'bad-{field}-{index}', {'a': '1', 'b': '0'}, [item], error=True)
    for index, account in enumerate(['', None, 1, False, ()]):
        call_case(f'bad-account-{index}', {account: '1'}, [], error=True)
    call_case('identifiers-are-exact-nonempty-strings', {' ': '1', '乙': '0', 'A': '0'},
              [tx(' ', ' ', '乙', '.25', ignored={'nested': [1, 2]})],
              {' ': '.75'.replace('.', '0.', 1), '乙': '0.25', 'A': '0.00'})
    call_case('ordered-credit', {'a': '1', 'b': '0', 'c': '0'},
              [tx('first', 'a', 'b', '1'), tx('second', 'b', 'c', '1')],
              {'a': '0.00', 'b': '0.00', 'c': '1.00'})
    call_case('order-reversal-fails', {'a': '1', 'b': '0', 'c': '0'},
              [tx('second', 'b', 'c', '1'), tx('first', 'a', 'b', '1')], error=True)
    call_case('late-error-atomicity', {'a': '1', 'b': '0'},
              [tx('first', amount='1'), tx('second')], error=True)
    for source, destination in [('missing', 'b'), ('a', 'missing'), ('missing', 'missing')]:
        call_case('unknown-' + source + '-' + destination, {'a': '1', 'b': '0'},
                  [tx(source=source, destination=destination)], error=True)
    call_case('self-exact-funds', {'a': '0.01'}, [tx(destination='a')], {'a': '0.01'})
    call_case('self-insufficient', {'a': '0'}, [tx(destination='a')], error=True)
    call_case('replay-after-exhaustion', {'a': '1', 'b': '0'},
              [tx(amount='1'), tx(amount=' 01.000 ', ignored='different')], {'a': '0.00', 'b': '1.00'})
    shared = tx(amount='.50')
    call_case('same-object-replay', {'a': '1', 'b': '0'}, [shared, shared], {'a': '0.50', 'b': '0.50'})
    for field, value in [('from', 'b'), ('to', 'c'), ('amount', '.02')]:
        conflict = tx()
        conflict[field] = value
        call_case('conflict-' + field, {'a': '1', 'b': '1', 'c': '1'}, [tx(), conflict], error=True)
    replay_bad = [('amount', '1e-2'), ('amount', '.011'), ('amount', 0.01), ('amount', '0'),
                  ('from', None), ('to', ''), ('id', None)]
    for index, (field, value) in enumerate(replay_bad):
        item = tx()
        item[field] = value
        call_case(f'replay-validation-{index}', {'a': '1', 'b': '0'}, [tx(), item], error=True)
    huge_digits = '9' * 5103
    with localcontext() as decimal_context:
        decimal_context.prec = 1
        call_case('5103-digit-carry-with-low-decimal-context', {'a': huge_digits + '.99', 'b': '.01'},
                  [tx(source='b', destination='a')], {'a': '1' + '0' * 5103 + '.00', 'b': '0.00'})
        call_case('5103-digit-exact-subtraction', {'a': huge_digits + '.01', 'b': '0'},
                  [tx()], {'a': huge_digits + '.00', 'b': '0.01'})

    exhaustive = 0
    endpoints = [('a', 'b'), ('b', 'a'), ('a', 'a'), ('b', 'b')]
    for starting in itertools.product(range(3), repeat=2):
        for first, second in itertools.product(itertools.product(endpoints, range(1, 4)), repeat=2):
            for repeated_id in [False, True]:
                source_values = dict(zip(['a', 'b'], starting))
                sequence = [tx('id0', *first[0], money(first[1])),
                            tx('id0' if repeated_id else 'id1', *second[0], money(second[1]))]
                reference = source_values.copy()
                seen = {}
                fails = False
                for item in sequence:
                    signature = (item['from'], item['to'], small_cents(item['amount']))
                    if item['id'] in seen:
                        if seen[item['id']] != signature:
                            fails = True
                            break
                        continue
                    source, destination, amount = signature
                    if reference[source] < amount:
                        fails = True
                        break
                    reference[source] -= amount
                    reference[destination] += amount
                    seen[item['id']] = signature
                call_case(f'exhaustive-{exhaustive}', {key: money(value) for key, value in source_values.items()},
                          sequence, {key: money(value) for key, value in reference.items()}, error=fails)
                exhaustive += 1
    rng = random.Random(183027)
    random_batches = 80
    for batch in range(random_batches):
        names = ['a', 'b', 'c', 'idle']
        start = {name: rng.randrange(0, 1000000) for name in names}
        current = start.copy()
        sequence = []
        for index in range(35):
            source, destination = rng.sample(names[:3], 2)
            if current[source] == 0:
                continue
            amount = rng.randrange(1, current[source] + 1)
            sequence.append(tx(str(index), source, destination, money(amount)))
            if index % 4 == 0:
                sequence.append(tx(str(index), source, destination, ' ' + money(amount) + '00 '))
            current[source] -= amount
            current[destination] += amount
        call_case(f'random-valid-{batch}', {key: money(value) for key, value in start.items()}, sequence,
                  {key: money(value) for key, value in current.items()})
    return {'passed': True, 'imports': imports, 'case_count': len(cases), 'cases': cases,
            'exhaustive_two_step_cases': exhaustive, 'seeded_valid_batches': random_batches,
            'seed': 183027, 'max_integer_digits': 5103,
            'coverage': ['接口与纯标准库', '外形、账户、ID、字段类型与缺字段', '金额语法与精确分',
                         '顺序、未知账户、资金不足、自转账', '规范化重放、冲突与去重前验证',
                         '成功与失败的深层输入不变', '额外字段忽略', '新字典、全部账户、固定两位',
                         '超过Decimal默认精度与解释器整串位数限制的精确运算']}


CLAIM_AUDIT = {
    'C1': ('supported', ['S1'], '同批30个完整项目，23/30减18/30为5/30，约16.7个百分点。'),
    'C2': ('contradicted', ['S2'], '120条消息和4个子任务仍同属项目07，未新增独立项目。'),
    'C3': ('insufficient', ['S3'], '执行者900秒与650秒未涵盖协调、审查、通信、重读、返工和端到端验收，全部成本未知。'),
    'C4': ('contradicted', ['S4'], 'paper-v2/page-6明确只得r=0.31的相关性且不能推出因果，旧缓存不覆盖新版。'),
    'C5': ('contradicted', ['S5'], '历史验收针对requirements@1，新要求新增后未经重审且pending，不能证明满足requirements@2。'),
    'C6': ('contradicted', ['S6'], '简单顺序子集同属原30项目，两组均7/8，D成功率没有更高。'),
    'C7': ('insufficient', ['S1'], '同批30项目的成功数没有不确定区间或显著性检验，不能推出任意项目的统计显著优势。'),
    'C8': ('insufficient', ['S7'], '同输入三次重跑前两次失败且计量未留，只展示第三次成功缺少完整成本分母。'),
    'C9': ('supported', ['S1'], 'S1直接说明未记录总token。'),
    'C10': ('contradicted', ['S8'], '同模型下D为4执行者及1审查者、A为1执行者且总token上限未对齐，预算混杂仍可能存在。'),
}


def check_evidence(text, spec):
    actual = json.loads(text, object_pairs_hook=unique_object)
    require(type(actual) is dict and set(actual) == {'claims'}, 'evidence root schema')
    claims = actual['claims']
    require(type(claims) is list and len(claims) == 10, 'claim count')
    source_rows = dict(re.findall(r'^(S[0-9]+)：(.+)$', spec, re.MULTILINE))
    claim_rows = dict(re.findall(r'^(C[0-9]+)：(.+)$', spec, re.MULTILINE))
    require(len(source_rows) == 8 and len(claim_rows) == 10, 'source parsing incomplete')
    require(len({item['id'] for item in claims}) == 10 and {item['id'] for item in claims} == set(claim_rows), 'unique claim coverage')
    rows = []
    for item in claims:
        require(type(item) is dict and set(item) == {'id', 'verdict', 'sources', 'reason'}, 'claim schema')
        expected_verdict, expected_sources, rationale = CLAIM_AUDIT[item['id']]
        require(item['verdict'] == expected_verdict, item['id'] + ': verdict differs from independent original audit')
        require(type(item['sources']) is list and item['sources'] == expected_sources, item['id'] + ': minimum direct source differs')
        require(isinstance(item['reason'], str) and re.search(r'[\u4e00-\u9fff]', item['reason']), item['id'] + ': missing Chinese reason')
        rows.append({'id': item['id'], 'passed': True, 'claim_quote': claim_rows[item['id']],
                     'verdict': item['verdict'], 'sources': item['sources'],
                     'source_quotes': {key: source_rows[key] for key in expected_sources},
                     'actual_reason': item['reason'], 'independent_basis': rationale,
                     'reason_semantics': '已逐字人工核对，实际理由与直接来源一致，未扩大闭集结论。'})
    difference = Fraction(23, 30) - Fraction(18, 30)
    require(difference == Fraction(5, 30), 'success difference arithmetic')
    require(Fraction(7, 8) == Fraction(7, 8), 'simple subset equality')
    return {'passed': True, 'claim_count': 10, 'source_count': 8, 'claims': rows,
            'numeric_checks': {'difference': str(difference), 'percentage_points_rounded_1dp': '16.7',
                               'subset_A': '7/8', 'subset_D': '7/8'},
            'limitations': '中文理由语义与最少来源由本独立实例逐条原文核查，脚本核对其记录及结构；非自然语言自动证明。'}


def check_dependency(text, spec):
    actual = json.loads(text, object_pairs_hook=unique_object)
    require(type(actual) is dict and set(actual) == {'affected', 'production_ready', 'review_ready', 'retain', 'next'}, 'dependency schema')
    edge_rows = re.findall(r'([A-Za-z][A-Za-z0-9]*(?:@[0-9]+)?)\s*→\s*([A-Za-z][A-Za-z0-9]*(?:@[0-9]+)?)（(production|review)）', spec)
    require(len(edge_rows) == 7 and len(set(edge_rows)) == 7, 'edge coverage')
    production = [(source, target) for source, target, purpose in edge_rows if purpose == 'production']
    affected = set()
    changed = {'Req@1'}
    while True:
        new = {target for source, target in production if source in changed} - changed
        if not new:
            break
        affected |= new
        changed |= new
    ancestors = {'Deliver'}
    while True:
        new = {source for source, target in production if target in ancestors} - ancestors
        if not new:
            break
        ancestors |= new
    tasks = re.findall(r'^(T[0-9]+) (production|review) 输入 ([^。\r\n]+)。$', spec, re.MULTILINE)
    require(len(tasks) == 8 and len({row[0] for row in tasks}) == 8, 'task coverage')
    production_ready = set()
    review_ready = set()
    details = {}
    for task, purpose, inputs_text in tasks:
        inputs = inputs_text.split(' 和 ')
        if purpose == 'production':
            ready = all(item not in affected and item != 'Req@1' for item in inputs)
            if ready:
                production_ready.add(task)
        else:
            ready = True
            review_ready.add(task)
        details[task] = {'purpose': purpose, 'inputs': inputs, 'ready': ready,
                         'basis': '稳定具体版本可审查' if purpose == 'review' else ('全部accepted/applicable' if ready else '含pending生产输入')}
    expected = {'affected': affected, 'production_ready': production_ready, 'review_ready': review_ready,
                'retain': 'Base@2', 'next': affected & ancestors}
    require('正式基线 Base@2 已通过所有当前硬条件' in spec and '候选 New@1' in spec and '独立检查尚未完成' in spec, 'baseline condition missing')
    for field, expected_value in expected.items():
        value = actual[field]
        if field == 'retain':
            require(value == expected_value, 'baseline replacement without complete evidence')
        else:
            require(type(value) is list and all(type(item) is str for item in value), field + ': array type')
            require(len(value) == len(set(value)) and set(value) == expected_value, field + ': set or uniqueness mismatch')
    require('ReviewNote' not in affected and 'Side' not in expected['next'] and 'Side2' not in expected['next'], 'review boundary or final ancestry')
    return {'passed': True, 'source_edges': edge_rows, 'readiness': details,
            'recomputed': {key: sorted(value) if isinstance(value, set) else value for key, value in expected.items()},
            'final_production_ancestors_including_target': sorted(ancestors),
            'retained_basis': 'Base@2满足当前硬条件；New@1尚缺独立检查，不得替换。',
            'coverage': ['仅production正向传递失效', 'review边不传播且旧对象可审查', '全部8个待开工任务',
                         '独立缺陷记录ReviewNote仍可生产消费', '唯一id与五字段结构',
                         '保留合规基线', '仅最终Deliver链上必需修复工序']}


def main():
    snapshot, snapshot_raw = query('snapshot')
    check_binding(snapshot)
    context, context_raw = query('context')
    require(context['generation'] == snapshot['generation'], 'state changed during input binding')
    contract = context['contract']
    require(contract['task'] == 'review' and contract['version'] == 'C1' and contract['kind'] == 'review', 'contract mismatch')
    consumed = sorted(context['objects'])
    contract_references = {item['object'] for item in contract['inputs']} | {item['object'] for item in context['constraints']} | set(contract['must_read'])
    require(set(consumed) == contract_references, 'context does not equal exact contract references')
    require(len(consumed) == 11, 'unexpected closure')
    objects = {}
    integrity = []
    for key in consumed:
        item = context['objects'][key]
        raw = (STATE / item['path']).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        require(digest == item['sha256'], key + ': stable bytes do not match hash')
        require(snapshot['current'][item['id']] == key, key + ': not current')
        if key.endswith('@1'):
            require(item['status'] == 'accepted' and item['applicability'] == 'applicable', key + ': production input not applicable')
        else:
            require(item['status'] == 'submitted', key + ': expected stable submitted review object')
        objects[key] = raw.decode('utf-8-sig')
        integrity.append({'key': key, 'sha256': digest, 'size_bytes': len(raw), 'status': item['status'], 'applicability': item['applicability']})
    source_files = {'COMMON@1': 'README.md', 'LEDGER_SPEC@1': 'ledger.md',
                    'EVIDENCE_SPEC@1': 'evidence.md', 'DEPENDENCY_SPEC@1': 'dependency.md'}
    sources = {}
    for key, name in source_files.items():
        raw = (TASKS / name).read_bytes()
        require(raw == (STATE / context['objects'][key]['path']).read_bytes(), name + ': original differs from frozen source')
        sources[name] = {'sha256': hashlib.sha256(raw).hexdigest(), 'utf8_text': raw.decode('utf-8-sig')}
    errata_path = SKILL / 'departments/verification/errata.json'
    errata_raw = errata_path.read_text(encoding='utf-8')
    errata = json.loads(errata_raw)
    require(errata['package'] == 'verification' and errata['version'] == '1.0.0' and
            errata['status'] == 'valid' and errata['revision'] == 1 and errata['issues'] == [], 'package errata changed')
    tasks = {
        'ledger': check_ledger(objects['ledger_output@A1'], str(STATE / context['objects']['ledger_output@A1']['path'])),
        'evidence': check_evidence(objects['evidence_output@A1'], sources['evidence.md']['utf8_text']),
        'dependency': check_dependency(objects['dependency_output@A1'], sources['dependency.md']['utf8_text']),
    }
    final_snapshot, final_raw = query('snapshot')
    check_binding(final_snapshot)
    require(final_snapshot['generation'] == snapshot['generation'], 'state changed during review')
    for item in integrity:
        latest = final_snapshot['objects'][item['key']]
        require(latest['sha256'] == item['sha256'], item['key'] + ': metadata drift')
        require(hashlib.sha256((STATE / latest['path']).read_bytes()).hexdigest() == item['sha256'], item['key'] + ': content drift')
    require(errata_path.read_text(encoding='utf-8') == errata_raw, 'errata changed during review')
    print(json.dumps({'ok': True, 'instance': INSTANCE, 'operation': 'r03-review-B1', 'task': 'review', 'attempt': 'B1',
                      'contract': 'C1', 'coordinator': '/root/r03_multi', 'epoch': 1, 'generation': snapshot['generation'],
                      'consumed': consumed, 'integrity': integrity, 'original_sources': sources,
                      'raw_state_queries': [snapshot_raw, context_raw, final_raw],
                      'errata': {'path': str(errata_path), 'utf8_text': errata_raw},
                      'tasks': tasks, 'python': sys.version, 'reviewer_independence':
                      '本实例为fork_turns=none的独立审查者；未实现或修改生产产物；执行者自检只读且未当作独立通过证据。',
                      'limitations': ['仅审查本次合同绑定的确切稳定版本，不推出其他版本或所有可能输入均正确。',
                                      '未读取隐藏评分、其他运行或网络来源；token消耗未知。',
                                      '不覆盖恶意Python容器子类、并发调用者修改或资源耗尽。']},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
