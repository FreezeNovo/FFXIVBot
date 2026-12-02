Status: ready-for-agent
Category: enhancement

# 移除群摘要类型筛选

核对群设置表单、策略读写、手动查询、预览及定时摘要。用含旧分类限制的合成群策略验证所有符合条件的活动均可查询，维护单独路由，区域、时间窗口和逐活动新鲜度仍生效。

## Comments

2026-11-28 已完成。[查询与投递回归](../../../tests/test_calendar_filters.py)通过旧分类限制造数，覆盖命令分页、预览与模拟定时投递，同时验证区域、窗口、新鲜度和维护路由。[群设置回归](../../../tests/test_web_access.py)覆盖表单和 API。
