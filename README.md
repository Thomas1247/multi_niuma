# 牛马一起干 · NiuMaZong

> 让协作有合同，让结论有证据，让中断后仍能继续。

**1.0.0 · 面向 Codex 的多智能体协作 Skill · Python 3.10+ · 仅使用标准库**

本仓库提供完整发行包；源码、测试、文档、工具和八部门知识卡均包含在 ZIP 中。

## 下载

- [下载完整发行包（ZIP）](./niuma-together-1.0.0.zip)
- [SHA-256 校验文件](./niuma-together-1.0.0.zip.sha256)
- [v1.0.0 GitHub Release](https://github.com/Thomas1247/multi_niuma/releases/tag/v1.0.0)

SHA-256：`8731a28dee87fe3d24e194bdf3d12f1cc6065f111c34695da5e125599fa624c2`

## 两项核心特色

- **项目关系记忆**：项目专属 SQLite 记录事实、合同、版本对象、登记的生产/消费关系和验收证据；递归展开必读闭包，并沿登记关系传播上游变化。未登记的语义依赖仍需人工发现。
- **部门本地知识库**：随包提供八部门离线核心知识卡；跨项目知识遵循“候选 → 核验 → 显式发布”，未发布候选不参与搜索，正式版本不原地覆盖。

两层记忆职责分离；项目合同可锁定部门知识包版本，并把采用的知识卡纳入项目必读上下文。

## 安装（PowerShell）

解压 ZIP 后，在解压出的 `niumazong-1.0.0` 目录执行：

```powershell
python -X utf8 -B scripts/install.py --destination (Join-Path $env:USERPROFILE '.codex\skills')
```

安装后刷新宿主，调用标识为 `shared-state-collaboration`。安装器逐文件校验 SHA-256，发现同名目录时拒绝覆盖。

## 验证与边界

本地验收通过：仓库测试 38 项、Skill 测试 101 项、评测测试 19 项；冻结重放 4 组、80 个文件通过。这些结果不等于真实宿主 A/B，也不构成普遍优于其他方案的承诺。

检索为离线字面 AND，不包含向量语义检索；不提供 Token/费用统计、宿主自动调用回执、强制 ACL、旧状态迁移、加密或后台联网同步。详细说明和 MIT 许可见发行包内文档。
