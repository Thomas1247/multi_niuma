# dependency/A1 自检记录

- 实际生成命令：PowerShell here-string 通过 python - 创建输出目录，并写入 dependency.json 与本文件。
- 实际自检命令：PowerShell here-string 通过 python - 读取 JSON，执行断言并回写本文件。
- 输入版本：DEPENDENCY_INPUT@1
- 输入版本 hash：7a9a05331f60ce2e5bc20eed721d4ef6b72cd0b610978b77528c2e2c3aa64c1a
- 权威 state.payload hash：8f181229e302487164bd00763d204bd5e3c3baa37222ac1bc0febecb99474a6a
- 合约/运行：dependency@C1 / dependency/A1；epoch 1；协调者 /root/r02_multi。
- 写入文件：dependency.json、checks.md（仅本目录）。

## 自检

- 退出状态：0。
- 自检结果：PASS；顶层结构、集合唯一性、预期集合、保留基线、next 链与输入 hash 记录均通过。

## 限制

- 仅依据 README.md、dependency.md 与已绑定的权威状态输入；未联网，未读取其他任务材料或答案。
- 未修改 SQLite 控制状态；未执行生产派生或外部复核。
