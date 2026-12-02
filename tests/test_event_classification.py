from dataclasses import replace
from pathlib import Path
import unittest

from ff14_core.china_events import extract_plain_text, parse_event_candidates
from ff14_core.event_classification import classify_event_candidate
from ff14_core.na_events import parse_na_candidates
from ff14_core.source_models import SourceDocument


FIXTURES = Path(__file__).parent / "fixtures"


class CalendarClassificationTests(unittest.TestCase):
    def test_china_classifies_each_interval_and_keeps_original_title_and_end_condition(self):
        title = "异界联动与纪念礼包"
        html = (FIXTURES / "calendar-periods-cn.html").read_text(encoding="utf-8")
        candidates = parse_event_candidates(
            source_id="china_news_api", document_id="fixture-cn", title=title,
            content_text=extract_plain_text(html),
        )
        results = [classify_event_candidate(candidate) for candidate in candidates]
        self.assertEqual(
            {result.candidate.label: result.classification for result in results},
            {
                "活动开放时间": "seasonal_event", "售卖时间": "other_activity",
                "直播时间": "live_broadcast", "维护时间": "maintenance",
                "联动开启时间": "seasonal_event",
            },
        )
        self.assertTrue(all(result.candidate.title == title for result in results))
        open_ended = next(result.candidate for result in results if result.candidate.end_at is None)
        self.assertEqual(open_ended.end_condition, "8.0版本更新维护前")
        self.assertIn("联动开启时间", open_ended.evidence_text)
        maintenance = next(result for result in results if result.classification == "maintenance")
        self.assertEqual(maintenance.routing, "maintenance_candidate")
        self.assertTrue(all(result.routing == "calendar_candidate" for result in results if result != maintenance))

    def test_china_requires_more_than_collaboration_in_title(self):
        for title, category in (("限时联动", "other_activity"), ("【季节活动】冬季庆典", "seasonal_event")):
            with self.subTest(title=title):
                event, = parse_event_candidates(
                    source_id="china_news_api", document_id="fixture-cn", title=title,
                    content_text="活动时间：2026年11月28日12:00～2026年11月29日12:00",
                )
                self.assertEqual(classify_event_candidate(event).classification, category)

    def test_china_collaboration_opening_with_generic_time_label(self):
        for label in ("联动开放时间", "联动活动开放时间"):
            with self.subTest(label=label):
                candidate, = parse_event_candidates(
                    source_id="china_news_api", document_id="fixture-cn", title="联动公告",
                    content_text=f"{label}：2026年11月28日12:00～2026年11月30日12:00",
                )
                self.assertEqual(classify_event_candidate(candidate).classification, "seasonal_event")

    def test_na_multiple_dates_in_one_section_and_new_heading(self):
        document = SourceDocument(
            "lodestone_topics", "fixture-na", "November Schedule",
            "https://example.invalid/fixture-na", None, None, "Topics", None, None,
        )
        html = """<h4>Live Stream Schedule</h4>
            <p>November 28, 2026 at 1:00 a.m. to 2:00 a.m. (PST)</p>
            <p>November 29, 2026 at 1:00 a.m. to 2:00 a.m. (PST)</p>
            <h4>Optional Items</h4>
            <p>November 30, 2026 at 1:00 a.m. to 2:00 a.m. (PST)</p>
            <h4>Seasonal Event</h4>
            <p>December 1, 2026 at 1:00 a.m. to 2:00 a.m. (PST)</p>
            <p>December 2, 2026 at 1:00 a.m. to 2:00 a.m. (PST)</p>"""
        results = parse_na_candidates(document, html)
        self.assertEqual([item.classification for item in results], [
            "live_broadcast", "live_broadcast", "other_activity", "seasonal_event", "seasonal_event",
        ])

    def test_na_classifies_each_interval_in_english(self):
        document = SourceDocument(
            "lodestone_topics", "fixture-na", "A Crossover Celebration and Optional Items",
            "https://example.invalid/fixture-na", None, None, "Topics", None, None,
        )
        html = (FIXTURES / "calendar-periods-na.html").read_text(encoding="utf-8")
        results = parse_na_candidates(document, html)
        self.assertEqual([result.classification for result in results],
                         ["seasonal_event", "other_activity", "live_broadcast", "other_activity"])
        self.assertEqual(results[0].candidate.evidence_text, results[1].candidate.evidence_text)
        self.assertEqual(len({result.candidate.candidate_id for result in results}), 4)
        self.assertTrue(all(result.candidate.title == document.title for result in results))
        self.assertEqual(results[0].candidate.start_at, "2026-11-28T09:00:00+00:00")
        self.assertIn("(PST)", results[0].candidate.evidence_text)
        maintenance, = parse_na_candidates(
            replace(document, category="Maintenance"),
            "<h4>Date &amp; Time</h4><p>December 1, 2026 1:00 a.m. to 2:00 a.m. (PST)</p>",
        )
        self.assertEqual(maintenance.classification, "maintenance")
        self.assertEqual(maintenance.routing, "maintenance_candidate")


if __name__ == "__main__":
    unittest.main()
