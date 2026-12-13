# ledger/A1 自检记录

- 操作：`op-ledger-A1`；实例：`/root/r02_multi/ledger_a1`；协调者：`/root/r02_multi`；epoch：`1`。
- 合同：`ledger@C1`；绑定：`ledger/A1`；输入版本：`README@1`、`LEDGER_INPUT@1`。
- 唯一写入目录：`OUTPUT_DIR\work\ledger\A1`。
- `tasks/README.md` SHA-256：`0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983`。
- `tasks/ledger.md` SHA-256：`3eeda730dd1cbefc65638dd4833bf57d1706a6b45e76185c8e50a367f152a1de`。
- 私有入口 `project.json` SHA-256：`7c5864722575a55804094fbfe6654c6ea978519938eb8f3ff918aa571a7be5bf`。
- 已将上述任务文件 hash 与权威 SQLite 输入对象记录逐项核对；只读连接使用 `mode=ro`。

## 实际自检命令

PowerShell 中执行，脚本直接保存在本记录中，无额外测试文件：

```powershell
python -B -c "from pathlib import Path; p=Path('OUTPUT_DIR/work/ledger/A1/checks.md'); code=p.read_text(encoding='utf-8').split(chr(96)*3+'python'+chr(10),1)[1].split(chr(96)*3,1)[0]; exec(compile(code,str(p),'exec'),{'__name__':'__main__','__file__':str(p)})"
```

## 自检脚本

