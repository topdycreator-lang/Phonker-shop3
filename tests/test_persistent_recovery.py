import tempfile,sqlite3,unittest,asyncio
from pathlib import Path
from theme_vote import DesignPoll,DURATION
class Recover(unittest.IsolatedAsyncioTestCase):
 async def test_store_database_and_backup_restore(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'shop.db';backup=Path(d)/'backup.db';clock=[1000]
   with sqlite3.connect(p) as c:
    c.execute('CREATE TABLE orders (id integer primary key, total integer)');c.execute('INSERT INTO orders VALUES(99,123)')
   poll=DesignPoll(p,lambda:clock[0],fixed_start=1000)
   for uid in range(1,6):
    added,state=await poll.restore_report(uid,'Demo','md3','',1000,[123]);self.assertTrue(added)
   self.assertEqual(state['total'],5);self.assertEqual(state['ends_at'],1000+DURATION)
   self.assertFalse((await poll.restore_report(1,'Demo','md3','',1000,[123]))[0]);self.assertEqual((await poll.vote(1,'Demo','glass','',[123]))[0],409)
   with sqlite3.connect(p) as c, sqlite3.connect(backup) as b:c.backup(b);self.assertEqual(c.execute('SELECT * FROM orders').fetchall(),[(99,123)])
   clock[0]+=100
   after=await DesignPoll(backup,lambda:clock[0],fixed_start=1000).status(None,[123]);self.assertEqual(after['total'],5);self.assertEqual(after['ends_at'],1000+DURATION)
   self.assertEqual(after['counts'],{'md3':5,'glass':0})
   with sqlite3.connect(backup) as c:self.assertEqual(c.execute('SELECT * FROM orders').fetchall(),[(99,123)])
 async def test_first_verified_vote_precedence(self):
  with tempfile.TemporaryDirectory() as d:
   p=DesignPoll(Path(d)/'shop.db',lambda:1100,fixed_start=1000)
   await p.vote(99,'Mock','glass','',[1]);self.assertTrue((await p.restore_report(99,'Mock','md3','',1010,[1]))[0]);self.assertEqual((await p.status(99,[1]))['my_vote'],'md3')
   self.assertFalse((await p.restore_report(99,'Mock','glass','',1050,[1]))[0])
