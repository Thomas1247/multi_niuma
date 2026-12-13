# S04 LangGraph Fault tolerance

- 类型：官方Python文档；核查时间2026-12-08。
- 定位：Retry boundaries and idempotency、missing acknowledgement、Limitations。
- URL：

~~~text
https://docs.langchain.com/oss/python/langgraph/fault-tolerance
~~~

原文短引：“Application code must make those effects idempotent.”

机制：重试和恢复可能重复执行已经发生效果的动作；缺少回执不能等同未执行。借鉴：派工记录操作身份，恢复先对账；结果未知时不直接重发。

边界：数据库事务不能包住远程宿主的创建代理或业务写入；不承诺exactly-once。第一版不默认编排部署等外部效果。

可信性：运行时边界说明高；未验证目标宿主可查询哪些实例状态。
