# 部门专业知识包

## 分层

核心 Skill 安装与部门专业资料分离：

- 核心安装保留八个部门的 `package.json`、`knowledge/core.json`、`knowledge/index.json` 与共享来源文件。它们提供轻量、离线、带索引的通用卡片。
- 专业 ZIP 提供对应部门的 `workflow.md`、`cases.md`、`errata.json` 以及将来增加的专业补充材料。ZIP 不包含 Skill 代码、核心卡片、SQLite 数据库或用户项目状态。
- 仓库中的专业资料源文件保持可见、可审阅；`scripts/package.py` 从这些源文件构建只含专业资料的 ZIP。构建输出不是仓库源码的替代品。

八个部门 ID：`coordination`、`planning`、`hr`、`archive`、`verification`、`engineering`、`research`、`writing`。技能调用标识为 `shared-state-collaboration`。

## 下载与安装

从 [GitHub Releases](https://github.com/Thomas1247/multi_niuma/releases) 选择与核心 Skill 兼容的部门包。每个 ZIP 必须与同名 `.zip.sha256` 一起下载，并在安装后检查：

~~~powershell
$skill = Join-Path $env:USERPROFILE '.codex\skills\shared-state-collaboration'
python -X utf8 -B (Join-Path $skill 'scripts/install_knowledge.py') --archive .\niuma-department-engineering-1.0.0.zip
python -X utf8 -B (Join-Path $skill 'scripts/knowledge.py') validate
~~~

ZIP 安装器只接受本地文件；不会联网取包。它先检查外部 SHA-256 sidecar，再验证 ZIP 路径、内部 `MANIFEST.sha256`、逐文件哈希、部门/版本身份及已安装核心索引。不同内容不会覆盖；相同包可重复安装。外部和内部哈希用于发现损坏或不一致，不是数字签名，也不证明来源真实性或授权。

核心卡可在没有专业 ZIP 时检索。缺失的专业包在 `knowledge.py validate` 输出中列于 `department_packs.missing`；需要专业工作流或案例时，先安装相应包并确认状态为 installed，不要臆造其内容。项目记录采用的包版本和实际读取的卡片；部门资料包不是常驻代理，也不是项目关系数据库。

## 维护和构建

新增或修订部门资料时，使用新包版本，不能静默覆盖已发布版本。构建默认要求输出目录不存在，防止覆盖既有发布物：

~~~powershell
python -X utf8 -B scripts/package.py --output-dir .\dist\department-packs-1.0.1
~~~

单独构建某部门可使用 `--department engineering`；若该部门存在多个发布版本，必须再明确指定 `--version`。每个 ZIP 有内部逐文件 `MANIFEST.sha256`，旁边的 `.zip.sha256` 校验整个 ZIP。GitHub Release tag 应与源码提交一致；专业知识 ZIP 作为单独 Release 附件。
