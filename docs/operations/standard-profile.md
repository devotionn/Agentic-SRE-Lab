# 标准实验

需要 Docker Compose v2 与完整 Git 历史。确保 18080/19090/19093/16686 未被占用；实验只操作随机生成的 compose project。

`python -m standard.experiment --rounds 1 --out .run/standard-smoke` 单轮；`make standard` 三轮。每轮分别构建健康、泄漏、对照的固定 commit，验证 8 次真实 HTTP、Prometheus 查询、Alertmanager firing、Jaeger trace ID 和源码 SHA256。保留失败记录并清理专用卷。不连接生产数据库，不需要模型密钥。没有 Docker 实测前状态为 IMPLEMENTED，不是 VERIFIED。该 runner 是独立确定性评测器，不是 Agent 自主实验。

## 真实模型入口

`make evaluate-standard`；或手动触发 live-agent-evaluation。配置 Secrets SRE_MODEL_API_KEY / SRE_MODEL_URL（完整 HTTPS Chat Completions 地址）及 Repository variable SRE_MODEL_ID。Agent 仅接收活跃版本、真实指标、关联日志及 Jaeger trace；不接收 Ground Truth、其他版本、Docker 工具或修复代码。可信控制器仍和 Agent 调用循环同进程，不能宣称系统级隔离。未配置时失败并归档 BLOCKED。引用覆盖门禁不等于语义 RCA 准确率。


## 无模型证据门禁
普通实验每次请求后通过 StandardGateway 获取完整四指标快照，归档 metric-evidence.json / metric-tool-calls.json / agent-raw/。后续 live 调查复用该 Gateway，仅在业务预期与证据门禁同时通过后固定 Prometheus 求值时间。运行 `python -m pytest -q tests/test_metric_scope.py tests/test_standard_gateway.py` 验证无需 Docker/模型的范围与时间契约。实际 Docker 门禁仍须三轮真实工作流。

宏观轮询上限 16 次、Agent 调查上限 12 次，轮询受 12 秒截止；两个调用账本分别归档。审核原件与新增边界测试见 [审核修复记录](../delivery/review-round1-hardening.md)。
