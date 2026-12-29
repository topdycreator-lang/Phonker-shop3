#!/usr/bin/env python3
"""Offline regression harness. No bot startup, API calls, real database or credentials.

The actual database.py SQL and callback function bodies are used. Standard library
SQLite async adapter is provided solely when aiosqlite isn't installed. This
preserves SQLite transactions/locking; it does not simulate Telegram itself.
Usage: python motis_offline_test.py /path/to/isolated/candidate
"""
import ast,asyncio,contextlib,importlib.util,logging,os,sqlite3,sys,tempfile,types,unittest
from pathlib import Path
CANDIDATE=Path(sys.argv.pop(1) if len(sys.argv)>1 else Path(__file__).parent).resolve()
sys.path.insert(0,str(CANDIDATE))
os.environ['BOT_TOKEN']=''
class AsyncCursor:
 def __init__(self,cur):self.cur=cur
 @property
 def lastrowid(self):return self.cur.lastrowid
 @property
 def rowcount(self):return self.cur.rowcount
 async def fetchone(self):return await asyncio.to_thread(self.cur.fetchone)
 async def fetchall(self):return await asyncio.to_thread(self.cur.fetchall)
 async def close(self):return await asyncio.to_thread(self.cur.close)
class AsyncConn:
 def __init__(self,path,*a,**kw):self.path=str(path);self.kw=kw;self.conn=None
 async def __aenter__(self):
  self.conn=await asyncio.to_thread(sqlite3.connect,self.path,timeout=self.kw.get('timeout',8),check_same_thread=False)
  return self
 async def __aexit__(self,*a):
  if self.conn is not None:await asyncio.to_thread(self.conn.close)
 async def execute(self,*a):return AsyncCursor(await asyncio.to_thread(self.conn.execute,*a))
 async def executemany(self,*a):return AsyncCursor(await asyncio.to_thread(self.conn.executemany,*a))
 async def executescript(self,*a):return AsyncCursor(await asyncio.to_thread(self.conn.executescript,*a))
 async def commit(self):return await asyncio.to_thread(self.conn.commit)
 async def rollback(self):return await asyncio.to_thread(self.conn.rollback)
 @property
 def row_factory(self):return self.conn.row_factory
 @row_factory.setter
 def row_factory(self,v):self.conn.row_factory=v
try:import aiosqlite
except ModuleNotFoundError:
 aiosqlite=types.ModuleType('aiosqlite');aiosqlite.connect=AsyncConn;aiosqlite.Row=sqlite3.Row;aiosqlite.IntegrityError=sqlite3.IntegrityError;aiosqlite.OperationalError=sqlite3.OperationalError;sys.modules['aiosqlite']=aiosqlite
