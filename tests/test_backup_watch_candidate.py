import asyncio, pathlib, sqlite3, sys, tempfile, types, unittest, os
from unittest.mock import patch
aiogram=types.ModuleType('aiogram'); aiotypes=types.ModuleType('aiogram.types')
class File:
    def __init__(self,path,filename): self.path=path; self.filename=filename
aiotypes.FSInputFile=File; aiogram.types=aiotypes
sys.modules['aiogram']=aiogram;sys.modules['aiogram.types']=aiotypes
import dbsafe
def newdb(path):
    c=sqlite3.connect(path)
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript('CREATE TABLE users(id INTEGER, balance INTEGER); CREATE TABLE orders(status TEXT); CREATE TABLE reviews(id INTEGER); CREATE TABLE products(id INTEGER); INSERT INTO users VALUES(1,10); INSERT INTO orders VALUES("new"); INSERT INTO products VALUES(1);')
    c.commit();return c
class Bot:
    def __init__(self): self.files=[];self.ref_ok=True;self.fail=False;self.deleted=[]
    async def send_document(self,recipient,doc,**kw):
        if self.fail: raise RuntimeError('mock offline')
        if isinstance(doc,File): 
            assert dbsafe.check_backup(doc.path)
            self.files.append((recipient,kw['caption'],doc.filename))
        return types.SimpleNamespace(document=types.SimpleNamespace(file_id='fake-file'), message_id=len(self.files))
    async def set_my_description(self,**kw):
        if not self.ref_ok: raise RuntimeError('mock ref error')
    async def pin_chat_message(self,*a,**kw):
        if not self.ref_ok: raise RuntimeError('mock pin error')
    async def delete_message(self,**kw): self.deleted.append(kw)

class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=pathlib.Path(self.tmp.name)/'test.db';self.con=newdb(self.path)
    async def asyncTearDown(self):
        self.con.close();self.tmp.cleanup()
    async def test_updates_without_count_changes(self):
        watch=dbsafe.BackupWatch(self.path);a=watch.poll();self.assertEqual(watch.poll(),a)
        self.con.execute('update users set balance=20');self.con.commit();self.assertGreater(watch.poll(),a)
        b=watch.poll(); self.con.execute("update orders set status='cancelled'");self.con.commit();self.assertGreater(watch.poll(),b);watch.close()
    async def test_rollback_not_change(self):
        watch=dbsafe.BackupWatch(self.path);a=watch.poll();self.con.execute('update users set balance=99');self.con.rollback();self.assertEqual(a,watch.poll());watch.close()
    async def test_backup_integrity_count_and_no_delete(self):
        bot=Bot();self.assertTrue(await dbsafe.send_backup(bot,self.path,[1,2],'test',everyone=False));self.assertEqual(len(bot.files),1)
        self.assertIn('Пользователей: 1, заказов: 1',bot.files[0][1]);self.assertTrue(await dbsafe.send_backup(bot,self.path,[1,2],'test',everyone=False))
        self.assertFalse(bot.deleted)
    async def test_telegram_failure_retry_signal(self):
        bot=Bot();bot.fail=True;self.assertFalse(await dbsafe.send_backup(bot,self.path,[1],'test'));bot.fail=False;self.assertTrue(await dbsafe.send_backup(bot,self.path,[1],'test'))
    async def test_ref_failure_retry_signal(self):
        bot=Bot();bot.ref_ok=False;self.assertFalse(await dbsafe.send_backup(bot,self.path,[1],'test'));self.assertFalse(bot.deleted)
    async def test_missing_source_not_created(self):
        missing=pathlib.Path(self.tmp.name)/'missing.db';self.assertIsNone(dbsafe.BackupWatch(missing).poll());self.assertFalse(missing.exists())
    async def test_recipient_allowlist(self):
        with patch.dict(os.environ, {'PHONKER_BACKUP_RECIPIENTS':'1,3'}):
            self.assertEqual(dbsafe.configured_backup_recipients([1,2,3]),(1,3))
        with patch.dict(os.environ, {'PHONKER_BACKUP_RECIPIENTS':'1,99'}):
            with self.assertRaises(RuntimeError): dbsafe.configured_backup_recipients([1,2,3])
    async def test_both_recipient_delivery(self):
        bot=Bot();calls=[];original=bot.send_document
        async def send(recipient,doc,**kw):
            calls.append(recipient)
            return await original(recipient,doc,**kw)
        bot.send_document=send
        self.assertTrue(await dbsafe.send_backup(bot,self.path,[1,3],'test',everyone=True,require_all=True))
        self.assertEqual(calls,[1,3])
    async def test_partial_delivery_not_acknowledged(self):
        bot=Bot();original=bot.send_document
        async def send(recipient,doc,**kw):
            if recipient==3: raise RuntimeError('mock second recipient unavailable')
            return await original(recipient,doc,**kw)
        bot.send_document=send
        self.assertFalse(await dbsafe.send_backup(bot,self.path,[1,3],'test',everyone=True,require_all=True))
    async def test_real_loop_update_and_retry(self):
        bot=Bot();old=(dbsafe.CHECK_EVERY,dbsafe.QUICK_GAP,dbsafe.RETRY_GAP);dbsafe.CHECK_EVERY=.02;dbsafe.QUICK_GAP=.03;dbsafe.RETRY_GAP=.05
        task=asyncio.create_task(dbsafe.backup_loop(bot,self.path,[1]))
        try:
            for _ in range(50):
                if bot.files: break
                await asyncio.sleep(.02)
            self.assertEqual(len(bot.files),1);self.con.execute('update users set balance=42');self.con.commit()
            for _ in range(50):
                if len(bot.files)>=2:break
                await asyncio.sleep(.02)
            self.assertEqual(len(bot.files),2)
        finally:
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
            dbsafe.CHECK_EVERY,dbsafe.QUICK_GAP,dbsafe.RETRY_GAP=old
if __name__=='__main__': unittest.main()
