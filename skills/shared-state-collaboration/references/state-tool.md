# 本地状态工具：实际接口与使用顺序

实现为 Python 3.10+ 标准库程序 `scripts/team_state.py`，仅使用本地文件和 SQLite；不安装框架，不联网，不启动代理。项目目录必须是本机文件系统上的新目录。SQLite 中一条版本化元数据快照是唯一权威源；正文和证据按 SHA-256 保存到 `objects/`。同一事务提交引用、适用性、通知待办和发布代次。`project.json` 只有固定 schema 与数据库入口；`views/` 是可重建视图。

新建项目使用状态格式 2。先读[完整交付与审查示例](long-tasks.md)，了解证据绑定、单人持久执行与整体交付清单。

## CLI

在 PowerShell 中将 `$skill` 设为实际技能目录，`$project` 是具体项目状态目录。下列命令创建一个新项目；已有目录先使用 `status`，必要时完整 `snapshot`。

```powershell
$skill = (Resolve-Path 'skills/shared-state-collaboration').Path
$project = '.team\demo'
python "$skill\scripts\team_state.py" --help
python "$skill\scripts\team_state.py" init --project $project --coordinator 'root'
python "$skill\scripts\team_state.py" status --project $project
python "$skill\scripts\team_state.py" check --project $project
```

全部子命令：

| 命令 | 额外参数 | 行为 |
| --- | --- | --- |
| `init` | `--coordinator` | 新建入口、SQLite、对象和工作目录，不覆盖 |
| `prepare` | `--source-file --id --version [--metadata-file]` | 完整复制正文，fsync 后发布内容地址文件，返回对象描述；不改变权威代次 |
| `apply` | `--coordinator --epoch --expected-generation --command-file` | 在事务中校验并执行一条 JSON 动作 |
| `status` | `[--run T1/A1] [--limit 20]` | 权威控制头、汇总计数、未开始和待复核轮次、待复核产物及活动操作。只读导航，不等于就绪或验收 |
| `snapshot` | 无 | 读取完整权威快照，用于需要跨全项目核查时 |
| `delivery` | 无 | 只读检查当前 delivery-plan、逐项依据、最终整合版本和未决操作。未通过返回 1 |
| `check` | 无 | SQLite 完整性、引用文件、哈希、schema、包勘误检查 |
| `export` | 无 | 导出带 generation 的只读 JSON 视图，不可据此放行控制动作 |
| `context` | `--run T1/A1` | 展开合同、祖先约束、must_read、输入及原始来源闭包；去重而不裁剪 |
| `backup` | `--destination` | SQLite 在线备份及已引用稳定对象，完成后写完成标记 |
| `restore` | `--destination` | `--project` 指向完整备份，校验后恢复至不存在的新目录 |

`prepare --metadata-file` 的 JSON 支持 `kind`、`dependencies`、`must_read`、`authority`、`scope`、`conditions`、`claim_type`。对象键为 `id@content_version`；id、版本不得包含 `/`、反斜杠或 `@`。`review_dependencies` 是 submit 按审查合同自动派生的内部字段，调用者不自行填写，不能用于生产产物绕过输入验收。

例如保存下列内容为 `command.json`，在全新项目上执行即可建立真实合同：

```json
{
  "action": "contract",
  "contract": {
    "task": "T1", "version": "C1", "parent": null,
    "goal": "生成一个可核查的本地说明文件",
    "boundary": "只写任务指定的说明文件",
    "constraints": [], "inputs": [], "packages": [],
    "tools": [], "writes": ["docs/demo.md"],
    "acceptance": ["内容满足用户要求"],
    "owner": "worker", "kind": "production",
    "stop_conditions": ["缺少证据或超出授权则阻塞"],
    "must_read": []
  }
}
```

```powershell
python "$skill\scripts\team_state.py" apply --project $project --coordinator 'root' --epoch 1 --expected-generation 0 --command-file 'command.json'
```

每次后续写入都从 `status` 取得当前 `coordinator`、`epoch`、`generation`，并结合当前轮次 `context` 与实际原文核对依据。需要全局核对、备份或诊断时读取 `snapshot`。status 的 limit 仅限制导航列表（1–100，不裁剪 context 的必读闭包），unstarted 不代表可直接派工。代次冲突后不得仅刷新控制头盲目重试。普通失败不提交元数据，退出码 2；`check` 有问题退出码 1。返回值包含 `generation`、`epoch`、`result`。

