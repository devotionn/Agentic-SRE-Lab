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


## 标准环境增量
```mermaid
flowchart LR
 C[可信 Compose 配置] --> G[StandardGateway]
 P[Prometheus 原始样本矩阵] --> G
 W[事件窗口] --> G
 G --> S[范围 / 采样新鲜度 / 完整性]
 S --> E[原始证据与拒绝原因归档]
 S --> V[普通实验确定性验证]
 S --> A[只读 Agent 引用门禁]
```

普通实验不再直接读取 result[0]；Agent 以同网关已固定的求值窗口收集指标。严格单目标范围不等于生产多租户身份认证。详细语义见 [增量交付](../delivery/metric-scope-validation.md)。
