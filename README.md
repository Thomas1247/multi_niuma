# 牛马一起干 · NiuMaZong

> 让协作有合同，让结论有证据，让中断后仍能继续。

**1.0.1 · 面向 Codex 的多智能体协作 Skill · Python 3.10+ · 仅使用标准库**

这是一个源码优先的公开仓库：核心 Skill、记忆工具、安装器、测试和设计文档均以普通目录和文件呈现。核心安装附八部门通用知识卡；部门工作流、案例与专业补充资料单独打包为按需 ZIP。ZIP 中不再放整套基础代码。

## 两项核心特色

- **项目关系记忆**：项目专属 SQLite 保存事实、合同、版本对象、登记的生产/消费关系和验收证据；递归展开必读闭包，并沿登记关系传播上游变化。未登记的语义依赖仍需人工发现。
- **部门本地知识库**：核心安装附八部门各一张带索引和来源绑定的通用卡；每部门的工作流、案例、勘误快照与后续专业资料以独立 ZIP 按需安装。跨项目经验遵循“候选 → 核验 → 显式发布”，未发布候选不参与搜索，正式版本不原地覆盖。

项目关系记忆与部门知识库职责分离；合同可锁定部门包版本，并将实际采用的知识卡登记到项目必读上下文。检索是离线字面 AND，不包含向量语义搜索。本项目不提供后台联网下载、用量统计、宿主自动调用回执、强制 ACL 或加密；文字范围约定不是权限隔离。

这些是可检查的设计特色，不是“普遍优于其他方案”的效果承诺。历史小样本基准未证明协作质量或耗时普遍优于单智能体；详见[历史实验报告](benchmarks/REPORT.md)、[产品说明](docs/产品介绍.md)和[设计—实现对照](docs/design-implementation-map.md)。

## 仓库结构

| 路径 | 内容 |
| --- | --- |
| `skills/shared-state-collaboration/` | Skill、核心工具、八部门核心卡、测试及可审阅的知识包源文件 |
| `scripts/`、`tests/` | 核心安装、部门 ZIP 构建、冻结重放与仓库级测试 |
| `benchmarks/` | 冻结评测材料和结果 |
| `docs/` | 架构、产品、原始设计档案和验收记录 |

仓库保留部门包源文件供审阅和构建；`scripts/install.py` 只安装核心知识卡和代码，不安装工作流/案例/勘误。正式下载时，在 [Releases](https://github.com/Thomas1247/multi_niuma/releases) 选择需要的部门 ZIP 与对应 `.sha256` 文件。

## 安装核心 Skill

从 GitHub 仓库主页选择 **Code → Download ZIP**，解压后在仓库根目录执行：

~~~powershell
python -X utf8 -B scripts/install.py --destination (Join-Path $env:USERPROFILE '.codex\skills')
~~~

安装器逐文件校验 SHA-256；若同名 Skill 已存在则拒绝覆盖。安装后刷新宿主，调用标识为 `shared-state-collaboration`。核心安装包含八部门通用知识卡，不需要先安装专业补充包。

## 按需安装部门专业包

1. 在 [1.0.1 Release](https://github.com/Thomas1247/multi_niuma/releases/tag/v1.0.1) 下载所需部门的 `niuma-department-<部门>-1.0.0.zip` **及同名 `.zip.sha256`**。
2. 用以下命令安装（每个部门包分别执行一次）：

~~~powershell
$skill = Join-Path $env:USERPROFILE '.codex\skills\shared-state-collaboration'
python -X utf8 -B (Join-Path $skill 'scripts/install_knowledge.py') --archive .\niuma-department-engineering-1.0.0.zip
python -X utf8 -B (Join-Path $skill 'scripts/knowledge.py') validate
~~~

`install_knowledge.py` 只读取本地 ZIP，不联网；校验外部 SHA-256、内部逐文件清单、部门身份和核心目录版本。路径不安全、校验不符、版本不兼容或会覆盖不同文件时拒绝安装。`validate` 会列出已安装和缺失的专业包；未装专业包不会阻止核心卡搜索，但 Skill 不应假装已读取缺失的专业工作流或案例。

部门包清单、版本规则和安装边界见[部门知识包说明](docs/department-packs.md)；知识库使用方法见[操作说明](skills/shared-state-collaboration/references/department-knowledge.md)。

## 验证与构建

~~~powershell
python -X utf8 -B -m unittest discover -s tests -p "test_*.py" -v
python -X utf8 -B -m unittest discover -s skills/shared-state-collaboration/tests -p "test_*.py" -v
python -X utf8 -B -m unittest discover -s benchmarks/evaluation -p "test_*.py" -v
python -X utf8 -B scripts/replay.py --frozen-root benchmarks/baseline
python -X utf8 -B skills/shared-state-collaboration/scripts/knowledge.py validate
python -X utf8 -B scripts/package.py
~~~

`package.py` 只构建八个独立部门知识 ZIP 及 SHA-256 文件，默认输出到 `dist/department-packs/`；不会再构建整套 Skill ZIP。GitHub tag 的源码归档提供完整文件树，Release 附件只提供专业知识包。远端 CI 结果以 GitHub Actions 页面实际状态为准。

1.0.0 历史 Release 保留；其标签生成的自动源码归档不含完整代码，请使用本仓库当前源码树或 1.0.1 及之后的标签。项目按 [MIT License](LICENSE) 发布；外部来源及下载材料遵从各自许可，不主张通用机制为学术首创。
