# 架构

```mermaid
flowchart LR
 L[HTTP Load] --> P[Payment release]
 P --> D[SQLite pool]
 P --> T[Metrics and events]
 T --> G[Evidence Gateway]
 R[Release commit] --> G
 G --> A[Read-only Agent]
 G --> V[Deterministic grader]
 V --> E[Evidence archive]
```

可信 evaluator 负责版本启动和结果断言；Agent 只能调用白名单工具。当前仍同进程，非系统级隔离；事件关联不等于 OTel 分布式 trace。
