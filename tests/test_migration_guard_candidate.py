import os, pathlib, sqlite3, tempfile, hashlib,base64,unittest,asyncio
from unittest.mock import patch
import migration_guard as g
class FakeDB:
    def is_empty(self,p): return True
    async def load_refs(self,*a): return []
class FailBot:
    async def download(self,*a,**kw): raise AssertionError('no download expected')
class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.env=patch.dict(os.environ,{"PHONKER_MIN_USERS":"3","PHONKER_MIN_ORDERS":"2","PHONKER_MIN_PRODUCTS":"1"});self.env.start()
        self.tmp=tempfile.TemporaryDirectory()
        self.d=pathlib.Path(self.tmp.name);self.db=self.d/'source.db';self.target=self.d/'target.db';self.secret=self.d/'backup.b64'
        c=sqlite3.connect(self.db)
        for t,n in [('users',3),('orders',2),('products',1)]:
            c.execute('create table '+t+'(id integer)')
            c.executemany('insert into '+t+' values (?)',[(i,) for i in range(n)])
        c.commit();c.close()
        self.seedbytes=self.db.read_bytes();self.secret.write_bytes(base64.b64encode(self.seedbytes));self.sha=hashlib.sha256(self.seedbytes).hexdigest()
    async def asyncTearDown(self): self.tmp.cleanup();self.env.stop()
    async def test_unapproved_no_db(self):
        with patch.dict(os.environ,{'PHONKER_START_APPROVED':'0'}):
            with self.assertRaises(RuntimeError): await g.recover_required(FailBot(),self.target,[1],FakeDB())
            self.assertFalse(self.target.exists())
    async def test_approved_private_seed(self):
        with patch.dict(os.environ,{'PHONKER_START_APPROVED':'1','PHONKER_BASELINE_SHA256':self.sha,'PHONKER_BASELINE_TS':'1','PHONKER_BASELINE_SECRET':str(self.secret)}):
            await g.recover_required(FailBot(),self.target,[1],FakeDB())
            self.assertEqual(self.target.read_bytes(),self.seedbytes)
    async def test_wrong_hash(self):
        with self.assertRaises(RuntimeError):g.decode_seed(self.secret,self.target,'0'*64)
        self.assertFalse(self.target.exists())
    async def test_corrupt_file(self):
        self.secret.write_bytes(base64.b64encode(b'wrong'))
        with self.assertRaises(RuntimeError):g.decode_seed(self.secret,self.target,hashlib.sha256(b'wrong').hexdigest())
        self.assertFalse(self.target.exists())
    async def test_preserve_nonempty(self):
        self.target.write_bytes(self.seedbytes)
        class Existing(FakeDB):
            def is_empty(self,p):return False
        with patch.dict(os.environ,{'PHONKER_START_APPROVED':'1','PHONKER_BASELINE_SHA256':self.sha}):
            await g.recover_required(FailBot(),self.target,[1],Existing())
            self.assertEqual(self.target.read_bytes(),self.seedbytes)
if __name__=='__main__': unittest.main()
