 # 工程状态

Phase 0 / Phase 1: IMPLEMENTING。

|能力|状态|
|---|---|
|远程历史版本重建|IMPLEMENTED|
|SQLite HTTP 纵向切片|TESTED（基线 7a65046 local-regression success）|
|PostgreSQL + Prometheus + Alertmanager + OTel/Jaeger|TESTED（基线 7a65046 standard-infrastructure success）|
|标准环境版本源码哈希校验与三轮独立实验|TESTED（历史基线三轮 CI success；增量另验）|
|标准遥测 Evidence Gateway 与真实模型入口|IMPLEMENTED（真实模型未运行）|
|Metric Evidence Scope & Freshness|IMPLEMENTED + 本地自动化验证；本增量真实 Docker CI 待验证|
|Ground Truth 系统隔离、自主验证与修复|PLANNED|
|GitHub First 完整审计|IMPLEMENTING|

公开 fixture 不是盲测。旧本地运行证据不得作为新远程 SHA 的验收依据。CI 必须成功归档真实证据。

新增测试先行与实测记录：[Evidence Scope & Freshness](docs/delivery/metric-scope-validation.md)。本地缺少 Docker，真实标准实验未通过本地验收。
