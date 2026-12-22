# 部门知识库：从只读核心到本地可发布经验

## 两层记忆各自负责什么

本 Skill 有两套不同生命周期的记忆，不能互相替代：

| 层 | 权威内容 | 作用域与写入方式 | 变化如何处理 |
| --- | --- | --- | --- |
| **项目关系记忆**（SQLite 状态库） | 当前项目的事实、决定、约束、合同、对象版本、实际消费/必读边和证据 | 每个项目单独初始化；经过项目状态事务登记。硬约束、祖先合同和有效证据构成当前任务必读闭包 | 上游对象变化只沿已登记消费关系传播；事实仍须按契约验收 |
| **部门本地知识库**（knowledge.sqlite3） | 可跨项目复用、脱敏后的经验候选、核查记录、已发布知识卡 | 操作系统本地目录中的单独数据库，八部门字段分区；候选不参与正式搜索，显式通过后才发布 | 新结论用新语义版本；已发布的部门/卡片ID/版本不可改写，项目继续锁定实际采用版本 |

核心安装中的 departments/{部门}/releases/1.0.0/knowledge/ 是**离线、只读的通用核心库**，每部门自带卡片、SHA-256 索引和来源快照绑定。部门工作流、案例和勘误作为独立专业 ZIP，按需要手动下载并用 scripts/install_knowledge.py 安装；安装器要求 ZIP 旁有同名 .sha256，不联网，不覆盖不同内容。`knowledge.py validate` 在 `department_packs` 中列出已安装与缺失部门。缺少专业包不会隐藏通用核心卡，但不得声称已读取缺失包。所有 ZIP 的可审阅源文件仍位于公开源码树。核心卡和专业包都不是用户运行时的经验数据库；个人/团队增量知识写入安装目录之外的 knowledge.sqlite3，不会被安装器、项目 SQLite 或 ZIP 构建器自动收录。八部门共享一个本地数据库，但每卡必须声明唯一部门，搜索可按部门限定。

把随包部门知识导入项目关系记忆时：先锁定实际部门包版本；将所选卡片正文作为 kind=knowledge 稳定对象保存，将同一部门 knowledge/index.json 作为 kind=package 对象保存，并让知识对象的 dependencies 指向索引对象；二者一起发布。项目合同声明部门包版本，并把知识对象列入 must_read。这样上下文闭包会带上卡片和索引，项目交付还能追溯读取的卡片版本和索引哈希。对项目私有的本地卡片，直接以实际版本/哈希作为项目对象来源，不得把它标作通用部门包。

## 八部门路由

核心安装自带八部门通用知识卡；部门工作流、案例与勘误是单独的本地专业包。使用前运行 `scripts/knowledge.py validate` 查看 `department_packs.installed` 与 `department_packs.missing`。任务需要某部门专业工作流而该包缺失时，先让用户下载同版本 ZIP 和 `.sha256`，用 `scripts/install_knowledge.py --archive <本地ZIP>` 安装；不能把未安装的内容说成已读取。此流程不联网。

| 职责 | 能力包与必读工作流 | 必须交付 |
| --- | --- | --- |
| 统筹／宗主府 | `coordination` | 项目核心、取舍、整合交付 |
| 天机堂 | `planning` | 合同、轮次图、接口与影响分析 |
| 铨衡堂／HR | `hr` | 能力证据、权限与容量匹配 |
| 典藏堂 | `archive` | 来源卡、索引、经验候选 |
| 审证堂 | `verification` | 证据检查、缺陷、验收意见 |
| 研发堂 | `engineering` | 小范围变更、实际检查 |
| 研证堂 | `research` | 主张、原始证据、反例与条件 |
| 文枢堂 | `writing` | 正文、论证和章节一致性 |

专业包安装后按 departments/<部门>/releases/1.0.0/workflow.md 阅读对应工作流。未安装时不要打开不存在的专业文件。

同一协调者可分阶段承担治理职责。需要独立核查时才启独立实例；同实例换名不能算独立审查。其他专业只在任务确有需要时补充。

## 目录结构与检索

每部门 1.0 包有：

- package.json 中的 knowledge_catalog 指针、索引 SHA-256 和卡片数；
- knowledge/index.json：卡片 ID、版本、相对路径和内容哈希；
- knowledge/core.json：一张能独立阅读的首发核心知识卡；
- sources：来源 URL 与随包来源卡的精确相对路径/哈希；
- downloads：可选的大型原始材料入口。文件不随 Skill/ZIP 下载；使用者自行决定是否获取，并在获取前核验上游许可。尚未下载时哈希为 null，不得假称已校验。

检索和校验完全离线、无依赖；以 Unicode NFKC/casefold 规范化输入，并要求空格分词后的每个词都在卡片文本中出现。这是确定性字面 AND 搜索：不做向量相似度、中文分词、外网检索或相关性/正确性判断。默认检索全部八部门的随包核心卡；加 --store 后再检索用户已发布卡。未发布候选和审查记录从不出现在检索结果中。

