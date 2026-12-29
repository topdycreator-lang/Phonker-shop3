"""Private staff order topics, role-separated actions and a protected buyer balance.
No external payment/refund requests. No forwarding of private chats or credentials.
"""
from __future__ import annotations

import asyncio
import staff_balance
import hashlib
import logging
import os
import re
import secrets
import sqlite3
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

LOGGER = logging.getLogger(__name__)
PREFIX = 'ow:'
CALLBACK_PATTERN = re.compile(r'^ow:1:([1-9][0-9]{0,18}):([a-f0-9]{20}):(fc|fp|ok|cn|cr|yn|yr|bk|rv)$')
EMAIL_PATTERN = re.compile(r'(?<![\w@])[^\s|@<>]+@[^\s|@<>]+\.[^\s|@<>]+',re.UNICODE)
EXPLICIT_EMAIL_PATTERN = re.compile(r'(?:^|\|)\s*почта\s*:\s*([^\s|<>]+)',re.I)
VALID_EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`~-]{1,64}@[A-Za-z0-9.-]{1,189}\.[A-Za-z]{2,24}$")
ACTIVE_STATUSES = {'pending','confirmed'}
SOURCE_LABELS = {'pending':'ожидает подтверждения оплаты','confirmed':'оплата подтверждена','completed':'завершён в магазине','cancelled':'отменён в магазине','rejected':'отклонён в магазине'}
ACTIONS = {
    'fc': 'Фрод кода', 'fp': 'Фрод оплаты', 'ok': 'Выполнен',
    'cn': 'Отменить без возврата', 'cr': 'Отменить с возвратом на баланс',
    'yn':'Подтвердить отмену без возврата','yr':'Предложить возврат на баланс','bk':'Назад', 'rv':'Проверка завершена',
}
REVIEW_ACTIONS = {'fc','fp','cn','cr'}
FULFILLMENT_ACTIONS = {'fc','fp','ok'}  # fp = issue flag only, never approval/financial action
FINANCE_ACTIONS = {'fp','cn','cr','yn','yr','bk','rv'}

def role_for_action(actor:int,action:str,fulfillment_ids:frozenset[int],finance_ids:frozenset[int])->str|None:
    if actor in fulfillment_ids and actor not in finance_ids and action in FULFILLMENT_ACTIONS:return 'fulfillment'
    if actor in finance_ids and actor not in fulfillment_ids and action in FINANCE_ACTIONS:return 'finance'
    return None


@dataclass(frozen=True)
class Settings:
    enabled: bool = False
    group_id: int = 0
    staff_ids: frozenset[int] = frozenset()
    private_confirmed: bool = False
    full_email: bool = False
    email_needed: bool = False
    thread_id: int|None = None
    error: str = ''
    fulfillment_ids: frozenset[int] = frozenset()
    finance_ids: frozenset[int] = frozenset()

    @classmethod
    def from_env(cls, env:Mapping[str,str]|None=None, *, legacy_group_id:int=0):
        x = os.environ if env is None else env
        if x.get('ORDER_WORKFLOW_ENABLED','0')!='1': return cls()
        try:
            group=int(x.get('ORDER_WORKFLOW_GROUP_ID','0'))
            def ids(key):return frozenset(int(p.strip()) for p in x.get(key,'').split(',') if p.strip())
            fulfillment=ids('ORDER_WORKFLOW_FULFILLMENT_IDS'); finance=ids('ORDER_WORKFLOW_FINANCE_IDS')
            staff=fulfillment|finance; explicit_staff=ids('ORDER_WORKFLOW_STAFF_IDS')
            thread=int(x['ORDER_WORKFLOW_THREAD_ID']) if x.get('ORDER_WORKFLOW_THREAD_ID','').strip() else None
        except (ValueError,TypeError):return cls(error='invalid_ids')
        if thread is not None:return cls(error='legacy_shared_thread_unsupported')
        if group>=0 or group==legacy_group_id or not fulfillment or not finance or fulfillment & finance or (explicit_staff and explicit_staff!=staff) or len(staff)>20 or any(i<=0 or i>2**52 for i in staff):
            return cls(error='missing_distinct_group_or_staff')
        private=x.get('ORDER_WORKFLOW_PRIVATE_CONFIRMED','0')=='1'
        if not private:return cls(error='private_group_not_confirmed')
        full = x.get('ORDER_WORKFLOW_SHOW_FULL_EMAIL','0')=='1'
        necessary = x.get('ORDER_WORKFLOW_EMAIL_NECESSARY','0')=='1'
        if full and not necessary:return cls(error='email_necessity_not_confirmed')
        return cls(enabled=True,group_id=group,staff_ids=staff,private_confirmed=private,full_email=full,email_needed=necessary,thread_id=thread,fulfillment_ids=fulfillment,finance_ids=finance)


class WorkflowError(Exception):
    pass


def clean_text(value: Any, length: int=140) -> str:
    raw=unicodedata.normalize('NFKC',str(value or ''))
    cleaned=' '.join(''.join(c if not unicodedata.category(c).startswith('C') else ' ' for c in raw).split())
    return cleaned[:length]


def order_parts(name:str, *, show_full_email:bool=False)->tuple[str,str]:
    # Only use the explicitly labelled *game account email* stored in this order.
    # Never look up users/accounts.login or accounts.email, chats, passwords or codes.
    name=clean_text(name,300)
    match=EXPLICIT_EMAIL_PATTERN.search(name)
    email=match.group(1).rstrip('.,;') if match else ''
    if not VALID_EMAIL_PATTERN.fullmatch(email) or len(email)>254:email=''
    # Product labels are also untrusted. Never display suffixes carrying email/promos.
    product=clean_text(name.split('|',1)[0],220)
    product=EMAIL_PATTERN.sub('[почта скрыта]',product)
    # Defensive second pass removes any remaining at-sign words/possible partial emails.
    product=re.sub(r'[^\s<>|]*@[^\s<>|]*','[почта скрыта]',product)
    product=product[:140] or 'Товар'
    if not email:return product,'не указана в карточке заказа'
    if show_full_email:return product,email
    local,domain=email.split('@',1)
    tld=domain.rsplit('.',1)[-1]
    return product,local[0]+'***@***.'+tld.lower()


def _status(value):
    return getattr(value,'value',value)


def callback_data(order_id:int, token:str, action:str)->str:
    value=f'ow:1:{order_id}:{token}:{action}'
    if len(value.encode('utf-8'))>64 or not CALLBACK_PATTERN.fullmatch(value): raise WorkflowError('invalid_callback')
    return value


def parse_callback(value:str|None):
    m=CALLBACK_PATTERN.fullmatch(value or '')
    return (int(m.group(1)),m.group(2),m.group(3)) if m else None


@dataclass(frozen=True)
class Order:
    id:int
    product_name:str
    price:int
    status:str
    delivered:bool
    contact_email:str = ""

    @property
    def active(self): return self.status in ACTIVE_STATUSES and not self.delivered


class Store:
    def __init__(self,database_path): self.path=Path(database_path).expanduser().resolve()

    @contextmanager
    def connection(self):
        # A nonexistent/mismatched path is a blocker, not permission to create a fresh shop database.
        if not self.path.is_file():raise WorkflowError('source_database_missing')
        con=sqlite3.connect(self.path.as_uri()+'?mode=rw',uri=True,timeout=8,isolation_level=None)
        con.row_factory=sqlite3.Row
        try:
            con.execute('PRAGMA foreign_keys=ON')
            columns={r[1] for r in con.execute('PRAGMA table_info(orders)')}
            if not {'order_id','product_name','price','status','delivered'}<=columns:raise WorkflowError('source_schema_mismatch')
            con.execute('''CREATE TABLE IF NOT EXISTS staff_workflow_cards (
                order_id INTEGER PRIMARY KEY REFERENCES orders(order_id),
                group_id INTEGER NOT NULL,
                message_id INTEGER,
                thread_id INTEGER,
                token TEXT NOT NULL UNIQUE,
                publish_state TEXT NOT NULL CHECK (publish_state IN ('sending','sent','uncertain')),
                state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open','pending_manual_review','completed_internal')),
                requested_action TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(group_id,message_id)
            )''')
            con.execute('''CREATE TABLE IF NOT EXISTS staff_workflow_audit (
                audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL REFERENCES orders(order_id),
                actor_id INTEGER NOT NULL,
                actor_role TEXT NOT NULL,
                action TEXT NOT NULL,
                before_state TEXT NOT NULL,
                after_state TEXT NOT NULL,
                callback_digest TEXT NOT NULL UNIQUE,
                group_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )''')
            if 'actor_role' not in {r[1] for r in con.execute('PRAGMA table_info(staff_workflow_audit)')}:
                con.execute("ALTER TABLE staff_workflow_audit ADD COLUMN actor_role TEXT NOT NULL DEFAULT 'unknown'")
            con.execute('CREATE INDEX IF NOT EXISTS staff_workflow_audit_order ON staff_workflow_audit(order_id,audit_id)')
            # Safe migration for installations that used the earlier flat staff queue.
            # Old rows default to legacy (never duplicate/move their messages).
            for column,definition in (
                ('topic_owned','INTEGER NOT NULL DEFAULT 0'),
                ('topic_state',"TEXT NOT NULL DEFAULT 'legacy'"),
                ('close_state',"TEXT NOT NULL DEFAULT 'open'"),
            ):
                if column not in {r[1] for r in con.execute('PRAGMA table_info(staff_workflow_cards)')}:
                    try:con.execute(f'ALTER TABLE staff_workflow_cards ADD COLUMN {column} {definition}')
                    except sqlite3.OperationalError:
                        if column not in {r[1] for r in con.execute('PRAGMA table_info(staff_workflow_cards)')}:raise
            con.execute('CREATE UNIQUE INDEX IF NOT EXISTS staff_workflow_group_order ON staff_workflow_cards(group_id,order_id)')
            con.execute('CREATE UNIQUE INDEX IF NOT EXISTS staff_workflow_owned_topic ON staff_workflow_cards(group_id,thread_id) WHERE topic_owned=1 AND thread_id IS NOT NULL')
            con.execute('CREATE TABLE IF NOT EXISTS sw_order_contact(order_id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,email TEXT NOT NULL)')
            yield con
        finally:con.close()

    @contextmanager
    def transaction(self):
        with self.connection() as con:
            con.execute('BEGIN IMMEDIATE')
            try:
                yield con
                con.commit()
            except BaseException:
                con.rollback();raise

    def _order(self,con,order_id)->Order|None:
        row=con.execute('SELECT order_id, product_name, price, status, COALESCE(delivered,0) FROM orders WHERE order_id=?',(order_id,)).fetchone()
        if not row:return None
        email=con.execute('SELECT c.email FROM sw_order_contact c JOIN orders o ON o.order_id=c.order_id AND o.user_id=c.user_id WHERE c.order_id=?',(order_id,)).fetchone()
        return Order(int(row[0]),str(row[1]),int(row[2]),str(row[3]),bool(row[4]),email[0] if email else '')

    def _card(self,con,order_id):
        row=con.execute('SELECT * FROM staff_workflow_cards WHERE order_id=?',(order_id,)).fetchone()
        return dict(row) if row else None

    def claim(self,order_id:int,group_id:int,thread_id:int|None=None):
        # Creating a topic and sending a message are both non-idempotent Telegram
        # operations. Journal the claim *before* each external side effect.
        if thread_id is not None:return 'static_thread_unsupported',None,None
        with self.transaction() as con:
            order=self._order(con,order_id)
            if order is None:return 'missing',None,None
            card=self._card(con,order_id)
            if card:
                if card['group_id']!=group_id:return 'group_conflict',None,None
                if not card['topic_owned']:return 'legacy_layout',None,None
                if card['publish_state']=='sent' and card['message_id'] is not None and card['thread_id'] is not None:return 'refresh',order,card
                if card['publish_state']=='sending' and card['topic_state']=='ready' and card['thread_id'] is not None:return 'topic_ready',order,card
                if card['publish_state']=='sending' and card['topic_state']=='create_ready':
                    if not order.active:return 'inactive',order,card
                    con.execute("UPDATE staff_workflow_cards SET topic_state='creating',updated_at=CURRENT_TIMESTAMP WHERE order_id=? AND group_id=? AND topic_state='create_ready'",(order_id,group_id))
                    return 'claimed',order,self._card(con,order_id)
                return 'uncertain',None,None
            if not order.active:return 'inactive',None,None
            token=secrets.token_hex(10)
            con.execute("INSERT INTO staff_workflow_cards(order_id,group_id,token,publish_state,topic_owned,topic_state) VALUES (?,?,?,'sending',1,'creating')",(order_id,group_id,token))
            return 'claimed',order,self._card(con,order_id)

    def postpone_create(self,order_id,group_id,token):
        # This is allowed only before invoking createForumTopic or on a proven
        # rejected request; otherwise the operation must remain uncertain.
        with self.transaction() as con:
            return con.execute("UPDATE staff_workflow_cards SET topic_state='create_ready',updated_at=CURRENT_TIMESTAMP WHERE order_id=? AND group_id=? AND token=? AND topic_owned=1 AND publish_state='sending' AND topic_state='creating' AND thread_id IS NULL",(order_id,group_id,token)).rowcount==1

    def mark_topic_created(self,order_id,group_id,token,thread_id):
        if not isinstance(thread_id,int) or isinstance(thread_id,bool) or thread_id<=1:return False
        with self.transaction() as con:
            return con.execute("UPDATE staff_workflow_cards SET thread_id=?,topic_state='ready',updated_at=CURRENT_TIMESTAMP WHERE order_id=? AND group_id=? AND token=? AND topic_owned=1 AND publish_state='sending' AND topic_state='creating' AND thread_id IS NULL AND message_id IS NULL",(thread_id,order_id,group_id,token)).rowcount==1

    def claim_card_send(self,order_id,group_id,token,thread_id):
        with self.transaction() as con:
            order=self._order(con,order_id)
            if order is None:return None,None
            result=con.execute("UPDATE staff_workflow_cards SET topic_state='card_sending',updated_at=CURRENT_TIMESTAMP WHERE order_id=? AND group_id=? AND token=? AND thread_id=? AND topic_owned=1 AND publish_state='sending' AND topic_state='ready' AND message_id IS NULL",(order_id,group_id,token,thread_id))
            if result.rowcount!=1:return None,None
            return order,self._card(con,order_id)

    def postpone_card(self,order_id,group_id,token,thread_id):
        # An explicit API rejection means no message was created. Preserve the
        # allocated thread and allow only the same thread to be retried later.
        with self.transaction() as con:
            return con.execute("UPDATE staff_workflow_cards SET topic_state='ready',updated_at=CURRENT_TIMESTAMP WHERE order_id=? AND group_id=? AND token=? AND thread_id=? AND topic_owned=1 AND publish_state='sending' AND topic_state='card_sending' AND message_id IS NULL",(order_id,group_id,token,thread_id)).rowcount==1

    def mark_sent(self,order_id,group_id,token,message_id,thread_id):
        if not isinstance(message_id,int) or isinstance(message_id,bool) or message_id<=0:return False
        with self.transaction() as con:
            result=con.execute("UPDATE staff_workflow_cards SET message_id=?,publish_state='sent',topic_state='sent',updated_at=CURRENT_TIMESTAMP WHERE order_id=? AND group_id=? AND token=? AND thread_id=? AND topic_owned=1 AND publish_state='sending' AND topic_state='card_sending' AND message_id IS NULL",(message_id,order_id,group_id,token,thread_id))
            return result.rowcount==1

    def mark_uncertain(self,order_id,group_id,token):
        with self.transaction() as con:
            con.execute("UPDATE staff_workflow_cards SET publish_state='uncertain',updated_at=CURRENT_TIMESTAMP WHERE order_id=? AND group_id=? AND token=? AND publish_state='sending'",(order_id,group_id,token))

    def mark_topic_closed(self,order_id,group_id,thread_id):
        with self.transaction() as con:
            return con.execute("UPDATE staff_workflow_cards SET close_state='closed',updated_at=CURRENT_TIMESTAMP WHERE order_id=? AND group_id=? AND thread_id=? AND topic_owned=1 AND publish_state='sent'",(order_id,group_id,thread_id)).rowcount==1

    def snapshot(self,order_id):
        with self.connection() as con:return self._order(con,order_id),self._card(con,order_id)

    def apply(self,*,order_id:int,token:str,action:str,actor_id:int,group_id:int,message_id:int,thread_id:int|None,callback_id:str,staff_ids:frozenset[int],fulfillment_ids:frozenset[int],finance_ids:frozenset[int]):
        # Defense in depth: the mutation boundary also enforces exact allowlist,
        # identity of the source order & bound Telegram message, source status,
        # freshness, and an atomic one-shot transition.
        role=role_for_action(actor_id,action,fulfillment_ids,finance_ids)
        if actor_id not in staff_ids or action not in ACTIONS or not role or not callback_id:return 'denied',None,None
        digest=hashlib.sha256(callback_id.encode()).hexdigest()
        with self.transaction() as con:
            card=self._card(con,order_id)
            order=self._order(con,order_id)
            if not card or not order:return 'not_found',None,None
            if card['publish_state']!='sent' or card['group_id']!=group_id or card['message_id']!=message_id or card['thread_id']!=thread_id:return 'wrong_card',None,None
            old=con.execute('SELECT order_id,actor_id,action FROM staff_workflow_audit WHERE callback_digest=?',(digest,)).fetchone()
            if old:
                if (old[0],old[1],old[2])==(order_id,actor_id,action):return 'already',order,card
                return 'denied',None,None
            if not secrets.compare_digest(card['token'],token):return 'stale',None,None
            if not card.get('topic_owned') or not isinstance(thread_id,int) or thread_id<=1:return 'wrong_card',None,None
            if card['state']=='completed_internal':return 'already',order,card
            if not order.active:return 'source_closed',order,card
            if action=='ok' and order.status!='confirmed':return 'payment_pending',order,card
            prev=card['state']; prior=card['requested_action']; state=prev; req=prior
            if action in ('yn','yr','bk'):
                if prev!='pending_manual_review' or prior not in ('confirm_cn','confirm_cr'):return 'stale',None,None
                if action=='bk':state,req='open',None
                elif action=='yn' and prior=='confirm_cn':
                    if not con.execute("UPDATE orders SET status='cancelled' WHERE order_id=? AND status IN ('pending','confirmed') AND COALESCE(delivered,0)=0",(order_id,)).rowcount:return 'source_closed',order,card
                    state,req='completed_internal','cancelled_no_refund'
                elif action=='yr' and prior=='confirm_cr':
                    if order.status!='confirmed':return 'payment_pending',order,card
                    eligible=staff_balance.request_offer(con,order_id)
                    state,req='pending_manual_review','credit_offered' if eligible else 'manual_refund'
                else:return 'stale',None,None
            elif action=='rv':
                if prev!='pending_manual_review' or prior not in ('fc','fp','manual_refund'):return 'stale',None,None
                state,req='open',None
            elif prev!='open':return 'already',order,card
            elif action in ('fc','fp'):state,req='pending_manual_review',action
            elif action in ('cn','cr'):
                if action=='cr' and order.status!='confirmed':return 'payment_pending',order,card
                state,req='pending_manual_review','confirm_'+action
            elif action=='ok':
                if not con.execute("UPDATE orders SET delivered=1,status='completed' WHERE order_id=? AND status='confirmed' AND COALESCE(delivered,0)=0",(order_id,)).rowcount:return 'source_closed',order,card
                state,req='completed_internal','issued'
            else:return 'denied',None,None
            result=con.execute("UPDATE staff_workflow_cards SET state=?,requested_action=?,token=?,updated_at=CURRENT_TIMESTAMP WHERE order_id=? AND token=? AND state=?",(state,req,secrets.token_hex(10),order_id,token,prev))
            if result.rowcount!=1:raise WorkflowError('conflict')
            con.execute('INSERT INTO staff_workflow_audit(order_id,actor_id,actor_role,action,before_state,after_state,callback_digest,group_id,message_id) VALUES (?,?,?,?,?,?,?,?,?)',(order_id,actor_id,role,action,prev,state,digest,group_id,message_id))
            return 'applied',self._order(con,order_id),self._card(con,order_id)

    def set_contact(self,uid,oid,email):
        if not VALID_EMAIL_PATTERN.fullmatch(email) or len(email)>254:return False
        with self.transaction() as con:
            if not con.execute("SELECT 1 FROM orders WHERE order_id=? AND user_id=? AND status IN ('pending','confirmed') AND COALESCE(delivered,0)=0",(oid,uid)).fetchone():return False
            con.execute('INSERT INTO sw_order_contact VALUES(?,?,?) ON CONFLICT(order_id) DO UPDATE SET email=excluded.email WHERE user_id=excluded.user_id',(oid,uid,email))
            return True

    def owner(self,oid):
        with self.connection() as con:
            row=con.execute('SELECT user_id FROM orders WHERE order_id=?',(oid,)).fetchone();return row[0] if row and isinstance(row[0],int) and row[0]>0 else None

    def review_summary(self):
        with self.connection() as c:
            fin=c.execute("SELECT order_id,requested_action FROM staff_workflow_cards WHERE state='pending_manual_review' ORDER BY order_id LIMIT 20").fetchall()
            count=0
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='payment_intake_review'").fetchone():
                count=c.execute("SELECT COUNT(*) FROM payment_intake_review WHERE state='pending_manual_review'").fetchone()[0]
            return list(fin),count

    def sync_ids(self,group_id:int):
        # Recover only a definitely unattempted side effect. Never repost unknown
        # create/send outcomes. Existing cards may be refreshed/closed.
        with self.connection() as con:
            recover=[int(r[0]) for r in con.execute("SELECT order_id FROM staff_workflow_cards WHERE group_id=? AND topic_owned=1 AND publish_state='sending' AND topic_state IN ('create_ready','ready') ORDER BY updated_at ASC LIMIT 20",(group_id,))]
            new=[int(r[0]) for r in con.execute('''SELECT o.order_id FROM orders o LEFT JOIN staff_workflow_cards c ON c.order_id=o.order_id WHERE o.status IN ('pending','confirmed') AND COALESCE(o.delivered,0)=0 AND c.order_id IS NULL ORDER BY o.order_id ASC LIMIT 20''')]
            old=[int(r[0]) for r in con.execute("SELECT order_id FROM staff_workflow_cards WHERE group_id=? AND topic_owned=1 AND publish_state='sent' ORDER BY updated_at DESC LIMIT 20",(group_id,))]
            uncertain=int(con.execute("SELECT count(*) FROM staff_workflow_cards WHERE group_id=? AND (publish_state='uncertain' OR (publish_state='sending' AND topic_state IN ('creating','card_sending','legacy'))) ",(group_id,)).fetchone()[0])
            return list(dict.fromkeys(recover+new+old)),uncertain


def render(order:Order,card:dict,settings:Settings):
    product,email=order_parts(order.product_name,show_full_email=settings.full_email and settings.email_needed and settings.private_confirmed)
    if order.contact_email:
        _,email=order_parts('товар | почта: '+order.contact_email,show_full_email=settings.full_email and settings.email_needed and settings.private_confirmed)
    status=SOURCE_LABELS.get(order.status,'статус требует проверки')
    if order.delivered:status='товар уже отмечен выданным в магазине'
    lines=[f'📦 Заказ №{order.id}',f'Товар: {product}',f'Сумма: {order.price} ₽',f'Игровая почта: {email}',f'Статус магазина: {status}']
    buttons=[]
    state=card.get('state','open')
    req=card.get('requested_action')
    def button(action,label=None):buttons.append((label or ACTIONS[action],callback_data(order.id,card['token'],action)))
    if req=='credited': lines.append('Возврат зачислен на баланс магазина с согласия покупателя. Не внешний банковский возврат.')
    elif req=='issued':lines.append('✅ Сотрудник подтвердил: товар выдан. Заказ завершён.')
    elif req=='cancelled_no_refund':lines.append('Заказ отменён. Денег не возвращали.')
    elif not order.active:lines.append('Заказ уже закрыт в магазине. Действия недоступны.')
    elif state=='pending_manual_review':
        if req in ('fc','fp'):
            lines.append('⚠️ '+ACTIONS[req]+': нужна ручная проверка. Ничего не заблокировано.')
            button('rv','Проверено → к заказу')
        elif req in ('confirm_cn','confirm_cr'):
            lines.append('Подтвердите решение по этому заказу. Пока заказ и деньги не изменены.')
            button('yn' if req=='confirm_cn' else 'yr');button('bk')
        elif req=='credit_offered':lines.append('Ожидает решения покупателя в личном /balance. Заказ ещё не отменён, возврат ещё не зачислен.')
        elif req=='manual_refund':
            lines.append('Нужна ручная сверка с покупателем и платёжным провайдером. Деньги не зачислены и заказ не отменён.');button('rv','К заказу после сверки')
        else:lines.append('Ранее созданная отметка: нужна ручная сверка. Автоматического возврата нет.')
    elif state=='completed_internal':lines.append('Архивная отметка сотрудника. Фактический статус указан выше.')
    else:
        lines.append('Выдача отмечает фактическую передачу товара. Отмену подтверждают финансы.')
        for action in ('fc','fp','ok','cn','cr'):
            if action in ('ok','cr') and order.status!='confirmed':continue
            button(action)
    return '\n'.join(lines),buttons


def aiogram_markup(buttons):
    if not buttons:return None
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text,callback_data=value)] for text,value in buttons])


class Workflow:
    def __init__(self,store:Store,settings:Settings,*,markup=aiogram_markup):
        self.store=store;self.settings=settings;self.markup=markup;self.tasks=set()

    def matches_group(self,chat_id):return self.settings.enabled and chat_id==self.settings.group_id

    async def verify_group(self,bot)->bool:
        """Fail closed when the group/audience cannot be verified right now.

        Bot API cannot inspect arbitrary invitations; operator's private-group
        attestation remains required. Count + membership checks ensure the actual
        current audience is exactly the configured employees + this bot.
        """
        s=self.settings
        if not s.enabled or not s.private_confirmed or s.thread_id is not None or not s.fulfillment_ids or not s.finance_ids or s.fulfillment_ids & s.finance_ids or s.staff_ids != (s.fulfillment_ids|s.finance_ids):return False
        async def verify():
            group=await bot.get_chat(s.group_id)
            if getattr(group,'id',None)!=s.group_id or _status(getattr(group,'type',None))!='supergroup' or not getattr(group,'is_forum',False):return False
            if getattr(group,'username',None) or getattr(group,'active_usernames',None) or getattr(group,'linked_chat_id',None):return False
            me=await bot.get_me();bot_id=getattr(me,'id',None)
            if not isinstance(bot_id,int) or bot_id<=0 or bot_id in s.staff_ids:return False
            member=await bot.get_chat_member(s.group_id,bot_id)
            if _status(getattr(member,'status',None))!='administrator' or getattr(getattr(member,'user',None),'id',None)!=bot_id or getattr(member,'can_manage_topics',False) is not True:return False
            count=await bot.get_chat_member_count(s.group_id)
            if count!=len(s.staff_ids)+1:return False
            for uid in s.staff_ids:
                member=await bot.get_chat_member(s.group_id,uid)
                user=getattr(member,'user',None)
                if getattr(user,'id',None)!=uid or getattr(user,'is_bot',False):return False
                status=_status(getattr(member,'status',None))
                if status not in ('member','creator','administrator') and not (status=='restricted' and getattr(member,'is_member',False)):return False
            return True
        try:return bool(await asyncio.wait_for(verify(),timeout=8))
        except Exception:return False

    @staticmethod
    def _definitive_rejection(error):
        # A Bot API rejection, not a local timeout/connection failure: no side
        # effect occurred. Avoid matching arbitrary exception message strings.
        return type(error).__module__.startswith('aiogram.exceptions') and type(error).__name__ in {
            'TelegramBadRequest','TelegramForbiddenError','TelegramNotFound','TelegramRetryAfter',
        }

    async def _maybe_close(self,bot,order,card):
        if order.active and card.get('state')!='completed_internal':return True
        if not card.get('topic_owned') or card.get('close_state')=='closed':return True
        if not await self.verify_group(bot):return False
        try:
            ok=await asyncio.wait_for(bot.close_forum_topic(chat_id=card['group_id'],message_thread_id=card['thread_id']),timeout=10)
            if ok is not True:return False
        except Exception as e:
            # Close is idempotent. Explicit already-closed response is success.
            if not (self._definitive_rejection(e) and ('topic_not_modified' in str(e).lower() or 'topic is not modified' in str(e).lower() or 'topic already closed' in str(e).lower())):
                LOGGER.warning('staff workflow topic close pending order=%s',order.id);return False
        try:return bool(await asyncio.to_thread(self.store.mark_topic_closed,order.id,card['group_id'],card['thread_id']))
        except Exception:return False

    async def _edit(self,bot,order,card):
        if (not card.get('topic_owned') or card.get('group_id')!=self.settings.group_id
            or card.get('publish_state')!='sent' or not isinstance(card.get('thread_id'),int)
            or card['thread_id']<=1 or not isinstance(card.get('message_id'),int) or card['message_id']<=0):
            return 'wrong_card'
        text,buttons=render(order,card,self.settings)
        try:
            message=await asyncio.wait_for(bot.edit_message_text(chat_id=card['group_id'],message_id=card['message_id'],text=text,reply_markup=self.markup(buttons),parse_mode=None),timeout=10)
            # Telegram may return True or the edited Message. Validate a Message result.
            if message is not None and message is not True and (getattr(getattr(message,'chat',None),'id',None)!=card['group_id'] or getattr(message,'message_id',None)!=card['message_id'] or getattr(message,'message_thread_id',None)!=card['thread_id']):
                raise WorkflowError('unexpected_edit_destination')
            outcome='refreshed'
        except Exception as e:
            # Never include payload/errors that might echo a game email in logs.
            if self._definitive_rejection(e) and 'message is not modified' in str(e).lower():outcome='unchanged'
            else:
                LOGGER.warning('staff workflow card edit failed order=%s',order.id);return 'edit_failed'
        await self._maybe_close(bot,order,card)
        return outcome

    async def publish_order(self,bot,order_id:int):
        if not self.settings.enabled:return 'disabled'
        if not await self.verify_group(bot):return 'group_not_verified'
        try:
            outcome,order,card=await asyncio.to_thread(self.store.claim,int(order_id),self.settings.group_id,self.settings.thread_id)
        except Exception:LOGGER.warning('staff workflow claim failed');return 'store_error'
        if outcome=='refresh':
            if not await self.verify_group(bot):return 'group_not_verified'
            return await self._edit(bot,order,card)
        if outcome not in ('claimed','topic_ready'):return outcome
        oid,group,token=order.id,card['group_id'],card['token']
        async def uncertain():
            try:await asyncio.to_thread(self.store.mark_uncertain,oid,group,token)
            except Exception:pass
            LOGGER.warning('staff workflow destination uncertain order=%s',oid)
            return 'uncertain'
        if outcome=='claimed':
            # Don't consume a create claim if we never called Telegram.
            if not await self.verify_group(bot):
                try:await asyncio.to_thread(self.store.postpone_create,oid,group,token)
                except Exception:pass
                return 'group_not_verified'
            try:
                topic=await asyncio.wait_for(bot.create_forum_topic(chat_id=group,name=f'Заказ №{oid}'),timeout=10)
            except Exception as e:
                if self._definitive_rejection(e):
                    try:await asyncio.to_thread(self.store.postpone_create,oid,group,token)
                    except Exception:pass
                    return 'topic_rejected'
                return await uncertain()
            thread=getattr(topic,'message_thread_id',None)
            try:
                if not await asyncio.to_thread(self.store.mark_topic_created,oid,group,token,thread):
                    raise WorkflowError('topic_bind_failed')
            except Exception:return await uncertain()
        else:thread=card['thread_id']
        # The topic is now journaled. If audience changes or the process crashes
        # before claiming card delivery, a later sync resumes this exact topic.
        if not await self.verify_group(bot):return 'group_not_verified'
        try:
            order,card=await asyncio.to_thread(self.store.claim_card_send,oid,group,token,thread)
        except Exception:return await uncertain()
        if not order or not card:return 'uncertain'
        try:
            text,buttons=render(order,card,self.settings)
            kw={'chat_id':group,'text':text,'reply_markup':self.markup(buttons),'parse_mode':None,'protect_content':True,'message_thread_id':thread}
            message=await asyncio.wait_for(bot.send_message(**kw),timeout=10)
        except Exception as e:
            if self._definitive_rejection(e):
                try:await asyncio.to_thread(self.store.postpone_card,oid,group,token,thread)
                except Exception:pass
                return 'card_rejected'
            return await uncertain()
        message_id=getattr(message,'message_id',0)
        if getattr(getattr(message,'chat',None),'id',None)!=group or getattr(message,'message_thread_id',None)!=thread:
            return await uncertain()
        try:
            if not await asyncio.to_thread(self.store.mark_sent,oid,group,token,message_id,thread):raise WorkflowError('card_bind_failed')
            order,card=await asyncio.to_thread(self.store.snapshot,oid)
        except Exception:return await uncertain()
        if order and card and not order.active:
            if await self.verify_group(bot):await self._edit(bot,order,card)
        return 'sent'

    def schedule(self,bot,order_id:int):
        # Does not delay legacy buyer/checkout workflows, no-op by default.
        if not self.settings.enabled:return
        async def task():
            try:await self.publish_order(bot,order_id)
            except Exception:LOGGER.warning('staff workflow local scheduling failed')
        t=asyncio.create_task(task());self.tasks.add(t);t.add_done_callback(self.tasks.discard)

    async def handle_callback(self,call):
        async def answer(text):
            try:await call.answer(text,show_alert=True)
            except Exception:pass
        s=self.settings;parsed=parse_callback(getattr(call,'data',None));user=getattr(call,'from_user',None);message=getattr(call,'message',None);chat=getattr(message,'chat',None)
        actor=getattr(user,'id',None);mid=getattr(message,'message_id',None);group_id=getattr(chat,'id',None);thread=getattr(message,'message_thread_id',None)
        if not s.enabled or parsed is None or actor not in s.staff_ids or getattr(user,'is_bot',False) or group_id!=s.group_id or not isinstance(mid,int) or mid<=0 or (s.thread_id is not None and thread!=s.thread_id) or (getattr(message,'date',None)==0):
            return await answer('Действие недоступно: нужна рабочая карточка и права сотрудника.')
        order_id,token,action=parsed
        if not role_for_action(actor,action,s.fulfillment_ids,s.finance_ids):return await answer('Эта кнопка не для вашей рабочей роли. Денежных действий нет.')
        if not await self.verify_group(call.bot):return await answer('Группа не подтверждена. Обратитесь к владельцу.')
        try: result,order,card=await asyncio.to_thread(self.store.apply,order_id=order_id,token=token,action=action,actor_id=actor,group_id=group_id,message_id=mid,thread_id=thread,callback_id=str(getattr(call,'id','') or ''),staff_ids=s.staff_ids,fulfillment_ids=s.fulfillment_ids,finance_ids=s.finance_ids)
        except Exception:return await answer('Не удалось записать действие. Статус магазина не изменён.')
        if result=='applied':
            await answer({'issued':'Товар отмечен выданным. Заказ завершён.','cancelled_no_refund':'Заказ отменён без возврата.','confirm_cn':'Проверьте номер и подтвердите отмену на карточке.','confirm_cr':'Проверьте сумму и подтвердите предложение на карточке.','credit_offered':'Возврат ожидает решения покупателя в /balance.','manual_refund':'Требуется ручная сверка. Деньги не возвращены.'}.get(card.get('requested_action'),'Рабочая отметка сохранена.'))
            # Only the winner of the committed transition may send a neutral notice.
            # Never relay seller/free-form text, card data, codes or other customers' details.
            what=card.get('requested_action')
            if what in ('credit_offered','issued','cancelled_no_refund'):
                buyer=await asyncio.to_thread(self.store.owner,order.id)
                notes={'credit_offered':f'По заказу №{order.id} предложен возврат {order.price} ₽ на баланс магазина (не на карту). Выберите сами в /balance; можно обратиться в поддержку.', 'issued':f'Магазин отметил заказ №{order.id} выданным. Если товара нет, обратитесь в поддержку.', 'cancelled_no_refund':f'Заказ №{order.id} отменён без возврата. Если вы не согласны, обратитесь в поддержку.'}
                if buyer:
                    try:await asyncio.wait_for(call.bot.send_message(chat_id=buyer,text=notes[what],parse_mode=None,protect_content=True),timeout=7)
                    except Exception:LOGGER.warning('buyer notice unavailable for order=%s',order.id)
            # Group membership may have changed since validation. Recheck before any edit containing even masked email.
            if await self.verify_group(call.bot):await self._edit(call.bot,order,card)
            return
        if result=='source_closed' and order and card and await self.verify_group(call.bot):await self._edit(call.bot,order,card)
        messages={'already':'Это действие уже учтено. Другой отметки не создано.','source_closed':'Заказ больше не активен в магазине. Никаких изменений.','payment_pending':'Сначала нужно фактически подтвердить оплату в действующем процессе магазина.'}
        return await answer(messages.get(result,'Карточка устарела или не соответствует заказу. Никаких изменений.'))

    async def handle_review(self,message):
        s=self.settings
        user=getattr(message,'from_user',None)
        if not self.matches_group(message.chat.id) or not user or user.is_bot or user.id not in s.finance_ids:return
        if not await self.verify_group(message.bot):return
        rows,n=await asyncio.to_thread(self.store.review_summary)
        names={'manual_refund':'сверить возврат','credit_offered':'покупатель выбирает возврат','confirm_cr':'подтверждение предложения','confirm_cn':'подтверждение отмены','fc':'проверка кода','fp':'проверка оплаты'}
        out=[f'Платежи на ручной сверке: {n}',f'Карточки (до 20): {len(rows)}']+[f'№{num}: {names.get(act,"проверка")}' for num,act in rows]
        if await self.verify_group(message.bot):await message.answer('\n'.join(out),protect_content=True,parse_mode=None)

    async def handle_email(self,message):
        uid=message.from_user.id
        if message.chat.id!=uid or message.from_user.is_bot:return
        args=(message.text or '').split()
        if len(args)!=3 or not re.fullmatch('[1-9][0-9]{0,15}',args[1]):
            return await message.answer('Для своего заказа: /orderemail номер адрес. Пароли и коды входа не отправляйте.')
        oid=int(args[1]);ok=await asyncio.to_thread(self.store.set_contact,uid,oid,args[2])
        if ok:self.schedule(message.bot,oid)
        await message.answer('Почта для этого заказа сохранена.' if ok else 'Проверьте номер своего открытого заказа и адрес.')

    async def handle_sync(self,message):
        s=self.settings;user=getattr(message,'from_user',None)
        if not self.matches_group(getattr(getattr(message,'chat',None),'id',None)) or getattr(user,'id',None) not in s.staff_ids or getattr(user,'is_bot',False) or (s.thread_id is not None and getattr(message,'message_thread_id',None)!=s.thread_id):return
        if not await self.verify_group(message.bot):return
        try:ids,uncertain=await asyncio.to_thread(self.store.sync_ids,s.group_id)
        except Exception:return
        sent=refreshed=0
        for oid in ids:
            result=await self.publish_order(message.bot,oid)
            if result=='sent':sent+=1
            elif result in ('refreshed','unchanged'):refreshed+=1
        if await self.verify_group(message.bot):
            try:await message.answer(f'Карточки: добавлено {sent}, проверено {refreshed}. Неясные отправки: {uncertain} (не повторяются автоматически).',protect_content=True)
            except Exception:pass

    async def ignore_staff_group_message(self,_message):
        # A dedicated workflow room must never relay messages/email/codes to buyers,
        # execute generic shop commands, or share its content elsewhere.
        return


def install(router,*,database_path,legacy_group_id=0,settings:Settings|None=None):
    from aiogram import F
    from aiogram.filters import Command
    s=settings if settings is not None else Settings.from_env(legacy_group_id=legacy_group_id)
    if s.error:LOGGER.warning('staff workflow disabled: %s',s.error)
    workflow=Workflow(Store(database_path),s)
    router.callback_query.register(workflow.handle_callback,F.data.startswith(PREFIX))
    if s.enabled:
        router.message.register(workflow.handle_email,F.chat.type=='private',Command('orderemail'))
        staff_balance.register(router,workflow)
        router.message.register(workflow.handle_review,F.chat.id==s.group_id,Command('workflow_review'))
        router.message.register(workflow.handle_sync,F.chat.id==s.group_id,Command('workflow_sync'))
        router.message.register(workflow.ignore_staff_group_message,F.chat.id==s.group_id)
    return workflow
