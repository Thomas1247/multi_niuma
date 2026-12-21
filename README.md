# 牛马一起干 · NiuMaZong

> **让长任务在改需求、换人和返工后仍有据可查。**

十章研究报告写到第八章，关键数据被更正了。哪些表格需要复算？哪些结论暂时不能交付？刚接手的人该先看哪份证据？

**牛马一起干** 是面向智能体工作流的本地协作 Skill。它记录每项成果用过的版本与通过验收的依据，沿登记的关系定位需要复核的下游。一个智能体可以独立续作，确有分工或独立审查需要时再组队。实际派工和权限管理由宿主提供。

`v1.1.0` · Python 3.10+ · 标准库 · [MIT](LICENSE) · [升级说明](docs/releases/v1.1.0.md) · [长任务指南](skills/shared-state-collaboration/references/long-tasks.md)

> 想先从宗门世界观认识这套协作方法？阅读 [宗门风格版 README](README-宗门版.md)；本页继续介绍真实架构、能力边界与安装方式。

## 一分钟看一次证据撤回

在源码根目录运行本地演练，无需账号和模型接口。

~~~powershell
python -X utf8 -B skills/shared-state-collaboration/scripts/long_task_demo.py
~~~

| 发生了什么 | 系统能核对什么 |
| --- | --- |
| 同一组合成数据按两种分母计算，差值分别为 +10 和 −15 个百分点 | 摘要和表格采用同一版本，并保留失访限制 |
| 重新打开临时项目并接手 | 可从交付清单追到任务、版本、检查记录和最终文件哈希 |
| 唯一的表格检查记录被撤回 | `before.ok` 为 true，`after.ok` 为 false。待补证的来源出现在 issues 中 |

另有[七件产物的传递失效测试](skills/shared-state-collaboration/tests/test_long_tasks.py)覆盖独立审查撤回、未受影响分支和跨会话恢复。这些结果检验本地协议。真实模型长任务收益按[对照方案](benchmarks/long-tasks.md)另测。

## 整体架构

牛马一起干不是把一段长提示词拆给几个角色，而是用**跨项目专业能力、项目级关系记忆、任务合同、执行轮次和证据验收**串起完整工作周期：

```mermaid
flowchart TB
    K[跨项目部门能力 K/P<br/>核心知识卡 · 专业包 · 本地知识库]
    G[用户目标 · 硬约束 · 验收条件] --> R[上层｜项目核心 R<br/>目标 · 全局约束 · 整体结构]
    R --> M[中层｜部门项目状态 M<br/>风险 · 成果索引 · 协作边界 I]
    R --> C[下层｜任务合同 C<br/>目标 · 输入版本 · 输出 · 验收条件]
    M --> C
    K -->|按需采用并锁定版本| C
    C --> A[执行轮次 A<br/>工作区 · 稳定提交 · 交接]
    A --> E[贯穿各层｜证据 E<br/>来源 · 检查方法 · 实际观察]
    E --> V[独立审查 · 影响复核 · 最终验收]
    V -->|可复用经验先成为候选，再经核验发布| K
```

| 记忆层 | 保存什么 | 在长任务中的作用 |
| --- | --- | --- |
| **上层：项目核心 R** | 项目目标、全局硬约束、共同术语、整体结构与验收标准 | 为所有任务提供共同依据；目标或全局约束改变时，重新检查受影响的工作 |
| **中层：部门状态 M 与协作边界 I** | 部门任务索引、风险、成果引用，以及部门间真实接口和兼容条件 | 让参与者只交换实际需要的接口、证据与决定，不必复制彼此全部工作记录 |
| **下层：任务合同 C 与执行轮次 A** | 子任务目标、适用约束、输入版本、工具与写入范围、交付和验收条件；每轮的草稿、提交、检查与交接 | 让任务可派发、可检查、可续接；新一轮读取当前有效依据，旧结果保留但不冒充新结果 |
| **跨项目复用：部门能力 K/P** | 部门方法、通用卡、专业包，以及通过核验后发布的本地知识 | 为不同项目提供可复用专业经验；项目采用时锁定实际版本，不把旧项目事实直接当成新项目事实 |
| **贯穿各层：证据 E** | 原始来源、代码或文件版本、检查方法、实际观察与审查结论 | 支撑事实、变更判断和验收；摘要用于导航，不能取代必要的原始证据 |

**关系如何流动：**

- **向下传递约束：**项目核心和父级任务合同把目标、硬约束、输入版本与验收条件传入子任务；子任务不能仅凭聊天摘要替代这些有效依据。
- **横向衔接接口：**同级部门围绕真实接口、数据语义、兼容条件和章节交接建立边界记录 I；只传递消费者需要的内容，不把所有内部草稿互相复制。
- **向上交付结果：**执行轮次提交稳定产物、检查结果、证据和未决风险；验收意见作为独立记录返回，不覆盖原始执行记录。
- **按实际消费传播变化：**区分生产依赖与审查依赖，沿已登记关系找出需要复核的下游；无关分支可继续。未登记的语义依赖仍需人工发现。

