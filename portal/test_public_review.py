import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from public_review import check
from case_review import prepared, content_key


class PublicReviewTest(unittest.TestCase):
    def test_names_and_institutions_must_match_same_author(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            (root/'originals').mkdir()
            project = dict(team=[dict(name='林文',bio='南方大学'), dict(name='黄欣',bio='北方大学'),dict(name='孙欣')])
            raw = json.dumps({'message':{'author':[
                dict(family='林',given='文',affiliation=[dict(name='北方大学')]),
                dict(family='黄',given='欣',affiliation=[dict(name='北方大学')]),
                dict(family='孙',given='欣',affiliation=[dict(name='南方大学')])
            ]}}).encode()
            source = root/'originals'/'paper'
            source.write_bytes(raw)
            items = [dict(kind='paper',id='1',mime='application/json',file='originals/paper',sha256=hashlib.sha256(raw).hexdigest()),
                     dict(kind='web',id='2',url='https://example.org',title='南方大学林文教授'),
                     dict(kind='patent',patent='CN1234567A',id='3')]
            result = check(project,[dict(text='CN1234567A')],items,root)
            self.assertEqual([len(x['links']) for x in result['people']],[0,1,0])
            self.assertEqual(result['matchedPatents'],1)
            source.write_bytes(b'{}')
            self.assertEqual(check(project,[],items,root)['matchedPeople'],0)

    def test_archive_scope(self):
        from unittest.mock import patch
        from case_review import reuse
        import time
        with tempfile.TemporaryDirectory() as base, patch.dict('os.environ',MOYAN_PRIVATE_DIR=base):
            pages = [dict(page=1,text='draft')]
            key = content_key(pages)
            folder = Path(base)/'review-cache'/key
            folder.mkdir(parents=True)
            manifest = dict(created=time.time(),pages=key,digest='a',kind='public-simulation',org='team',title='project')
            path = folder/'manifest.json'
            path.write_text(json.dumps(manifest))
            self.assertTrue(prepared(pages))
            self.assertFalse(prepared([dict(page=1,text='edited')]))
            for digest,title in [('a','other'),('b','project')]:
                self.assertIsNone(reuse([dict(digest=digest,kind='bp')],pages,dict(title=title,org='team'),{},folder,self.fail))
            manifest['created'] -= 73*3600
            path.write_text(json.dumps(manifest))
            self.assertFalse(prepared(pages))
