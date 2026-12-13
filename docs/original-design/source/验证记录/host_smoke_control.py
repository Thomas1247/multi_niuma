"""配合真实宿主工具调用的本地验证；本脚本不创建或通信代理。"""
import importlib.util
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent / 'host-smoke'
SKILL = Path(__file__).resolve().parents[1] / 'skills/shared-state-collaboration'
spec = importlib.util.spec_from_file_location('team_state', SKILL / 'scripts/team_state.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def save(name, value):
    (BASE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def apply(state, action, **values):
    current = state.snapshot()
    return state.apply(dict(action=action, **values), current['coordinator'],
                       current['epoch'], current['generation'])


def main():
    stage = sys.argv[1]
    if stage == 'init':
        BASE.mkdir(exist_ok=True)
        state = module.TeamState.init(BASE / 'project', '/root')
        source = BASE / 'source.txt'
        source.write_text('一次本地样例通过工具校验；未做跨任务对照；全部token消耗未知。', encoding='utf-8')
        obj = state.prepare(source, 'E', '1')
        apply(state, 'publish', objects=[obj], evidence=['本次真实宿主验证给定材料'])
        apply(state, 'contract', contract=dict(
            task='H', version='C1', parent=None, constraints=[],
            goal='基于E@1写80字以内中文结论，正文另附任务与操作身份',
            boundary='只写project/result.txt，不扩展事实、不联网',
            inputs=[{'object': 'E@1', 'purpose': 'production'}],
            packages=[], tools=['read', 'write'], writes=['result.txt'],
            acceptance=['保留未做对照和token未知', '不宣称提效'],
            owner='host-smoke-worker', stop_conditions=['未确认START或材料不足则等待'],
            must_read=['E@1'], kind='production'))
        run = apply(state, 'run', task='H', contract='C1', attempt='A1')['result']['run']
        dispatch = apply(state, 'dispatch', run=run, operation='host-smoke-op',
                         capacity=1, granted_tools=['read', 'write'], config={'test': 'real-host'})
        save('dispatch.json', dispatch)
        state.export()
        print(json.dumps({'project': str(state.project), 'run': run, 'dispatch': dispatch}, ensure_ascii=False))
        return
    state = module.TeamState(BASE / 'project')
    if stage == 'bind':
        instance = sys.argv[2]
        assert not (state.project / 'result.txt').exists(), '绑定前产生了产物'
        receipt = {'tool': 'collaboration__spawn_agent', 'task_name': instance,
                   'observation': '真实工具返回；初始执行者只读待命，尚无result.txt'}
        apply(state, 'bind', operation='host-smoke-op', instance=instance, receipt=receipt)
        permit = apply(state, 'activate', operation='host-smoke-op')['result']
        save('host-receipt.json', receipt)
        save('permit.json', permit)
        print(json.dumps(permit, ensure_ascii=False))
    elif stage == 'ack':
        permit = json.loads((BASE / 'permit.json').read_text(encoding='utf-8'))
        assert not (state.project / 'result.txt').exists(), 'START确认前产生了产物'
        result = apply(state, 'start_ack', operation='host-smoke-op',
                       instance=permit['instance'], token=permit['token'])
        save('start-confirmation.json', result)
        print(json.dumps(result, ensure_ascii=False))
    elif stage == 'finish':
        permit = json.loads((BASE / 'permit.json').read_text(encoding='utf-8'))
        output = state.project / 'result.txt'
        text = output.read_text(encoding='utf-8')
        assert 'H/A1' in text and 'host-smoke-op' in text
        assert '未做' in text and '未知' in text
        obj = state.prepare(output, 'result', '1', kind='artifact', dependencies=['E@1'])
        apply(state, 'submit', run='H/A1', operation='host-smoke-op',
              instance=permit['instance'], token=permit['token'], objects=[obj],
              checks=['执行者真实交付；主协调者读取result.txt核身份、来源条件与限制'])
        proof = BASE / 'inspection.txt'
        proof.write_text('主协调者实际读取正文：保留未做跨任务对照及token未知；未宣称提效。\n' + text, encoding='utf-8')
        evidence = state.prepare(proof, 'inspection', '1')
        apply(state, 'publish', objects=[evidence], evidence=['实际文件检查'])
        accepted = apply(state, 'accept', run='H/A1', objects=['result@1'], reviewer='/root',
                         checks=[{'condition': value, 'passed': True, 'evidence': ['inspection@1']}
                                 for value in ['保留未做对照和token未知', '不宣称提效']],
                         limitations=['单次小样例，未执行效果对照实验'], integrate=True)
        checked = state.check()
        assert checked['ok'], checked
        state.export()
        save('result.json', {'accepted': accepted, 'check': checked, 'text': text,
                             'host_mode': '真实原生子代理；非故障恢复或效率实验'})
        print(json.dumps(checked, ensure_ascii=False))
    else:
        raise ValueError('仅支持init/bind/ack/finish')


if __name__ == '__main__':
    main()
