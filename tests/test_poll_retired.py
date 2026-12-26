import tempfile, sqlite3, unittest
from pathlib import Path
from theme_vote import DesignPoll, DURATION
from theme_vote_bot import result_text
class Bot:
    def __init__(self): self.sent=[]
    async def send_message(self,*a,**kw): self.sent.append(a)
class Retirement(unittest.IsolatedAsyncioTestCase):
    async def test_retire_silently_without_losing_votes(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'shop.db'
            p=DesignPoll(path,lambda:1001,fixed_start=1000)
            for uid,choice in [(1,'glass'),(2,'md3'),(3,'glass')]:
                self.assertEqual((await p.vote(uid,'Test',choice,'',[99]))[0],200)
            retired=DesignPoll(path,lambda:1002,fixed_start=1000,retired=True)
            st=await retired.status(None,[99])
            self.assertFalse(st['open']);self.assertTrue(st['archived'])
            self.assertEqual(st['counts'],{'md3':1,'glass':2})
            self.assertEqual(st['ends_at'],1000+DURATION)
            self.assertEqual(st['winner'],'md3')
            self.assertEqual((await retired.vote(4,'Test','md3','',[99]))[0],409)
            bot=Bot();await retired.flush(bot);self.assertEqual(bot.sent,[])
            self.assertIn('Оставили новый дизайн',result_text(st))
            with sqlite3.connect(path) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM design_votes').fetchone()[0],3)
                self.assertEqual(c.execute("SELECT count(*) FROM design_vote_outbox WHERE event='final'").fetchone()[0],0)
            self.assertEqual((await DesignPoll(path,lambda:1003,retired=True).status(None,[99]))['total'],3)
