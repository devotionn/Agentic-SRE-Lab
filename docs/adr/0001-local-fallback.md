# ADR 0001：本地轻量实验

Docker 不可用且直接 Git 网络 DNS 失败。先保留标准库 HTTP/SQLite 实验，通过 Git Data API 重建远程版本，使用 CI 验证。正式 PostgreSQL 和遥测栈为独立标准 profile。不得将本地阈值称为 Alertmanager 告警。
