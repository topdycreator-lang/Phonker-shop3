"""Synthetic only. No Telegram requests, no real shop DB, no secrets."""
import asyncio
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as N
from dataclasses import replace

from order_workflow import Settings, Store, Workflow, order_parts, parse_callback, callback_data, render

GROUP=-1001234567890
FULFILL=10101
FINANCE=20202
BOT=30303


def settings(**overrides):
    env={'ORDER_WORKFLOW_ENABLED':'1','ORDER_WORKFLOW_GROUP_ID':str(GROUP),'ORDER_WORKFLOW_FULFILLMENT_IDS':str(FULFILL),'ORDER_WORKFLOW_FINANCE_IDS':str(FINANCE),'ORDER_WORKFLOW_PRIVATE_CONFIRMED':'1'}
    env.update(overrides)
    return Settings.from_env(env,legacy_group_id=-1009999)


def open_synthetic(path):
    with sqlite3.connect(path) as con:
        con.executescript('''
        CREATE TABLE orders(order_id INTEGER PRIMARY KEY,user_id INTEGER, product_name TEXT, price INTEGER,status TEXT, delivered INTEGER);
        CREATE TABLE wallets(user_id INTEGER,balance INTEGER);
        CREATE TABLE payouts(id INTEGER,amount INTEGER,status TEXT);
        CREATE TABLE products(product_id INTEGER,stock INTEGER);
        CREATE TABLE notifications(id INTEGER, body TEXT);
        INSERT INTO wallets VALUES(900,1450);
        INSERT INTO payouts VALUES(10,300,'pending');
        INSERT INTO products VALUES(1,7);
        ''')
        for oid in range(1,15):
            status='pending' if oid==11 else ('completed' if oid==12 else 'confirmed')
            con.execute('INSERT INTO orders VALUES(?,?,?,?,?,?)',(oid,900+oid,f'Пасс {oid} | почта: test{oid}@example.test | промо: HIDDEN_TEST',500+oid,status,int(oid==12)))


def source_snapshot(path):
    with sqlite3.connect(path) as con:return {table:con.execute('SELECT * FROM '+table+' ORDER BY 1').fetchall() for table in ('orders','wallets','payouts','products','notifications')}

class FakeBot:
    def __init__(self):self.sent=[];self.edits=[];self.calls=[];self.count=3;self.public=False;self.fail=False;self.thread=None;self.change_after_count=None;self.count_checks=0
    async def get_chat(self,chat_id):
        self.calls.append(('chat',chat_id));return N(id=chat_id,type='supergroup',username='public' if self.public else None,active_usernames=[],linked_chat_id=None,is_forum=True)
    async def create_forum_topic(self,**kw):self.thread=2000+(self.thread or 0)+1;return N(message_thread_id=self.thread)
    async def close_forum_topic(self,**kw):self.calls.append(('close',kw['message_thread_id']));return True
    async def get_me(self):self.calls.append(('me',));return N(id=BOT)
    async def get_chat_member(self,chat_id,user_id):
        self.calls.append(('member',chat_id,user_id));return N(status='administrator' if user_id==BOT else 'member',can_manage_topics=True,user=N(id=user_id,is_bot=user_id==BOT))
    async def get_chat_member_count(self,chat_id):
        self.count_checks+=1;self.calls.append(('count',chat_id));return self.count+1 if self.change_after_count and self.count_checks>=self.change_after_count else self.count
    async def send_message(self,**kwargs):
        self.sent.append(kwargs);await asyncio.sleep(0.002)
        if self.fail:raise RuntimeError('uncertain fake transport')
        return N(message_id=5000+len(self.sent),chat=N(id=kwargs['chat_id']),message_thread_id=kwargs.get('message_thread_id'))
    async def edit_message_text(self,**kwargs):self.edits.append(kwargs)