层级表示**职责和上下文范围**，不是“上层的话一定更真实”，也不是访问权限。R/M/I/C/A 等项目对象由每个项目独立的 SQLite 状态库关联管理；规范正文保持单一权威，其他视图引用具体版本，不为每个智能体复制一套互相漂移的记忆。必读依据沿登记关系递归展开；摘要和索引只负责导航，不能替代关键原文。

## 项目关系记忆和部门知识库如何配合

### 1. 项目关系记忆：从聊天摘要，转向“依据—版本—消费—影响”关系

项目关系记忆不是把历史对话越存越多，而是把**事实、正式决定、硬约束、任务合同、稳定产物、实际消费关系和验收证据**放进同一条可追踪的项目脉络。每个对象分别记录内容类型、发布权威与状态、共享范围、适用条件与生命周期、派生依赖。

因此，跨会话继续工作时可以追溯“当前任务必须依据什么”；接口、来源或上游产物变化时，可以沿已登记的生产／审查消费关系找出受影响工作，而不是盲目重做全部任务。没有登记的关系不会被工具自动猜出，哈希和结构校验也不等于语义正确。

### 2. 部门本地知识库：跨项目复用方法，不混入项目私有事实

核心安装附八部门通用知识卡；更具体的部门工作流、案例和勘误以独立 ZIP 按需安装。个人或团队还可在 Skill 安装目录之外初始化独立的本地 SQLite 知识库，保存跨项目的经验候选、核查证据和已发布知识。它与每个项目自己的关系记忆分开，也不会被 Skill 安装器或 ZIP 构建器打包。

知识按 **候选 → 核验 → 显式发布** 演进：核对来源、适用条件、反例和脱敏后，发布版本才进入离线检索；已发布版本不原地覆盖。某项目真正采用知识卡时，再把该卡及版本登记为本项目的依据。这样既能累积方法，也避免把某个旧项目的结论误当成所有项目都适用的事实。

## 适合解决什么问题？

**特别适合：**

- 需要跨会话或多阶段推进，不能靠临时聊天摘要维持状态的复杂任务；
- 有多个可独立交付的子任务，需要统筹接口、依赖和最终整合的工作；
- 依据可能变化，必须判断既有下游产物是否仍有效的项目；
- 需要不同智能体承担执行与独立核查，并让结果带有可复查证据的任务；
- 希望把经过核验的专业方法和案例沉淀下来，在不同项目间复用的团队或个人。

简单问答可直接完成，多条件任务可结构化自检。长任务支持单人持久推进，独立核查或必要分工再启用协作。缺关键材料或权限时明确指出受阻范围。

## 八个部门能力方向

部门代表可复用的专业资料和工作方法，不代表运行时必须创建八个独立智能体。核心安装提供八张通用卡；专业工作流、案例和勘误包可按需要单独获取。

| 部门 | 主要关注点 |
| --- | --- |
| 统筹／宗主府 `coordination` | 目标、取舍、整体一致性与最终整合 |
| 天机堂 `planning` | 任务分解、合同、依赖、接口与影响分析 |
| 铨衡堂 `hr` | 能力证据、权限条件与资源匹配 |
| 典藏堂 `archive` | 来源、知识索引与经验候选 |
| 审证堂 `verification` | 独立检查、缺陷与验收意见 |
| 研发堂 `engineering` | 代码变更、实现与实际检查 |
| 研证堂 `research` | 主张、来源证据、适用条件与反例 |
| 文枢堂 `writing` | 文稿、论证结构与章节一致性 |

## 宿主要求与能力边界

- Skill 面向支持加载 Skill 文档并能运行本地 Python 工具的智能体工作流，不限定某一家模型产品。不同宿主的代理创建、消息和权限接口需要按宿主适配。
- 该项目不是代理运行平台、后台服务或自动下载器。多智能体启动、通信、停止及真实回执由宿主提供；项目本地工具管理它能够记录和校验的状态。
- 本地 SQLite、SHA-256 与文字范围约定不提供文件 ACL、加密、代理身份认证或恶意本地进程隔离。哈希检查字节是否一致，不证明来源可信或结论正确。
- 依赖和消费关系必须如实登记；知识检索是离线字面关键词 AND，不是向量语义搜索。
- 这些是可检查的工程设计特色，不代表“全球首创”或已证明普遍更快、更省、更好。历史小样本结果及其限制见[实验报告](benchmarks/REPORT.md)。

