from html.parser import HTMLParser
from datetime import date
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch
from pathlib import Path
import tempfile
import unittest

from ff14_core.storage import StateStore
from ff14_web.app import create_app, _format_range, _render_calendar_entry, _parse_month
from ff14_core.source_models import CalendarEntry


class LayoutParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.shells = 0
        self.navigation = False

    def handle_starttag(self, tag, attrs):
        classes = dict(attrs).get('class', '').split()
        if tag == 'main' and 'app-shell' in classes:
            self.shells += 1
        if tag == 'nav' and 'topnav' in classes:
            self.navigation = True


class WebLayoutTests(unittest.TestCase):
    def test_default_month_uses_beijing_day_at_the_year_boundary(self):
        with patch('ff14_web.app.datetime') as clock:
            clock.now.return_value = datetime.fromisoformat('2027-01-01T00:30:00+08:00')
            self.assertEqual(_parse_month(None).first_day, date(2027, 1, 1))
            clock.now.assert_called_with(ZoneInfo('Asia/Shanghai'))

    def test_utc_event_times_display_in_beijing_including_cross_day(self):
        entry = CalendarEntry('fixture', 'fixture', 'https://example.invalid', '测试', '日历候选',
            '2026-10-27T16:30:00+00:00', '2026-10-28T18:00:00+00:00', 'fixture')
        self.assertIn('00:30', _render_calendar_entry(entry, date(2026, 10, 28), show_region=True))
        self.assertEqual(_format_range(entry.start_at, entry.end_at), '2026-10-28 00:30 至 2026-10-29 02:00')

    def test_management_pages_use_the_shared_styled_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            store = StateStore(Path(directory) / 'test.sqlite3')
            store.initialize()
            store.save_onebot_group('12345', enabled=True)
            routes = {r.path: r.endpoint for r in create_app(store).routes if hasattr(r, 'methods')}
            self.assertNotIn('/news', routes)
            access = routes['/access']().body.decode()
            self.assertIn('data-news-group="12345"', access)
            self.assertNotIn('href="/news"', access)
            for path in ('/settings', '/sources', '/articles', '/access'):
                with self.subTest(path=path):
                    html = routes[path]().body.decode()
                    parser = LayoutParser()
                    parser.feed(html)
                    self.assertEqual(parser.shells, 1, path)
                    self.assertTrue(parser.navigation, path)