class FakeCall:
    def __init__(self,bot,data,card,*,actor=FULFILL,group=GROUP,message=None,thread=None,ident='q1'):
        self.bot=bot;self.data=data;self.from_user=N(id=actor,is_bot=False);self.id=ident;self.message=N(chat=N(id=group),message_id=card['message_id'] if message is None else message,message_thread_id=card['thread_id'] if thread is None else thread,date=1);self.answers=[]
    async def answer(self,text,**kw):self.answers.append((text,kw))


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'synthetic.sqlite3';open_synthetic(self.path);self.base=source_snapshot(self.path);self.s=settings();self.bot=FakeBot();self.w=Workflow(Store(self.path),self.s,markup=lambda b:b or None)
    async def asyncTearDown(self): self.temp.cleanup()
    def counts(self):
        with sqlite3.connect(self.path) as con:
            tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            return tuple(con.execute('SELECT count(*) FROM '+t).fetchone()[0] if t in tables else 0 for t in ('staff_workflow_cards','staff_workflow_audit'))
    def card(self,n):return self.w.store.snapshot(n)[1]
    def audit(self):
        with sqlite3.connect(self.path) as con:return con.execute('SELECT order_id,actor_id,actor_role,action,before_state,after_state FROM staff_workflow_audit ORDER BY audit_id').fetchall()
    async def publish(self,n):self.assertEqual(await self.w.publish_order(self.bot,n),'sent');return self.card(n)
    async def click(self,n,act,*,who=FULFILL,ident='q1',data=None,group=GROUP,msg=None,thread=None):
        card=self.card(n); c=FakeCall(self.bot,data or callback_data(n,card['token'],act),card,actor=who,ident=ident,group=group,message=msg,thread=thread);await self.w.handle_callback(c);self.assertEqual(len(c.answers),1);return c
    def no_source_effects(self):self.assertEqual(source_snapshot(self.path),self.base)
    def test_config_strict_roles(self):
        self.assertTrue(self.s.enabled);self.assertFalse(Settings.from_env({}).enabled)
        for bad in ({'ORDER_WORKFLOW_FINANCE_IDS':''},{'ORDER_WORKFLOW_FULFILLMENT_IDS':str(FINANCE)},{'ORDER_WORKFLOW_PRIVATE_CONFIRMED':'0'},{'ORDER_WORKFLOW_STAFF_IDS':'444'},{'ORDER_WORKFLOW_GROUP_ID':'-1009999'},{'ORDER_WORKFLOW_SHOW_FULL_EMAIL':'1'}):self.assertFalse(settings(**bad).enabled,bad)
        self.assertTrue(settings(ORDER_WORKFLOW_SHOW_FULL_EMAIL='1',ORDER_WORKFLOW_EMAIL_NECESSARY='1').full_email)
    async def test_disabled_no_side_effect(self):
        w=Workflow(Store(self.path),Settings(),markup=lambda b:b);self.assertEqual(await w.publish_order(self.bot,1),'disabled');self.assertEqual(self.bot.calls,[]);self.assertEqual(self.counts(),(0,0));self.no_source_effects()
    async def test_publish_masked_no_buyer(self):
        c=await self.publish(1);m=self.bot.sent[0];self.assertEqual(m['chat_id'],GROUP);self.assertTrue(m['protect_content']);self.assertIn('t***@***.test',m['text']);self.assertNotIn('test1@example.test',m['text']);self.assertNotIn('HIDDEN_TEST',m['text']);self.assertEqual(len(m['reply_markup']),5);self.assertEqual(c['message_id'],5001);self.assertTrue(all(parse_callback(d)[0]==1 and len(d.encode())<=64 for _,d in m['reply_markup']));self.no_source_effects()
    async def test_duplicate_publish(self):
        r=await asyncio.gather(self.w.publish_order(self.bot,1),self.w.publish_order(self.bot,1));self.assertIn('sent',r);self.assertEqual(len(self.bot.sent),1);self.assertEqual(self.counts(),(1,0));self.assertIn(await self.w.publish_order(self.bot,1),('refreshed','unchanged'));self.assertEqual(len(self.bot.sent),1);self.no_source_effects()
    async def test_group_not_verified_and_changed(self):
        self.bot.public=True;self.assertEqual(await self.w.publish_order(self.bot,1),'group_not_verified');self.assertEqual(self.counts(),(0,0));self.bot.public=False;self.bot.change_after_count=2;self.assertEqual(await self.w.publish_order(self.bot,1),'group_not_verified');self.assertEqual(self.bot.sent,[]);self.assertEqual(self.card(1)['topic_state'],'create_ready');self.no_source_effects()
    async def test_ambiguous_send_not_repeated(self):
        self.bot.fail=True;self.assertEqual(await self.w.publish_order(self.bot,1),'uncertain');self.bot.fail=False;self.assertEqual(await self.w.publish_order(self.bot,1),'uncertain');self.assertEqual(len(self.bot.sent),1);self.no_source_effects()
    async def test_roles_and_finance_effects(self):
        for i in range(1,6):await self.publish(i)
        # Fulfilment cannot request cancellation/refund; finance cannot mark fulfilment.
        for actor,action,oid in [(FULFILL,'cn',1),(FULFILL,'cr',2),(FINANCE,'ok',3),(FINANCE,'fc',4),(777,'fp',5)]:
            await self.click(oid,action,who=actor,ident=f'deny-{oid}');self.assertEqual(self.card(oid)['state'],'open')
        self.assertEqual(self.counts(),(5,0))
        for oid,actor,action,state in [(1,FULFILL,'fc','pending_manual_review'),(2,FINANCE,'cr','pending_manual_review'),(3,FULFILL,'ok','completed_internal'),(4,FINANCE,'cn','pending_manual_review'),(5,FINANCE,'fp','pending_manual_review')]:
            c=await self.click(oid,action,who=actor,ident=f'pass-{oid}');self.assertEqual(self.card(oid)['state'],state);self.assertTrue(c.answers[0][0])
        self.assertEqual(self.counts(),(5,5));self.assertEqual([x[2] for x in self.audit()],['fulfillment','finance','fulfillment','finance','finance']);self.assertEqual(self.w.store.snapshot(3)[0].status,'completed');self.assertTrue(all(m['chat_id'] in (GROUP,903) for m in self.bot.sent+self.bot.edits));self.assertTrue(all(m['chat_id']==GROUP for m in self.bot.edits))
    async def test_cross_order_wrong_group_and_message(self):
        ca=await self.publish(1);cb=await self.publish(2)
        await self.click(1,'ok',data=callback_data(2,ca['token'],'ok'),ident='a');await self.click(1,'ok',data=callback_data(2,cb['token'],'ok'),ident='b');await self.click(1,'ok',group=-1009999,ident='c');await self.click(1,'ok',msg=999,ident='d');await self.click(1,'ok',data='ow:bad',ident='e');self.assertEqual(self.counts(),(2,0));self.assertEqual(self.card(1)['state'],'open');self.assertEqual(self.card(2)['state'],'open');self.no_source_effects()
    async def test_replay_duplicate_and_concurrent(self):
        c=await self.publish(1);d=callback_data(1,c['token'],'fc');e=callback_data(1,c['token'],'cn');a,b=FakeCall(self.bot,d,c,actor=FULFILL,ident='r1'),FakeCall(self.bot,e,c,actor=FINANCE,ident='r2');await asyncio.gather(self.w.handle_callback(a),self.w.handle_callback(b));self.assertEqual(self.counts(),(1,1));await self.w.handle_callback(a);await self.w.handle_callback(b);self.assertEqual(self.counts(),(1,1));self.no_source_effects()
    async def test_source_pending_and_closed(self):
        c=await self.publish(11);self.assertEqual(len(self.bot.sent[-1]['reply_markup']),3);await self.click(11,'ok',ident='pending');self.assertEqual(self.card(11)['state'],'open');self.assertEqual(await self.w.publish_order(self.bot,12),'inactive');c=await self.publish(1)
        with sqlite3.connect(self.path) as db:db.execute("UPDATE orders SET status='completed' WHERE order_id=1")
        self.base=source_snapshot(self.path);await self.click(1,'ok',ident='closed');self.assertEqual(self.card(1)['state'],'open');self.assertEqual(self.counts(),(2,0));self.assertIsNone(self.bot.edits[-1]['reply_markup']);self.no_source_effects()
    async def test_full_email_requires_confirmed_roles_group_and_necessity(self):
        self.w=Workflow(Store(self.path),settings(ORDER_WORKFLOW_SHOW_FULL_EMAIL='1',ORDER_WORKFLOW_EMAIL_NECESSARY='1'),markup=lambda b:b);self.assertEqual(await self.w.publish_order(self.bot,1),'sent');self.assertIn('test1@example.test',self.bot.sent[0]['text']);self.bot.count=4;self.assertEqual(await self.w.publish_order(self.bot,2),'group_not_verified');self.assertEqual(len(self.bot.sent),1);self.no_source_effects()
    async def test_explicit_thread_stale_config(self):
        self.assertFalse(settings(ORDER_WORKFLOW_THREAD_ID='42').enabled)

    def test_no_other_email_source(self):
        product,mail=order_parts('Про пасс illegal@example.test | промо: something');self.assertNotIn('illegal@example.test',product);self.assertEqual(mail,'не указана в карточке заказа')
        product,mail=order_parts('Пасс | почта: not-an-email');self.assertEqual(mail,'не указана в карточке заказа')
        product,mail=order_parts('Пасс | почта: test@example.test - выпало: Brawl Pass');self.assertEqual(mail,'t***@***.test')

if __name__=='__main__':unittest.main()
