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


## 第一轮审核后状态机

```mermaid
flowchart LR
 M[可信监控轮询 · 独立预算] --> P[Probe: 范围 / 时间 / 原始与 envelope seal]
 P --> B{四指标是否匹配业务预期}
 B -->|否| R[归档拒绝且继续轮询]
 B -->|是| F[唯一提交冻结时间与选中样本]
 F --> A[Agent · 独立预算]
 A --> V[引用校验 + 锚点覆盖门禁]
```

SQLite 与标准 Gateway 共用运行内 EvidenceSeal；任何公开元数据改写均不得通过校验。完整性不等于源端真实性。
