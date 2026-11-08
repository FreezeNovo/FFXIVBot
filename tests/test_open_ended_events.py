from datetime import datetime
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ff14_core.china_events import extract_plain_text, parse_event_candidates
from ff14_core.sources import ChinaNewsDetailService, HttpResponse
from ff14_core.source_models import SourceDocument, ActivityDigestPolicy
from ff14_core.storage import StateStore
from ff14_core.calendar import CalendarQueryService, ActivityDigestRenderer, ActivityDigestWorkflow
from ff14_web.app import create_app


FIXTURE = Path(__file__).parent / 'fixtures' / 'china_news_detail_394486.json'
NOW = datetime.fromisoformat('2026-11-09T12:00:00+00:00')


class DetailTransport:
    def __init__(self):
        self.payload = json.loads(FIXTURE.read_text())
        self.error = None

    def get(self, url):
        if self.error:
            raise self.error
        return HttpResponse(200, json.dumps(self.payload).encode())


class OpenEndedEventTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.clock = patch('ff14_core.storage.utc_now_text', return_value=NOW.isoformat())
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.store = StateStore(Path(self.directory.name) / 'test.sqlite3')
        self.store.initialize()
        self.transport = DetailTransport()
        data = self.transport.payload['Data']
        self.document = SourceDocument('china_news_api', str(data['Id']), data['Title'],
            'https://ff.web.sdo.com/web8/index.html#/newstab/newscont/394486',
            data['PublishDate'], None, data['CategoryCode'], None, None)
        self.store.record_source_success(source_id=self.document.source_id, display_name='CN',
            http_status=200, raw_payload=b'fixture', documents=(self.document,))
        self.service = ChinaNewsDetailService(self.store, self.transport)
        self.target = self.store.save_onebot_group('12345', enabled=True)
        self.store.set_activity_digest_policy(self.target.target_id, ActivityDigestPolicy(enabled=True))

    def test_official_keybound_event_retains_unknown_end(self):
        data = json.loads(FIXTURE.read_text())['Data']
        candidates = parse_event_candidates(
            source_id='china_news_api', document_id=str(data['Id']),
            title=data['Title'], content_text=extract_plain_text(data['Content']),
        )
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].start_at, '2026-10-28T16:00:00+08:00')
        self.assertIsNone(candidates[0].end_at)
        self.assertEqual(candidates[0].end_condition, '8.0版本更新维护前')
        self.assertIn('8.0版本更新维护前', candidates[0].evidence_text)

    def test_detail_to_calendar_and_digest_survives_restart_and_repeat(self):
        self.assertEqual(self.service.refresh_document(self.document), 1)
        original = self.store.get_event_candidates('china_news_api')[0].candidate
        self.assertIsNone(original.end_at)
        self.assertEqual(original.start_at, '2026-10-28T08:00:00+00:00')
        self.assertEqual(self.service.refresh_document(self.document), 0)
        self.store.initialize()
        self.assertEqual(self.store.get_event_candidates('china_news_api')[0].candidate, original)
        routes = {r.path: r.endpoint for r in create_app(self.store).routes if hasattr(r, 'methods')}
        html = routes['/']('2026-11').body.decode()
        self.assertIn('魔光键影', html)
        self.assertIn('结束时间待定', html)
        self.assertIn('8.0版本更新维护前', html)
        self.assertNotIn('魔光键影', routes['/']('2026-09').body.decode())
        digest = CalendarQueryService(self.store).query(self.target, now=NOW, automatic=True)
        self.assertEqual(len(digest.ongoing), 1)
        self.assertFalse(digest.ending)
        text = ActivityDigestRenderer().render(digest)
        self.assertIn('结束时间待定：8.0版本更新维护前', text)
        self.assertNotIn('None', text)
        flow = ActivityDigestWorkflow(self.store, CalendarQueryService(self.store))
        flow.plan_due(now=NOW)
        self.assertEqual(len(self.store.list_pending_notifications(stream='activity_digest')), 1)
        self.store.initialize()
        flow.plan_due(now=NOW)
        self.assertEqual(len(self.store.list_pending_notifications(stream='activity_digest')), 1)

    def test_unknown_end_is_upcoming_then_ongoing_never_ending(self):
        self.service.refresh_document(self.document)
        query = CalendarQueryService(self.store)
        future = query.query(self.target, now=datetime.fromisoformat('2026-10-28T07:59:00+00:00'))
        self.assertEqual(len(future.upcoming), 1)
        self.assertIn('开始时间: 2026/10/28 16:00', ActivityDigestRenderer().render(future))
        started = query.query(self.target, now=datetime.fromisoformat('2026-10-28T08:00:00+00:00'))
        self.assertEqual(len(started.ongoing), 1)
        self.assertFalse(started.ending)

    def test_later_exact_end_replaces_open_end_without_duplicates(self):
        self.service.refresh_document(self.document)
        self.transport.payload['Data']['Content'] = self.transport.payload['Data']['Content'].replace(
            '8.0版本更新维护前', '2026年11月10日16:00')
        self.assertEqual(self.service.refresh_document(self.document), 1)
        candidates = self.store.get_event_candidates('china_news_api')
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].candidate.end_at, '2026-11-10T08:00:00+00:00')
        self.assertEqual(candidates[0].candidate.end_condition, '')
        self.assertFalse(CalendarQueryService(self.store).query(self.target,
            now=datetime.fromisoformat('2026-11-11T00:00:00+00:00')).ongoing)

    def test_failure_and_parse_zero_preserve_last_valid_and_age_out(self):
        self.service.refresh_document(self.document)
        original = self.store.get_event_candidates('china_news_api')
        self.transport.error = TimeoutError('fixture timeout')
        self.service.refresh_cached_documents()
        self.assertEqual(self.store.get_event_candidates('china_news_api'), original)
        self.transport.error = None
        self.transport.payload['Data']['Content'] = '<p>活动时间另行公告</p>'
        self.service.refresh_document(self.document)
        self.assertEqual(self.store.get_event_candidates('china_news_api'), original)
        self.assertEqual(self.store.get_event_verification('china_news_api', '394486')['error_kind'], 'parse_zero')
        later = datetime.fromisoformat('2026-11-12T12:00:00+00:00')
        query = CalendarQueryService(self.store)
        self.assertEqual(query.query(self.target, now=later, automatic=True).excluded_count, 1)
        manual = query.query(self.target, now=later)
        self.assertEqual(len(manual.ongoing), 1)
        self.assertIn('数据年龄', ActivityDigestRenderer().render(manual))

    def test_only_supported_end_conditions_and_real_starts_are_accepted(self):
        for text in ('活动时间：即日起～8.0版本更新维护前',
                     '活动时间：2026年10月28日16:00～',
                     '活动时间：2026年10月28日16:00～另行通知',
                     '维护时间：2026年10月28日16:00～8.0版本更新维护前',
                     '活动时间：2026年2月30日16:00～8.0版本更新维护前'):
            with self.subTest(text=text):
                self.assertEqual(parse_event_candidates(source_id='fixture', document_id='1',
                    title='fixture', content_text=text), ())

    def test_cross_year_condition_is_retained_and_duplicate_evidence_deduplicates(self):
        text = '活动时间：2026年12月31日晚上11点～8.0版本更新维护前'
        candidates = parse_event_candidates(source_id='fixture', document_id='1', title='fixture',
            content_text=text + ' ' + text)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].start_at, '2026-12-31T23:00:00+08:00')
        with self.assertRaises(ValueError):
            replace(candidates[0], kind='maintenance')
