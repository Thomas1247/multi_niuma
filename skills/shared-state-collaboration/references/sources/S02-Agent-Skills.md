# S02 Agent Skills Specification

- 类型：官方格式规范；页面未标修订号或发布日期。
- 核查时间：2026-12-08；读取目录结构、元数据、Progressive disclosure。
- 最终复核：web工具成功取得官方全文；命令行直连曾超时，不影响已读取原页的证据范围。
- URL：

~~~text
https://agentskills.io/specification
~~~

原文短引：“Agents load skills progressively, pulling in more detail only as a task calls for it.”

机制：元数据、正文、按需资源；允许脚本、参考文件与资源。metadata允许扩展字段，示例版本不是规范版本。

借鉴：部门知识和工作流封装为按需能力包。边界：格式规范不会增加宿主工具、ACL、可靠队列或事务；版本字段与渐进加载本身不是创新。

可信性：格式机制高；没有效果证明；现行动态文档需按目标宿主再核兼容。
