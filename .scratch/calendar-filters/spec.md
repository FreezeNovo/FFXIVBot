# 活动摘要与月历调整

状态：已实施，离线验收记录见 [TODO.md](../../TODO.md#活动摘要与月历调整2026-11-28)。产品行为见 [GOAL.md](../../GOAL.md#月历分类与区域筛选)，查询与路由边界见 [ARCHITECTURE.md](../../ARCHITECTURE.md)。

调整前，摘要按群分类代码过滤，月历按全局标签策略过滤。维护者确认实际部署中各群均未限制活动类别。验收覆盖含历史筛选值的合成数据库。

## 实施与验收

- [移除群摘要类型筛选](issues/01-digest.md)
- [统一国服与 NA 的月历分类](issues/02-classification.md)
- [实现月历组合筛选与配色](issues/03-month-view.md)
- [验证旧库兼容与投递连续性](issues/04-upgrade.md)
