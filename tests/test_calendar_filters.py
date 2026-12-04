import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from html.parser import HTMLParser
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from ff14_app.migration_preview import preview_migration
from ff14_core.application import CoreApplication
from ff14_core.calendar import ActivityDigestWorkflow, CalendarQueryService
from ff14_core.config import AppConfig
from ff14_core.messaging import CommandRequest, SendResult
from ff14_core.source_models import ActivityDigestPolicy, ChinaNewsDetail, ClassifiedEventCandidate, EventCandidate, MaintenancePolicy, SourceDocument
from ff14_core.storage import StateStore
from ff14_web.app import create_app
from test_calendar import FakeMessaging


NOW = datetime.fromisoformat("2026-11-28T12:00:00+00:00")


class MonthMarkup(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.categories = []
        self.links = {}
        self.entries = {}
        self.day = None
        self.read_day = False
        self.feed(page.body.decode())

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "div" and attrs.get("class") == "day-number":
            self.read_day = True
        if tag == "input" and attrs.get("type") == "checkbox" and attrs.get("name") == "category":
            self.categories.append((attrs["value"], "checked" in attrs))
        if tag == "a":
            if "aria-label" in attrs:
                self.links[attrs["aria-label"]] = attrs["href"]
            if attrs.get("class", "").startswith("calendar-entry"):
                self.entries.setdefault(attrs["href"], []).append((self.day, attrs["class"]))

    def handle_data(self, data):
        if self.read_day:
            self.day = int(data)
            self.read_day = False


class CalendarFilterTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "fixture.sqlite3"
        self.store = StateStore(self.database)
        self.store.initialize()
        self.target = self.store.save_onebot_group("12345", enabled=True)
        self.policy = ActivityDigestPolicy(enabled=True, regions=("cn",), ending_window_minutes=60)
        self.store.set_activity_digest_policy(self.target.target_id, self.policy)
        with self.store._connection() as connection:
            connection.execute("UPDATE activity_digest_policy SET classification_codes_json = ?",
                               ('["seasonal_event"]',))
            connection.execute("INSERT INTO calendar_category_policy VALUES (?, 0, ?)",
                               ("其他运营活动", NOW.isoformat()))

    def record(self, identifier, title, *, region="cn", classification="other_operational",
               label="活动时间", start_day=28, kind="activity", verified_at=NOW, days=2):
        source = "china_news_api" if region == "cn" else "lodestone_topics"
        start = NOW.replace(day=start_day, hour=8)
        end = start + timedelta(days=days)
        url = f"https://example.invalid/{identifier}"
        document = SourceDocument(source, identifier, title, url, NOW.isoformat(), None, None, None, None)
        candidate = EventCandidate(source, identifier, title, "fixture", kind, label, f"fixture {identifier}",
                                   start.isoformat(), end.isoformat(), "UTC", "explicit", region=region)
        maintenance = kind == "maintenance"
        classified = ClassifiedEventCandidate(
            candidate, classification, "维护" if maintenance else "其他运营活动",
            "maintenance_candidate" if maintenance else "calendar_candidate",
            "维护候选" if maintenance else "日历候选", "fixture",
        )
        with patch("ff14_core.storage.utc_now_text", return_value=verified_at.isoformat()):
            self.store.record_source_success(source_id=source, display_name=region, http_status=200,
                                             raw_payload=b"fixture", documents=(document,))
            self.store.record_china_detail_success(
                ChinaNewsDetail(source, identifier, title, NOW.isoformat(), f"<p>{identifier}</p>", identifier),
                (classified,), "china-time-v4" if region == "cn" else "na-time-v1",
            )
        return url

    def test_month_combines_region_and_category_and_keeps_choice_on_month_links(self):
        cn = self.record("cn", "同名活动", classification="collaboration_event", label="联动开启时间")
        na = self.record("na", "同名活动", region="global-na", classification="seasonal_event", start_day=29)
        sale = self.record("sale", "礼包售卖")
        cn_maintenance = self.record("cn-maint", "服务器重启", classification="maintenance", kind="maintenance")
        na_maintenance = self.record("na-maint", "NA worlds restart", classification="maintenance",
                                     kind="maintenance", region="global-na", start_day=30)
        month = next(route.endpoint for route in create_app(self.store).routes if route.path == "/")
        default = month("2026-11")
        default_html = default.body.decode()
        markup = MonthMarkup(default)
        self.assertEqual(markup.categories, [("seasonal_event", True), ("live_broadcast", True),
                                             ("other_activity", True), ("maintenance", True)])
        self.assertEqual(set(markup.entries), {cn, na, sale, cn_maintenance, na_maintenance})
        self.assertEqual(markup.entries[cn][0][0], 28)
        self.assertEqual(markup.entries[na][0][0], 29)
        self.assertIn('<span class="entry-label">国服</span>', default_html)
        self.assertIn('<span class="entry-label">NA</span>', default_html)
        for url, label in ((cn_maintenance, "国服 · 维护"), (na_maintenance, "NA · 维护")):
            self.assertIn("category-maintenance", markup.entries[url][0][1])
            self.assertIn(f'<span class="entry-label">{label}</span>', default_html)
        self.assertEqual(set(MonthMarkup(month("2026-11", category=["seasonal_event"])).entries), {cn, na})
        self.assertEqual(set(MonthMarkup(month("2026-11", "cn", ["seasonal_event"])).entries), {cn})

        filtered = MonthMarkup(month("2026-11", "global-na", ["", "maintenance"]))
        self.assertEqual(set(filtered.entries), {na_maintenance})
        self.assertEqual(filtered.categories[-1], ("maintenance", True))
        query = parse_qs(urlsplit(filtered.links["下个月"]).query)
        next_page = month(query["month"][0], query["region"][0], query["category"])
        self.assertEqual(set(MonthMarkup(next_page).entries), {na_maintenance})
        self.assertEqual(set(MonthMarkup(month("2026-11")).entries), set(markup.entries))
        empty = month("2026-11", category=[""])
        self.assertFalse(MonthMarkup(empty).entries)
        self.assertIn("本月没有符合筛选条件的条目", empty.body.decode())
        self.assertEqual(self.store.get_activity_digest_policy(self.target.target_id), self.policy)
        with self.store._connection() as connection:
            self.assertEqual(connection.execute("SELECT included FROM calendar_category_policy").fetchall(), [(0,)])

    def test_summary_preview_command_and_dispatch_ignore_legacy_type_but_respect_region_time_and_age(self):
        self.record("seasonal", "季节庆典", classification="seasonal_event")
        self.record("pack", "纪念礼包")
        self.record("stale", "过旧活动", verified_at=NOW - timedelta(hours=73))
        self.record("far", "窗口外活动", start_day=11, days=1)
        self.record("na", "Other region", region="global-na")
        self.record("maintenance", "维护公告", classification="maintenance", kind="maintenance")
        self.record("upcoming-maint", "未来维护", classification="maintenance", kind="maintenance", start_day=29)
        self.record("na-maint", "未订区域维护", region="global-na", classification="maintenance", kind="maintenance")
        for index in range(8):
            self.record(f"other-{index}", f"运营活动{index} " + "长标题" * 35)

        app = CoreApplication.create(AppConfig(self.database))
        app.start()
        preview = app.digest_workflow.preview(self.target, now=NOW)
        self.assertIn("纪念礼包", preview)
        self.assertIn("过旧活动", preview)
        self.assertIn("运营活动7", preview)
        self.assertIn("维护公告", preview)
        self.assertIn("未来维护", preview)
        for excluded in ("窗口外活动", "Other region", "未订区域维护"):
            self.assertNotIn(excluded, preview)
        self.store.set_owner_user_id("fixture-owner")
        request = CommandRequest(self.target, "fixture-owner", None, "活动")
        with patch.object(app.digest_workflow, "preview", partial(app.digest_workflow.preview, now=NOW)):
            result = asyncio.run(app.command_service.handle(request))
        self.assertTrue(result.followups)
        self.assertEqual("\n".join(message.text for message in (result.message, *result.followups)), preview)

        port = FakeMessaging()
        asyncio.run(app.digest_workflow.tick(port, now=NOW))
        posted = "\n".join(message for _, message in port.sent)
        for included in ("维护公告", "未来维护", "季节庆典", "纪念礼包", "运营活动7", "另有 1 项信息因过旧或未核实未展示"):
            self.assertIn(included, posted)
        for excluded in ("窗口外活动", "Other region", "未订区域维护", "过旧活动"):
            self.assertNotIn(excluded, posted)
        self.assertTrue(all(len(message) <= 900 for _, message in port.sent))

    def test_sent_maintenance_reminder_does_not_consume_digest_entry(self):
        with patch("ff14_core.storage.utc_now_text", return_value=(NOW - timedelta(days=1)).isoformat()):
            self.store.set_maintenance_policy(self.target.target_id, MaintenancePolicy(enabled=True))
        self.record("cn-maint", "国服停机", classification="maintenance", kind="maintenance")
        self.record("na-maint", "NA 停机", classification="maintenance", kind="maintenance", region="global-na")
        self.store.set_activity_digest_policy(self.target.target_id, replace(self.policy, regions=("cn", "global-na")))
        app = CoreApplication.create(AppConfig(self.database))
        port = FakeMessaging()
        asyncio.run(app.maintenance_workflow.tick(port, now=NOW))
        self.assertEqual(len(port.sent), 1)
        self.assertIn("国服停机", port.sent[0][1])
        asyncio.run(app.digest_workflow.tick(port, now=NOW))
        digest = "\n".join(text for _, text in port.sent[1:])
        for marker in ("【维护】C-国服停机", "【维护】NA-NA 停机", "开始时间: 2026/11/28 16:00 北京时间",
                       "结束时间: 2026/11/30 16:00 北京时间"):
            self.assertIn(marker, digest)
        self.assertEqual(asyncio.run(app.digest_workflow.tick(port, now=NOW)), 0)

    def test_legacy_database_copy_preserves_schedule_and_frozen_delivery_pages(self):
        self.record("seasonal", "季节庆典", classification="seasonal_event")
        self.record("pack", "历史隐藏礼包")
        completed = self.store.save_onebot_group("54321", enabled=True)
        schedule = replace(self.policy, digest_hour=19, digest_minute=45)
        self.store.set_activity_digest_policy(completed.target_id, schedule)
        window_key = NOW.date().isoformat()
        for target, pages in ((self.target, ("已发送第一页", "原批次第二页")), (completed, ("当天已发送",))):
            entries = CalendarQueryService(self.store).query(target, now=NOW).ongoing
            for index, message in enumerate(pages):
                key = f"activity_digest:{target.target_id}:{window_key}:{index}"
                notification = self.store.create_notification_candidate(
                    business_key=key, target_id=target.target_id, stream="activity_digest", window_key=window_key,
                    message_text=message, kind="digest", region='["cn"]', expires_at="2026-11-28T16:00:00+00:00",
                )
                self.store.save_digest_members(key, entries[:1])
                if index == 0:
                    claim = self.store.claim_notification(notification, now=NOW)
                    self.store.finish_delivery_attempt(claim.attempt_id, SendResult(True, "fixture-old"))

        copy = self.database.with_name("preview.sqlite3")
        report = preview_migration(self.database, copy)
        self.assertEqual((report["previous_schema"], report["preview_schema"]), ("24", "24"))
        for _ in range(2):
            upgraded = StateStore(copy)
            upgraded.initialize()
            self.assertEqual(upgraded.recover_interrupted_deliveries(), 0)
            self.assertEqual(upgraded.get_activity_digest_policy(completed.target_id), schedule)
            self.assertEqual(upgraded.get_event_candidates("china_news_api"),
                             self.store.get_event_candidates("china_news_api"))
            upgraded.validate_integrity()

        workflow = ActivityDigestWorkflow(upgraded, CalendarQueryService(upgraded))
        self.assertIn("历史隐藏礼包", workflow.preview(self.target, now=NOW))
        self.assertEqual(workflow.plan_due(now=NOW), 0)
        port = FakeMessaging()
        asyncio.run(workflow.tick(port, now=NOW))
        self.assertEqual(port.sent, [("12345", "原批次第二页")])
        restarted = StateStore(copy)
        restarted.initialize()
        asyncio.run(ActivityDigestWorkflow(restarted, CalendarQueryService(restarted)).tick(port, now=NOW))
        self.assertEqual(port.sent, [("12345", "原批次第二页")])
        self.assertEqual(len(restarted.list_deliveries()), 3)
        self.assertTrue(all(record.status == "sent" and record.attempts == 1 for record in restarted.list_deliveries()))
        self.assertEqual(len(self.store.list_pending_notifications()), 1)
