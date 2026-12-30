"""No tests use real SMTP, environment credentials or project data."""
from email import policy
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import smtplib
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import research_mail as mail


class ResearchMail(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = {}
        fake = SimpleNamespace(environ=self.env, replace=os.replace)
        env = patch.object(mail,'os',fake)
        env.start()
        self.addCleanup(env.stop)
        for api in ('SMTP','SMTP_SSL'):
            patcher = patch.object(mail.smtplib,api)
            setattr(self,api,patcher.start())
            self.addCleanup(patcher.stop)
        self.project = {'id':'example-A','title':'测试 <膜研>','revision':8}
        self.deep = {'items':[{'id':'1'}], 'analysis':{'flags':['1','1','2'],
                     'markets':[{'key':'A','unit':'元/年','som':180000},
                                {'key':'B','unit':'元/年','som':None},
                                {'key':'C','unit':'元/年','som':351784.65}]}}

    def build(self, name='one', recipient=''):
        return mail.create(self.root/name,self.project,self.deep,'ready',recipient,77.9)

    def message(self, name='one'):
        path = self.root/name/'notifications'
        raw = (path/'research.eml').read_bytes()
        self.assertNotIn(b'\n',raw.replace(b'\r\n',b''))
        receipt = json.loads((path/'receipt.json').read_text('utf-8'))
        self.assertEqual(receipt['sha256'],hashlib.sha256(raw).hexdigest())
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        self.assertFalse(msg.defects)
        self.assertEqual(msg.get_content_type(),'multipart/alternative')
        self.assertTrue(msg['From'] and msg['Message-ID'] and msg['Date'])
        self.assertEqual(msg.get_body(('plain',)).get_content().strip(),mail.preview(self.root/name))
        self.assertEqual(msg.get_body(('html',)).get_content().strip().splitlines(),
                         (path/'preview.html').read_text('utf-8').splitlines())
        return msg

    def test_validate(self):
        for addr in ('','person@example.org','a.b+team@sub.example.org'):
            self.assertTrue(mail.validate(addr))
        for addr in ('@',None,True,' ','x@x','x@.test.net','a@a.net,b@b.net','x..z@aa.net',
                     'John <x@y.com>', 'a@b.net\r\nBcc: x@test.net','a@b.net\n','x'*65+'@site.org'):
            self.assertFalse(mail.validate(addr))
            with self.assertRaises(ValueError):
                self.build(recipient=addr)

    def test_local_no_address(self):
        r = self.build()
        self.assertEqual(r['status'],'已生成完成通知邮件原件（待配 SMTP 外发）')
        self.assertEqual((r['accepted'],r['captured'],r['flags']),(False,1,2))
        msg = self.message()
        self.assertEqual(len(msg['To'].addresses),0)
        self.assertIn('moyan.invalid',msg['From'])
        t = mail.preview(self.root/'one')
        for value in ['18 万元/年','待核','35.18 万元/年','1 分 17.9 秒',
                      'https://membrane.cvunicorn.com/#research=example-A&revision=8&report=1']:
            self.assertIn(value,t)
        self.SMTP.assert_not_called()
        self.SMTP_SSL.assert_not_called()

    def test_model_not_run_and_partial(self):
        self.build('not_run')
        self.assertIn('长文模型未运行',mail.preview(self.root/'not_run'))
        self.deep.update(synthesis={'status':'生成未完成 · 仅见资料对照','sections':[]})
        mail.create(self.root/'one',self.project,self.deep,'partial')
        expected='部分完成 · 长文模型未通过 / 仅本机检索和公式核算，需人工补审'
        self.assertIn(expected,mail.preview(self.root/'one'))
        self.assertIn(expected,self.message().get_body(('html',)).get_content())

    def test_failure(self):
        result = mail.create(self.root/'one',self.project,None,'failed')
        self.assertFalse(result['accepted'])
        t = mail.preview(self.root/'one')
        self.assertIn('中断',t)
        self.assertNotIn('&report=',t)
        self.assertNotIn('落盘外证',t)
        self.assertNotIn('SOM',t)
        self.message()

    def test_html_and_origin(self):
        self.project.update(id='a&report=1"',title='</div>\r\nBcc: demo@example.org <img src=x>')
        self.deep['analysis']['flags']=['<script>alert(0)</script>']
        self.env['MOYAN_RESEARCH_ORIGIN']='http://127.0.0.1:18843'
        self.build()
        msg = self.message()
        self.assertFalse(msg.get('Bcc'))
        html = msg.get_body(('html',)).get_content()
        self.assertNotIn('<img',html)
        self.assertNotIn('<script',html)
        self.assertIn('&lt;script&gt;',html)
        self.assertIn('research=a%26report%3D1%22&amp;revision=8',html)
        for bad in ['javascript:evil','https://example.com/path','https://x@y.net','http://example.com']:
            self.env['MOYAN_RESEARCH_ORIGIN']=bad
            with self.assertRaises(ValueError):
                self.build('other')

    def test_modified_message_is_rejected(self):
        self.build()
        (self.root/'one/notifications/research.eml').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            mail.preview(self.root/'one')

    def enable_mock(self):
        self.env.update(MOYAN_ENABLE_RESEARCH_MAIL='1',MOYAN_RESEARCH_MAIL_ALLOWLIST='audit@example.org',
                        SMTP_HOST='smtp.example.org',SMTP_PORT='465',SMTP_FROM='sender@example.org',
                        SMTP_USER='fixture',SMTP_PASSWORD='example-only')

    def test_default_and_allowlist(self):
        self.enable_mock()
        self.env['MOYAN_ENABLE_RESEARCH_MAIL']='0'
        self.assertFalse(self.build('disabled','audit@example.org')['accepted'])
        self.env['MOYAN_ENABLE_RESEARCH_MAIL']='1'
        self.assertFalse(self.build('noaddress')['accepted'])
        self.assertFalse(self.build('other','audit@unlisted.net')['accepted'])
        self.env['MOYAN_RESEARCH_ORIGIN']='http://127.0.0.1:18843'
        self.assertFalse(self.build('local','audit@example.org')['accepted'])
        self.SMTP.assert_not_called()
        self.SMTP_SSL.assert_not_called()

    def test_mock_ssl_and_replay(self):
        self.enable_mock()
        client = self.SMTP_SSL.return_value.__enter__.return_value
        client.send_message.return_value={}
        result = self.build(recipient='audit@example.org')
        self.assertTrue(result['accepted'])
        self.assertNotIn('example-only',str(result))
        self.assertNotIn('audit@example.org',str(result))
        self.assertEqual(client.send_message.call_args.kwargs['to_addrs'],['audit@example.org'])
        self.assertNotIn('example-only',str(self.message()))
        with self.assertRaises(ValueError):
            self.build(recipient='audit@example.org')
        client.send_message.assert_called_once()

    def test_mock_starttls_failure(self):
        self.enable_mock()
        self.env['SMTP_PORT']='587'
        client = self.SMTP.return_value.__enter__.return_value
        client.starttls.side_effect=smtplib.SMTPException('example-only')
        result = self.build(recipient='audit@example.org')
        self.assertFalse(result['accepted'])
        self.assertNotIn('example-only',str(result))
        client.login.assert_not_called()
        client.send_message.assert_not_called()
        self.message()


if __name__=='__main__':
    unittest.main()
