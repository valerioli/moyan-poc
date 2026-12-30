"""Multipart contract tests against an isolated vault, with synthetic inputs only."""
import base64
import hashlib
import tempfile
import unittest
from unittest.mock import patch

import server as s

A = dict(id='owner', name='Synthetic applicant', role='applicant')
B = dict(id='other', name='Other applicant', role='applicant')
BLOCK = s.PART_SIZE
PAGES = [dict(page=1, text='TEST PAGE: synthetic only', status='ok')]


def encode(raw):
    return base64.b64encode(raw).decode('ascii')


class FileParts(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(s, DB=None, CIPHER=None, SETUP=None, ORIGINS=set(), EXPERIENCE=False))
        self.home = self.enterContext(tempfile.TemporaryDirectory(prefix='synthetic-parts-'))
        s.init(self.home, [])
        self.db = s.connect()
        self.addCleanup(self.db.close)
        with self.db:
            for actor in (A, B):
                self.db.execute("INSERT INTO auth_users(id,name,role,login,salt,verifier,created) VALUES (?,?,?,?,X'00',X'00',0)",
                                (actor['id'], actor['name'], actor['role'], actor['id']))
            status, result = s.projects.handle(self.db, '/api/projects/create', {}, A)
        self.assertEqual(status, 200)
        self.p = result['project']
        self.pid = self.p['id']
        self.raw = b'synthetic-source-' + b'x'*(BLOCK-17) + b'final'
        self.make(self.raw)

    def make(self, raw):
        self.parts = []
        n = (len(raw)+BLOCK-1)//BLOCK
        digest = hashlib.sha256(raw).hexdigest()
        for i in range(n):
            body = dict(id=self.pid, version=self.p['version'], kind='bp', name='sample.pdf',
                        transfer='a'*32, part=i, total=n, size=len(raw), digest=digest,
                        bytes=encode(raw[i*BLOCK:(i+1)*BLOCK]))
            if not i:
                body['pages'] = PAGES
            self.parts.append(body)

    def call(self, data, actor=A, op='add'):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            return s.fileop(self.db, actor, op, data)

    def deny(self, expected, *args, **kwargs):
        with self.assertRaises(s.Denied) as exc:
            self.call(*args, **kwargs)
        self.assertEqual(exc.exception.args[0], expected)

    def count(self, table):
        return self.db.execute('SELECT count(*) FROM '+table).fetchone()[0]

    def test_packed_blocks_reject_expansion_and_trailing_data(self):
        import gzip
        raw=self.raw[:BLOCK]
        first=dict(self.parts[0],gzip=True)
        for bad in (b'not compressed',gzip.compress(raw+b'x'),gzip.compress(raw)+b'x',gzip.compress(raw)[:-2]):
            self.deny(400,dict(first,bytes=encode(bad)))
        result=self.call(dict(first,bytes=encode(gzip.compress(raw))))
        self.assertTrue(result['received'])
        fid=self.call(self.parts[1])['id']
        chunk,_=self.call(dict(id=first['id'],fid=fid,part=0,gzip=True),op='open')
        self.assertEqual(gzip.decompress(chunk),raw)

    def test_sealed_intermediate_and_retry_then_read(self):
        first, last = self.parts
        for _ in range(2):
            self.assertEqual(self.call(first), {'part': 0, 'received': True})
        for table in ('audit', 'files', 'permits'):
            self.assertEqual(self.count(table), 0)
        self.assertEqual(self.call({'id':self.pid}, op='list')['files'], [])
        self.assertEqual(self.count('file_parts'), 1)
        sealed = self.db.execute('SELECT content,idx FROM file_parts').fetchone()
        self.assertNotIn(b'synthetic-source-', sealed[0])
        self.assertNotIn(b'TEST PAGE', sealed[1])
        self.deny(403, last, B)
        self.deny(409, dict(last, version=first['version']+1))
        self.deny(409, dict(last, name='another.pdf'))
        self.deny(409, dict(first, pages=[dict(page=2,text='different')]))
        fid = self.call(last)['id']
        self.assertEqual(self.call(last), {'id':fid, 'duplicate':True})
        self.deny(409,dict(last,bytes=encode(b'wrong')))
        self.assertEqual(self.count('file_parts'), 0)
        self.assertEqual(self.count('files'), 1)
        self.assertEqual(self.count('audit'), 1)
        request = dict(id=self.pid, fid=fid)
        self.assertEqual(self.call(request,op='pages')['pages'], PAGES)
        self.deny(403, dict(request,part=0), B, 'open')
        for n in (-1, True, 2, 0.5):
            self.deny(400, dict(request,part=n), op='open')
        joined = b''.join(self.call(dict(request,part=n), op='open')[0] for n in (0,1))
        self.assertEqual(joined, self.raw)
        self.assertEqual(self.call(request,op='open'), (self.raw,'sample.pdf'))

    def test_size_sequence_metadata_checksum(self):
        first, last = self.parts
        self.deny(409, last)
        for change in (dict(part=False),dict(total=3),dict(digest='f'*63),dict(transfer='F'*32),
                       dict(bytes='YQ=='),dict(pages=[]),dict(kind='market'),dict(version=True)):
            self.deny(409 if 'version' in change else 400,dict(first,**change))
        self.deny(413,dict(first,size=s.PART_LIMIT+1))
        self.assertEqual(self.count('file_parts'),0)
        self.call(first)
        self.deny(400,dict(last,pages=PAGES))
        self.deny(409,dict(last,bytes=encode(b'wrong')))
        self.assertEqual(self.count('files'),0)
        self.assertEqual(self.count('file_parts'),1)

    def test_limit_cancel_expire(self):
        first, last = self.parts
        self.call(first)
        self.call(dict(first,transfer='b'*32))
        self.deny(413,dict(first,transfer='c'*32))
        cancel=dict(id=self.pid, transfer=first['transfer'], cancel=True)
        self.deny(403,cancel,B)
        self.assertEqual(self.call(cancel),{'cancelled':True})
        self.deny(409,last)
        self.assertEqual(self.count('file_parts'),1)
        with patch.object(s.time,'time',return_value=s.time.time()+s.PART_TTL+1):
            self.call({'id':self.pid},op='list')
        self.assertEqual(self.count('file_parts'),0)

    def test_exact_twenty_mib_and_middle_replay(self):
        self.make(b'1'*s.PART_LIMIT)
        self.deny(409,self.parts[2])
        for i,piece in enumerate(self.parts[:-1]):
            self.assertEqual(self.call(piece)['part'],i)
        self.assertTrue(self.call(self.parts[2])['received'])
        self.deny(409,dict(self.parts[2],bytes=encode(b'2'*BLOCK)))
        self.assertIn('id',self.call(self.parts[-1]))
        self.assertEqual(self.count('file_parts'),0)
        self.assertEqual(self.db.execute('SELECT size FROM files').fetchone()[0],s.PART_LIMIT)

    def test_existing_single_request_kept(self):
        small=dict(id=self.pid,version=self.p['version'],name='old.txt',pages=PAGES,bytes=encode(b'old'))
        fid=self.call(small)['id']
        self.assertEqual(self.call(small),dict(id=fid,duplicate=True))
        self.assertEqual(self.call(dict(id=self.pid,fid=fid,part=0),op='open'),(b'old','old.txt'))


if __name__=='__main__':
    unittest.main()
