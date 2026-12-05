# 源码研究（固定 Commit 初步审计）

## HolmesGPT
- SHA: b213f8741f4eee52b5f1a25ef93ab160931c560c
- [tool_calling_llm.py](https://github.com/HolmesGPT/holmesgpt/blob/b213f8741f4eee52b5f1a25ef93ab160931c560c/holmes/core/tool_calling_llm.py)：ToolCallingLLM L305、call L717、执行决策 L361、审批 L846、重复调用检查 L1069；模型交互与工具执行分离。
- [safeguards.py](https://github.com/HolmesGPT/holmesgpt/blob/b213f8741f4eee52b5f1a25ef93ab160931c560c/holmes/core/safeguards.py)：精确重复工具检查 L8、保护函数 L24。借鉴有界执行，不复制。
- LICENSE 实读 Apache-2.0。上下文压缩、持久化、集成测试及 CI 完整审计仍待补齐。

## Microsoft AIOpsLab
- SHA: 576c3f080c7ae2459a972afd4a2f8d5f01828430
- [orchestrator.py](https://github.com/microsoft/AIOpsLab/blob/576c3f080c7ae2459a972afd4a2f8d5f01828430/aiopslab/orchestrator/orchestrator.py)：init_problem L34，注入 L78，ask_agent L103，ask_env L113，start_problem L145，异常恢复 L178-180。借鉴可信控制器和 finally 清理，避免将其 shell 能力直接暴露给 Agent。
- [parser.py](https://github.com/microsoft/AIOpsLab/blob/576c3f080c7ae2459a972afd4a2f8d5f01828430/aiopslab/orchestrator/parser.py)：validate L16、parse L34、parse_args L105、eval_ast_node L194。自研只读固定 Schema。
- LICENSE 路径返回 404；许可未核实，禁止复制代码。测试、grader、CI 待深查。

## OpenTelemetry Demo
- SHA: 2f1422df0fc348e9302fc3a196af4df9244e60e7
- [compose.yaml](https://github.com/open-telemetry/opentelemetry-demo/blob/2f1422df0fc348e9302fc3a196af4df9244e60e7/compose.yaml)：FLAGD 与 OTLP endpoint L53-60、HTTP/protobuf L101-106、service.criticality L150-152。借鉴服务身份与遥测端点配置。
- LICENSE 实读 Apache-2.0；暂不引入完整业务栈，后续审计故障案例、Collector、测试和 CI。

## psycopg
- SHA: 81d0f97bf9bb471dfa32b37d37f013875b38b90b
- [pool.py](https://github.com/psycopg/psycopg/blob/81d0f97bf9bb471dfa32b37d37f013875b38b90b/psycopg_pool/psycopg_pool/pool.py)：wait L140、connection L173、getconn L195、超时 L216-220、连接检查 L223-245。标准服务直接使用 getconn/putconn API，固定 3.2.3 版本待真实 CI 兼容性验证。
- LICENSE.txt 实读 LGPL-3.0 文本；发布分发前核查固定版本与依赖许可义务。当前未复制上游源码。

研究记录来自真实固定 Commit 文件读取，非完整 15 维审计；其余指定项目与测试、CI、版本级许可核验继续列为 Phase 0 未完成。
