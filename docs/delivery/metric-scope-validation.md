# Evidence Scope & Freshness Validation 增量交付

## 基线（独立读取 7a65046392e4e4384f25024c676c18b3daf1c414）

- main d4f4d1f 仅 README；PR #1 开放、Draft，原分支 phase0-1/vertical-slice；真实 fixture 历史保留。
- 基线 local-regression run 47475353848、standard-infrastructure run 47475353868 均 success；标准工作流执行三轮。旧 STATUS 中“待 CI”已过时，但不是本增量的验证依据。
- 已实现/验证：真实 SQLite HTTP、三版本 PostgreSQL/Prometheus/Alertmanager/Jaeger、容器源码 hash；历史 CI 通过。
- 已实现但尚未验证：真实模型入口（手动 workflow，未运行）；配置不等于模型实验成功。系统级隔离、盲测、自主修复仍未完成。
- 根因：旧 standard/gateway.py 仅检查 success 和非空 result；validate 只验 hash/incident/release，不核验标签与时间；旧 standard/experiment.py 直接读取 result[0]，普通实验绕过 gateway。lab/evidence.py 是独立的 SQLite 文本指标适配器，不宣称具备 Prometheus 样本级语义。
- 复现：见 [六组原始结果](metric-scope-baseline.txt)、[自动化 RED 实测](metric-scope-red.txt)。原始契约 20 项：13 失败、7 通过；原有测试 7 通过。保留 RED commit。

## 证据生命周期

可信 Compose 配置 -> 请求事件窗口 -> 对固定指标集合发起带显式 time 的 instant query（range selector） -> 原始 matrix -> 逐指标精确标签匹配 -> 选最新原始样本 -> 时间与数值校验 -> 原始 JSON + SHA256 -> 可引用证据/拒绝原因 -> Agent 引用和覆盖门禁。普通实验和 live Agent 共用 StandardGateway；首次完整业务预期匹配且证据门禁通过后才固定求值时间，后续 Agent 不会读取其他时间窗口的最新状态。
 
- event time：请求开始到结束；sample time：range matrix values 中真实采样时间；query evaluation time：明确传入 Prometheus 的 time；collection time：控制器取证完成时间。
- job=payment、instance=payment:8080 来自版本化受信配置（与 prometheus.yml 一致）；四个必需指标，单目标严格匹配；混杂、重复、缺标签、未知指标名直接拒绝。
- scrape=2s，容许事件结束后最多 12s 取得快照；原始样本必须在事件结束之后（含边界）、不晚于求值时间，并且距求值不超过 6s；不使用 HTTP 接收时间作为采样时间。该策略面向事件后的累计计数，不是瞬时请求期间的时序重建。
- Prometheus 默认 lookback 5 分钟，instant vector 的查询时间与原始样本可不同；staleness 会使过期序列消失，也可能在默认 lookback 内返回较旧样本。官方 [query basics](https://prometheus.io/docs/prometheus/latest/querying/basics/) 与 [timestamp()](https://prometheus.io/docs/prometheus/latest/querying/functions/)；本实现选择一次 range matrix 查询（15s）避免值与 timestamp 两次独立查询的配对竞态。
- Collection status: ok/partial/failed；integrity status: verified/failed；scope/freshness: passed/failed/not_verified/not_evaluated；applicability: applicable/rejected；拒绝保留原始响应、原因及 artifact。超大证据按既有 60KB 限制仅保留错误。运行中保存 hash，避免同时篡改原文件和可见 hash 通过检查。
- 示例：event=[100,102]，query=106，sample=104，collection=106，接纳；sample=99 或 107，拒绝；query=106 但原始 sample=−3494，仍拒绝。
- 通过适用性和覆盖门禁只代表证据具备支持分析的最低条件，不保证 RCA 正确；同标签伪造、Prometheus 服务端篡改、指标与版本的密码学绑定未解决。不同 Compose run 依赖独立项目、固定端口、独立临时容器，禁止并行占用端口。同一标签的不同业务对象需要后续 run/release 标签与可信来源认证。轻量 SQLite 路径未升级为 Prometheus。
- 不使用真实模型；fake protocol 只验证决策门禁。原有日志、trace、源码关联不变。

## 验证矩阵与证据

|类别|覆盖|
|---|---|
|范围|正确、错误 instance/job/name、缺标签、混合和重复目标|
|完整性|必需指标缺失、空响应、NaN/Inf、重复样本、原始文件篡改及同时修改可见 digest|
|时间|过期、未来、结束边界、求值边界、vector 求值时间不能冒充原始采样时间、多样本、固定求值|
|业务路径|普通 evaluator metric_snapshot、同 Gateway 后续调查、无模型 grade、模拟 Agent 协议、真实 HTTP 查询参数结构|
|回归|原有 7 项、聚焦 pytest、全量 pytest、make test、compileall|

本地执行机没有 Docker，单轮实验与 make standard 均因 docker 命令不存在停止；不能宣称本地真实标准实验通过。GitHub Actions 必须另行验证本增量 SHA 的三轮实测及归档。历史 CI 不代替本次 CI。

第一轮独立审核修复与新增边界见 [审核记录](review-round1-hardening.md)。