单个产物可因证据撤回而失效，即使原轮次仍显示 accepted。查看 `counts.pending_current_outputs`、`pending_outputs` 和 `truncated.pending_outputs`，必要时读取完整快照。交付前须重跑 `delivery` 并核对实际交付文件。历史报告或普通脚本写出的 release.json 不能作为当前放行凭证。

## 动作字段

以下字段均位于 `apply` 的命令 JSON 顶层；每次仅一个 `action`。数组中的对象键绑定不可变版本。

| action | 必需字段及约束 |
| --- | --- |
| `publish` | `objects` 为 prepare 返回的完整描述数组；`evidence` 为实际依据位置/检查说明。只供协调者发布核心、接口、来源、决策等规范对象；执行产物用 submit。新版本触发生产消费者及其派生物传递失效，待通知事件与新引用同事务提交 |
| `contract` | `contract` 完整字段见上例；子任务 `parent:{task,version}`；`constraints:[{object,clauses:[条目]}]`；`inputs:[{object,purpose:production或review}]`；`packages:[{id,version}]`。需独立审查时加 `independent_review:true`。父约束按条目继承，父任务所有输入不自动下发；合同升级使旧轮次及其产物、实际下游待重判并保存通知，历史验收不覆盖 |
| `run` | `task,contract,attempt`，可选 `dependencies`（唯一的前置轮次ID数组）与 `feedback`。普通执行依赖要求整个前置轮次当前有效并全部验收，轮次不可覆盖 |
| `start_local` | `run,operation,granted_tools`。单人生产轮次使用当前协调者身份，原子完成本地许可登记，返回 submit 所需许可 |
| `expect` | `operation,instance,expectations`。在审查 bind 后 activate 前冻结一次，键为验收条件原文，值为独立预期 |
| `dispatch` | `run,operation,capacity,granted_tools,config`。在调用宿主创建前记录意图；capacity 为现场核实的本项目可用总槽位，含已占用本项目槽位。核输入用途、包锁及勘误、工具、文件冲突与容量；返回 READ_ONLY_WAIT |
| `bind` | `operation,instance,receipt`。receipt 存真实宿主回执，不能凭执行者自报ID绑定 |
| `activate` | `operation`。绑定后返回 `type,operation,task,attempt,instance,coordinator,epoch,token,warnings`；合同从不可变的任务/轮次引用读取并核对当前版本。token 是合作协议指纹，不是秘密、身份认证或宿主API |
| `start_ack` | `operation,instance,token`。实际送达 START 并核对后由协调者记录；重复相同许可不启动第二份执行 |
| `submit` | `run,operation,instance,token,objects,checks`。START 未确认、合同/轮次已替代或输入失效时拒绝。产物 dependencies 必须包括合同实际消费、约束、must_read 与反馈；额外生产派生依据也须有效 |
| `accept` | `run,objects,reviewer,checks:[{condition,passed:true,evidence:[对象键]}],limitations`；可选 `integrate:true`。条件非空且唯一，检查须一一对应；直接证据须已验收、为fact且非被验轮次产物，生产来源须已验收、完整适用。独立审查另核正式报告，见下文 |
| `reject` | `run,defects:[明确修正条件],evidence:[对象键]`。保留原提交与缺陷，修正另建 A2；不改写 A1 输入 |
| `reconcile` | `operation,outcome,receipt`；outcome 为 `unknown/not_created/stopped/bound`，bound 还需 instance。结果未知保持阻塞；not_created 仅在确证未创建时释放；已绑定实例交接需新轮次 |
| `recover` | `new_coordinator,old_stopped:true,evidence`。使用快照所示旧绑定和代次提交交接；必须先核实旧协调者及全部未决/活动实例停止并完成对账，再提升 epoch。恢复时观察包勘误，仅对实际消费者发布影响；包问题不阻止无关任务接手 |
| `ack` | `event,task,attempt,instance,versions`。必须与 outbox 中完整元组一致；重复ACK幂等。ACK不恢复产物适用性，不代替验收 |
| `lock_package` | `package,version,errata_path,tools`。errata_path 是实际可读本地入口；版本不静默覆盖 |
| `upgrade_package` | 同 lock_package，另需 `reason,evidence`；先停止使用旧包的活动实例，显式迁移并使消费者待重判 |
| `observe_errata` | 无额外字段；读取所有锁定包的独立勘误入口，变化在本项目事务发布影响与通知。不可读或版本倒退保留 `observation_error`、返回 `issues` 并定向阻塞消费者，不当作无勘误，不阻塞无关任务 |
| `record` | `note`；记录简短决策依据，不保存内部思维链 |

