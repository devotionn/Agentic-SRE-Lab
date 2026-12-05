 # 工程状态

Phase 0 / Phase 1: IMPLEMENTING。

|能力|状态|
|---|---|
|远程历史版本重建|IMPLEMENTED|
|SQLite HTTP 纵向切片|TESTED（前序 SHA 核心 CI 通过，Artifact 漏归档已修复；新 SHA 待验）|
|PostgreSQL + Prometheus + Alertmanager + OTel/Jaeger|IMPLEMENTED（待当前 SHA CI）|
|标准环境版本源码哈希校验与三轮独立实验|IMPLEMENTED（待 CI）|
|标准遥测 Evidence Gateway 与真实模型入口|IMPLEMENTED（待 CI；真实模型 BLOCKED）|
|Ground Truth 系统隔离、自主验证与修复|PLANNED|
|GitHub First 完整审计|IMPLEMENTING|

公开 fixture 不是盲测。旧本地运行证据不得作为新远程 SHA 的验收依据。CI 必须成功归档真实证据。
