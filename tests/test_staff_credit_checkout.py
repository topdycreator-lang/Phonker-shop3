"""Exercise registered aiogram routes with an in-memory Telegram transport and actual test SQLite."""
import asyncio, sqlite3, tempfile, time, unittest
from pathlib import Path
from aiogram import Bot, Dispatcher, Router
from aiogram.client.session.base import BaseSession
from aiogram.types import Update, Message
from order_workflow import Settings, Store, Workflow, install, callback_data
import staff_balance as sb

class MemorySession(BaseSession):
    def __init__(self):super().__init__();self.out=[];self.mid=50
    async def close(self):pass
    async def stream_content(self,*a,**k):raise AssertionError('no network');yield
    async def make_request(self,bot,method,timeout=None):
        kind=method.__api_method__;self.out.append((kind,method));self.mid+=1
        if kind in ('answerCallbackQuery','editMessageReplyMarkup'):return True
        if kind=='getMe':return bot.me_fixture
        if kind=='sendMessage':
            return Message.model_validate({'message_id':self.mid,'date':int(time.time()),'chat':{'id':method.chat_id,'type':'private'},'text':method.text},context={'bot':bot})
        raise AssertionError('Unexpected transport action '+kind)

class WalletFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'synthetic.sqlite';self.store=Store(self.path)
        with sqlite3.connect(self.path) as c:
            c.executescript('''CREATE TABLE orders(order_id INTEGER PRIMARY KEY,user_id INTEGER,product_id INTEGER,product_name TEXT,price INTEGER,status TEXT,delivered INTEGER DEFAULT 0);
            CREATE TABLE products(product_id INTEGER PRIMARY KEY,name TEXT,price INTEGER,stock INTEGER,active INTEGER);
            CREATE TABLE platega_tx(user_id INTEGER,price INTEGER,status TEXT,product_id INTEGER,tx_id TEXT PRIMARY KEY,order_id INTEGER);
            CREATE TABLE payment_intake_receipts(provider TEXT,receipt_id TEXT,user_id INTEGER,product_id INTEGER,amount INTEGER,currency TEXT,order_id INTEGER);
            INSERT INTO products VALUES(1,'Демо-книга',200,3,1),(2,'Тестовый набор',150,1,1),(3,'Pass Case',50,1,1);
            INSERT INTO orders VALUES(50,600,1,'Демо-книга',200,'confirmed',0);
            INSERT INTO platega_tx VALUES(600,200,'paid',1,'synthetic',50);
            INSERT INTO payment_intake_receipts VALUES('platega','synthetic',600,1,200,'RUB',50);''')
        settings=Settings(enabled=True,group_id=-1009000,staff_ids=frozenset({71,72}),fulfillment_ids=frozenset({71}),finance_ids=frozenset({72}),private_confirmed=True)
        r=Router();self.workflow=install(r,database_path=self.path,settings=settings);self.dp=Dispatcher();self.dp.include_router(r)
        self.session=MemorySession();self.bot=Bot(token='101:NOT_A_REAL_TOKEN',session=self.session);from aiogram.types import User
        self.bot.me_fixture=User(id=101,is_bot=True,first_name='Test',username='offline_bot');self.uid=800;self.seq=0;self.scheduled=[];self.workflow.schedule=lambda bot,oid:self.scheduled.append(oid)
        with self.store.transaction() as c:
            c.execute("INSERT INTO staff_workflow_cards(order_id,group_id,thread_id,message_id,topic_owned,publish_state,token,state) VALUES(50,-1009000,500,700,1,'sent',?,'open')",('a'*20,))
    async def asyncTearDown(self):await self.bot.session.close();self.temp.cleanup()
    def action(self,action,actor=72,digest=None):
        card=self.store.snapshot(50)[1];return self.store.apply(order_id=50,token=card['token'],action=action,actor_id=actor,group_id=-1009000,message_id=700,thread_id=500,callback_id=digest or 'callback'+action,staff_ids=frozenset({71,72}),fulfillment_ids=frozenset({71}),finance_ids=frozenset({72}))
    def approve(self):
        self.assertEqual(self.action('cr')[0],'applied');self.assertEqual(self.action('yr')[2]['requested_action'],'credit_offered');return sb.wallet(self.store,600)[1][0][2]
    async def feed(self,uid,*,text=None,data=None):
        self.seq+=1
        user={'id':uid,'first_name':'Test','is_bot':False};msg={'message_id':900+self.seq,'date':int(time.time()),'chat':{'id':uid,'type':'private'},'from':user,'text':text or 'Кнопка'}
        payload={'update_id':self.seq,**({'callback_query':{'id':str(self.seq),'from':user,'chat_instance':'synthetic','message':msg,'data':data}} if data else {'message':msg})}
        await self.dp.feed_update(self.bot,Update.model_validate(payload,context={'bot':self.bot}))
    async def test_real_dispatch_balance_accept_quote_buy_repeat(self):
        token=self.approve();self.assertEqual(sb.wallet(self.store,600)[0],0)
        await self.feed(600,text='/balance');panel=self.session.out[-1][1];self.assertIn('200 ₽',panel.text);self.assertEqual(panel.reply_markup.inline_keyboard[0][0].callback_data,'sw:a:'+token)
        await self.feed(601,data='sw:a:'+token);self.assertEqual(sb.wallet(self.store,600)[0],0)
        await self.feed(600,data='sw:a:'+token);await self.feed(600,data='sw:a:'+token);self.assertEqual(sb.wallet(self.store,600)[0],200)
        await self.feed(600,text='/balance');listmsg=self.session.out[-1][1];self.assertEqual({row[0].callback_data for row in listmsg.reply_markup.inline_keyboard},{'sw:q:1','sw:q:2'})
        await self.feed(600,data='sw:q:2');quote=self.session.out[-1][1];self.assertIn('Подтвердить списание 150',quote.reply_markup.inline_keyboard[0][0].text);value=quote.reply_markup.inline_keyboard[0][0].callback_data
        await self.feed(601,data=value);self.assertEqual(sb.wallet(self.store,600)[0],200)
        await self.feed(600,data=value);await self.feed(600,data=value);self.assertEqual(sb.wallet(self.store,600)[0],50)
        with sqlite3.connect(self.path) as c:self.assertEqual(c.execute('SELECT stock FROM products WHERE product_id=2').fetchone()[0],0);self.assertEqual(c.execute('SELECT COUNT(*) FROM orders').fetchone()[0],2);self.assertEqual(c.execute('SELECT COUNT(*) FROM sw_credit_ledger').fetchone()[0],2)
        self.assertEqual(len(self.scheduled),2)
    async def test_race_finalize_credits_and_debits(self):
        t=self.approve();r=await asyncio.gather(*(asyncio.to_thread(sb.accept,self.store,600,t,True) for _ in range(10)));self.assertEqual(sum(v[0]=='credited' for v in r),1)
        quotes=[sb.quote(self.store,600,2)[0] for _ in range(4)];r=await asyncio.gather(*(asyncio.to_thread(sb.spend,self.store,600,t) for t in quotes));self.assertEqual(sum(v[0]=='purchased' for v in r),1);self.assertEqual(sb.wallet(self.store,600)[0],50)
    async def test_manual_review_no_fake_credit(self):
        with sqlite3.connect(self.path) as c:c.execute("UPDATE payment_intake_receipts SET currency='XTR'")
        self.action('cr');r=self.action('yr');self.assertEqual(r[2]['requested_action'],'manual_refund');self.assertEqual(sb.wallet(self.store,600),(0,[]));self.assertEqual(self.store.snapshot(50)[0].status,'confirmed')
    async def test_pending_reconciliation_excludes_automatic_balance_credit(self):
        with sqlite3.connect(self.path) as c:
            c.execute('CREATE TABLE payment_intake_review(provider TEXT,receipt_id TEXT,state TEXT)');c.execute("INSERT INTO payment_intake_review VALUES('platega','synthetic','pending_manual_review')")
        self.action('cr');self.assertEqual(self.action('yr')[2]['requested_action'],'manual_refund');self.assertEqual(sb.wallet(self.store,600),(0,[]))
    async def test_customer_chooses_credit_only_once_and_no_repeat_notification(self):
        token=self.approve();self.assertEqual(sb.accept(self.store,600,token,False)[0],'declined');self.assertEqual(sb.accept(self.store,600,token,True)[0],'already');self.assertEqual(sb.wallet(self.store,600),(0,[]))
    async def test_declined_credit_no_money_or_order_change(self):
        t=self.approve();await self.feed(600,data='sw:r:'+t);self.assertEqual(sb.wallet(self.store,600),(0,[]));self.assertEqual(self.store.snapshot(50)[0].status,'confirmed')
    async def test_cancel_confirm_or_back_and_fulfill(self):
        self.action('cn');self.assertEqual(self.store.snapshot(50)[0].status,'confirmed');self.action('bk');self.assertEqual(self.store.snapshot(50)[1]['state'],'open');self.action('cn',digest='again');self.assertEqual(self.action('yn')[1].status,'cancelled');self.assertEqual(sb.wallet(self.store,600)[0],0);self.assertNotEqual(self.action('ok',actor=71)[0],'applied')
    async def test_review_flag_no_account_side_effects(self):
        self.action('fc',actor=71);self.assertEqual(self.store.snapshot(50)[0].status,'confirmed');self.action('rv');self.assertEqual(self.action('ok',actor=71)[1].status,'completed');self.assertEqual(sb.wallet(self.store,600)[0],0)
    async def test_email_bound_to_order_owner_only(self):
        await self.feed(601,text='/orderemail 50 fake@example.test');self.assertFalse(self.store.snapshot(50)[0].contact_email)
        await self.feed(600,text='/orderemail 50 432112');self.assertFalse(self.store.snapshot(50)[0].contact_email)
        await self.feed(600,text='/orderemail 50 buyer@example.test');self.assertEqual(self.store.snapshot(50)[0].contact_email,'buyer@example.test');self.assertEqual(self.scheduled,[50])
    async def test_quote_rechecks_price_and_receipt(self):
        t=self.approve();sb.accept(self.store,600,t,True);q=sb.quote(self.store,600,2)[0]
        with sqlite3.connect(self.path) as c:c.execute('UPDATE products SET price=199 WHERE product_id=2')
        self.assertEqual(sb.spend(self.store,600,q)[0],'stale');self.assertIsNone(sb.quote(self.store,600,3));self.assertEqual(sb.wallet(self.store,600)[0],200)
if __name__=='__main__':unittest.main()
