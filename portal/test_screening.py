"""Validate the screening boundaries without calling a real service."""
import json
import os
import unittest
from unittest.mock import patch
from collections import deque
import assistant
import screening


class TestReview(unittest.TestCase):
    def test_missing(self):
        data = screening.screening([dict(id='test',name='example',page=1,text='')],'local',online=False)
        self.assertIsNone(data['score'])
        self.assertEqual(data['coverage'],0)
        self.assertIsNone(data['market']['tam'])
        self.assertTrue(data['notes'][0]['empty'])
        self.assertEqual(data['papers']['items'],[])

    def test_no_footer_in_claim(self):
        result=screening.snapshot([dict(page=1,id='example',name='test',text='研发负责人张某，单位成本 3,200 元。\n本项目可交付年产能 25 万平方米。\n第 1 页 / 共 1 页')])
        self.assertEqual(result['dims'][0]['points'],1)
        self.assertEqual(result['dims'][3]['quote'],'本项目可交付年产能 25 万平方米')
        self.assertIn('3,200',result['dims'][7]['quote'])

    def test_wrapped_value(self):
        data=screening.snapshot([dict(page=1,id='test',name='demo',text='年产能\n25 万平方米。\n第 1 页 / 共 1 页')])
        self.assertEqual(data['dims'][3]['quote'],'年产能 25 万平方米')
        self.assertEqual(data['dims'][3]['points'],2)
        self.assertEqual(data['score'],100)

    def test_library(self):
        docs=screening.facts()
        self.assertGreaterEqual(len(docs),88)
        self.assertEqual(len(set(item['url'] for item in docs)),len(docs))
        self.assertEqual(len(set(item['collection'] for item in docs)),4)

    @patch.dict(os.environ, {'MOYAN_AI':'1','GONKA_API_KEY':'mock','GONKA_MODEL':'test'})
    @patch('assistant.http.client.HTTPSConnection')
    def test_chat(self, client):
        conn = client.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"choices":[{"message":{"content":"Example"}}]}'
        self.assertEqual('Example',assistant.answer('example@example.org',history=[dict(role='system',content='untrusted')]))
        body=json.loads(conn.request.call_args.kwargs['body'])
        self.assertNotIn('example@example.org',str(body))
        self.assertEqual([x['role'] for x in body['messages']],['system','user'])
        response.read.return_value = b'{"choices":[{"message":{"content":" "}}]}'
        with self.assertRaises(RuntimeError):assistant.answer('sample')

    @patch.object(assistant,'_history',deque())
    @patch.object(assistant,'enabled',lambda:True)
    @patch.dict(os.environ, {'MOYAN_AI_MAX_CALLS':'5'})
    def test_limit(self):
        self.assertTrue(all(assistant.reserve(1) for _ in range(4)))
        self.assertFalse(assistant.reserve(1))
        self.assertTrue(assistant.reserve(2))
        self.assertFalse(assistant.reserve(3))

    @patch('assistant.reserve',return_value=True)
    @patch('assistant.answer',return_value='test')
    def test_screening_sanitized(self, answer,reserve):
        class Immediate:
            def __init__(self,target,**kw): self.target=target
            def start(self): self.target()
        import threading
        with patch('screening.threading.Thread',Immediate), patch('screening._lock',threading.RLock()):
            pages=[dict(page=4,id='ZZZTestFile',name='hidden-name',text='锂电隔膜 产线负责人 privatePersonABC')]
            for _ in range(2):
                result=screening.screening(pages,'secretActor',True,False)
            self.assertEqual(result['model']['state'],'ok')
            self.assertEqual(answer.call_count,1)
            for private in ('hidden-name','privatePersonABC','secretActor','ZZZTestFile'):
                self.assertNotIn(private,str(answer.call_args))
