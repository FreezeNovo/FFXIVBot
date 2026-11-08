import json
from pathlib import Path
import tempfile
import unittest

from ff14_core.sources import ChinaNewsDetailApi, ChinaNewsDetailService, HttpResponse, PARSER_VERSION
from ff14_core.source_models import SourceDocument
from ff14_core.storage import StateStore
from ff14_web.app import create_app


class RedirectDetailTests(unittest.TestCase):
    def test_empty_content_with_official_outlink_is_manual_only_not_repeated_failure(self):
        payload = (Path(__file__).parent / 'fixtures' / 'china_news_detail_392112.json').read_bytes()
        data = json.loads(payload)['Data']
        class Transport:
            def get(self, url):
                return HttpResponse(200, payload)
        with tempfile.TemporaryDirectory() as directory:
            store = StateStore(Path(directory) / 'test.sqlite3')
            store.initialize()
            document = SourceDocument('china_news_api', str(data['Id']), data['Title'], data['OutLink'],
                data['PublishDate'], None, data['CategoryCode'], data['Summary'], None)
            store.record_source_success(source_id='china_news_api', display_name='CN', http_status=200,
                raw_payload=payload, documents=(document,))
            result = ChinaNewsDetailService(store, Transport()).refresh_cached_documents()
            self.assertEqual(result.failure_count, 0)
            self.assertFalse(store.get_event_candidates('china_news_api'))
            record = store.get_event_verification('china_news_api', str(data['Id']))
            self.assertEqual(record['error_kind'], 'manual_only')
            self.assertIsNone(record['last_success_at'])
            self.assertFalse(store.get_documents_needing_detail_review('china_news_api', parser_version=PARSER_VERSION))
            endpoint = next(r.endpoint for r in create_app(store).routes if r.path == '/sources')
            html = endpoint().body.decode()
            self.assertIn('manual_only', html)
            self.assertIn('外链正文需人工核查', html)
            self.assertIn(data['OutLink'], html)
            with store._connection() as connection:
                self.assertEqual(connection.execute('SELECT parse_status FROM source_document_detail').fetchone()[0], 'manual_only')
                self.assertTrue(connection.execute("SELECT 1 FROM source_snapshot WHERE source_id LIKE '%/redirect/%' AND payload=?", (payload,)).fetchone())

    def test_missing_content_without_a_valid_redirect_still_fails(self):
        for link in ('', 'javascript:alert(1)', '/relative'):
            class Transport:
                def get(self, url):
                    return HttpResponse(200, json.dumps({'Code':'0','Data':{'Id':1,'Content':'','OutLink':link}}).encode())
            with self.subTest(link=link), self.assertRaisesRegex(ValueError, '缺少 Content'):
                ChinaNewsDetailApi().fetch(Transport(), '1')

    def test_redirect_preserves_previous_events_and_same_body_can_recover(self):
        body = (Path(__file__).parent / 'fixtures' / 'china_news_detail_394486.json').read_bytes()
        payload = json.loads(body)
        class Transport:
            def get(self, url):
                return HttpResponse(200, json.dumps(payload).encode())
        with tempfile.TemporaryDirectory() as directory:
            store = StateStore(Path(directory) / 'test.sqlite3')
            store.initialize()
            data = payload['Data']
            document = SourceDocument('china_news_api', str(data['Id']), data['Title'], 'https://example.invalid/article',
                data['PublishDate'], None, data['CategoryCode'], None, None)
            store.record_source_success(source_id='china_news_api', display_name='CN', http_status=200,
                raw_payload=body, documents=(document,))
            service = ChinaNewsDetailService(store, Transport())
            service.refresh_document(document)
            original = store.get_event_candidates('china_news_api')
            last_success = store.get_event_verification('china_news_api', document.document_id)['last_success_at']
            content = data['Content']
            data['Content'] = ''
            data['OutLink'] = 'https://example.invalid/external'
            service.refresh_document(document)
            self.assertEqual(store.get_event_candidates('china_news_api'), original)
            self.assertEqual(store.get_event_verification('china_news_api', document.document_id)['last_success_at'], last_success)
            data['Content'] = content
            service.refresh_document(document)
            self.assertEqual(store.get_detail_parse_status('china_news_api', document.document_id), 'parsed')
            self.assertIsNone(store.get_event_verification('china_news_api', document.document_id)['error_kind'])
