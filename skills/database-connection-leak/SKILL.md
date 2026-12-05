---
name: database-connection-leak
description: Investigate suspected connection checkout leaks using pool metrics, request evidence and versioned source.
---
# 数据库连接泄漏

区分连接未归还、数据库慢查询、连接上限、网络故障。池占用持续上升和 acquire 超时支持泄漏，但不能单独确认；核对实际发布源码与 get/return 路径。控制相同负载和池大小，比较缺陷与修复版；没有独立实验时保持 Probable 或 Unknown。
