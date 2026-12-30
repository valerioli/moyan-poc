"""Offline checks for the explicit, fixed-vocabulary search. No real HTTP in tests."""
import concurrent.futures
import threading
import time
import unittest
import urllib.parse
from unittest.mock import patch

import literature as lib


SAMPLE = {
    'title': ['Nanofiltration <i>membrane</i> for water processing'],
    'DOI': '10.5555/synthetic.fixture.1',
    'published': {'date-parts': [[2024, 11]]},
}


class Literature(unittest.TestCase):
    def setUp(self):
        for key in ('_CACHE', '_ACTIVE', '_RETRY'):
            self.enterContext(patch.object(lib, key, {}))
        self.read = self.enterContext(patch.object(lib, '_read', side_effect=OSError('offline')))

    def wait_for_idle(self):
        limit = time.monotonic() + 1
        while lib._ACTIVE and time.monotonic() < limit:
            time.sleep(.005)
        self.assertFalse(lib._ACTIVE)

    def test_enumeration_rejects_unknown_data_without_network(self):
        for bad in ('water?', 'water detail', '张三', 'water\n', '', {}, ['water'], 1, None):
            with self.assertRaises(ValueError):
                lib.search(bad)
        self.read.assert_not_called()
        self.assertEqual(set(lib._TOPICS), set('water nf uf hydrogen battery electronics packaging gas acoustic other'.split()))
        for key in lib._TOPICS:
            for provider in lib._ENDPOINTS:
                u = urllib.parse.urlparse(lib._url(key, provider))
                self.assertEqual(u.scheme, 'https')
                self.assertIn(u.hostname, ('api.crossref.org', 'www.ebi.ac.uk'))
                self.assertTrue(urllib.parse.unquote_plus(u.query).isascii())
                self.assertNotIn('key=', u.query)

    def test_crossref_dedup_validation_and_copy(self):
        entries = [
            None, {'title': []}, dict(SAMPLE, DOI='javascript:alert(0)'),
            dict(SAMPLE, DOI='10.5555/../../x'), dict(SAMPLE, title=['Unrelated report']),
            dict(SAMPLE, published={'date-parts': [[9999]]}), SAMPLE,
            dict(SAMPLE, DOI='10.5555/DUPLICATE'),dict(SAMPLE,title=['Nanofiltration membrane duplicate'])
        ]
        self.read.side_effect = lambda _: {'message': {'items': entries}}
        result = lib.search('nf')
        self.wait_for_idle()
        self.assertEqual(result['status'], 'live')
        self.assertRegex(result['at'], r'^\d{4}-\d{2}-\d{2}$')
        self.assertEqual(result['items'], [{
            'title': 'Nanofiltration membrane for water processing',
            'url': 'https://doi.org/10.5555/synthetic.fixture.1', 'source': 'Crossref', 'year': '2024'
        }])
        result['items'][0]['title'] = 'changed by caller'
        again = lib.search('nf')
        self.assertEqual(again['status'], 'cache')
        self.assertNotEqual(again['items'][0]['title'], 'changed by caller')
        self.assertEqual(self.read.call_count, 2)

    def test_europe_pmc_fallback(self):
        def provider(url):
            if 'crossref' in url:
                raise OSError('Provider offline')
            return {'resultList': {'result': [
                {'title': 'Ultrafiltration membrane surfaces', 'doi': '10.5555/second', 'pubYear': '2023'},
                {'title': 'Ultrafiltration membrane durability', 'doi': '10.5555/first', 'pubYear': '2024'},
            ]}}
        self.read.side_effect = provider
        data = lib.search('uf')
        self.wait_for_idle()
        self.assertEqual(data['items'][0]['source'], 'Europe PMC')
        self.assertEqual(data['items'][0]['year'], '2024')

    def test_missing_returns_no_fabrication_or_retries(self):
        for _ in range(3):
            self.assertEqual(lib.search('gas'), {'status':'unavailable','at':'','items':[]})
        self.assertEqual(self.read.call_count, 2)
        self.wait_for_idle()

    def test_expired_cache_survives_failure_without_restamping(self):
        lib._CACHE['nf'] = (time.monotonic() - lib._TTL - 5,'2024-06-01',[{'title':'Earlier material'}])
        old = lib.search('nf')
        self.wait_for_idle()
        self.assertEqual(old['status'], 'cache')
        self.assertEqual(old['at'], '2024-06-01')
        self.assertEqual(old, lib.search('nf'))
        self.assertEqual(self.read.call_count, 2)

    def test_concurrent_waiters_share_one_probe_each_and_timeout(self):
        release = threading.Event()
        self.read.side_effect = lambda _: (release.wait(1), {'message': {'items': [SAMPLE]}})[1]
        self.assertLessEqual(lib._WAIT, 5.5)
        with patch.object(lib, '_WAIT', .1):
            start = time.monotonic()
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                    results = list(pool.map(lib.search, ['nf'] * 8))
                self.assertLess(time.monotonic() - start, .8)
                self.assertTrue(all(x['status']=='unavailable' for x in results))
                self.assertEqual(self.read.call_count, 2)
            finally:
                release.set()
        self.wait_for_idle()
        self.assertEqual(lib.search('nf')['status'], 'cache')
        self.assertEqual(self.read.call_count, 2)


if __name__ == '__main__':
    unittest.main()
