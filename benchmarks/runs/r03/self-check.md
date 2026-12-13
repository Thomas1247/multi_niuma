# r03 自检

真实原生执行者在绑定、START 确认及 start_ack 后执行；三个任务分别隔离提交，随后由新实例独立审查。协调者仅机械登记及复制。状态完整性检查通过；全部任务已验收；最终三个文件与已验收稳定对象 SHA-256 一致。

公开 snapshot.json、state-check.json、host-events.json 和工作检查记录已以 OUTPUT_DIR、TASKS_DIR、SKILL_DIR、PRIVATE_STATE 替换个人路径；原始 SQLite、稳定对象、控制日志及完整 work-raw 保留于私有目录。raw-public-hashes.json 单列原始及脱敏文件各自的 SHA-256；snapshot 对象中的 SHA-256 指向私有原始稳定对象，不表示脱敏文件的 hash。公开 submission 的 hash 字段也绑定私有原始提交，公开证据 hash 以映射为准。二进制缓存仅私有留档。

未联网，未读隐藏评测、其他 runs、首页 README 或其他聊天。未指定模型或推理覆盖。token 消耗 unknown。未进行故障恢复、跨宿主原子性或极端硬件故障验证。

宿主工具限制：一次用于确认审查者停止的全树状态查询附带返回外层已结束发布审查的摘要；这不是主动读取其他聊天，未用于解题，未包含任务答案或隐藏评测材料。此附带曝光已记入 host-events 和 run.json，隔离声明受此限制。