更多设计细节：[产品介绍](docs/产品介绍.md) · [架构说明](docs/architecture.md) · [设计—实现对照](docs/design-implementation-map.md) · [原始设计档案](docs/original-design/README.md)

---

## 开始使用

**升级提醒**　新版项目状态使用格式 2。使用旧版完成在途项目，或保留原库后在新项目重新登记并核验所需资料。请勿手动修改数据库版本。已有安装不会被覆盖，建议先在独立目录体验新版。

示例请求可直接交给能加载本 Skill 的智能体。

> 使用 $shared-state-collaboration 维护这篇多章节报告。先固定研究对象和统计口径，保存可接手的项目记录。摘要、结果与结论需要逐条对照原始数据，最后给出可复查的整体验收结果。

### 安装核心 Skill

从仓库下载源码并解压，在仓库根目录运行。下面以 Codex 的 Skills 目录为例；使用其他宿主时，将目标目录换成该宿主的 Skills 目录：

~~~powershell
python -X utf8 -B scripts/install.py --destination (Join-Path $env:USERPROFILE '.codex\skills')
~~~

安装器逐文件核验 SHA-256；目标位置已有同名 Skill 时会拒绝覆盖。安装后刷新宿主，调用标识为 `shared-state-collaboration`。核心安装已包含八部门通用知识卡，可先用核心能力，不必先下载专业包。

### 按需安装部门专业包

1. 打开 [牛马一起干 v1.1.0 Release](https://github.com/Thomas1247/multi_niuma/releases/tag/v1.1.0)，下载需要的 `niuma-department-<部门>-1.0.0.zip` **和同名 `.zip.sha256`**。
2. 对下载的本地 ZIP 执行安装。下面仍以 Codex 的安装目录为例：

~~~powershell
$skill = Join-Path $env:USERPROFILE '.codex\skills\shared-state-collaboration'
python -X utf8 -B (Join-Path $skill 'scripts/install_knowledge.py') --archive .\niuma-department-engineering-1.0.0.zip
python -X utf8 -B (Join-Path $skill 'scripts/knowledge.py') validate
~~~

安装器离线运行，并检查外部 SHA-256、ZIP 内部文件清单、部门身份和版本兼容性。不安全路径、校验不符、版本不兼容或覆盖不同内容时会拒绝安装。专业包详情见[部门包说明](docs/department-packs.md)，知识库操作见[部门知识库指南](skills/shared-state-collaboration/references/department-knowledge.md)。

### 初始化部门本地知识库（可选）

跨项目个人／团队知识库存放在 Skill 安装目录之外，与项目状态库分开。首次使用时选一个本机目录初始化；以下以 Windows 的本地应用数据目录为例：

~~~powershell
$skill = Join-Path $env:USERPROFILE '.codex\skills\shared-state-collaboration'
$store = Join-Path $env:LOCALAPPDATA 'NiuMaZong-1.0\knowledge'
python -X utf8 -B (Join-Path $skill 'scripts/knowledge.py') init --store $store
python -X utf8 -B (Join-Path $skill 'scripts/knowledge.py') search --query '事务 哈希' --department engineering --store $store
~~~

`init` 仅用于首次创建知识库；候选、核查和显式发布流程见[部门知识库指南](skills/shared-state-collaboration/references/department-knowledge.md)。知识库是你的本地资料，不要提交到公开仓库或加入 ZIP。

## 仓库内容

| 路径 | 内容 |
| --- | --- |
| `skills/shared-state-collaboration/` | Skill、核心工具、八部门通用卡、专业包源文件与测试 |
| `scripts/`、`tests/` | 核心安装器、部门包构建、回放工具与仓库级测试 |
| `benchmarks/` | 评测任务、历史结果、冻结材料与重放工具 |
| `docs/` | 产品与架构说明、原始设计档案、实现对照和验收记录 |

本仓库以完整源码目录为主：核心代码和知识卡可直接浏览；Release 附件只提供按需安装的部门专业 ZIP 与校验文件，不重复打包整套基础代码。

## 验证与构建

~~~powershell
python -X utf8 -B -m unittest discover -s tests -p "test_*.py" -v
python -X utf8 -B -m unittest discover -s skills/shared-state-collaboration/tests -p "test_*.py" -v
python -X utf8 -B -m unittest discover -s benchmarks/evaluation -p "test_*.py" -v
python -X utf8 -B scripts/replay.py --frozen-root benchmarks/baseline
python -X utf8 -B skills/shared-state-collaboration/scripts/knowledge.py validate
python -X utf8 -B scripts/package.py
~~~

`package.py` 生成八个部门 ZIP 与 SHA-256 文件，默认输出到 `dist/department-packs/`，不会生成整套 Skill ZIP。历史 `v1.0.0` Release 保留；该版本的自动源码归档不含完整代码，请使用本仓库源码树或 `v1.0.1` 及之后的标签。