def load_file(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
class Fake:
 """Unknown remote methods are logged then fail closed. No network imports."""
 def __init__(self):self.calls=[]
 def __getattr__(self,key):
  async def fn(*args,**kw):
   self.calls.append((key,args,kw))
   if key in ('send_message','edit_message_text','edit_text','reply','answer','delete_message'):return types.SimpleNamespace(message_id=111)
   if key=='get_chat':return types.SimpleNamespace(first_name='Fixture',username='fixture')
   raise RuntimeError('unexpected remote method '+key)
  return fn
class FakeMessage(Fake):
 text='Fixture order'
class Call(Fake):
 def __init__(self,actor,data):super().__init__();self.from_user=types.SimpleNamespace(id=actor,is_bot=False);self.data=data;self.message=FakeMessage()
class Schedule:
 def __init__(self):self.calls=[]
 def schedule(self,bot,oid):self.calls.append(oid)
class Case(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='motis-offline-');self.path=Path(self.tmp.name)/'fixture.sqlite'
  cfg=types.ModuleType('config');cfg.DB_PATH=str(self.path);cfg.ADMIN_IDS=[71];cfg.CURRENCY='RUB';sys.modules['config']=cfg
  self.db=load_file('database',CANDIDATE/'database.py');await self.db.init_db()
  self.pid=await self.db.add_product('Fixture product','fake',150,stock=10)
  self.bot=Fake();self.extra=Fake()
  # open_topic is a fake side effect, not a Telegram API.
  async def open_topic(*args,**kwargs):self.extra.calls.append(('open_topic',args,kwargs))
  self.extra.open_topic=open_topic;self.provider=Fake();self.schedule=Schedule();self.show=[];self.notice=[]
  async def show(*a,**kw):self.show.append(a)
  async def notice(*a,**kw):self.notice.append(a)
  async def state_clear():pass
  async def product(pid):return await self.db.get_product(pid)
  ns={'db':self.db,'bot':self.bot,'extras':self.extra,'staff_order_workflow':self.schedule,'platega':self.provider,'config':cfg,'logging':logging,'asyncio':asyncio,'aiosqlite':aiosqlite,'is_admin':lambda uid:uid==71,'admin_ids':lambda:[71],
      'show':show,'send_post_pay_notice':notice,'resolve_product':product,'roll_case_name':lambda n:n,'state_for':lambda uid:types.SimpleNamespace(clear=state_clear)}
  for key in ['order_paid_admin_kb','order_wait_kb','order_chat_kb','review_offer_kb','main_menu_kb','InlineKeyboardButton','InlineKeyboardMarkup']:ns[key]=(lambda *a,**k:None)
  targets={'cb_order_ok','cb_order_no','cb_order_cancel','cb_order_delivered','cb_order_done','deliver_order','offer_review','review_wait_start','review_wait_sql'}
  nodes=[n for n in ast.parse((CANDIDATE/'main.py').read_text()).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in targets]
  if {n.name for n in nodes}!=targets:raise RuntimeError('missing legacy functions')
  for n in nodes:n.decorator_list=[]
  exec(compile(ast.Module(body=nodes,type_ignores=[]),'mocked-main-ast','exec'),ns);self.handlers=types.SimpleNamespace(**ns)
 async def asyncTearDown(self):
  self.tmp.cleanup()
 async def oid(self,status='pending',product=None):return await self.db.create_order(83,self.pid if product is None else product,'Fixture purchase',150,status=status)
 async def status(self,oid):return ((await self.db.get_order(oid))[5],await self.db.order_is_delivered(oid))
 async def stock(self):return (await self.db.get_product(self.pid))[4]
 async def race(self,oid,method1,method2):
  """Ensure two legacy handlers actually see the same pre-transition row."""
  old=self.db.get_order;event=asyncio.Event();seen=0
  async def read(key):
   nonlocal seen
   row=await old(key)
   if key==oid and seen<2:
    seen+=1
    if seen==2:event.set()
    try:await asyncio.wait_for(event.wait(),timeout=.4)
    except asyncio.TimeoutError:pass
   return row
  self.db.get_order=read
  try:return await asyncio.gather(method1(),method2())
  finally:self.db.get_order=old
 def assert_no_payment_api(self):
  self.assertEqual(self.provider.calls,[])
  self.assertFalse(any('refund' in n or 'payment' in n for n,*_ in self.bot.calls))
 async def test_admin_guard_and_invalid_cancel_payload(self):
  oid=await self.oid()
  for name,prefix in [('cb_order_ok','order_ok:'),('cb_order_no','order_no:'),('cb_order_cancel','order_cancel:'),('cb_order_delivered','order_deliv:')]:
   call=Call(84,prefix+str(oid)+(':yes' if name=='cb_order_cancel' else ''))
   await getattr(self.handlers,name)(call)
   self.assertTrue(call.calls)
  await self.handlers.cb_order_done(Call(84,'order_done:'+str(oid)))
  await self.handlers.cb_order_cancel(Call(71,'order_cancel:'+str(oid)+':no'))
  await self.handlers.cb_order_cancel(Call(71,'order_cancel:'+str(oid)))
  for name in ('cb_order_ok','cb_order_no','cb_order_delivered','cb_order_done'):await getattr(self.handlers,name)(Call(71,'fixture:xyz'))
  self.assertEqual(await self.status(oid),('pending',False));self.assertEqual(await self.stock(),10);self.assertEqual(self.schedule.calls,[]);self.assertEqual(self.bot.calls,[]);self.assert_no_payment_api()
 async def test_double_confirm_and_snapshot_quantity(self):
  oid=await self.oid()
  await self.race(oid,lambda:self.handlers.cb_order_ok(Call(71,'order_ok:'+str(oid))),lambda:self.handlers.cb_order_ok(Call(71,'order_ok:'+str(oid))))
  self.assertEqual(await self.status(oid),('confirmed',False));self.assertEqual(await self.stock(),9);self.assertEqual(len(self.extra.calls),1)
  snap=await self.db.snap_create(83,'Fixture cart',150,[(self.pid,'A',50,3)])
  oid=await self.oid(product=-snap)
  await asyncio.gather(self.db.confirm_pending_order(oid),self.db.confirm_pending_order(oid));self.assertEqual(await self.stock(),6)
  self.assert_no_payment_api()
 async def test_confirm_reject_interleaving(self):
  oid=await self.oid()
  await self.race(oid,lambda:self.handlers.cb_order_ok(Call(71,'order_ok:'+str(oid))),lambda:self.handlers.cb_order_no(Call(71,'order_no:'+str(oid))))
  st,_=await self.status(oid)
  self.assertIn(st,('confirmed','rejected'));self.assertEqual(await self.stock(),9 if st=='confirmed' else 10);self.assertEqual(len(self.schedule.calls),1);self.assert_no_payment_api()
 async def test_cancel_delivery_interleaving(self):
  oid=await self.oid(status='confirmed')
  await self.race(oid,lambda:self.handlers.cb_order_cancel(Call(71,'order_cancel:'+str(oid)+':yes')),lambda:self.handlers.cb_order_delivered(Call(71,'order_deliv:'+str(oid))))
  self.assertIn(await self.status(oid),(('completed',True),('cancelled',False)));self.assert_no_payment_api()
 async def test_double_cancel_does_not_refund(self):
  oid=await self.oid(status='confirmed')
  await self.race(oid,lambda:self.handlers.cb_order_cancel(Call(71,'order_cancel:'+str(oid)+':yes')),lambda:self.handlers.cb_order_cancel(Call(71,'order_cancel:'+str(oid)+':yes')))
  self.assertEqual(await self.status(oid),('cancelled',False));self.assertEqual(len(self.schedule.calls),1);self.assertEqual(len(self.bot.calls),1);self.assertEqual(await self.stock(),10);self.assert_no_payment_api()
 async def test_delivery_and_legacy_completion_are_once(self):
  oid=await self.oid(status='confirmed')
  a,b=await self.race(oid,lambda:self.handlers.deliver_order(oid),lambda:self.handlers.deliver_order(oid))
  self.assertEqual(sum(bool(x[0]) for x in (a,b)),1);self.assertEqual(await self.status(oid),('completed',True));self.assertEqual(len(self.bot.calls),1)
  old=await self.oid(status='confirmed')
  with sqlite3.connect(self.path) as con:con.execute("UPDATE orders SET delivered=1 WHERE order_id=?",(old,))
  done=[await self.db.complete_delivered_order(old,84),*await asyncio.gather(self.db.complete_delivered_order(old,83),self.db.complete_delivered_order(old,83))]
  self.assertEqual(sum(done),1);self.assertFalse(done[0]);self.assertEqual(await self.status(old),('completed',True));self.assert_no_payment_api()
 async def test_stock_order_atomic_rollback(self):
  oid=await self.oid()
  with sqlite3.connect(self.path) as con:con.execute("CREATE TRIGGER qa_abort_confirm BEFORE UPDATE OF status ON orders WHEN NEW.status='confirmed' BEGIN SELECT RAISE(ABORT,'fixture failure'); END;")
  with self.assertRaises((sqlite3.IntegrityError,aiosqlite.IntegrityError)):
   await self.db.confirm_pending_order(oid)
  self.assertEqual(await self.stock(),10);self.assertEqual(await self.status(oid),('pending',False))
  with sqlite3.connect(self.path) as con:con.execute('DROP TRIGGER qa_abort_confirm')
  self.assertTrue(await self.db.confirm_pending_order(oid));self.assertEqual(await self.stock(),9)
 async def wallet_fixture(self,valid=True):
  if not (CANDIDATE/'staff_balance.py').exists():self.skipTest('wallet module not in candidate')
  staff=load_file('staff_balance',CANDIDATE/'staff_balance.py')
  workflow=load_file('order_workflow',CANDIDATE/'order_workflow.py')
  oid=await self.oid(status='confirmed');store=workflow.Store(self.path)
  with store.transaction() as con:
   con.execute("INSERT INTO platega_tx(tx_id,user_id,product_id,price,status,order_id) VALUES(?,?,?,?,?,?)",('fixture-receipt',83,self.pid,150 if valid else 151,'paid',oid))
   con.execute("INSERT INTO staff_workflow_cards(order_id,group_id,token,publish_state,state,requested_action) VALUES(?,?,?,'sent','pending_manual_review','credit_offered')",(oid,-100999,'fixture-card'))
   con.execute('CREATE TABLE IF NOT EXISTS payment_intake_receipts(provider TEXT,receipt_id TEXT,user_id INTEGER,product_id INTEGER,amount INTEGER,currency TEXT,order_id INTEGER)')
   con.execute('INSERT INTO payment_intake_receipts VALUES(?,?,?,?,?,?,?)',('platega','fixture-receipt',83,self.pid,150,'RUB',oid))
   offered=staff.request_offer(con,oid)
   tok=con.execute("SELECT token FROM sw_credit_offers WHERE order_id=?",(oid,)).fetchone()
  return staff,store,oid,offered,tok[0] if tok else None
 async def test_duplicate_credit_owner_guard(self):
  staff,store,oid,offered,tok=await self.wallet_fixture()
  self.assertTrue(offered);self.assertEqual(staff.accept(store,999,tok,True)[0],'not_found')
  res=await asyncio.gather(*(asyncio.to_thread(staff.accept,store,83,tok,True) for _ in range(5)))
  self.assertEqual(sum(r[0]=='credited' for r in res),1);self.assertEqual(await self.status(oid),('cancelled',False));self.assertEqual(staff.wallet(store,83)[0],150)
  with store.transaction() as con:self.assertEqual(con.execute("SELECT COUNT(*) FROM sw_credit_ledger WHERE order_id=? AND kind='credit'",(oid,)).fetchone()[0],1)
  self.assert_no_payment_api()
 async def test_credit_races_legacy_delivery(self):
  staff,store,oid,offered,tok=await self.wallet_fixture();self.assertTrue(offered)
  credit,delivered=await asyncio.gather(asyncio.to_thread(staff.accept,store,83,tok,True),self.handlers.deliver_order(oid))
  st,flag=await self.status(oid);balance=staff.wallet(store,83)[0]
  self.assertIn((st,flag,balance),(('completed',True,0),('cancelled',False,150)))
  self.assertEqual((credit[0]=='credited')+bool(delivered[0]),1);self.assert_no_payment_api()
 async def test_wallet_spend_race_no_negative_balance(self):
  staff,store,oid,offered,tok=await self.wallet_fixture();self.assertTrue(offered)
  self.assertEqual(staff.accept(store,83,tok,True)[0],'credited')
  first=staff.quote(store,83,self.pid);second=staff.quote(store,83,self.pid)
  self.assertIsNotNone(first);self.assertIsNotNone(second)
  self.assertEqual(staff.spend(store,999,first[0])[0],'stale')
  results=await asyncio.gather(asyncio.to_thread(staff.spend,store,83,first[0]),asyncio.to_thread(staff.spend,store,83,second[0]))
  self.assertEqual(sum(r[0]=='purchased' for r in results),1);self.assertEqual(staff.wallet(store,83)[0],0);self.assertEqual(await self.stock(),9)
  i=0 if results[0][0]=='purchased' else 1
  again=staff.spend(store,83,(first,second)[i][0])
  self.assertEqual(again,('already',results[i][1]));self.assertEqual(await self.stock(),9);self.assert_no_payment_api()
 async def test_stale_legacy_buttons_after_credit(self):
  staff,store,oid,offered,tok=await self.wallet_fixture();self.assertTrue(offered)
  self.assertEqual(staff.accept(store,83,tok,True)[0],'credited')
  await asyncio.gather(self.handlers.cb_order_ok(Call(71,'order_ok:'+str(oid))),self.handlers.cb_order_no(Call(71,'order_no:'+str(oid))),self.handlers.cb_order_cancel(Call(71,'order_cancel:'+str(oid)+':yes')),self.handlers.cb_order_delivered(Call(71,'order_deliv:'+str(oid))),self.handlers.cb_order_done(Call(83,'order_done:'+str(oid))))
  self.assertEqual(await self.status(oid),('cancelled',False));self.assertEqual(staff.wallet(store,83)[0],150);self.assertEqual(await self.stock(),10);self.assert_no_payment_api()
 async def test_mismatched_receipt_never_offers_credit(self):
  staff,store,oid,offered,tok=await self.wallet_fixture(valid=False)
  self.assertFalse(offered);self.assertIsNone(tok);self.assertEqual(staff.wallet(store,83)[0],0);self.assertEqual(await self.status(oid),('confirmed',False))
if __name__=='__main__':unittest.main(verbosity=2)