勘误文件最小真实格式如下；不可读、身份不符、修订号倒退均停止放行：

```json
{"package":"development","version":"1.0.0","revision":1,"status":"valid"}
```

status 允许 `valid/invalid/review`。`lock_package` 登记本项目采用版本与入口，项目启动、恢复、关键使用和验收前现场读取；不能将上次核查当作永久有效。通知的 versions 为新对象版本；合同为 `contract:任务ID@合同版本`；包为 `package:包ID@版本#errata-修订号`，不可核查时为 `package:包ID@版本#errata-unavailable`。工具只保留本项目使用登记，没有全局项目注册服务或后台更新器。

## 可运行的完整本地示例

将下一段保存为技能根目录中的临时 Python 文件后运行。它只在临时目录演练真实状态机；`receipt` 和实例ID明确是模拟夹具，不能作为真实宿主适配完成证据。真实执行时，应在 dispatch 和 bind 之间调用宿主创建，在 activate 与 start_ack 之间真实发送 START 并收到确认。

```python
import importlib.util
from pathlib import Path
import tempfile

skill = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('team_state', skill / 'scripts' / 'team_state.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

with tempfile.TemporaryDirectory() as directory:
    workspace = Path(directory)
    state = module.TeamState.init(workspace / '.team' / 'demo', 'coordinator')

    def commit(action, **fields):
        current = state.snapshot()
        return state.apply(dict(action=action, **fields), current['coordinator'],
                           current['epoch'], current['generation'])['result']

    core = workspace / 'core.md'
    core.write_text('REQ-1: 交付明确说明的本地文档。', encoding='utf-8')
    prepared = state.prepare(core, 'R', '1', kind='core')
    commit('publish', objects=[prepared], evidence=['用户目标和REQ-1的原始记录'])
    contract = dict(task='T1', version='C1', parent=None,
                    goal='完成说明文档', boundary='仅指定本地文档',
                    constraints=[dict(object='R@1', clauses=['REQ-1'])],
                    inputs=[], packages=[], tools=[], writes=['docs/demo.md'],
                    acceptance=['内容满足用户要求'], owner='worker',
                    stop_conditions=['证据不足则阻塞'], must_read=[], kind='production')
    commit('contract', contract=contract)
    run = commit('run', task='T1', contract='C1', attempt='A1')['run']
    commit('dispatch', run=run, operation='op-1', capacity=1, granted_tools=[], config={})
    commit('bind', operation='op-1', instance='simulation-worker',
           receipt={'fixture': '仅本地模拟；此处应替换为实际宿主创建回执'})
    permit = commit('activate', operation='op-1')
    commit('start_ack', operation='op-1', instance='simulation-worker', token=permit['token'])
    output = workspace / 'demo.md'
    output.write_text('已完成用户要求的说明文档。', encoding='utf-8')
    artifact = state.prepare(output, 'result', '1', kind='artifact', dependencies=['R@1'])
    commit('submit', run=run, operation='op-1', instance='simulation-worker',
           token=permit['token'], objects=[artifact], checks=['已实际读取R@1并核对文档'])
    proof = workspace / 'check.txt'
    proof.write_text('实际检查：说明文档包含交付结果，与REQ-1一致。', encoding='utf-8')
    evidence = state.prepare(proof, 'check', '1', kind='evidence',
                             verification=dict(targets=['result@1'], condition='内容满足用户要求',
                                               method='读回并与 REQ-1 比较', observed='有明确的交付说明',
                                               passed=True))
    commit('publish', objects=[evidence], evidence=['本次实际检查输出'])
    commit('accept', run=run, objects=['result@1'], reviewer='simulation-reviewer',
           checks=[dict(condition='内容满足用户要求', passed=True, evidence=['check@1'])],
           limitations=['这是本地状态演练，没有启动真实代理'])
    assert state.snapshot()['runs'][run]['status'] == 'accepted'
    assert state.check()['ok']
    print('本地状态演练通过；generation=', state.snapshot()['generation'])
```

