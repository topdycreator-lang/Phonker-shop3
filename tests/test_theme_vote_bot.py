import asyncio
import tempfile
import unittest
from pathlib import Path
from theme_vote import DesignPoll,percentages,DURATION
from theme_vote_bot import AnnouncementQueue,result_text
class Bot:
    def __init__(self):self.sent=[]
    async def send_message(self,who,text,**kwargs):self.sent.append((who,text))
class BotPollTests(unittest.IsolatedAsyncioTestCase):
    async def test_shared_results_and_broadcast(self):
        with tempfile.TemporaryDirectory() as d:
            clock=[1000];path=Path(d)/'poll.sqlite3';poll=DesignPoll(path,lambda:clock[0]);queue=AnnouncementQueue(path)
            st=await poll.status(None,[99]);self.assertEqual(percentages(st['counts']),{'md3':0.0,'glass':0.0})
            for uid,choice in [(1,'md3'),(2,'glass'),(3,'md3')]:
                await poll.vote(uid,'Test',choice,'',[99])
            st=await poll.status(1,[99]);self.assertIn('2 чел. (66.7%)',result_text(st));self.assertIn('1 чел. (33.3%)',result_text(st));self.assertIn('Всего голосов: 3',result_text(st))
            self.assertEqual((await poll.vote(1,'Test','glass','',[99]))[0],409)
            self.assertTrue(await queue.enqueue([1,1,2,3]));self.assertFalse(await queue.enqueue([1,2,3,4]))
            bot=Bot();await queue.run(bot,None,poll,lambda:[99],interval=0);self.assertEqual(len(bot.sent),3)
            restart=AnnouncementQueue(path);await restart.run(bot,None,poll,lambda:[99],interval=0);self.assertEqual(len(bot.sent),3)
            self.assertEqual(await restart.summary(),{'sent':3});self.assertTrue(await queue.send_review(bot,'@review',None));self.assertFalse(await restart.send_review(bot,'@review',None));self.assertEqual(len(bot.sent),4)
            clock[0]+=DURATION;st=await poll.status(2,[99]);self.assertIn('Победитель: Новый дизайн (V25)',result_text(st));self.assertFalse(st['open'])
    async def test_bot_handlers_mock(self):
        import sys,types
        from unittest.mock import patch
        from theme_vote_bot import install
        class Query:
            def in_(self,_):return self
        class Registry:
            def __init__(self):self.handlers=[]
            def register(self,handler,*_):self.handlers.append(handler)
        class Router:
            def __init__(self):self.message=Registry();self.callback_query=Registry()
        class Obj:
            def __init__(self,**kw):self.__dict__.update(kw)
        aiogram=types.ModuleType('aiogram');aiogram.F=Obj(data=Query())
        filters=types.ModuleType('aiogram.filters');filters.Command=lambda command:command
        atypes=types.ModuleType('aiogram.types');atypes.InlineKeyboardMarkup=Obj;atypes.InlineKeyboardButton=Obj;atypes.WebAppInfo=Obj
        class Msg:
            def __init__(self,uid):self.from_user=Obj(id=uid,username='tester',first_name='Test');self.chat=Obj(type='private');self.text=''
            async def answer(self,text,**kw):self.text=text;self.keyboard=kw.get('reply_markup')
            async def edit_text(self,text,**kw):await self.answer(text,**kw)
            async def edit_reply_markup(self,**kw):self.keyboard=None
        class Call:
            def __init__(self,msg,data,bot):self.message=msg;self.data=data;self.from_user=msg.from_user;self.bot=bot
            async def answer(self,*args,**kw):self.response=args
        with tempfile.TemporaryDirectory() as d,patch.dict(sys.modules,{'aiogram':aiogram,'aiogram.filters':filters,'aiogram.types':atypes}):
            async def recipients():return [1,2]
            router=Router()
            show,on_release=install(router,database_path=Path(d)/'v.sqlite3',admin_ids=lambda:[99],is_admin=lambda x:x==99,list_recipients=recipients,site_url=lambda:'https://phonkershop.com/')
            bot=Bot();msg=Msg(1)
            await on_release(bot,auto=False);self.assertEqual(bot.sent,[])
            await show(msg);self.assertIn('Всего голосов: 0',msg.text);self.assertTrue(hasattr(msg.keyboard.inline_keyboard[0][0],'web_app'));self.assertEqual(len(msg.keyboard.inline_keyboard[1]),2)
            cb=router.callback_query.handlers[0]
            await cb(Call(msg,'design:glass',bot));self.assertIn('1 чел. (100.0%)',msg.text)
            await cb(Call(msg,'design:md3',bot));self.assertIn('Твой голос: Старый дизайн (25.11)',msg.text)
            admin=Msg(99);await router.message.handlers[1](admin);self.assertIn('Предпросмотр рассылки 2',admin.text)
            await router.callback_query.handlers[1](Call(msg,'design_announce:confirm',bot));self.assertEqual(bot.sent,[])
            await router.callback_query.handlers[1](Call(admin,'design_announce:confirm',bot));await asyncio.sleep(.4);self.assertEqual(len(bot.sent),2)
if __name__=='__main__':unittest.main()
