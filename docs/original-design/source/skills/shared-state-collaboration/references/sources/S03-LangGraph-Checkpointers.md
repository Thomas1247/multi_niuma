# S03 LangGraph Checkpointers

- 类型：官方Python文档；页面未标固定修订日期。
- 核查时间：2026-12-08；读取Core concepts、Threads、Checkpoints及恢复说明。
- URL：

~~~text
https://docs.langchain.com/oss/python/langgraph/checkpointers
~~~

原文短引：“A checkpointer saves a snapshot of graph state at each super-step, organized into threads.”

机制：按super-step保存状态；区分新输入、失败续跑和历史重放。借鉴：清楚定义一致状态及恢复边界，不把复用项目ID当作自动恢复。

边界：本方案不会仅靠Skill文字获得LangGraph运行时。采用本地状态工具的恢复保证须独立实现和测试。

可信性：机制说明高；文档可能随版本变化；未运行框架。