## 审查与失效的语义

生产输入必须已验收、当前适用并通过完整性检查。审查任务的 `purpose:review` 可绑定稳定的待验收或存在问题的对象，以形成缺陷报告。历史受审对象保存在 `review_dependencies`，其被拒收不自动否定已经验收、明确针对该版本的缺陷结论；A2可消费已验收B1反馈。上下文清单仍可追溯受审原文，不能将B1用于声称已检查另一个版本。真正的生产派生依赖继续传递失效。

对象可为 fact/hypothesis/proposal/decision；验收是发布状态，不改变其认识论类型。工具核查结构与稳定文件，语义正确、是否真的阅读、真实检查是否充分、工具权限和宿主回执真实性仍由执行与验收负责。独立审查标识检查也是合作协议，不能防止操作者填写虚假身份。

independent_review:true 时，直接证据须由 reviewer 对应的已绑定实例在已验收、适用的 review 轮次中提交。JSON正文为 {"findings":[{"condition":"合同条件原文","targets":["产物@版本"],"expected":"从原文独立推导的预期","passed":true,"method":"实际命令或核对步骤","observed":"观察结果及原始输出位置"}]}。condition 不重复，targets 属于报告的 review_dependencies；每个验收条件的正向条目必须覆盖本次全部 objects。缺少非空 expected、method 或 observed 的报告拒绝作为独立验收证据。负面报告可以验收为已完成的审查，但不能用来验收未通过的对象。外部直接发布记录不冒充独立代理报告；普通自检仍可使用真实本地检查记录，无需增加实例。

普通执行依赖在派工、激活、提交、验收与下游生产验证时，均要求前置轮次仍处于有效验收状态，合同、完整产物及证据仍适用。上游合同、产物或证据变化会沿已登记的普通轮次依赖传递。若只实际消费某个产物而不是整个轮次，使用精确的合同输入及产物依赖，不要添加多余的轮次边。纯历史排序不要登记成当前门禁。已拒收生产者的稳定对象仍可由明确绑定该版本的 review 输入和执行依赖启动复审；旧对象的 pending 适用性不放行生产消费者，无关执行依赖也不受审查例外放行。

`pending` 的旧对象和旧轮次不原地改回适用；根据影响开新核证或修正轮次，绑定当前合同和有效输入后重新提交、验收。若原正文仍正确，可在新轮次以新 content_version 和当前依据重新登记，复用同一 SHA-256 内容文件；不得覆盖旧元数据。无关任务继续使用自身有效版本。

## 兼容、备份与实现边界

项目入口、数据库 user_version 和快照的 schema 都须为 2。状态格式 1 支持 snapshot 和 export，check 会报告版本差异。旧记录没有强制的验收证据绑定，无法自动补成已验证关系。旧项目用原版继续，或保留原库备份，在新目录按最新合同重新登记和验收需要沿用的产物。不要原地改版本号。知识卡、包与迭代报告各自使用独立格式版本。

`backup` 使用 SQLite backup API固定一个已提交代次，再复制其稳定对象，最后生成完成标记。备份不含在途工作目录、未引用文件、外部包目录与勘误入口；这些应按项目需要另行保存。恢复只写入新目录并检查物理及结构完整性，保留包勘误/不可读入口等业务待处理状态；这些问题按实际消费者限制就绪，不阻止无关任务恢复。恢复状态库不会消除宿主仍在运行的实例，再次派工仍需真实宿主对账。

已测试 SQLite 正常提交/回滚、事务中断注入、提交后重开、完整性和备份恢复；未测试真实断电、硬盘损坏、跨主机事务或网络共享盘。不存在文件ACL、远程 exactly-once、全局原子勘误撤回、后台调度或模型效果提升保证。
