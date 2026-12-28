"""Check NOAA CPC ingestion offline, including malformed releases and cache fallback."""
import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modules.outlook import enso_index as roni


def html():
    headings = ''.join(f'<abbr>{s} <span>months</span></abbr>' for s in roni.SEASONS)
    def year(y, count):
        cells = ''.join(f'<td><span class="roni-normal">{m / 10:.1f}</span></td>'
                        for m in range(1, count + 1))
        return f'<tr><th scope="row"><p>{y}</p></th>{cells}</tr>'
    return ('ERSST.v6' + headings + ''.join(year(y, 12) for y in range(1950, 2000))
            + year(2000, 2)).encode()


class Roni(unittest.TestCase):
    def test_archived_noaa_comparison(self):
        report = json.loads((ROOT / 'tasks/AlgaDoc-alerts/AlgaDoc-RONI.json').read_bytes())
        with patch.object(roni, 'fetch', side_effect=AssertionError('offline network request')):
            data = roni.index()
        self.assertEqual(data['source'], report['source'])
        self.assertEqual(data['dataset'], report['dataset'])
        self.assertIn('1950-01', data['values'])
        self.assertIn('2026-10', data['values'])
        for month, reading in report['central_month'].items():
            self.assertEqual(data['values'][month], reading['value'])

    def test_no_retrospective_flags_used(self):
        data = roni.parse(html(), dt.date(2000, 4, 5))
        self.assertEqual(data['values']['1999-12'], 1.2)
        self.assertEqual(data['values']['2000-02'], .2)
        self.assertEqual(len(data['values']), 602)
        self.assertEqual(data['values'], roni.parse(html().replace(b'normal', b'warm'),
                                                  dt.date(2000, 4, 5))['values'])

    def test_unusable_series(self):
        source = html()
        for old, new in [(b'ERSST.v6', b'ERSST.v7'), (b'DJF', b'JFM'), (b'0.1', b'NaN'),
                         (b'0.1', b'-99.9'), (b'0.1', b'-9.9'), (b'0.1', b''),
                         (b'1953', b'1954'), (b'<td>', b'')]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                roni.parse(source.replace(old, new, 1), dt.date(2000, 4, 5))
        # A centred February value requires all of March to have elapsed.
        with self.assertRaises(ValueError):
            roni.parse(source, dt.date(2000, 3, 31))

    def test_live_cache_never_replaces_offline_series(self):
        previous = roni.parse(html(), dt.date(2000, 4, 5))
        fresh = roni.parse(html(), dt.date(2000, 4, 6))
        with tempfile.TemporaryDirectory() as root, \
                patch.object(roni, 'CACHE', Path(root) / 'AlgaDoc-roni.json'), \
                patch.object(roni, '_packaged', return_value=previous), \
                patch.object(roni, 'today', return_value=dt.date(2000, 4, 6)) as date, \
                patch.object(roni, 'fetch', return_value=fresh) as fetch, \
                patch.object(roni, '_retry_at', 0):
            roni.CACHE.write_text('{broken')
            self.assertEqual(roni.index(live=True), fresh)
            self.assertEqual(roni.index(live=True), fresh)
            self.assertEqual(roni.index(), previous)
            fetch.assert_called_once()
            date.return_value = dt.date(2000, 4, 7)
            fetch.side_effect = roni.requests.Timeout()
            self.assertEqual(roni.index(live=True), fresh)
            self.assertEqual(roni.index(live=True), fresh)
            self.assertEqual(fetch.call_count, 2)

    def test_incomplete_refresh_cannot_replace_a_newer_archive(self):
        previous = roni.parse(html(), dt.date(2000, 4, 5))
        partial = roni.parse(html().rsplit(b'<tr>', 1)[0], dt.date(2000, 4, 6))
        with tempfile.TemporaryDirectory() as root, \
                patch.object(roni, 'CACHE', Path(root) / 'AlgaDoc-roni.json'), \
                patch.object(roni, '_packaged', return_value=previous), \
                patch.object(roni, 'today', return_value=dt.date(2000, 4, 6)), \
                patch.object(roni, 'fetch', return_value=partial), \
                patch.object(roni, '_retry_at', 0):
            self.assertEqual(roni.index(live=True), previous)
            self.assertFalse(roni.CACHE.exists())


if __name__ == '__main__':
    unittest.main()
