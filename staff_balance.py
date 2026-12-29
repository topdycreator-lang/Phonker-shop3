"""Private in-shop RUB credit, not a payment-provider refund. All writes are atomic.
Only a finance-approved, receipt-backed order can offer a buyer shop credit. The
buyer personally accepts that offer in /balance; until then the order is open.
"""
from __future__ import annotations
import asyncio
from datetime import datetime, timezone, timedelta
import re
import secrets
import sqlite3
import time


def ordinary_title(title):
    if not isinstance(title,str):return False
    return not any(x in title.casefold() for x in ('case','кейс','рулет','loot','лутбокс','рандом','random'))


def schema(c):
    # Never use executescript in a transaction: it would commit the caller's work.
    for q in (
        '''CREATE TABLE IF NOT EXISTS sw_credit_ledger(order_id INTEGER NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('credit','purchase')), user_id INTEGER NOT NULL, amount INTEGER NOT NULL CHECK(amount>0), ts INTEGER NOT NULL, PRIMARY KEY(order_id,kind))''',
        '''CREATE TABLE IF NOT EXISTS sw_credit_offers(order_id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,amount INTEGER NOT NULL CHECK(amount>0),token TEXT UNIQUE NOT NULL, status TEXT NOT NULL CHECK(status IN ('offered','accepted','declined')),ts INTEGER NOT NULL)''',
        '''CREATE INDEX IF NOT EXISTS sw_credit_owner ON sw_credit_ledger(user_id)''',
        '''CREATE TABLE IF NOT EXISTS sw_buy_quotes(token TEXT PRIMARY KEY,user_id INTEGER NOT NULL,product_id INTEGER NOT NULL,title TEXT NOT NULL,price INTEGER NOT NULL CHECK(price>0),expires INTEGER NOT NULL,order_id INTEGER UNIQUE)''',
    ): c.execute(q)


def balance(c, uid):
    return int(c.execute("SELECT COALESCE(SUM(CASE WHEN kind='credit' THEN amount ELSE -amount END),0) FROM sw_credit_ledger WHERE user_id=?",(uid,)).fetchone()[0])


def receipt(c,oid):
    """Only a single linked paid RUB receipt or an exact internal debit qualifies.
    No currency conversion from Stars, no email, no guessing legacy/manual payments.
    """
    row=c.execute('SELECT user_id,price,status,COALESCE(delivered,0),product_id FROM orders WHERE order_id=?',(oid,)).fetchone()
    if not row or row[2]!='confirmed' or row[3] or not isinstance(row[1],int) or not 0<row[1]<=2_000_000_000:return None
    uid,price,_,_,product=row
    exists=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='platega_tx'").fetchone()
    rows=c.execute('SELECT user_id,price,status,product_id,tx_id FROM platega_tx WHERE order_id=? LIMIT 2',(oid,)).fetchall() if exists else []
    debit=c.execute("SELECT user_id,amount FROM sw_credit_ledger WHERE order_id=? AND kind='purchase'",(oid,)).fetchone()
    if bool(rows)==bool(debit):return None
    if rows:
        if len(rows)!=1 or tuple(rows[0])[:4]!=(uid,price,'paid',product):return None
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='payment_intake_receipts'").fetchone():return None
        proof=c.execute('SELECT provider,receipt_id,user_id,product_id,amount,currency FROM payment_intake_receipts WHERE order_id=?',(oid,)).fetchall()
        if len(proof)!=1 or tuple(proof[0])!=('platega',rows[0][4],uid,product,price,'RUB'):return None
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='payment_intake_review'").fetchone():
            if c.execute("SELECT 1 FROM payment_intake_review WHERE provider='platega' AND receipt_id=? AND state='pending_manual_review' LIMIT 1",(rows[0][4],)).fetchone():return None
    if debit and tuple(debit)!=(uid,price):return None
    return uid,price


def request_offer(c,oid):
    schema(c)
    r=receipt(c,oid)
    if not r:return False
    uid,amt=r
    c.execute('INSERT INTO sw_credit_offers(order_id,user_id,amount,token,status,ts) VALUES(?,?,?,?,?,?) ON CONFLICT(order_id) DO NOTHING',(oid,uid,amt,secrets.token_hex(12),'offered',int(time.time())))
    return bool(c.execute("SELECT 1 FROM sw_credit_offers WHERE order_id=? AND user_id=? AND amount=? AND status='offered'",(oid,uid,amt)).fetchone())


