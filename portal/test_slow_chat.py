"""Exercise delivery without network calls or a real account."""
import os
import sqlite3
import threading
import unittest
from unittest.mock import patch
import chat_queue as queue
import server


class SlowChat(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,MOYAN_CHAT_UNLIMITED='0'))
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.enterContext(patch.object(server,'EXPERIENCE',True))
        self.enterContext(patch.object(queue,'_jobs',{}))
        self.enterContext(patch.object(queue,'WAIT_SECONDS',.08))
        self.enterContext(patch('assistant.enabled',return_value=True))
        self.enterContext(patch('assistant.visitors_enabled',return_value=True))
        self.reserve=self.enterContext(patch('assistant.reserve',return_value=True))
        self.answer=self.enterContext(patch('assistant.answer',return_value='Answer'))
        self.rid='6'*32

    def ask(self,poll=False,ip='one',user=None,token='',**extra):
        payload=dict(id='general',engine='cloud',chatId=self.rid)
        if poll:payload['poll']=True
        else:payload['question']='How do I apply?'
        return server.chat(self.db,user,token,{**payload,**extra},ip)

    @patch.dict(os.environ, MOYAN_CHAT_UNLIMITED='1')
    def test_unlimited_clients_still_share_one_generation_per_message(self):
        self.reserve.return_value=False
        self.enterContext(patch.object(queue,'WAIT_SECONDS',1))
        actor={'id':'user-1','role':'applicant'}
        with patch('identity.user',return_value=actor):
            for n in range(30):
                self.rid='%032x'%n
                for auth in ({},{'user':actor,'token':'sid'}):
                    self.assertEqual(self.ask(**auth)[0],200)
                    self.assertEqual(self.ask(**auth)[0],200)
                    self.assertEqual(self.ask(True,**auth)[0],200)
        self.assertEqual(self.answer.call_count,60)
        self.reserve.assert_not_called()

    def test_slow_answer_and_duplicate_submission(self):
        latch=threading.Event()
        self.addCleanup(latch.set)
        self.answer.side_effect=lambda *a,**kw:latch.wait(2) and 'Answer'
        self.assertEqual(self.ask()[0],202)
        self.assertEqual(self.ask()[0],202)
        self.assertEqual(self.ask(True,ip='other')[0],404)
        self.assertEqual(self.ask(question='Something else')[0],409)
        latch.set()
        self.assertTrue(next(iter(queue._jobs.values())).ready.wait(1))
        self.assertEqual(self.ask(True)[1],{'engine':'cloud','answer':'Answer'})
        self.assertEqual(self.ask(True)[0],200)
        self.reserve.assert_called_once()
        self.answer.assert_called_once()

    def test_no_orphan_poll_or_private_payload(self):
        self.assertEqual(self.ask(True)[0],404)
        for extra in [dict(chatId=''),dict(poll=True,snippets=[]),dict(poll=True,question='private'),dict(history=[{}])]:
            with self.assertRaises(server.Denied):
                self.ask(**extra)
        self.reserve.assert_not_called()
        self.answer.assert_not_called()

    def test_actor_session_project_and_access(self):
        actor={'id':'one','role':'staff'}
        other={'id':'two','role':'staff'}
        with patch('identity.user',return_value=actor) as user, patch('projects.access',return_value=True) as access:
            self.assertEqual(self.ask(user=actor,token='session',id='proj')[0],200)
            self.assertEqual(self.ask(True,user=actor,token='else',id='proj')[0],404)
            self.assertEqual(self.ask(True,user=actor,token='session',id='other')[0],404)
            user.return_value=other
            self.assertEqual(self.ask(True,user=other,token='session',id='proj')[0],404)
            user.return_value=actor
            access.return_value=False
            with self.assertRaises(server.Denied):
                self.ask(True,user=actor,token='session',id='proj')
            access.return_value=True
            user.return_value=None
            with self.assertRaises(server.Denied):
                self.ask(True,user=actor,token='session',id='proj')
        self.assertEqual(self.ask(True)[0],404)
        self.answer.assert_called_once()

    def test_safe_failure_codes_without_replay(self):
        for i,(exc,reason) in enumerate([(TimeoutError(),'slow'),(RuntimeError('empty'),'empty'),
                                         (RuntimeError('provider-429'),'busy'),(OSError('private'),'connection')]):
            self.rid=('%032x'%i)
            self.answer.side_effect=exc
            reply=self.ask()
            self.assertEqual(reply[1]['reason'],reason)
            self.assertEqual(reply,self.ask(True))
            self.assertNotIn('private',str(reply))
        self.assertEqual(self.answer.call_count,4)

    def test_expiry_and_budget(self):
        self.reserve.return_value=False
        self.assertEqual(self.ask()[0],429)
        self.answer.assert_not_called()
        self.reserve.return_value=True
        self.assertEqual(self.ask()[0],200)
        key,job=next(iter(queue._jobs.items()))
        queue._expire(key,job)
        self.assertEqual(self.ask(True)[0],404)
        self.answer.assert_called_once()
