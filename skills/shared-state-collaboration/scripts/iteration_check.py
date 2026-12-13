"""只读核查迭代比较的版本、证据与选择前提；不判断文字主张的真假。"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from team_state import TeamState


class ReportError(ValueError):
    """比较记录不满足明确的结构、依据或选择条件。"""


def require(condition, message):
    if not condition:
        raise ReportError(message)


def strings(value, label, *, nonempty=True):
    require(isinstance(value, list) and (bool(value) or not nonempty), f'{label}须为数组')
    require(all(isinstance(item, str) and item.strip() for item in value), f'{label}含空值或非字符串')
    require(len(value) == len(set(value)), f'{label}含重复项')
    return value


def accepted_object(state, snapshot, key, seen=None):
    require(isinstance(key, str) and key in snapshot['objects'], f'稳定对象不存在：{key}')
    obj = snapshot['objects'][key]
    require(obj['status'] == 'accepted', f'对象未验收：{key}')
    require(obj['applicability'] == 'applicable' and snapshot['current'].get(obj['id']) == key,
            f'对象已被替代或待重判：{key}')
    require(state._integrity(obj) is None, f'对象完整性失败：{key}')
    seen = set() if seen is None else seen
    if key not in seen:
        seen.add(key)
        historical = set(obj.get('review_dependencies', []))
        for dependency in (set(obj['dependencies']) - historical) | set(obj['must_read']):
            accepted_object(state, snapshot, dependency, seen)
    return obj


def evaluated_side(state, snapshot, report, side):
    value = report[side]
    require(isinstance(value, dict), f'{side}须为对象')
    rid = value['run']
    require(rid in snapshot['runs'], f'{side}轮次不存在：{rid}')
    run = snapshot['runs'][rid]
    require(run['task'] == report['task'] and run['contract'] == report['contract'],
            f'{side}不属于所比较的同一任务与合同')
    require(run['status'] == 'accepted' and run['applicability'] == 'applicable',
            f'{side}轮次未验收或待重判')
    keys = strings(value['objects'], f'{side}.objects')
    require(set(keys) == set(run['outputs']), f'{side}须包含该轮完整产物，不能省略不利结果')
    objects = {}
    for key in keys:
        obj = accepted_object(state, snapshot, key)
        require(obj.get('run') == rid, f'{side}产物与轮次未绑定：{key}')
        objects[key] = obj
    return objects


def observation(state, snapshot, value, targets, label):
    require(isinstance(value, dict), f'{label}须为对象')
    outcome = value['outcome']
    require(outcome in {'pass', 'fail', 'unknown'}, f'{label}.outcome不受支持')
    evidence = strings(value.get('evidence'), f'{label}.evidence', nonempty=outcome != 'unknown')
    bound = set()
    for key in evidence:
        require(key not in targets, f'{label}不能用被评产物自身充当观察证据')
        obj = accepted_object(state, snapshot, key)
        require(obj.get('claim_type') == 'fact', f'{label}不能仅用假设、提案或决定充当观察证据')
        dependencies = set(obj['dependencies']) | set(obj.get('review_dependencies', []))
        require(bool(dependencies & set(targets)), f'{label}证据未绑定本侧被评版本：{key}')
        bound.update(dependencies)
    if evidence:
        require(set(targets) <= bound, f'{label}证据未覆盖本侧全部被评产物')
    return outcome


def current_selection(state, snapshot, report, rubric):
    selection_id = rubric.get('selection_id')
    require(isinstance(selection_id, str) and selection_id.strip()
            and not any(char in selection_id for char in '/@\\'),
            'rubric须冻结正式选择对象selection_id')
    key = report['selection']
    obj = accepted_object(state, snapshot, key)
    require(obj['kind'] == 'decision' and obj['id'] == selection_id,
            'selection不是冻结ID对应的当前正式选择决定')
    value = json.loads(state._path(obj['path']).read_text(encoding='utf-8'))
    require(isinstance(value, dict) and value.get('task') == report['task']
            and value.get('contract') == report['contract'] and value.get('rubric') == report['rubric'],
            '正式选择的任务、合同或rubric与比较记录不符')
    selected_objects = strings(value.get('selected_objects'), 'selection.selected_objects')
    require(value.get('selected_run') == report['baseline']['run']
            and set(selected_objects) == set(report['baseline']['objects']),
            'baseline必须精确等于当前正式选择，不能改用较差历史轮次')
    dependencies = set(obj['dependencies']) - set(obj.get('review_dependencies', []))
    require({report['rubric'], *selected_objects} <= dependencies,
            '正式选择缺少rubric或完整已选产物的生产依赖')
    return key


def improvement_supported(criteria, checks, rubric):
    for criterion in criteria:
        if criterion['required']:
            require(checks[criterion['id']]['candidate']['outcome'] == 'pass',
                    f'候选尚未满足硬条件：{criterion["id"]}')
    comparisons = {key: value['comparison'] for key, value in checks.items()}
    if rubric['selection_rule'] == 'pareto':
        require(all(value in {'same', 'better'} for value in comparisons.values()),
                'Pareto选择存在退化或未知比较，不能晋升')
        require('better' in comparisons.values(), '未证明任何改进，不能以最新版本代替最佳版本')
        return
    for key in rubric['priority']:
        result = comparisons[key]
        if result == 'same':
            continue
        require(result == 'better', '词典序首个非相同比较不是已证实改进')
        return
    raise ReportError('全部比较相同，未证明可晋升的改进')


def _validate(state, snapshot, report):
    require(isinstance(report, dict), '比较记录须为JSON对象')
    require(type(report.get('schema_version')) is int and report['schema_version'] == 1,
            '不支持的比较记录schema_version')
    require(isinstance(report.get('task'), str) and isinstance(report.get('contract'), str),
            '必须明确任务及不可变合同版本')
    task = snapshot['tasks'].get(report['task'])
    require(task is not None and task['current_contract'] == report['contract'], '任务合同不存在或已被替代')
    contract = snapshot['contracts'][f'{report["task"]}@{report["contract"]}']
    rubric_key = report['rubric']
    rubric_obj = accepted_object(state, snapshot, rubric_key)
    require(rubric_key in state._closure(snapshot, state._references(contract)),
            '比较标准未在冻结合同的显式必读/消费闭包中采用')
    rubric = json.loads(state._path(rubric_obj['path']).read_text(encoding='utf-8'))
    require(isinstance(rubric, dict) and isinstance(rubric.get('criteria'), list) and rubric['criteria'],
            'rubric缺少criteria')
    criteria = rubric['criteria']
    ids, hard_conditions = [], []
    for criterion in criteria:
        require(isinstance(criterion, dict) and isinstance(criterion.get('id'), str)
                and criterion['id'].strip(), '标准条目缺少明确id')
        require(isinstance(criterion.get('condition'), str) and criterion['condition'].strip()
                and type(criterion.get('required')) is bool, '标准条目缺少条件或required布尔值')
        ids.append(criterion['id'])
        if criterion['required']:
            hard_conditions.append(criterion['condition'])
    require(len(ids) == len(set(ids)), 'rubric标准ID重复')
    require(len(hard_conditions) == len(set(hard_conditions))
            and set(hard_conditions) == set(contract['acceptance']),
            'rubric硬条件必须完整对应合同验收，不能删除或增加硬要求')
    require(rubric.get('selection_rule') in {'pareto', 'lexicographic'}, 'rubric须明确采用Pareto或词典序')
    if rubric['selection_rule'] == 'lexicographic':
        require(set(strings(rubric.get('priority'), 'rubric.priority')) == set(ids),
                '词典序priority须为全部标准ID的明确全排列')

    sides = {name: evaluated_side(state, snapshot, report, name) for name in ('baseline', 'candidate')}
    require(report['baseline']['run'] != report['candidate']['run'], '基线与候选必须是不同执行轮次')
    require({obj['id'] for obj in sides['baseline'].values()}.isdisjoint(
            {obj['id'] for obj in sides['candidate'].values()}),
            '候选须用独立对象ID，不能提交时覆盖已验收基线')
    selection_key = current_selection(state, snapshot, report, rubric)
    for package_ref in contract['packages']:
        package = snapshot['packages'].get(package_ref['id'])
        require(package is not None and package['version'] == package_ref['version'], '合同部门包未锁定或版本改变')
        status = state._package_status(package)
        require(status == package['observed'] and status['status'] == 'valid', '包勘误未核查或当前不适用')

    require(isinstance(report.get('checks'), list), 'checks须为数组')
    checks = {}
    for check in report['checks']:
        require(isinstance(check, dict) and check.get('id') in ids, '检查条目不属于冻结标准')
        key = check['id']
        require(key not in checks, f'检查条目重复：{key}')
        require(isinstance(check.get('rationale'), str) and check['rationale'].strip(), f'检查缺少简短依据：{key}')
        baseline = observation(state, snapshot, check['baseline'], sides['baseline'], f'{key}.baseline')
        candidate = observation(state, snapshot, check['candidate'], sides['candidate'], f'{key}.candidate')
        comparison = check.get('comparison')
        require(comparison in {'better', 'same', 'worse', 'unknown'}, f'比较结果不受支持：{key}')
        if 'unknown' in {baseline, candidate}:
            require(comparison == 'unknown', f'未证实的检查不能给出确定比较：{key}')
        elif baseline == 'pass' and candidate == 'fail':
            require(comparison == 'worse', f'候选从通过变失败，不能隐藏退化：{key}')
        elif baseline == 'fail' and candidate == 'pass':
            require(comparison == 'better', f'从失败变通过的比较记录不一致：{key}')
        checks[key] = check
    require(set(checks) == set(ids), 'checks必须逐项覆盖冻结标准')
    require(all(checks[c['id']]['baseline']['outcome'] == 'pass' for c in criteria if c['required']),
            '基线被新证据推翻或硬要求未知；先撤回适用性并转故障修正，不能作为健康基线保留')

    decision, selected = report.get('decision'), report.get('selected')
    require(decision in {'promote', 'retain', 'continue', 'blocked', 'complete'}, '决定类型不受支持')
    require(selected in {'baseline', 'candidate'}, 'selected须明确基线或候选')
    require(isinstance(report.get('reason'), str) and report['reason'].strip(), '决定缺少依据')
    require(type(report.get('budget_exhausted', False)) is bool, 'budget_exhausted须为布尔值')
    if decision in {'retain', 'continue', 'blocked'}:
        require(selected == 'baseline', '保留、继续或阻塞时须保持已验收基线')
    if decision == 'promote':
        require(selected == 'candidate', '晋升必须明确选择候选')
    if decision == 'promote' or (decision == 'complete' and selected == 'candidate'):
        improvement_supported(criteria, checks, rubric)
    if decision == 'complete':
        require(all(checks[c['id']][selected]['outcome'] == 'pass' for c in criteria if c['required']),
                '所选产物尚未满足全部硬要求，当前最好不等于完成')
    if decision == 'continue':
        require(not report.get('budget_exhausted', False), '已有预算已耗尽，不能继续追加迭代')
        next_step = report.get('next_step')
        require(isinstance(next_step, dict) and all(isinstance(next_step.get(field), str)
                and next_step[field].strip() for field in ('hypothesis', 'evidence_plan', 'expected_observation')),
                '继续须给可判别假设、证据计划与预期观察，不能只要求再改一遍')
    return {'decision': decision, 'selected': selected, 'selected_objects': sorted(sides[selected]),
            'rubric': rubric_key, 'selection': selection_key,
            'limitations': ['仅核结构、版本、证据绑定和选择前提；不证明检查陈述真实或评分标准已获用户授权。',
                            '校验不提交决定、不发布正式产物、不替代最终整体集成验收。']}


def validate_report(state: TeamState, report: dict) -> dict:
    generation = None
    try:
        with closing(state._connect()) as connection:
            snapshot = state._load(connection)
            generation = snapshot['generation']
            state._compatible(snapshot, connection)
        result = _validate(state, snapshot, report)
        return dict(ok=True, validated_generation=generation, issues=[], **result)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, sqlite3.Error) as exc:
        return {'ok': False, 'validated_generation': generation, 'issues': [str(exc)]}


def main(argv=None):
    parser = argparse.ArgumentParser(description='只读检查迭代候选比较；不自动晋升或修改项目状态')
    parser.add_argument('--project', required=True)
    parser.add_argument('--report-file', required=True)
    args = parser.parse_args(argv)
    try:
        from team_state import TeamState
        state = TeamState(args.project)
        report = json.loads(Path(args.report_file).read_text(encoding='utf-8'))
        result = validate_report(state, report)
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        result = {'ok': False, 'validated_generation': None, 'issues': [str(exc)]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
