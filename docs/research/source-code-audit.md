# 源码研究（初步）

- [HolmesGPT tool_calling_llm.py](https://github.com/HolmesGPT/holmesgpt/blob/master/holmes/core/tool_calling_llm.py)：重复工具保护与上下文限制的入口；借鉴有界执行，不直接复制。
- [AIOpsLab](https://github.com/microsoft/AIOpsLab)：orchestrator/evaluators 与 fault/workload generators；借鉴可信评测器与 Agent 分离。
- [OpenTelemetry Demo compose.yaml](https://github.com/open-telemetry/opentelemetry-demo/blob/main/compose.yaml)：服务拓扑与 feature flag；不引入完整业务栈。
- [psycopg pool.py](https://github.com/psycopg/psycopg/blob/master/psycopg_pool/psycopg_pool/pool.py)：getconn/putconn 与池超时；计划使用 API，不复制实现。

以上为分支入口研究，非固定 SHA 完整审计。Commit、测试、CI 与许可证仍需补齐。
