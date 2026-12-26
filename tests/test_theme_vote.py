import asyncio
import tempfile
import unittest
from pathlib import Path
from aiohttp import web
from aiohttp.test_utils import TestClient,TestServer
from theme_vote import DesignPoll,setup,DURATION
class Bot:
    def __init__(self):self.messages=[]
    async def send_message(self,to,msg,**kw):self.messages.append((to,msg,kw))
class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_poll(self):
        with tempfile.TemporaryDirectory() as d:
            clock=[1000]
            p=DesignPoll(Path(d)/'v.sqlite3',lambda:clock[0]); b=Bot()
            state=await p.status(None,[99]);self.assertEqual(state['ends_at'],1000+DURATION)
            results=await asyncio.gather(p.vote(1,'@test','glass','круто',[99]),p.vote(1,'@test','md3','повтор',[99]))
            self.assertEqual(sorted(r[0] for r in results),[200,409])
            await p.vote(2,'@test2','glass','',[99])
            await p.flush(b);await p.flush(b);self.assertEqual(len(b.messages),2)
            self.assertIn('ID 2',b.messages[-1][1])
            self.assertEqual((await p.status(2,[99]))['counts']['glass'],2 if results[0][0]==200 else 1)
            clock[0]+=DURATION
            result=await p.status(None,[99]);self.assertFalse(result['open'])
            self.assertEqual(result['winner'],'glass' if results[0][0]==200 else 'md3')
            self.assertEqual((await p.vote(3,'anon','glass','',[99]))[0],409)
            await p.flush(b);self.assertEqual(len(b.messages),3)
            restart=DesignPoll(Path(d)/'v.sqlite3',lambda:clock[0]+1000)
            self.assertEqual((await restart.status(None,[99]))['ends_at'],1000+DURATION)
    async def test_http(self):
        with tempfile.TemporaryDirectory() as d:
            b=Bot();app=web.Application()
            def auth(req):return (int(req.headers['X-Test-User']),{'username':'tester'}) if 'X-Test-User' in req.headers else None
            async def card(uid):return {'first_name':'Test'}
            setup(app,auth,card,{'bot':b,'admin_ids':lambda:[99]},Path(d)/'v.sqlite3',retired=False)
            async with TestClient(TestServer(app)) as c:
                self.assertEqual((await c.post('/api/theme-vote',json={'choice':'md3'})).status,401)
                self.assertEqual((await c.post('/api/theme-vote',headers={'X-Test-User':'11'},json={'choice':'bad'})).status,400)
                r=await c.post('/api/theme-vote',headers={'X-Test-User':'11'},json={'choice':'md3','comment':'hello'})
                self.assertEqual(r.status,200);self.assertEqual((await r.json())['counts']['md3'],1)
                r=await c.post('/api/theme-vote',headers={'X-Test-User':'11'},json={'choice':'glass'});self.assertEqual(r.status,409)
if __name__=='__main__':unittest.main()
