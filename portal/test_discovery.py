"""Use public local references and a synthetic OpenAIRE response, with no network calls."""
import json
import pathlib
import threading
import time
import unittest
import urllib.parse
from unittest.mock import patch, MagicMock

import discovery as d


def pages(text):
    return [dict(id='sample', page=1, text=text, name='private-title.pdf')]


def fake(title='Nanofiltration membrane performance in water', doi='10.1234/demo'):
    return {'mainTitle':title, 'pids':[{'scheme':'doi','value':doi}]}


class DiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = pathlib.Path(__file__).parent / 'knowledge'
        cls.facts = [dict(json.loads(x[2:]),collection=path.stem)
                     for path in sorted(root.glob('*.md'))
                     for x in path.read_text('utf8').splitlines() if x.startswith('- {')]

    def setUp(self):
        d._CACHE.clear()
        d._ACTIVE.clear()

    def local(self, key, text):
        with patch.object(d, '_fetch') as fetch:
            result = d.collect(key, pages(text), self.facts, False)
            fetch.assert_not_called()
        self.assertEqual('offline', result['status'])
        items = result['items']
        self.assertEqual(len(items),len({i['url'] for i in items}))
        for item in items:
            self.assertEqual(set(item), {'title','source','url','kind','why'})
            self.assertTrue(item['url'].startswith('https://'))
        return result['topic'], '\n'.join(i['title'] for i in items)

    def test_feed_and_application_are_distinct(self):
        topic, titles = self.local('water', '海水淡化反渗透膜 脱盐率 国家自然科学基金')
        self.assertIn('海水',topic)
        self.assertIn('SW30HRLE',titles)
        self.assertNotIn('BW30', titles)
        self.assertIn('国家自然科学基金',titles)
        self.assertIn('BW30',self.local('water', '苦咸水反渗透')[1])
        self.assertIn('XP 77',self.local('water', '中空纤维超滤 PVDF')[1])
        self.assertIn('NF1000',self.local('nf','工业纳滤 资源回收')[1])

    def test_technology_and_member_signals(self):
        _, titles = self.local('battery','液流电池 膜电阻 领英 论文')
        self.assertIn('Nafion',titles)
        self.assertNotIn('Celgard',titles)
        self.assertIn('LinkedIn',titles)
        self.assertIn('Crossref',titles)
        _, titles = self.local('battery','PP/PE/PP 三层锂电池隔膜 专利')
        self.assertIn('Celgard® 2325',titles)
        self.assertNotIn('Nafion', titles)
        self.assertIn('国家知识产权局',titles)
        self.assertIn('PATENTSCOPE',titles)
        self.assertIn('3M™ Optically', self.local('electronics','显示贴合 光学胶')[1])
        self.assertNotIn('聚酰亚胺',self.local('electronics','显示贴合 光学胶')[1])
        self.assertIn('有机溶剂纳滤', self.local('nf','耐溶剂纳滤')[1])

    def test_team_lookups_are_empty_of_personal_terms(self):
        result = d.collect('other',pages('SecretTeam 同名 OpenAlex ORCID'),self.facts,False)
        urls = [i['url'] for i in result['items']]
        self.assertIn('https://orcid.org/orcid-search/search',urls)
        self.assertIn('https://openalex.org/authors',urls)
        self.assertNotIn('SecretTeam',str(result))

    def test_unknown_or_blank_cannot_trigger_a_request(self):
        with patch.object(d, '_fetch') as fetch:
            for family,text in [('private-company','unknown person'),('nf','  ')]:
                r = d.collect(family,pages(text),[],True)
                self.assertEqual(r['status'],'unavailable')
                self.assertEqual(r['items'],[])
                self.assertIn('待确认',r['topic'])
            fetch.assert_not_called()

    def test_fixed_query_and_sanitized_response(self):
        opener = MagicMock()
        reply = opener.open.return_value.__enter__.return_value
        reply.status = 200
        reply.read.return_value = json.dumps({'results':[
            fake(), fake('Nanofiltration membrane variations'), fake(doi='10.1234/alt'),
            fake('Unrelated publication','10.1234/other'), fake(doi='https://private.example/'),
            fake('Retracted nanofiltration membrane study','10.1234/retracted')
        ]}).encode()
        with patch.object(d.urllib.request,'build_opener',return_value=opener):
            a=d.collect('nf',pages('SecretTopic 陈某 123456 纳滤'),[])
            self.assertEqual(a['status'],'live')
            self.assertEqual(len(a['items']),1)
            self.assertEqual(a['items'][0]['url'],'https://doi.org/10.1234/demo')
            a['items'][0]['title']='edit'
            b=d.collect('nf',pages('private-company'),[])
            self.assertEqual('cache',b['status'])
            self.assertNotEqual('edit',b['items'][0]['title'])
            opener.open.assert_called_once()
            req=opener.open.call_args.args[0]
            parsed=urllib.parse.urlsplit(req.full_url)
            self.assertEqual('api.openaire.eu', parsed.hostname)
            self.assertEqual(['nanofiltration membrane'],urllib.parse.parse_qs(parsed.query)['search'])
            self.assertNotIn('SecretTopic',urllib.parse.unquote(req.full_url))
            self.assertIsNone(req.data)

    def test_failure_reuses_only_the_local_reference_library(self):
        with patch.object(d,'_fetch',side_effect=TimeoutError) as fetch:
            for _ in range(2):
                r=d.collect('gas',pages('二氧化碳气体分离'),self.facts)
                self.assertEqual(r['status'],'unavailable')
                self.assertIn('MEMCARB',str(r))
                self.assertNotIn('OpenAIRE Graph',str(r))
            fetch.assert_called_once()

    def test_deadline_and_single_flight(self):
        release=threading.Event()
        with patch.object(d,'_TIMEOUT',.05), patch.object(d,'_fetch',side_effect=lambda k: release.wait(1) and []) as fetch:
            started=time.monotonic()
            try:
                for _ in range(2):
                    self.assertEqual('unavailable',d.collect('gas',pages('气体分离'),[])['status'])
                self.assertLess(time.monotonic()-started,.5)
                fetch.assert_called_once()
                ready=next(iter(d._ACTIVE.values()))[0]
            finally:
                release.set()
            self.assertTrue(ready.wait(.5))


if __name__ == '__main__':
    unittest.main()