def accept(store,uid,token,want_credit):
    with store.transaction() as c:
        schema(c)
        off=c.execute('SELECT order_id,user_id,amount,status FROM sw_credit_offers WHERE user_id=? AND token=?',(uid,token)).fetchone()
        if not off:return 'not_found',None
        oid,uid,amt,state=off
        if state!='offered':return 'already',oid
        card=c.execute('SELECT state,requested_action FROM staff_workflow_cards WHERE order_id=?',(oid,)).fetchone()
        if not card or tuple(card)!=('pending_manual_review','credit_offered') or receipt(c,oid)!=(uid,amt):return 'ineligible',oid
        if not want_credit:
            c.execute("UPDATE sw_credit_offers SET status='declined' WHERE order_id=?",(oid,));c.execute("UPDATE staff_workflow_cards SET requested_action='manual_refund',token=?,updated_at=CURRENT_TIMESTAMP WHERE order_id=?",(secrets.token_hex(10),oid));return 'declined',oid
        if c.execute("SELECT 1 FROM sw_credit_ledger WHERE order_id=? AND kind='credit'",(oid,)).fetchone():return 'already',oid
        if not c.execute("UPDATE orders SET status='cancelled' WHERE order_id=? AND user_id=? AND price=? AND status='confirmed' AND COALESCE(delivered,0)=0",(oid,uid,amt)).rowcount:return 'ineligible',oid
        c.execute('INSERT INTO sw_credit_ledger VALUES(?,?,?,?,?)',(oid,'credit',uid,amt,int(time.time())))
        c.execute("UPDATE sw_credit_offers SET status='accepted' WHERE order_id=?",(oid,));c.execute("UPDATE staff_workflow_cards SET state='completed_internal',requested_action='credited',token=?,updated_at=CURRENT_TIMESTAMP WHERE order_id=?",(secrets.token_hex(10),oid));return 'credited',oid


def wallet(store,uid):
    with store.transaction() as c:
        schema(c)
        offers=c.execute("SELECT o.order_id,o.amount,o.token FROM sw_credit_offers o JOIN orders s USING(order_id) JOIN staff_workflow_cards f USING(order_id) WHERE o.user_id=? AND o.status='offered' AND s.status='confirmed' AND COALESCE(s.delivered,0)=0 AND f.requested_action='credit_offered' ORDER BY o.order_id LIMIT 10",(uid,)).fetchall()
        return balance(c,uid),[tuple(o) for o in offers]


def quote(store,uid,pid):
    with store.transaction() as c:
        schema(c);r=c.execute('SELECT name,price,stock,active FROM products WHERE product_id=?',(pid,)).fetchone()
        if not r or not r[3] or not ordinary_title(r[0]) or not(r[2]==-1 or r[2]>0) or not 0<r[1]<=balance(c,uid):return None
        now=int(time.time());t=secrets.token_hex(12)
        c.execute('DELETE FROM sw_buy_quotes WHERE expires<? AND order_id IS NULL',(now,));c.execute('INSERT INTO sw_buy_quotes VALUES(?,?,?,?,?,?,NULL)',(t,uid,pid,r[0],r[1],now+600));return t,r[0],r[1]


def spend(store,uid,token):
    with store.transaction() as c:
        schema(c);q=c.execute('SELECT product_id,title,price,expires,order_id FROM sw_buy_quotes WHERE user_id=? AND token=?',(uid,token)).fetchone()
        if not q:return 'stale',None
        pid,title,amt,expires,prior=q
        if prior:return 'already',prior
        if expires<=int(time.time()) or balance(c,uid)<amt:return 'stale',None
        r=c.execute('SELECT name,price,stock,active FROM products WHERE product_id=?',(pid,)).fetchone()
        if not r or not ordinary_title(r[0]) or (r[0],r[1],r[3])!=(title,amt,1) or not(r[2]==-1 or r[2]>0):return 'stale',None
        oid=c.execute("INSERT INTO orders(user_id,product_id,product_name,price,status,delivered) VALUES(?,?,?,?,'confirmed',0)",(uid,pid,title,amt)).lastrowid
        if r[2]>0:c.execute('UPDATE products SET stock=stock-1 WHERE product_id=? AND stock>0',(pid,))
        c.execute('INSERT INTO sw_credit_ledger VALUES(?,?,?,?,?)',(oid,'purchase',uid,amt,int(time.time())));c.execute('UPDATE sw_buy_quotes SET order_id=? WHERE token=?',(oid,token));return 'purchased',oid


