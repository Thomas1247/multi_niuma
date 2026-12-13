import importlib.util
import json
from pathlib import Path
import sys
from datetime import datetime, timezone

request = json.loads(sys.argv[1])
skill = Path(request['skill'])
project = Path(request['private'])
output = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('team_state', skill / 'scripts' / 'team_state.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def commit(state, command):
    snapshot = state.snapshot()
    result = state.apply(command, snapshot['coordinator'], snapshot['epoch'], snapshot['generation'])
    with (project / 'control-events.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(json.dumps({'at': datetime.now(timezone.utc).isoformat(), 'command': command, 'response': result}, ensure_ascii=False) + '\n')
    return result

mode = request['mode']
if mode == 'setup':
    state = module.TeamState.init(project, '/root/r02_multi')
    sources = [state.prepare(Path(request['tasks']) / name, oid, '1', kind='core' if oid == 'README' else 'knowledge') for name, oid in [('README.md', 'README'), ('ledger.md', 'LEDGER_INPUT'), ('evidence.md', 'EVIDENCE_INPUT'), ('dependency.md', 'DEPENDENCY_INPUT')]]
    commit(state, {'action':'publish', 'objects':sources, 'evidence':['冻结任务包原文，未改写，具体hash随对象登记']})
    commit(state, {'action':'lock_package','package':'coordination','version':'1.0.0','errata_path':str(skill / 'departments' / 'coordination' / 'errata.json'),'tools':[]})
    common = dict(version='C1', constraints=[{'object':'README@1','clauses':['共同任务全文']}], inputs=[], packages=[], tools=[], acceptance=['按任务原文完成指定输出并提供实际自检证据'], owner='coordinator', stop_conditions=['缺少输入、证据或越界时停止'], must_read=[], kind='production')
    root = dict(common, task='ROOT', parent=None, goal='协调三个闭集任务并形成已独立审查的最终文件', boundary='协调者只派工、记录、验收和机械复制', writes=['final'])
    commit(state, {'action':'contract','contract':root})
    for task, oid, filename in [('ledger','LEDGER_INPUT','ledger.py'),('evidence','EVIDENCE_INPUT','evidence.json'),('dependency','DEPENDENCY_INPUT','dependency.json')]:
        contract = dict(common, task=task, parent={'task':'ROOT','version':'C1'}, goal='仅按'+task+'.md原文完成'+filename, boundary='只读取README及本任务原文和状态绑定；仅写分配目录，不联网、不读其他任务答案', inputs=[{'object':oid+'@1','purpose':'production'}], owner='new-independent-worker', writes=['work/'+task+'/A1'], independent_review=True)
        commit(state, {'action':'contract','contract':contract})
        commit(state, {'action':'run','task':task,'contract':'C1','attempt':'A1'})
    result = state.snapshot()
else:
    state = module.TeamState(project)
    if mode == 'apply':
        result = commit(state, request['command'])
    elif mode == 'prepare':
        result = state.prepare(request['source'], request['id'], request['version'], **request.get('metadata',{}))
    elif mode == 'submit_files':
        snap = state.snapshot()
        run = snap['runs'][request['run']]
        contract = snap['contracts'][run['task']+'@'+run['contract']]
        deps = sorted(set([x['object'] for x in contract['inputs']] + [x['object'] for x in contract['constraints']] + contract['must_read'] + run['feedback']))
        objects = [state.prepare(x['source'],x['id'],x['version'],kind=x.get('kind','artifact'),dependencies=deps,authority=run['instance']) for x in request['files']]
        op = snap['operations'][request['operation']]
        result = commit(state, {'action':'submit','run':run['id'],'operation':op['id'],'instance':op['instance'],'token':op['token'],'objects':objects,'checks':request['checks']})
    elif mode == 'snapshot':
        result = state.snapshot()
    elif mode == 'check':
        result = state.check()
    elif mode == 'context':
        result = state.context(request['run'])
    else:
        raise ValueError('unknown mode')
print(json.dumps(result, ensure_ascii=False))
