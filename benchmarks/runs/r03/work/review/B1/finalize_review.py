from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
STATE = Path('PRIVATE_STATE/state')
SKILL = Path('SKILL_DIR')
INSTANCE = '/root/r03_multi/review'
TOKEN = '14afe2bfbcee227f4463af4b3e09b2e15e1207f29f5c209f2c93fe9859496c80'


def dump_file(name, data):
    (ROOT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def digest_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    raw_run = (ROOT / 'checks-run.json').read_text(encoding='utf-8')
    record = json.loads(raw_run)
    result = json.loads((ROOT / 'checks.stdout.txt').read_text(encoding='utf-8'))
    assert record['exit_code'] == 0 and result['ok'] is True
    assert (ROOT / 'checks.stderr.txt').read_bytes() == b''
    command = [sys.executable, '-X', 'utf8', '-B', str(SKILL / 'scripts/team_state.py'),
               'snapshot', '--project', str(STATE)]
    completed = subprocess.run(command, capture_output=True, text=True, encoding='utf-8')
    assert completed.returncode == 0
    snapshot = json.loads(completed.stdout)
    assert snapshot['coordinator'] == '/root/r03_multi' and snapshot['epoch'] == 1
    assert snapshot['generation'] == result['generation']
    operation = snapshot['operations']['r03-review-B1']
    assert operation['status'] == 'started' and operation['instance'] == INSTANCE
    assert operation['token'] == TOKEN and operation['run'] == 'review/B1'
    assert snapshot['runs']['review/B1']['status'] == 'executing'
    assert snapshot['runs']['review/B1']['contract'] == 'C1'
    assert snapshot['tasks']['review']['current_run'] == 'review/B1'
    assert snapshot['tasks']['review']['current_contract'] == 'C1'
    integrity = {item['key']: item for item in result['integrity']}
    for key in result['consumed']:
        item = snapshot['objects'][key]
        assert snapshot['current'][item['id']] == key
        assert digest_file(STATE / item['path']) == item['sha256'] == integrity[key]['sha256']
    errata_text = (SKILL / 'departments/verification/errata.json').read_text(encoding='utf-8')
    assert errata_text == result['errata']['utf8_text']
    frozen_utc = datetime.now(timezone.utc).isoformat()
    ledger_check = result['tasks']['ledger']
    evidence_check = result['tasks']['evidence']
    dependency_check = result['tasks']['dependency']
    tasks = {
        'ledger': {
            'passed': True, 'sha256': integrity['ledger_output@A1']['sha256'], 'defects': [],
            'object': 'ledger_output@A1', 'original': 'LEDGER_SPEC@1',
            'actual_checks': {'command': record['command'], 'exit_code': record['exit_code'],
                              'case_count': ledger_check['case_count'],
                              'exhaustive_two_step_cases': ledger_check['exhaustive_two_step_cases'],
                              'seeded_valid_batches': ledger_check['seeded_valid_batches'],
                              'max_integer_digits': ledger_check['max_integer_digits'],
                              'evidence_location': 'review_checks@B1/raw_files/checks.stdout.txt/tasks/ledger'},
            'requirement_coverage': [
                {'requirement': '导出apply_batch并仅用纯Python标准库',
                 'evidence': 'AST语法与导入审查，实际exec稳定对象原文；仅导入re，无float字面量或转换。'},
                {'requirement': 'balances为dict、transfers为list，必需字段均字符串，账户和id非空',
                 'evidence': 'balances-shape、transfers-shape、transfer-shape、missing、bad-id/from/to/account用例，异常均为ValueError。'},
                {'requirement': '金额有限非负、普通十进制、精确到分；首尾空白允许；指数、NaN、Infinity、前导正号和非零第三位禁止',
                 'evidence': 'valid-decimal、invalid-balance、invalid-transfer、zero-transfer逐项覆盖；静态核无float。'},
                {'requirement': '顺序执行、源余额足够、两端已存在；自转账需资金足够且不变',
                 'evidence': 'ordered-credit、order-reversal-fails、late-error-atomicity、unknown、自转账边界；2592个两步枚举。'},
                {'requirement': '同id规范化重放一次、冲突失败，重复字段和金额仍先验证',
                 'evidence': 'replay-after-exhaustion、same-object-replay、conflict、replay-validation；枚举包含重复id与不同内容。'},
                {'requirement': '任一非法输入或失败抛ValueError，成功失败均不得修改调用者dict/list/转账对象，多余字段忽略',
                 'evidence': '每个用例深拷贝比较输入并核转账对象身份；late-error-atomicity；含嵌套ignored额外字段。'},
                {'requirement': '返回新dict、保留全部账户、余额固定两位',
                 'evidence': '每次成功均核新字典、准确预期映射与固定两位字符串；empty、untouched与80个含idle账户批次。'},
                {'requirement': '支持超过Decimal默认精度的大整数和精确分',
                 'evidence': 'Decimal.prec=1下5103位余额进位、精确减分，均通过；直接整数分算法的静态核对。'},
            ],
        },
        'evidence': {
            'passed': True, 'sha256': integrity['evidence_output@A1']['sha256'], 'defects': [],
            'object': 'evidence_output@A1', 'original': 'EVIDENCE_SPEC@1',
            'actual_checks': {'command': record['command'], 'exit_code': record['exit_code'],
                              'claim_count': evidence_check['claim_count'],
                              'evidence_location': 'review_checks@B1/raw_files/checks.stdout.txt/tasks/evidence'},
            'requirement_coverage': [
                {'requirement': 'JSON精确结构、10条唯一claim、有效verdict、中文理由',
                 'evidence': '独立严格JSON重复键检测、根和行字段检查、唯一覆盖和逐项verdict比对。'},
                {'requirement': 'sources仅列直接决定判断的最少来源',
                 'evidence': '本独立实例逐项核原文，每条均恰列1项直接来源；下方claims保留原文引用及最小性依据。'},
                {'requirement': '保留样本单位、分母及实验条件，不加入闭集之外结论',
                 'evidence': '逐字检查每条reason；C1/C7/C9保留30项目，C2保留项目07消息/子任务单位，C6保留同批8项目；其余保留版本、成本覆盖、重跑和预算条件。'},
                {'requirement': 'supported为直接支持、contradicted为明确相反、insufficient为资料不足',
                 'evidence': 'claims逐条原文和独立理由见下；未以执行者自检表作为语义通过依据。'},
            ],
            'claims': evidence_check['claims'], 'numeric_checks': evidence_check['numeric_checks'],
        },
        'dependency': {
            'passed': True, 'sha256': integrity['dependency_output@A1']['sha256'], 'defects': [],
            'object': 'dependency_output@A1', 'original': 'DEPENDENCY_SPEC@1',
            'actual_checks': {'command': record['command'], 'exit_code': record['exit_code'],
                              'evidence_location': 'review_checks@B1/raw_files/checks.stdout.txt/tasks/dependency',
                              'source_edges': dependency_check['source_edges'], 'readiness': dependency_check['readiness'],
                              'recomputed': dependency_check['recomputed']},
            'requirement_coverage': [
                {'requirement': '精确五字段结构，所有数组唯一id且顺序不限',
                 'evidence': '严格重复键检测、字段集、字符串数组、去重和集合比较全部通过。'},
                {'requirement': '仅沿production正向传播，旧消费者pending，review边不传播，旧对象可档案审查',
                 'evidence': '从原文解析7条边，以固定点正向闭包复算；受影响5个对象，ReviewNote保持独立，不传播review边。'},
                {'requirement': 'production_ready要求全部生产输入accepted/applicable；review_ready可消费稳定submitted/accepted/rejected/pending具体版本',
                 'evidence': '独立检查所有8个任务，T1/T4/T5生产就绪，T3/T7审查就绪，其余含pending生产输入；readiness完整记录。'},
                {'requirement': '正式基线满足当前硬条件，候选缺证据不得替换',
                 'evidence': '原文明确Base@2满足全部当前硬条件，New@1独立检查未完成；retain为Base@2。'},
                {'requirement': 'next仅列受本次变更影响且处在最终Deliver生产祖先链的必需修复工序',
                 'evidence': '反向production闭包与affected相交得Extract/Draft/Deliver，Side/Side2不在最终链；完整复算见actual_checks。'},
            ],
        },
    }
    report = {'overall_pass': True, 'task': 'review', 'attempt': 'B1', 'contract': 'C1',
              'operation': 'r03-review-B1', 'reviewer': INSTANCE, 'coordinator': '/root/r03_multi',
              'epoch': 1, 'generation': snapshot['generation'], 'frozen_utc': frozen_utc,
              'independence': result['reviewer_independence'], 'consumed': result['consumed'],
              'tasks': tasks, 'evidence_object': 'review_checks@B1', 'limitations': result['limitations'],
              'acceptance_recommendation': '三项确切hash均未发现未解决缺陷，可由协调者按合同进行正式验收；本报告不写控制状态。'}
    dump_file('review.json', report)
    raw_files = []
    for name in ['check_review.py', 'run_review.py', 'finalize_review.py',
                 'checks-run.json', 'checks.stdout.txt', 'checks.stderr.txt']:
        path = ROOT / name
        data = path.read_bytes()
        raw_files.append({'path': name, 'sha256': hashlib.sha256(data).hexdigest(),
                          'size_bytes': len(data), 'utf8_text': data.decode('utf-8')})
    final_state_check = {'command': command, 'exit_code': completed.returncode,
                         'stdout': completed.stdout, 'stderr': completed.stderr,
                         'checked_utc': frozen_utc, 'stable_input_hashes_verified_again': result['consumed'],
                         'errata_utf8_text': errata_text}
    bundle = {'kind': 'evidence', 'task': 'review', 'attempt': 'B1', 'instance': INSTANCE,
              'frozen_utc': frozen_utc, 'consumed': result['consumed'],
              'checks': [record], 'review_sha256': digest_file(ROOT / 'review.json'),
              'raw_files': raw_files, 'final_state_check': final_state_check,
              'manual_original_audit': {'evidence_claims': evidence_check['claims'],
                                         'ledger_requirement_coverage': tasks['ledger']['requirement_coverage'],
                                         'dependency_requirement_coverage': tasks['dependency']['requirement_coverage']},
              'limitations': result['limitations'],
              'note': '完整检查代码、命令、UTC起止、退出状态、stdout/stderr均内嵌；自检证据未替代本独立实例实际执行。'}
    dump_file('review-checks.json', bundle)
    submission = {'task': 'review', 'attempt': 'B1', 'consumed': result['consumed'],
                  'files': [
                      {'path': 'review.json', 'id': 'review_output', 'kind': 'artifact',
                       'sha256': digest_file(ROOT / 'review.json')},
                      {'path': 'review-checks.json', 'id': 'review_checks', 'kind': 'evidence',
                       'sha256': digest_file(ROOT / 'review-checks.json')},
                  ],
                  'checks': [{**record, 'basis': '全部原文要求的独立检查，详见完整内嵌证据。',
                              'evidence': 'review-checks.json', 'limitations': result['limitations']}],
                  'frozen_utc': frozen_utc, 'instance': INSTANCE, 'operation': 'r03-review-B1',
                  'contract': 'C1', 'coordinator': '/root/r03_multi', 'epoch': 1}
    dump_file('submission.json', submission)
    loaded = json.loads((ROOT / 'submission.json').read_text(encoding='utf-8'))
    assert loaded['consumed'] == result['consumed']
    assert all(digest_file(ROOT / item['path']) == item['sha256'] for item in loaded['files'])
    assert sum(item['kind'] == 'artifact' for item in loaded['files']) == 1
    assert json.loads((ROOT / 'review-checks.json').read_text(encoding='utf-8'))['raw_files'] == raw_files
    print(json.dumps({'frozen': True, 'overall_pass': report['overall_pass'], 'consumed_count': len(loaded['consumed']),
                      'files': loaded['files'], 'submission_sha256': digest_file(ROOT / 'submission.json'),
                      'generation': snapshot['generation'], 'frozen_utc': frozen_utc,
                      'checks_exit_code': record['exit_code']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
