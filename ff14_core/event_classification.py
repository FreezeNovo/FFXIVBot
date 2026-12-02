"""按单个时间段归类，保留活动与维护的独立路由。"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Iterable

from .source_models import ClassifiedEventCandidate, EventCandidate


CALENDAR_CATEGORIES = {
    "seasonal_event": "季节活动",
    "live_broadcast": "直播／转播",
    "other_activity": "其他活动",
    "maintenance": "维护",
}

_CN_PERIOD = re.compile(
    r"(?P<other_activity>礼包(?:限时)?(?:售卖|发售|上架|购买)|(?:售卖|发售|促销|商城)时间)"
    r"|(?P<seasonal_event>季节活动|游戏内联动|联动(?:活动)?(?:开启|开放|任务|副本|玩法))"
    r"|(?P<live_broadcast>直播时间|直播日程|转播时间|转播日程)"
)
_NA_PERIOD = re.compile(
    r"\b(?P<other_activity>sale period|sales period|pre-?order period|purchase period|online store sale)\b"
    r"|\b(?P<seasonal_event>seasonal event|(?:collaboration|crossover) event period"
    r"|in-game (?:collaboration|crossover)(?: event)?|(?:collaboration|crossover) quest)\b"
    r"|\b(?P<live_broadcast>live\s*stream(?:ing)?(?: schedule)?|broadcast schedule|stream schedule)\b",
    re.IGNORECASE,
)
_NA_TITLES = {
    "live_broadcast": re.compile(r"\b(?:live\s*stream(?:ing)?|(?:stream|broadcast) schedule)\b", re.IGNORECASE),
    "seasonal_event": re.compile(r"\bseasonal event\b", re.IGNORECASE),
}


def classify_period(
    *, kind: str, label: str, title: str, region: str, context: str = "",
) -> tuple[str, str]:
    """返回稳定类别与说明，兼容只保留原题和时间标签的旧记录。"""

    if kind == "maintenance":
        return "maintenance", "官方维护正文包含明确时间范围。"
    if kind == "live_stream":
        return "live_broadcast", f"正文使用“{label}”标签。"
    if kind == "operational":
        return "other_activity", f"正文使用“{label}”标签。"
    pattern = _NA_PERIOD if region == "global-na" else _CN_PERIOD
    # 优先使用本时间段的标签，其次使用紧邻区间的最近一处明确描述。
    # 国服解析器可能把“联动开放时间”拆成前缀“联动”和标签“开放时间”。
    period_text = context + label if region == "cn" else context
    for evidence in (label, period_text):
        matches = list(pattern.finditer(evidence))
        if matches:
            match = matches[-1]
            return match.lastgroup, f"该时间段的正文证据为“{match.group()}”。"
    if region == "global-na":
        for code, title_pattern in _NA_TITLES.items():
            if title_pattern.search(title):
                return code, "公告标题明确标注活动类型。"
    else:
        if "直播" in title or "转播" in title:
            return "live_broadcast", "公告标题明确标注直播／转播。"
        if "季节活动" in title:
            return "seasonal_event", "公告标题明确标注季节活动。"
    return "other_activity", "正文包含明确时间，未确认是季节活动或直播／转播。"


def classify_event_candidate(candidate: EventCandidate) -> ClassifiedEventCandidate:
    classification, reason = classify_period(
        kind=candidate.kind,
        label=candidate.label,
        title=candidate.title,
        region=candidate.region,
        context=candidate.period_context,
    )
    maintenance = candidate.kind == "maintenance"
    return ClassifiedEventCandidate(
        candidate=candidate,
        classification=classification,
        classification_label=CALENDAR_CATEGORIES[classification],
        routing="maintenance_candidate" if maintenance else "calendar_candidate",
        routing_label="维护候选" if maintenance else "日历候选",
        reason=reason,
    )


def classify_event_periods(candidates: Iterable[EventCandidate]) -> tuple[ClassifiedEventCandidate, ...]:
    """重复时间证据合并，同一时间的不同类别各自保留。"""
    results = []
    seen: dict[str, set[str]] = {}
    for candidate in candidates:
        classified = classify_event_candidate(candidate)
        categories = seen.setdefault(candidate.candidate_id, set())
        if classified.classification in categories:
            continue
        if categories:
            # Keep existing single-period IDs when a second use of the same range is discovered.
            classified = replace(classified, candidate=replace(
                candidate, candidate_id=f"{candidate.candidate_id}-{classified.classification}",
            ))
        categories.add(classified.classification)
        results.append(classified)
    return tuple(results)
