"""Local synthetic Telegram forum lifecycle QA. No tokens, network, real buyers, or money."""
import asyncio
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as N

from order_workflow import Settings, Store, Workflow, callback_data

GROUP=-1001234567890
STAFF=frozenset({101,102})
BOT_ID=103

# Only this precise fake class simulates a definitive Bot API rejection.
Rejected=type('TelegramBadRequest',(Exception,),{'__module__':'aiogram.exceptions'})

class FakeForumBot:
    def __init__(self):
        self.creates=[];self.sends=[];self.edits=[];self.closes=[];self.reads=[]
        self.private=True;self.forum=True;self.manage=True;self.count=3
        self.fail_create=None;self.fail_send=None;self.fail_close=None
        self.wrong_thread=False;self.wrong_group=False;self.fixed_thread=None
        self.verify_reads=0;self.audience_changes_at=None
        self.bound={}
    async def get_chat(self,chat_id):
        self.reads.append(('get_chat',chat_id))
        return N(id=chat_id,type='supergroup',is_forum=self.forum,username=None if self.private else 'public',active_usernames=[],linked_chat_id=None)
    async def get_me(self):return N(id=BOT_ID)
    async def get_chat_member(self,chat_id,user_id):
        return N(status='administrator' if user_id==BOT_ID else 'member',user=N(id=user_id,is_bot=user_id==BOT_ID),can_manage_topics=self.manage if user_id==BOT_ID else False)
    async def get_chat_member_count(self,chat_id):
        self.verify_reads+=1
        return self.count+int(self.audience_changes_at is not None and self.verify_reads>=self.audience_changes_at)
    async def create_forum_topic(self,**kw):
        self.creates.append(kw);await asyncio.sleep(.005)
        if self.fail_create:raise self.fail_create
        return N(message_thread_id=self.fixed_thread if self.fixed_thread is not None else 2000+len(self.creates))
    async def send_message(self,**kw):
        self.sends.append(kw);await asyncio.sleep(.005)
        if self.fail_send:raise self.fail_send
        mid=5000+len(self.sends);thread=kw['message_thread_id']
        self.bound[mid]=thread
        return N(chat=N(id=kw['chat_id']+(1 if self.wrong_group else 0)),message_id=mid,message_thread_id=thread+(1 if self.wrong_thread else 0))
    async def edit_message_text(self,**kw):
        self.edits.append(kw)
        return N(chat=N(id=kw['chat_id']),message_id=kw['message_id'],message_thread_id=self.bound[kw['message_id']])
    async def close_forum_topic(self,**kw):
        self.closes.append(kw)
        if self.fail_close:raise self.fail_close
        return True

class ForumTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'synthetic.sqlite3'
        with sqlite3.connect(self.path) as con:
            con.execute('CREATE TABLE orders(order_id INTEGER PRIMARY KEY,user_id INTEGER,product_name TEXT,price INTEGER,status TEXT,delivered INTEGER)')
            for i in range(1,8):con.execute('INSERT INTO orders VALUES(?,?,?,?,?,?)',(i,777,'Выдуманный товар | почта: test@example.test',100+i,'confirmed',0))
        self.base=self.source_rows()
        self.store=Store(self.path);self.bot=FakeForumBot()
        self.settings=Settings(enabled=True,group_id=GROUP,staff_ids=STAFF,private_confirmed=True,fulfillment_ids=frozenset({101}),finance_ids=frozenset({102}))
        self.workflow=Workflow(self.store,self.settings,markup=lambda b:b or None)
    async def asyncTearDown(self):
        self.assertEqual(self.source_rows(),self.base,'Workflow must not mutate shop orders')
        self.temp.cleanup()
    def source_rows(self):
        with sqlite3.connect(self.path) as con:return con.execute('SELECT * FROM orders ORDER BY order_id').fetchall()
    def card(self,n):return self.store.snapshot(n)[1]
    async def publish(self,n):
        return await self.workflow.publish_order(self.bot,n)
    async def test_exactly_one_topic_and_card_for_same_order_under_race(self):
        result=await asyncio.gather(*(self.publish(1) for _ in range(12)))
        self.assertEqual(result.count('sent'),1);self.assertEqual(len(self.bot.creates),1);self.assertEqual(len(self.bot.sends),1)
        c=self.card(1);m=self.bot.sends[0]
        self.assertEqual(self.bot.creates[0],{'chat_id':GROUP,'name':'Заказ №1'})
        self.assertEqual((c['group_id'],c['thread_id'],c['message_id'],c['topic_owned']),(GROUP,2001,5001,1))
        self.assertEqual(m['message_thread_id'],c['thread_id']);self.assertTrue(m['protect_content']);self.assertNotIn('test@example.test',m['text'])
        self.assertEqual(await self.publish(1),'refreshed');self.assertEqual(len(self.bot.creates),1);self.assertEqual(len(self.bot.sends),1)
    async def test_two_orders_same_buyer_are_distinct(self):
        self.assertEqual(await self.publish(1),'sent');self.assertEqual(await self.publish(2),'sent')
        self.assertNotEqual(self.card(1)['thread_id'],self.card(2)['thread_id'])
        self.assertEqual(len(self.bot.creates),2)
        self.assertTrue(all(x['chat_id']==GROUP for x in self.bot.sends))
    async def test_nonforum_and_missing_management_fail_closed(self):
        self.bot.forum=False;self.assertEqual(await self.publish(1),'group_not_verified')
        self.bot.forum=True;self.bot.manage=False;self.assertEqual(await self.publish(1),'group_not_verified')
        self.bot.manage=True;self.bot.private=False;self.assertEqual(await self.publish(1),'group_not_verified')
        self.assertEqual(self.bot.creates,[]);self.assertIsNone(self.card(1))
    async def test_legacy_static_topic_rejected(self):
        env={'ORDER_WORKFLOW_ENABLED':'1','ORDER_WORKFLOW_GROUP_ID':str(GROUP),'ORDER_WORKFLOW_FULFILLMENT_IDS':'101','ORDER_WORKFLOW_FINANCE_IDS':'102','ORDER_WORKFLOW_PRIVATE_CONFIRMED':'1','ORDER_WORKFLOW_THREAD_ID':'2001'}
        s=Settings.from_env(env,legacy_group_id=-1009999);self.assertFalse(s.enabled);self.assertEqual(s.error,'legacy_shared_thread_unsupported')
    async def test_ambiguous_topic_create_never_repeated(self):
        self.bot.fail_create=RuntimeError('synthetic timeout');self.assertEqual(await self.publish(1),'uncertain')
        self.bot.fail_create=None;self.assertEqual(await self.publish(1),'uncertain')
        self.assertEqual(len(self.bot.creates),1);self.assertEqual(self.bot.sends,[]);self.assertEqual(self.card(1)['publish_state'],'uncertain')
    async def test_ambiguous_card_send_never_repeated(self):
        self.bot.fail_send=RuntimeError('synthetic timeout')
        self.assertEqual(await self.publish(1),'uncertain');self.assertEqual(self.card(1)['thread_id'],2001)
        self.bot.fail_send=None;self.assertEqual(await self.publish(1),'uncertain')
        self.assertEqual(len(self.bot.creates),1);self.assertEqual(len(self.bot.sends),1)
    async def test_resume_persisted_topic_without_recreate(self):
        kind,o,c=self.store.claim(1,GROUP,None);self.assertEqual(kind,'claimed')
        self.assertTrue(self.store.mark_topic_created(1,GROUP,c['token'],2424))
        ids,uncertain=self.store.sync_ids(GROUP);self.assertIn(1,ids);self.assertEqual(uncertain,0)
        self.assertEqual(await self.publish(1),'sent');self.assertEqual(self.bot.creates,[])
        self.assertEqual(len(self.bot.sends),1);self.assertEqual(self.bot.sends[0]['message_thread_id'],2424)
    async def test_crash_before_create_or_during_send_not_blindly_retried(self):
        _,_,a=self.store.claim(1,GROUP,None);self.assertEqual(await self.publish(1),'uncertain')
        _,_,b=self.store.claim(2,GROUP,None);self.assertTrue(self.store.mark_topic_created(2,GROUP,b['token'],2202))
        o,c=self.store.claim_card_send(2,GROUP,b['token'],2202);self.assertTrue(c)
        self.assertEqual(await self.publish(2),'uncertain')
        ids,uncertain=self.store.sync_ids(GROUP);self.assertNotIn(1,ids);self.assertNotIn(2,ids);self.assertEqual(uncertain,2);self.assertEqual(self.bot.creates+self.bot.sends,[])
    async def test_rejected_create_allows_retry_but_not_ambiguous(self):
        self.bot.fail_create=Rejected('synthetic bad request');self.assertEqual(await self.publish(1),'topic_rejected')
        self.assertEqual(self.card(1)['topic_state'],'create_ready')
        self.bot.fail_create=None;self.assertEqual(await self.publish(1),'sent')
        self.assertEqual(len(self.bot.creates),2);self.assertEqual(len(self.bot.sends),1)
    async def test_rejected_card_resumes_same_topic(self):
        self.bot.fail_send=Rejected('synthetic bad request');self.assertEqual(await self.publish(1),'card_rejected')
        c=self.card(1);self.assertEqual(c['topic_state'],'ready');self.assertEqual(c['thread_id'],2001)
        self.bot.fail_send=None;self.assertEqual(await self.publish(1),'sent')
        self.assertEqual(len(self.bot.creates),1);self.assertEqual([x['message_thread_id'] for x in self.bot.sends],[2001,2001])
    async def test_audience_change_before_create_then_recover(self):
        self.bot.audience_changes_at=2;self.assertEqual(await self.publish(1),'group_not_verified')
        self.assertEqual(self.bot.creates,[]);self.assertEqual(self.card(1)['topic_state'],'create_ready')
        self.bot.audience_changes_at=None;self.assertEqual(await self.publish(1),'sent');self.assertEqual(len(self.bot.creates),1)
    async def test_audience_change_after_create_no_send_then_resume(self):
        self.bot.audience_changes_at=3;self.assertEqual(await self.publish(1),'group_not_verified')
        self.assertEqual(len(self.bot.creates),1);self.assertEqual(self.bot.sends,[]);self.assertEqual(self.card(1)['topic_state'],'ready')
        self.bot.audience_changes_at=None;self.assertEqual(await self.publish(1),'sent');self.assertEqual(len(self.bot.creates),1);self.assertEqual(len(self.bot.sends),1)
    async def test_wrong_response_thread_or_group_not_bound(self):
        self.bot.wrong_thread=True;self.assertEqual(await self.publish(1),'uncertain');self.assertIsNone(self.card(1)['message_id'])
        self.bot.wrong_thread=False;self.bot.wrong_group=True;self.assertEqual(await self.publish(2),'uncertain');self.assertIsNone(self.card(2)['message_id'])
    async def test_duplicate_thread_response_cannot_bind_two_orders(self):
        self.bot.fixed_thread=2222;self.assertEqual(await self.publish(1),'sent')
        self.assertEqual(await self.publish(2),'uncertain');self.assertIsNone(self.card(2)['thread_id']);self.assertEqual(len(self.bot.sends),1)
    async def test_terminal_card_refreshed_then_closed_once(self):
        self.assertEqual(await self.publish(1),'sent')
        with sqlite3.connect(self.path) as c:c.execute("UPDATE orders SET status='completed',delivered=1 WHERE order_id=1")
        self.base=self.source_rows()
        self.assertEqual(await self.publish(1),'refreshed')
        self.assertIsNone(self.bot.edits[-1]['reply_markup'])
        self.assertEqual(self.bot.closes,[{'chat_id':GROUP,'message_thread_id':2001}]);self.assertEqual(self.card(1)['close_state'],'closed')
        self.assertEqual(await self.publish(1),'refreshed');self.assertEqual(len(self.bot.closes),1);self.assertEqual(len(self.bot.creates),1)
    async def test_close_recovery_is_idempotent(self):
        await self.publish(1)
        with sqlite3.connect(self.path) as c:c.execute("UPDATE orders SET status='cancelled' WHERE order_id=1")
        self.base=self.source_rows()
        self.bot.fail_close=RuntimeError('synthetic timeout')
        self.assertEqual(await self.publish(1),'refreshed');self.assertEqual(self.card(1)['close_state'],'open')
        self.bot.fail_close=Rejected('TOPIC_NOT_MODIFIED')
        self.assertEqual(await self.publish(1),'refreshed');self.assertEqual(self.card(1)['close_state'],'closed')
        self.assertEqual(len(self.bot.creates),1);self.assertEqual(len(self.bot.sends),1)
    async def test_legacy_flat_cards_not_reposted(self):
        # This models a previous generic staff queue using a shared topic. No extra
        # messages are created and neither shared topic nor legacy card is closed.
        self.store.snapshot(1)
        with sqlite3.connect(self.path) as con:
            con.execute("INSERT INTO staff_workflow_cards(order_id,group_id,message_id,thread_id,token,publish_state) VALUES (1,?,?,22,'abcdefgh01','sent')",(GROUP,9001))
            con.execute("INSERT INTO staff_workflow_cards(order_id,group_id,message_id,thread_id,token,publish_state) VALUES (2,?,?,22,'abcdefgh02','sent')",(GROUP,9002))
        self.assertEqual(await self.publish(1),'legacy_layout');self.assertEqual(await self.publish(2),'legacy_layout')
        self.assertEqual(self.bot.creates+self.bot.sends+self.bot.closes,[])

if __name__=='__main__':unittest.main()