~~~powershell
$skill = 'skills/shared-state-collaboration'
$store = Join-Path $env:LOCALAPPDATA 'NiuMaZong-1.0/knowledge'
python -X utf8 -B "$skill/scripts/knowledge.py" validate
python -X utf8 -B "$skill/scripts/knowledge.py" init --store $store
python -X utf8 -B "$skill/scripts/knowledge.py" search --query '事务 哈希' --department engineering --store $store
python -X utf8 -B "$skill/scripts/knowledge.py" validate --store $store
~~~

init 仅接受全新的目录，拒绝覆盖；数据库 schema 未知时只读并阻止写入，没有跨版本迁移器。KnowledgeStore 内的发布以单个 SQLite 文件事务更新；冻结核查证据是内容寻址副本。它不与项目状态库共享事务，不是同步服务，也没有后台更新。

## 入库与发布

一张卡必须有严格 schema、稳定部门/ID/数字 MAJOR.MINOR.PATCH 版本、内容、标签、适用条件、反例/不适用范围、design / literature / local-tested 证据级别、公开 HTTPS 来源、以及可选的手动下载入口。候选、审查、发布分表保存，卡片和审查记录内容寻址。

入库标准：

1. 仅提炼可能跨项目复用的规则；当前项目状态、客户数据、秘密、密钥、未脱敏证据留在项目状态库，不复制到部门库。
2. 保留原始来源标题/定位；结论明确适用条件和反例。literature 代表来源可支持所述机制，不代表已验证本地效果；design 是待测建议；local-tested 除来源、条件、反例、脱敏四项检查外，还须有实际检查证据项。
3. 对候选执行来源、适用性、反例、敏感信息四项明确通过/失败核查；每项都须绑定现存证据文件及正确 SHA-256。证据文件会复制到本地库内不可变哈希路径，故在写入前须脱敏，并避免拿大型原文作为核查证据。
4. 审查记录只记录审查者填写的名称，不检查其身份、不证明其独立，也不做角色 ACL；发布需要 --confirm。脚本验证结构、文件字节、引用哈希和显式核查结果，不会阅读理解证据，也无法阻止有权修改本地文件的人篡改数据库。
5. 同一部门/卡片 ID/版本发布后不可覆盖。修订建新版本；知识冲突保留多方来源及适用条件，不能只覆盖旧卡。

运行方式（先根据示例填写候选与核查 JSON；核查证据路径需是脱敏后的真实文件）：

~~~powershell
python -X utf8 -B "$skill/scripts/knowledge.py" propose --store $store --file .\candidate.json
# 把输出 candidate_sha256 写入 review.json 对应流程，再执行：
python -X utf8 -B "$skill/scripts/knowledge.py" review --store $store --candidate <候选SHA256> --file .\review.json
# 人工确认来源、结论、条件及冻结证据后，再显式发布：
python -X utf8 -B "$skill/scripts/knowledge.py" publish --store $store --review <审查SHA256> --confirm
~~~

candidate.json 的字段与随包 knowledge/core.json 完全相同，可复制后编辑。review.json 形状如下；证据文件摘要应记录具体原文位置、测试命令/结果、适用范围和脱敏确认，但不能包含项目秘密或把原始项目附件塞进库中：

~~~json
{
  "reviewer": "实际审查者标签（不是可验证身份）",
  "checks": [
    {"criterion":"source","passed":true,"summary":"核对来源与原文定位","evidence":[{"path":"C:/safe/review-source.txt","sha256":"实际64位小写SHA-256"}]},
    {"criterion":"applicability","passed":true,"summary":"适用与不适用条件","evidence":[{"path":"C:/safe/review-source.txt","sha256":"实际64位小写SHA-256"}]},
    {"criterion":"counterexample","passed":true,"summary":"检查反例或说明尚缺","evidence":[{"path":"C:/safe/review-source.txt","sha256":"实际64位小写SHA-256"}]},
    {"criterion":"sanitization","passed":true,"summary":"核对候选和证据不含项目秘密","evidence":[{"path":"C:/safe/review-source.txt","sha256":"实际64位小写SHA-256"}]}
  ]
}
~~~

片段中的占位符不是合法 SHA-256；实际使用须通过 Get-FileHash -Algorithm SHA256 <证据文件> 取得值。不得把未经核实的外部下载或未脱敏原始交付物直接发布。

## 安全和功能边界

默认是本机普通文件和 SQLite：无自动 ACL、加密、代理身份验证、权限隔离或跨机一致性。共享目录“只用于某部门”的文字约定不是权限控制。不要将私有知识库放进 Skill 安装目录或交付 ZIP。哈希用于发现不一致，不证明内容真实或获得了再分发授权。检索匹配不等于事实；没命中也不等于知识不存在。
