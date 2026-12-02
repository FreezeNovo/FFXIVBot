Status: ready-for-agent
Category: enhancement

# 统一国服与 NA 的月历分类

以固定中英文样本覆盖短期联动、礼包售卖、模糊标题、直播及维护。覆盖同文多时段分别分类、沿用原题，以及开放结束条件。明确旧候选如何使用新分类；如需重新解析，限定范围并验证失败保留最后有效快照。

## Comments

2026-11-28 已完成。[中英文固定样本](../../../tests/test_event_classification.py)覆盖同篇多区间、同一日期的不同类别、模糊标题、维护、直播及开放结束条件。[旧 NA 复查回归](../../../tests/test_p3_na_freshness.py)覆盖解析失败保留有效快照与恢复后更新类别。
