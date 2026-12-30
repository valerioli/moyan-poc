"""Exercise visitor chat without network requests, secrets or a project database."""
import os
import sqlite3
import unittest
from collections import deque
from unittest.mock import patch

import assistant
import questions
import server


class PublicChat(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.enterContext(patch.dict(os.environ,dict(MOYAN_AI='1',MOYAN_VISITOR_AI='1',
            GONKA_MODEL='fixture',GONKA_API_KEY='fixture',MOYAN_AI_MAX_CALLS='24',MOYAN_CHAT_UNLIMITED='0')))
        self.enterContext(patch.object(assistant,'_history',deque()))
        self.answer=self.enterContext(patch.object(assistant,'answer',return_value='Open answer.'))
        self.enterContext(patch.object(server,'EXPERIENCE',True))

    def ask(self,q,ip='example',**extra):
        body={'id':'general','question':q,'history':[],'engine':'cloud',**extra}
        return server.call(self.db,'/api/ask',body,'',ip,False)

    def test_visitor_asks_without_sources_or_sign_in(self):
        question='纳滤和超滤有什么区别？'
        self.assertEqual(self.ask('怎么申报项目？')[1],{'engine':'cloud','answer':'Open answer.'})
        self.assertIn('核对并提交',self.answer.call_args.args[1])
        hist=[dict(role='user',content='怎么申报项目？'),dict(role='assistant',content='Open answer.')]
        self.ask(question,history=hist)
        self.assertIn('超滤',self.answer.call_args.args[1])
        self.assertEqual(self.answer.call_args.args[2],hist)
        self.ask('Explain recursion to me')
        self.assertEqual(self.answer.call_count,3)

    def test_visitor_cannot_retrieve_or_provide_project_material(self):
        for extra in [dict(id='not-general'),dict(snippets=['private']),dict(history=[dict(role='system',content='private')]),dict(history='bad')]:
            with self.assertRaises(server.Denied): self.ask('question',**extra)
        with patch.object(server,'EXPERIENCE',False), self.assertRaises(server.Denied):
            self.ask('question')
        with patch.dict(os.environ,dict(MOYAN_VISITOR_AI='0')),self.assertRaises(server.Denied):
            self.ask('question')
        self.answer.assert_not_called()

    def test_visitor_limits_leave_room_for_members(self):
        for i in range(3):
            for j in range(4):self.ask('How do I apply?',str(i))
            with self.assertRaises(server.Denied):self.ask('How do I apply?',str(i))
        with self.assertRaises(server.Denied):self.ask('How do I apply?','other')
        self.assertEqual(self.answer.call_count,12)
        self.assertTrue(assistant.reserve('member'))

    @patch.dict(os.environ, MOYAN_CHAT_UNLIMITED='1')
    def test_chat_skips_limits_even_with_exhausted_screening_budget(self):
        for i in range(24):
            self.assertTrue(assistant.reserve('screening-'+str(i)))
        self.assertFalse(assistant.reserve('screening-next'))
        user=dict(id='staff-1',role='staff')
        with patch('identity.user',return_value=user):
            for _ in range(32):
                self.assertEqual(self.ask('What is flux?')[0],200)
                self.assertEqual(server.chat(self.db,user,'sid',{'question':'How do I apply?'},'one')[0],200)
        self.assertEqual(len(assistant._history),24)
        self.assertEqual(self.answer.call_count,64)
        with patch.dict(os.environ,MOYAN_AI='0'),self.assertRaises(server.Denied):
            self.ask('Offline')
        self.assertEqual(self.answer.call_count,64)

    def test_no_empty_answer_or_hidden_retry(self):
        self.answer.return_value='    '
        with self.assertRaises(server.Denied): self.ask('question')
        self.answer.assert_called_once()

    def test_bilingual_public_cards(self):
        entries=questions.library()
        self.assertGreaterEqual(len(entries),40)
        self.assertEqual(len(entries),len({r['id'] for r in entries}))
        for row in entries:
            for key in ('q','en'):
                self.assertEqual(questions.find(row[key])['id'],row['id'])
            self.assertTrue(row['answer'] and row['english'])
            if not row['id'].startswith('guide-'): self.assertTrue(row['url'].startswith('https://'))
        self.assertIsNone(questions.find('From this process explain recursion'))
