# PR #2 第一轮独立审核修复

基线 d463327b35da9ae278de7647382c553bd67e744b。独立审核原附件 `tests/test_sre_review.py` 原样纳入，2606 字节，SHA256 e12a25f199bb79f1752aca35e378353e2dd4603fcacb6ce05bafccb01b3ab665。原有断言未降低、未删除。

## 复现与根因

|问题|源码根因|修复|
|---|---|---|
|P1 过早冻结|StandardGateway.collect 只要范围与新鲜度合格便设置 _metric_evaluation，experiment.metric_snapshot 之后才对比业务指标|monitor_poll 探测与接受分离；四指标同时匹配且完整性、范围、新鲜度、采集截止时间通过才固定求值时间|
|P2 元数据可篡改|validate 只比较原始 JSON 和 payload/hash；使用私有时间重新 assess 却未核验公开 observed_at、event_time_window、query_evaluation_time；source 改写可绕过 metric 分支|公共 EvidenceSeal 保存原始 SHA256 与完整证据 envelope SHA256；先核验二者，再核验业务/时间；失败在运行内不可重新接受|
|P2 预算共享|metric_snapshot 使用 Agent collect，len(calls) 同时限制轮询及调查|独立可信计数器与调用账本：monitor_poll 16 次；Agent 12 次；失败尝试计数；轮询仍受 12 秒事件后截止，不能通过清理公开调用列表重置额度|

相邻缺陷：SQLite Gateway 原先允许改写公开时间、payload、hash 与 raw 后通过校验，复用 EvidenceSeal；普通 readiness 原先仅检查 pool_used=0，现检查四指标均为初始预期 (0,0,0,4)；未达业务预期的有效样本原先可作为 Agent 引用，现拒绝并保存原因；直接 Agent query 不再隐式固定时间；冻结后回读选中样本变化拒绝；覆盖门禁要求已提交锚点且所有引用指标和锚点一致。

## 生命周期及接口

monitor_poll -> 原始记录 + 私有 seal -> 时间范围/完整性评估 -> 业务预期匹配 -> rejected（保存原因，不冻结）或 accepted（唯一冻结）-> Agent 调查复用固定时间及选中样本 -> grade。成功后同一预期的再次轮询返回已接受记录，不产生额外调用或改变时间。

- 轮询和调查调用归档分别是 metric-tool-calls.json / agent-tool-calls.json；前者每条关联 poll_acceptance、business_expectation_status；证据归档中保留完整原始数据，即使不适用于 RCA。
- 轮询开始和结束必须位于事件结束后 12 秒宽限期（前置范围/时间门禁仍要求采样在事件后）；网络缓慢可能超过截止，超时返回不能冻结，HTTP 请求本身保留原有超时而非强制取消。
- Agent 在接受锚点后允许延迟回读历史查询（不是以当前时间重新查询）；初始单次 collect 用于原有 scope 校验测试，但不能单独满足完整 RCA grade。
- EvidenceSeal 包含所有公开元数据、类型、标识、URI、范围、时间、状态及 payload。仅可信控制器可在接受/拒绝状态变更时重新 seal；校验失败保持拒绝。它是内存内完整性信任锚，不是签名或外部存储持久证明，也不认证 Prometheus 服务端。
- 原有日志/trace/源码关联策略未放宽；同标签伪造、生产级多租户隔离、真实模型语义 RCA 保持未验证。

## RED / GREEN 实测

|套件|修复前|修复后|
|---|---|---|
|独立审核原件 5 项|3 passed, 2 failed|5 passed|
|新增边界首批 18 项|18 failed|18 passed|
|进一步边界 9 项|新增验证，未在旧接口执行|9 passed|
|聚焦（含原 30 项）|旧基线 30 passed|62 passed|
|全量（原 35 + 新 32）|旧基线 35 passed|67 passed|
|make test|旧基线通过|67 passed|
|SQLite 真实 HTTP 三轮|旧基线通过|3/3 passed|
|compileall|旧基线通过|PASS|
|本地 Docker|无 Docker|BLOCKED；不能宣称本地真实标准实验通过|

原始失败记录 [审核原件](review-round1-red.txt)、[新增边界](review-round1-boundary-red.txt)。标准 CI 显式运行审核原件与边界测试，再执行完整三轮真实实验、归档 JUnit 和证据。最新 CI 及独立 artifact 审计记录见 [PR #2](https://github.com/devotionn/Agentic-SRE-Lab/pull/2)；旧 SHA 的通过不作为本次验收依据。

无需模型即可执行：

```bash
python -m pytest -q tests/test_sre_review.py tests/test_sre_review_boundaries.py
make test
python scripts/audit_review_artifact.py /path/to/standard-evidence.zip --expected-tests 62
```

审计脚本只依赖标准库，不调用 Gateway 或 assess；重算 raw SHA256 并核验记录、原始样本时间、精确目标、业务期望、轮询日志、三轮九个 release 结果和 JUnit。真实模型未运行。PR 保持 Draft，等待第二轮独立审核。
