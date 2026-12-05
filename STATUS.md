# 工程状态

Phase 0 / Phase 1: IMPLEMENTING。

|能力|状态|
|---|---|
|远程历史版本重建|IMPLEMENTED|
|SQLite HTTP 纵向切片、取证、模型循环|IMPLEMENTED（新 SHA 待 CI）|
|PostgreSQL + Prometheus + Alertmanager + OTel/Jaeger|IMPLEMENTED（Compose 实测待 CI）|
|标准环境版本源码哈希校验与三轮独立实验|IMPLEMENTED（待 CI）|
|真实模型评测|BLOCKED：无配置|
|Ground Truth 系统隔离、自主验证与修复|PLANNED|
|GitHub First 完整审计|IMPLEMENTING|

旧本地运行证据不得作为新远程 SHA 的验收依据。CI 结果必须独立核验。标准环境未接入 Agent Evidence Gateway，尚非完整 Phase 1。
