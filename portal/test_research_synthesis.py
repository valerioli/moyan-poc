"""Only fake transports and generated documents. No hosted calls."""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import research_synthesis as model
import research_jobs as jobs


class Synthesis(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.pages=[dict(page=2,text="工况对照")]
        self.deep=dict(items=[dict(id='src-a',title='同行公开材料')],analysis={})
        self.answers=[dict(text=k+" 这是一段用来确认引用核对范围的模拟文本。检验条件及市场线索仍需要进一步检查。",
                           sources=['BP2','E01']) for k in model.TOPICS]
        self.ids={'BP2':'BP2','E01':'src-a'}
        self.enterContext(patch.dict(os.environ,{'GONKA_API_KEY':'FAKE_TOKEN','GONKA_MODEL':'testing'}))

    def test_reference_binding_and_partial_rejection(self):
        rows=model.parse(json.dumps(self.answers),self.ids)
        self.assertEqual(rows[2]['sources'],['BP2','src-a'])
        for incomplete in ([],self.answers[:6],self.answers+[self.answers[0]]):
            with self.assertRaises(ValueError):model.parse(json.dumps(incomplete),self.ids)
        for ref in (['BP1'],['BP2'],['BP2','E02'],None,{'BP2':True},['E01']):
            with self.assertRaises(ValueError):
                model.parse(json.dumps([self.answers[0],dict(self.answers[1],sources=ref),*self.answers[2:]]),self.ids)

    def test_disabled_without_hash_and_reject_multiple_or_private(self):
        fingerprint='4'*64
        files=[dict(kind='bp',digest=fingerprint)]
        with patch.dict(os.environ,MOYAN_SERVER_PARSE='1',MOYAN_RESEARCH_SYNTHESIS='1',MOYAN_SYNTHESIS_BP_SHA256=fingerprint):
            self.assertTrue(jobs.review_allowed(files,{}))
            for other in ([],files+files,files+[dict(kind='internal')],[dict(kind='bp',digest='1'*64)]):
                self.assertFalse(jobs.review_allowed(other,{}))
            self.assertFalse(jobs.review_allowed(files,dict(people=['person'])))
            self.assertFalse(jobs.review_allowed(files,dict(companies=['org'])))
            with patch.dict(os.environ,MOYAN_RESEARCH_SYNTHESIS='0'):self.assertFalse(jobs.review_allowed(files,{}))

    def test_empty_content_timeout_malformed_and_transient_http(self):
        for i,response in enumerate([{'choices':[{'message':{'content':''}}]},None,{'choices':[{'message':{'content':'invalid'}}]},429]):
            d=self.root/str(i)
            with patch('http.client.HTTPSConnection') as client:
                con=client.return_value
                if response is None:con.connect.side_effect=TimeoutError
                else:
                    r=con.getresponse.return_value
                    r.status=429 if response==429 else 200
                    r.getheader.return_value='30'
                    stream=io.BytesIO(json.dumps(response).encode())
                    r.read.side_effect=stream.read
                    r.readline.side_effect=stream.readline
                self.assertFalse(model.analyze(self.pages,self.deep,d)['sections'])
                meta=json.loads((d/'model-request.json').read_text('utf8'))
                self.assertEqual(meta['sections'],0)
                self.assertEqual(meta['attempts'],1)
                if response==429:self.assertEqual(meta['wait'],30)
                self.assertNotIn('FAKE_TOKEN',str(meta))
                if response is None:self.assertEqual(meta['stage'],'connect')

    def test_streaming_and_duplicate_avoidance(self):
        content=json.dumps(self.answers,ensure_ascii=False)
        frames=[{'choices':[dict(delta={'content':v})]} for v in [content[:20],content[20:]]]
        frames.append(dict(choices=[],usage={'prompt_tokens':40,'completion_tokens':25}))
        s=io.BytesIO((': heartbeat\n\n'+''.join('data: '+json.dumps(f,ensure_ascii=False)+'\n\n' for f in frames)+'data: [DONE]\n').encode())
        with patch('http.client.HTTPSConnection') as client:
            r=client.return_value.getresponse.return_value;r.status=200
            r.readline.side_effect=s.readline
            self.assertEqual(len(model.analyze(self.pages,self.deep,self.root)['sections']),7)
            with self.assertRaises(FileExistsError):model.analyze(self.pages,self.deep,self.root)
            self.assertEqual(client.call_count,1)
        log=json.loads((self.root/'model-request.json').read_text('utf8'))
        self.assertEqual(log['usage']['completion_tokens'],25)
        self.assertEqual(log['outputSha256'],hashlib.sha256(content.encode()).hexdigest())
        self.assertNotIn(content,str(log))

    def test_crosscheck_never_changes_score(self):
        output=dict(self.deep,status='partial',verification={'rate':0,'verified':0})
        with patch.object(model,'analyze',return_value={'sections':self.answers}):
            jobs.crosscheck(output,self.pages,self.root,lambda e:None,time.monotonic())
        self.assertEqual(output['status'],'ready')
        self.assertEqual(output['verification'],{'rate':0,'verified':0})
        self.assertNotIn('score',output)


    def test_provider_truncation_and_missing_end(self):
        for suffix,reason in [(b'data: [DONE]\n','length'),(b'','')]:
            frame={'choices':[dict(delta={'content':'[]'},finish_reason=reason)]}
            stream=io.BytesIO(b'data: '+json.dumps(frame).encode()+b'\n'+suffix)
            with self.assertRaises(ValueError):
                model._receive(stream,{},time.monotonic(),10)

    def test_slow_first_word_still_allows_completion(self):
        frame={'choices':[dict(delta={'content':'[]'})]}
        stream=io.BytesIO(b'data: '+json.dumps(frame).encode()+b'\ndata: [DONE]\n')
        with patch.object(model.time,'monotonic',side_effect=lambda:350):
            self.assertEqual(model._receive(stream,{'firstTextSeconds':150},0,540),'[]')
            with self.assertRaises(TimeoutError):model._receive(stream,{'firstTextSeconds':150},0,340)

    def test_annotations_follow_ids_after_reorder_and_keep_raw_intact(self):
        rows=model.parse(json.dumps(self.answers),self.ids)
        rows[1]['text']='E01 比较的数据需要先核实。液相绝压应复查。'
        rows[2]['text']='成本、行业类比和合格品良率应复算。'
        rows[3]['text']='自筹资金尚无证明。'
        pages=[dict(page=i,text=t) for i,t in enumerate(['', '渗透侧绝对压力 500 Pa','设计良率 90%','自筹资金'],1)]
        deep=dict(items=[dict(id='src-b',title='外部乙'),dict(id='src-a',title='外部甲')],
                  analysis={'markets':[dict(key='B',steps=[{'source':'src-a'},{'source':'src-b'}])]})
        output=model.annotated(rows,pages,deep,self.ids)
        self.assertIn('外部甲',output[1]['text'])
        self.assertNotIn('E01',output[1]['text'])
        self.assertIn('500 Pa',output[1]['checks'][0])
        self.assertIn('BP3',output[2]['sources'])
        self.assertIn('src-b',output[2]['sources'])
        self.assertIn('BP4',output[3]['sources'])
        self.assertNotIn('BP3',rows[2]['sources'])
        self.assertIn('E01',rows[1]['text'])
        rows[1]['text']='缺失来源 E02'
        with self.assertRaises(ValueError):model.annotated(rows,pages,deep,self.ids)

    def test_third_round_counts_are_retained(self):
        deep=dict(items=[dict(kind='patent',patent='sample',owner='org',claim='')],
                  verification=dict(total=2,verified=1,pending=1),
                  analysis=dict(flags=['review','review'],markets=[dict(steps=[1,2])]),
                  events=[dict(bygroup=dict(patent=dict(done=4,total=4)))])
        stats=jobs.completed_notice(deep,self.pages,30)
        self.assertEqual((stats['patentChecks'],stats['patentGaps'],stats['formulas'],stats['flags']),(1,1,2,1))
        self.assertEqual(stats['bygroup']['patent']['done'],4)
