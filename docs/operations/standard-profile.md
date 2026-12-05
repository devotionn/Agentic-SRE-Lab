# 标准实验

需要 Docker Compose v2 与完整 Git 历史。确保 18080/19090/19093/16686 未被占用；实验只操作随机生成的 compose project。

`python -m standard.experiment --rounds 1 --out .run/standard-smoke` 单轮；`make standard` 三轮。每轮分别构建健康、泄漏、对照的固定 commit，验证 8 次真实 HTTP、Prometheus 查询、Alertmanager firing、Jaeger trace ID 和源码 SHA256。保留失败记录并清理专用卷。不连接生产数据库，不需要模型密钥。没有 Docker 实测前状态为 IMPLEMENTED，不是 VERIFIED。该 runner 是独立确定性评测器，不是 Agent 自主实验。