```python
from copy import deepcopy
from decimal import Decimal, localcontext
import hashlib
import importlib.util
from pathlib import Path
import random
import sys

assert sys.dont_write_bytecode
root = Path(__file__).parent
spec = importlib.util.spec_from_file_location('ledger_under_test', root / 'ledger.py')
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)
count = 0

def check(balances, transfers, expected=None, invalid=False):
    global count
    original_balances = deepcopy(balances)
    original_transfers = deepcopy(transfers)
    try:
        result = ledger.apply_batch(balances, transfers)
    except ValueError:
        assert invalid, (balances, transfers)
    else:
        assert not invalid, (balances, transfers, result)
        assert result == expected, (result, expected)
        assert result is not balances
        assert all(isinstance(k, str) and isinstance(v, str) for k, v in result.items())
    finally:
        assert balances == original_balances
        assert transfers == original_transfers
    count += 1

def transfer(ident='x', source='a', target='b', amount='1', **extras):
    return {'id': ident, 'from': source, 'to': target, 'amount': amount, **extras}

check({}, [], {})
check({'a': '0', 'b': ' 1.000 ', 'c': '.10'}, [],
      {'a': '0.00', 'b': '1.00', 'c': '0.10'})
check({'a': '2', 'b': '1', 'c': '0'},
      [transfer('x', amount='2'), transfer('y', 'b', 'a', '3')],
      {'a': '3.00', 'b': '0.00', 'c': '0.00'})
check({'a': '1', 'b': '0'}, [transfer(), transfer(amount=' 1.000 ')],
      {'a': '0.00', 'b': '1.00'})
check({'a': '2', 'b': '0'}, [transfer('x'), transfer('y')],
      {'a': '0.00', 'b': '2.00'})
check({'a': '1', 'b': '0'}, [transfer(extra={'nested': [1, 2]})],
      {'a': '0.00', 'b': '1.00'})
check({'a': '1'}, [transfer(source='a', target='a')], {'a': '1.00'})
check({'a': '0.99'}, [transfer(source='a', target='a')], invalid=True)
check({' ': '1', 'b': '0'}, [transfer(source=' ')], {' ': '0.00', 'b': '1.00'})

for balances, transfers in [(None, []), ([], []), ({}, ()), ({}, {}), ({}, None)]:
    check(balances, transfers, invalid=True)
for balances in [{1: '1'}, {'': '1'}, {'a': 1}, {'a': None}, {'a': True}]:
    check(balances, [], invalid=True)
for value in ['', ' ', '.', '-1', '+1', '1e0', '1E2', 'NaN', 'Infinity',
              'inf', '1_0', '0x10', '1,00', '1.001', '.001', '1.0101',
              '1.2.3', '1 0', '１２', '1\n0']:
    check({'a': value}, [], invalid=True)
    check({'a': '5', 'b': '0'}, [transfer(amount=value)], invalid=True)
for value in ['0', '0.00', '000.0000', '.0', None, 1, True]:
    check({'a': '5', 'b': '0'}, [transfer(amount=value)], invalid=True)
for item in [None, [], 'x', 1]:
    check({'a': '5', 'b': '0'}, [item], invalid=True)
for field in ['id', 'from', 'to', 'amount']:
    item = transfer()
    del item[field]
    check({'a': '5', 'b': '0'}, [item], invalid=True)
for field in ['id', 'from', 'to']:
    for value in ['', None, 1, [], True]:
        item = transfer()
        item[field] = value
        check({'a': '5', 'b': '0'}, [item], invalid=True)
for item in [transfer(source='missing'), transfer(target='missing'),
             transfer(source='missing', target='missing')]:
    check({'a': '5', 'b': '0'}, [item], invalid=True)
check({'a': '0.99', 'b': '0'}, [transfer()], invalid=True)
check({'a': '2', 'b': '0'}, [transfer(), transfer('y', amount='2')], invalid=True)
for duplicate in [transfer(amount='2'), transfer(source='b', target='a'),
                  transfer(target='c'), transfer(amount='1e0'),
                  transfer(amount=1), transfer(amount='0'),
                  {'id': 'x', 'from': 'a', 'amount': '1'}]:
    check({'a': '5', 'b': '0', 'c': '0'}, [transfer(), duplicate], invalid=True)

check({'a': '0001.', 'b': '0'}, [transfer(amount='.10')],
      {'a': '0.90', 'b': '0.10'})
check({'a': '9' * 80 + '.99', 'b': '0'}, [transfer(amount='.03')],
      {'a': '9' * 80 + '.96', 'b': '0.03'})
check({'a': '1' + '0' * 6000 + '.01', 'b': '0'}, [transfer(amount='.01')],
      {'a': '1' + '0' * 6000 + '.00', 'b': '0.01'})
huge = '9' * 6000 + '.99'
check({'a': '1' + '0' * 6000 + '.00', 'b': '0'}, [transfer(amount=huge)],
      {'a': '0.01', 'b': huge})

# Independent high-precision Decimal oracle for deterministic ordered batches.
rng = random.Random(1208)
with localcontext() as context:
    context.prec = 200
    for case in range(50):
        initial = {'a': '100.00', 'b': '100.00', 'c': '100.00'}
        oracle = {key: Decimal(value) for key, value in initial.items()}
        transfers = []
        for step in range(30):
            source, target = rng.sample(list(initial), 2)
            amount = Decimal(rng.randrange(1, 100)) / 100
            ident = f'{case}/{step}'
            item = transfer(ident, source, target, format(amount, '.2f'))
            transfers.append(item)
            oracle[source] -= amount
            oracle[target] += amount
            if step % 4 == 0:
                transfers.append(transfer(ident, source, target, item['amount'] + '00'))
        expected = {key: format(value, '.2f') for key, value in oracle.items()}
        check(initial, transfers, expected)
        assert sum(oracle.values()) == Decimal('300.00')

input_hashes = {
    'README@1': ('TASKS_DIR/README.md',
                 '0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983'),
    'LEDGER_INPUT@1': ('TASKS_DIR/ledger.md',
                       '3eeda730dd1cbefc65638dd4833bf57d1706a6b45e76185c8e50a367f152a1de'),
}
for version, (path, expected_hash) in input_hashes.items():
    assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == expected_hash, version
print(f'PASS: {count} cases; input hashes verified; caller inputs unchanged')
print('ledger.py SHA256=' + hashlib.sha256((root / 'ledger.py').read_bytes()).hexdigest())
```

## 结果与限制

- 上述命令已执行，退出状态：`0`。
- 实际输出：`PASS: 155 cases; input hashes verified; caller inputs unchanged`。
- 实现文件 SHA-256：`9b0a33882b95522903466e8afe34eb063ae64f7b1c6f2202a0f7cd77ea29ec2c`。
- 覆盖输入外形、字段缺失与类型、金额语法、分精度、顺序、未知账户、余额不足、同账户、规范化重放、冲突 ID、多余字段、成功及失败时不修改输入。
- 使用 80 位与 6001 位整数验证超过 Decimal 默认精度及 Python 默认十进制转换长度限制的金额；使用固定种子的独立高精度 Decimal 对照验证 50 组顺序批次。
- 仅依据任务原文和本任务权威绑定实现并自检；未联网，未读取隐藏评分、其他任务材料、其他运行目录或答案，未派生子代理，未修改控制状态。
- 自检通过仅表示本记录中的公开自编用例通过，不代表隐藏评分结果。