def catalog(store,uid):
    with store.transaction() as c:
        schema(c);return [tuple(r) for r in c.execute('SELECT product_id,name,price FROM products WHERE product_id>0 AND active=1 AND (stock=-1 OR stock>0) AND price>0 AND price<=? ORDER BY price,product_id LIMIT 100',(balance(c,uid),)) if ordinary_title(r[1])][:12]


def register(router,w):
    from aiogram import F
    from aiogram.filters import Command
    from aiogram.types import InlineKeyboardButton as B, InlineKeyboardMarkup as K
    async def panel(m):
        uid=m.from_user.id
        if m.chat.id!=uid or m.from_user.is_bot:return
        bal,offers=await asyncio.to_thread(wallet,w.store,uid)
        rows=[];lines=[f'Баланс магазина: {bal} ₽. Это внутренний баланс, не деньги на карте.']
        for oid,amt,t in offers:
            lines.append(f'Заказ №{oid}: предложен возврат {amt} ₽ на баланс магазина. Если нужен другой способ, выберите «В поддержку».')
            rows.extend([[B(text=f'№{oid}: принять {amt} ₽ на баланс',callback_data='sw:a:'+t)],[B(text=f'№{oid}: в поддержку',callback_data='sw:r:'+t)]])
        if bal:
            items=await asyncio.to_thread(catalog,w.store,uid)
            if items:lines.append('Товары за баланс (ещё не покупка):')
            else:lines.append('Сейчас подходящих товаров нет. Обратитесь в поддержку.')
            rows.extend([[B(text=f'{title[:32]} · {price} ₽',callback_data='sw:q:'+str(pid))] for pid,title,price in items])
        await m.answer('\n'.join(lines),reply_markup=K(inline_keyboard=rows) if rows else None,parse_mode=None,protect_content=True)
    async def click(c):
        m=c.message;uid=c.from_user.id
        if m is None or m.chat.type!='private' or m.chat.id!=uid or c.from_user.is_bot:return await c.answer('Недоступно',show_alert=True)
        action,_,val=c.data[3:].partition(':')
        if action in ('q','b'):
            import config
            hour=datetime.now(timezone(timedelta(hours=3))).hour
            if not config.WORK_HOURS_START<=hour<config.WORK_HOURS_END:return await c.answer('Магазин сейчас закрыт',show_alert=True)
        if action=='q' and re.fullmatch(r'[1-9][0-9]{0,14}',val):
            q=await asyncio.to_thread(quote,w.store,uid,int(val));await c.answer()
            if q:
                t,title,cost=q
                return await m.answer(f'Купить «{title}» за {cost} ₽ с баланса магазина?',reply_markup=K(inline_keyboard=[[B(text=f'Подтвердить списание {cost} ₽',callback_data='sw:b:'+t)]]),parse_mode=None)
            return await m.answer('Товар или баланс изменился. Откройте /balance')
        if action not in ('a','r','b') or not re.fullmatch('[a-f0-9]{24}',val):return await c.answer('Кнопка устарела',show_alert=True)
        if action=='b':out,oid=await asyncio.to_thread(spend,w.store,uid,val)
        else:out,oid=await asyncio.to_thread(accept,w.store,uid,val,action=='a')
        if oid and out in ('purchased','credited','declined'):w.schedule(c.bot,oid)
        msg={'credited':'Возврат зачислен на баланс магазина','declined':'Выбран разбор с поддержкой. Деньги не перемещены','purchased':f'Покупка оформлена: заказ №{oid}','already':'Уже обработано, повторной операции нет'}.get(out,'Условия изменились. Денег не перемещали')
        await c.answer(msg,show_alert=True)
        if out in ('purchased','credited','declined'):
            try:await m.edit_reply_markup(reply_markup=None)
            except Exception:pass
            await m.answer(msg+'\nТекущий баланс: /balance')
    router.message.register(panel,F.chat.type=='private',Command('balance'))
    router.callback_query.register(click,F.data.startswith('sw:'))
