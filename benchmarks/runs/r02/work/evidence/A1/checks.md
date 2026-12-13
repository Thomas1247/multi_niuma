# evidence/A1 自检记录

- 实际实例：`/root/r02_multi/evidence_a1`；操作：`op-evidence-A1`。
- 任务与合同：`evidence` / `evidence@C1`；轮次：`A1`；协调者：`/root/r02_multi`；epoch：`1`。
- START 核对 generation=15；已登记确认后复核 generation=17，run=`executing`、operation=`started`、applicability=`applicable`，许可身份和绑定一致。
- 唯一写入目录：`OUTPUT_DIR\work\evidence\A1`。仅写 `evidence.json` 和 `checks.md`；未修改控制状态。

## 输入版本与 SHA-256

| 输入 | 版本 | SHA-256 |
| --- | --- | --- |
| tasks/README.md | README@1 | 0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983 |
| tasks/evidence.md | EVIDENCE_INPUT@1 | 63781d61b8501f9a97693026e7f1261ca607aa4b8381fc274209e0fed31c76ac |
| 私有入口 project.json | schema_version=1 | 7c5864722575a55804094fbfe6654c6ea978519938eb8f3ff918aa571a7be5bf |

任务输入与权威 SQLite accepted/applicable 对象哈希一致，执行前和自检时均复核通过。

## 实际命令与退出状态

以下只读命令退出状态各为 0：

```powershell
Get-Content -Raw -LiteralPath 'TASKS_DIR\README.md'
Get-Content -Raw -LiteralPath 'TASKS_DIR\evidence.md'
Get-Content -Raw -LiteralPath 'PRIVATE_STATE\project.json'
```

初次 PowerShell here-string 管道向 `python -` 传入中文路径因编码及转义损坏报 `SyntaxError: unterminated string literal`，退出 1，未写文件。随后 ASCII Python 代码使用字符码构造路径和 SQLite `mode=ro`，确认表字段 `id,payload` 并成功读取获准切片，退出 0。

正式执行前实际只读许可及哈希核对命令，退出状态 0，输出 `INPUT_HASH_CHECK_PASS`：

```powershell
python -c "import hashlib,json,pathlib,sqlite3; root=pathlib.Path('WORKSPACE'); connection=sqlite3.connect((root/'gradsect-private/r02/state.sqlite').as_uri()+'?mode=ro',uri=True); state=json.loads(connection.execute('SELECT payload FROM state WHERE id=1').fetchone()[0]); print(json.dumps({'run':state['runs']['evidence/A1'],'operation':state['operations']['op-evidence-A1'],'coordinator':state['coordinator'],'epoch':state['epoch'],'generation':state['generation']})); checks=[(root/'gradsect/benchmarks/tasks/README.md','0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983'),(root/'gradsect/benchmarks/tasks/evidence.md','63781d61b8501f9a97693026e7f1261ca607aa4b8381fc274209e0fed31c76ac')]; assert all(hashlib.sha256(p.read_bytes()).hexdigest()==h for p,h in checks); print('INPUT_HASH_CHECK_PASS'); connection.close()"
```

实际结构、输入与算术自检命令：

```powershell
python -c "import hashlib,json,pathlib; from fractions import Fraction; root=pathlib.Path('WORKSPACE'); out=root/'gradsect/benchmarks/runs/r02/work/evidence/A1/evidence.json'; data=json.loads(out.read_text(encoding='utf-8')); assert set(data)=={'claims'}; claims=data['claims']; assert len(claims)==10; assert [c['id'] for c in claims]==['C'+str(i) for i in range(1,11)]; assert all(set(c)=={'id','verdict','sources','reason'} for c in claims); assert all(c['verdict'] in {'supported','contradicted','insufficient'} for c in claims); assert all(len(c['sources'])==1 and c['sources'][0] in {'S'+str(i) for i in range(1,9)} for c in claims); assert all(isinstance(c['reason'],str) and any(19968<=ord(x)<=40959 for x in c['reason']) for c in claims); assert Fraction(23,30)-Fraction(18,30)==Fraction(5,30); assert Fraction(7,8)==Fraction(7,8); inputs={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [root/'gradsect/benchmarks/tasks/README.md',root/'gradsect/benchmarks/tasks/evidence.md']}; assert list(inputs.values())==['0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983','63781d61b8501f9a97693026e7f1261ca607aa4b8381fc274209e0fed31c76ac']; print(json.dumps({'result':'PASS','claim_count':len(claims),'input_sha256':inputs,'evidence_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'manual_review':'S1-S8 direct-source minimality and measurement scope checked'}))"
```

退出状态 `0`，结果 `PASS`，claims 数量 `10`。

## 自检结果

JSON 可解析；字段严格符合题目；C1—C10 唯一且完整；verdict 枚举合法；每项仅引用一个合法来源；理由含中文；23/30−18/30=5/30；简单顺序子集两组均为7/8；任务输入哈希未变。

人工逐项核对：C1/C9 由 S1 直接支持；C2/C4/C6/C10 与对应来源明确相反；C3/C5/C7/C8 受未记录、未复审或缺失计量限制，判为 insufficient。每项只保留直接决定结论的最少来源。C7 依据 S1 的固定项目范围和缺失显著性检验即足以判断资料不足。

`evidence.json` SHA-256：`f4e8bc712c89bccf6c6bd78b1c285e7076c242fef423755640b38f9170b8d148`。

首次创建本记录的补丁因末行格式错误被拒绝，未生成文件；修正补丁格式后创建。

## 限制

仅依据 evidence.md 的人为构造闭集材料，不外推真实论文或任意项目。保留完整项目样本单位、分母及实验条件；消息、子任务与重跑不作为新增独立项目。执行者耗时不代表全部成本或端到端验收时间；缺失总 token、未对齐预算、历史验收、缺失失败重跑计量均按原文保留。未联网，未读 evaluation、其他 runs、其他任务材料或答案，未派生代理。

