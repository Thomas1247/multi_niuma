# GitHub 源码树与部门知识包发布

## 1.0.1 分层发布

- `main` 保存完整可浏览的源码树：Skill、安装器、知识逻辑、核心卡片、测试、评测与文档。
- 根目录不再放整套 Skill 的发行 ZIP。核心 Skill 由 GitHub 仓库源码树安装。
- Release 只附加按部门拆分的专业知识 ZIP 与对应 `.sha256`。核心卡片和索引仍在源码树与核心安装中。
- 核心安装过滤掉部门 `workflow.md`、`cases.md` 与部门勘误快照；执行 `install_knowledge.py` 才会将 ZIP 专业资料导入本机 Skill。

构建部门包：

~~~powershell
python -X utf8 -B scripts/package.py
~~~

默认输出八个 `niuma-department-<部门>-1.0.0.zip` 及 sidecar 到 `dist/department-packs/`。输出目录已存在时构建器拒绝覆盖。版本化 ZIP 包括部门勘误、工作流、案例和该版本下的专业补充文件；不含源码、通用核心卡或 SQLite。

将完整源码提交并推送后，把 `v1.0.1` tag 推送到 GitHub。`.github/workflows/release-v1.0.1.yml` 会重新运行全部测试、冻结重放和核心知识校验，再从仓库源码构建八个 ZIP 与 sidecar，并以仓库的 `GITHUB_TOKEN` 创建 Release 和上传附件。GitHub 自动生成的 Source code ZIP/TAR.GZ 来自 tag 目标的完整源码树；Release 附件只放专业数据包。不要把整个项目单一 ZIP 当作源码树。

## 历史 1.0.0

`v1.0.0` 是已公开的历史发行，不删除、不移动。该 tag 指向最初的 README-only 提交，因此它自动生成的 Source code ZIP/TAR.GZ 不含完整 Skill；当时的完整发行 ZIP 仍是 1.0.0 Release 附件。1.0.1 的 tag 及后续版本应指向含完整源码的提交，从而避免重复该问题。

## 本地检查

~~~powershell
python -X utf8 -B -m unittest discover -s tests -p "test_*.py" -v
python -X utf8 -B -m unittest discover -s skills/shared-state-collaboration/tests -p "test_*.py" -v
python -X utf8 -B -m unittest discover -s benchmarks/evaluation -p "test_*.py" -v
python -X utf8 -B scripts/replay.py --frozen-root benchmarks/baseline
python -X utf8 -B skills/shared-state-collaboration/scripts/knowledge.py validate
python -X utf8 -B scripts/package.py
~~~

本地通过不等于 GitHub Actions 远端通过；只有 Actions 实际显示成功后才应报告 CI 通过。SHA-256 仅校验字节一致性，不是签名。
