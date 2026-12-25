# Agentic-SRE-Lab

面向 AI Coding 时代的证据驱动可靠性工程实验室。**Phase 0 / Phase 1 进行中**，不是生产就绪的 AI SRE 平台。

## 轻量实验

真实 HTTP + SQLite 连接池，三个真实 Git 版本、结构化取证、独立对照实验与可选只读模型调查。GitHub 历史由 API 重建，SHA 与旧本地实验不同。

```bash
git clone -b phase0-1/vertical-slice https://github.com/devotionn/Agentic-SRE-Lab.git
cd Agentic-SRE-Lab
python -m pip install pytest==9.0.2
make test
make demo
```

## 标准实验

需要 Docker Compose v2。运行 `make standard`：真实 PostgreSQL 池泄漏、Prometheus 规则、Alertmanager 告警、OTel SDK 导出至 Jaeger。每轮构建对应 Git 版本，校验容器源码哈希。默认三轮。历史基线 CI 已通过；本增量实际状态见 STATUS。已新增标准遥测只读 Agent 入口 `make evaluate-standard`，真实模型未验收。见 [运行文档](docs/operations/standard-profile.md)。

结果位于 .run/；CI Artifact 保留真实输出。配置环境变量后可执行 make evaluate，缺少凭据时 BLOCKED，模型结果非确定性验收。

### Evidence Scope & Freshness Validation

标准实验和可选 live Agent 共享同一个证据网关。四个必需指标必须属于受信 job/instance，并使用 Prometheus 原始样本时间验证事件后的有限取证窗口；不匹配、过期、非法或歧义证据不可用于有效结论。运行 `python -m pytest -q tests/test_metric_scope.py tests/test_standard_gateway.py`，不需要模型或 Docker。详见 [测试与证据生命周期](docs/delivery/metric-scope-validation.md)。第一轮独立审核修复：业务预期满足后才冻结、完整 envelope 封印、轮询与调查独立预算；参见 [审核修复记录](docs/delivery/review-round1-hardening.md)。

[状态](STATUS.md) · [架构](docs/architecture/overview.md) · [研究](docs/research/source-code-audit.md)

历史源码实验依赖完整 Git 历史；禁止 squash/rebase 合并导致 fixture commit 不可达。使用 merge commit。无生产权限、无自动修复。公开案例不是盲测。
