# ADR 0002：正式实验 profile

使用实际 PostgreSQL/psycopg pool、Prometheus、Alertmanager、OTel SDK + OTLP HTTP + Jaeger。选择单服务优先，不启动无关业务组件。Compose 仅绑定本机端口；服务非 root、只读、无 Docker socket。构建上下文由可信控制器按固定 Git SHA 提取，校验容器源码哈希；独立实验清理卷。直接依赖固定版本（不是最新版），镜像 tag 尚待 CI 拉取确认，传递依赖和镜像 digest 锁定尚未完成。Jaeger 暂代 Tempo，避免额外 Collector 服务；Loki 和多服务调用链仍未接入。
