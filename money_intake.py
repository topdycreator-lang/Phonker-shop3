"""Transactional payment intake for existing checkout paths.

No network calls, refunds, balance credits, or customer/finance messages here.
Only caller-verified provider records and Telegram successful_payment updates
may enter these functions. Unknown legacy / inconsistent receipts are recorded
for a human finance review rather than guessed or reissued as another order.
"""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable, Any

STAR_PREFIX = "order2:"
_TOKEN = re.compile(r'^order2:([A-Za-z0-9_-]{32})$')


@dataclass(frozen=True)
class IntakeResult:
    state: str
    order_id: int | None = None
    user_id: int | None = None
    product_id: int | None = None
    name: str = ""
    price: int = 0
    promo: str = "-"
    reason: str = ""
    new_review: bool = False


@contextmanager
def _tx(path):
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise RuntimeError("payment database missing")
    con = sqlite3.connect(p.as_uri() + '?mode=rw', uri=True, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("BEGIN IMMEDIATE")
        con.execute("""CREATE TABLE IF NOT EXISTS stars_payment_intents (
            token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
            name TEXT NOT NULL, price INTEGER NOT NULL, stars INTEGER NOT NULL,
            promo TEXT NOT NULL, checkout_query TEXT UNIQUE, used_charge TEXT UNIQUE,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS payment_intake_receipts (
            provider TEXT NOT NULL, receipt_id TEXT NOT NULL, user_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL, amount INTEGER NOT NULL, currency TEXT NOT NULL,
            order_id INTEGER NOT NULL UNIQUE REFERENCES orders(order_id),
            uid_intent TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(provider, receipt_id)
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS payment_intake_review (
            review_id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL,
            receipt_id TEXT NOT NULL, user_id INTEGER, amount TEXT, currency TEXT,
            reason TEXT NOT NULL, state TEXT DEFAULT 'pending_manual_review',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(provider, receipt_id, reason)
        )""")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _positive_int(x):
    return isinstance(x, int) and not isinstance(x, bool) and x > 0


def _db_order(c, oid):
    return c.execute("SELECT order_id,user_id,product_id,product_name,price,status FROM orders WHERE order_id=?", (oid,)).fetchone()


def _manual(c, provider, key, uid, amount, currency, reason):
    # Store only fields required for manual reconciliation; no invoice payload,
    # account email, raw provider message, token, or credentials.
    key = str(key or '')[:180]
    if not key:
        return IntakeResult('review', user_id=uid, reason=reason)
    cur = c.execute("""INSERT OR IGNORE INTO payment_intake_review
                       (provider,receipt_id,user_id,amount,currency,reason)
                       VALUES (?,?,?,?,?,?)""",
                    (provider, key, uid, str(amount)[:40] if amount is not None else None,
                     str(currency or '')[:16], reason))
    return IntakeResult('review', user_id=uid, reason=reason, new_review=cur.rowcount > 0)


def _item_details(c, uid, pid):
    """Return stored order name and product lines, never accept browser strings."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid == 0:
        return None
    if pid > 0:
        row = c.execute("SELECT name,price FROM products WHERE product_id=?", (pid,)).fetchone()
        if row is None:
            return None
        return str(row[0]), int(row[1]), [(pid, 1)]
    row = c.execute("SELECT user_id,name,price,items FROM cart_snaps WHERE snap_id=?", (-pid,)).fetchone()
    if row is None or row['user_id'] != uid:
        return None
    try:
        raw = json.loads(row['items'])
        if not isinstance(raw, list) or not raw or len(raw)>100:
            return None
        items = []
        for item, _name, _price, qty in raw:
            if not _positive_int(item) or not _positive_int(qty) or qty>100:
                return None
            items.append((item,qty))
        return str(row['name']), int(row['price']), items
    except (ValueError,TypeError,KeyError):
        return None


def _commit_order(c, provider, key, uid, pid, name, rub, charged, currency, promo, intent, name_factory):
    # Name factory (e.g. existing server-side Case selection) executes once, in
    # the transaction. Every replay reads the immutable existing order.
    name = str(name_factory(name))
    cur = c.execute("INSERT INTO orders(user_id,product_id,product_name,price,status) VALUES(?,?,?,?,'confirmed')",
                    (uid,pid,name,rub))
    oid = cur.lastrowid
    c.execute("""INSERT INTO payment_intake_receipts
                 (provider,receipt_id,user_id,product_id,amount,currency,order_id,uid_intent)
                 VALUES(?,?,?,?,?,?,?,?)""", (provider,key,uid,pid,charged,currency,oid,intent))
    # Paid funds must not disappear on stock exhaustion. Existing product stock
    # semantics (-1 unlimited, finite clamped to 0) retained. A human fulfils the
    # paid order; shortage is separately recorded by caller as review if needed.
    details = _item_details(c,uid,pid)
    for item, qty in details[2] if details else []:
        c.execute("UPDATE products SET stock=MAX(stock-?,0) WHERE product_id=? AND stock>0",(qty,item))
    if pid < 0:
        c.execute("DELETE FROM cart WHERE user_id=?", (uid,))
    return IntakeResult('created',oid,uid,pid,name,rub,promo)


def issue_stars(path, uid:int, pid:int, rub:int, stars:int, promo:str|None=None) -> str:
    """Issue a one-use opaque invoice bound to user, item snapshot and amount."""
    if not all(_positive_int(x) for x in (uid,rub,stars)):
        raise ValueError("invalid Stars invoice")
    with _tx(path) as c:
        details = _item_details(c,uid,pid)
        if not details or rub > details[1]:
            raise ValueError("invoice product or price is no longer valid")
        token = secrets.token_urlsafe(24)
        c.execute("""INSERT INTO stars_payment_intents(token,user_id,product_id,name,price,stars,promo)
                     VALUES(?,?,?,?,?,?,?)""",
                  (token,uid,pid,details[0],rub,stars,str(promo or '-')[:100]))
        return STAR_PREFIX + token


def reserve_stars(path,payload,uid,currency,stars,query_id):
    """Precheckout is user-bound and retries of the same query are idempotent."""
    m = _TOKEN.fullmatch(payload or '')
    if not m or currency != 'XTR' or not _positive_int(stars) or not query_id:
        return False
    with _tx(path) as c:
        row=c.execute("SELECT * FROM stars_payment_intents WHERE token=?",(m[1],)).fetchone()
        if (row is None or row['user_id']!=uid or row['stars']!=stars
            or row['used_charge'] is not None or row['checkout_query'] not in (None,query_id)):
            return False
        c.execute("UPDATE stars_payment_intents SET checkout_query=? WHERE token=?",(str(query_id),m[1]))
        return True


def accept_stars(path,payload,uid,currency,stars,charge_id,name_factory:Callable[[str],str]=str):
    """Handle a Telegram successful_payment update, not a precheckout or click."""
    key=str(charge_id or '')
    with _tx(path) as c:
        if not key:
            return _manual(c,'stars',key,uid,stars,currency,'missing_charge_id')
        existing=c.execute("SELECT * FROM payment_intake_receipts WHERE provider='stars' AND receipt_id=?",(key,)).fetchone()
        m=_TOKEN.fullmatch(payload or '')
        if existing:
            o=_db_order(c,existing['order_id'])
            if (o and existing['user_id']==uid and existing['amount']==stars
                and existing['currency']==currency and m and existing['uid_intent']==m[1]):
                return IntakeResult('duplicate',o[0],uid,o[2],o[3],o[4])
            return _manual(c,'stars',key,uid,stars,currency,'receipt_identity_mismatch')
        if not m:
            return _manual(c,'stars',key,uid,stars,currency,'legacy_or_unknown_invoice')
        row=c.execute("SELECT * FROM stars_payment_intents WHERE token=?",(m[1],)).fetchone()
        if not row:
            return _manual(c,'stars',key,uid,stars,currency,'invoice_not_found')
        if (currency!='XTR' or not _positive_int(stars) or uid!=row['user_id']
            or stars!=row['stars'] or not row['checkout_query']):
            return _manual(c,'stars',key,uid,stars,currency,'invoice_identity_or_amount_mismatch')
        if row['used_charge']:
            return _manual(c,'stars',key,uid,stars,currency,'invoice_already_consumed')
        if not _item_details(c,uid,row['product_id']):
            return _manual(c,'stars',key,uid,stars,currency,'stored_product_missing')
        result=_commit_order(c,'stars',key,uid,row['product_id'],row['name'],row['price'],
                             stars,'XTR',row['promo'],m[1],name_factory)
        c.execute("UPDATE stars_payment_intents SET used_charge=? WHERE token=?",(key,m[1]))
        return result


def _same_amount(actual, expected):
    try:
        if isinstance(actual,bool):
            return False
        v=Decimal(str(actual))
        return v.is_finite() and v == Decimal(expected)
    except (InvalidOperation,TypeError,ValueError):
        return False


def accept_platega(path,tx_id,provider_details:dict[str,Any],name_factory:Callable[[str],str]=str):
    """Accept an authenticated GET /transaction/{id} result (never client status)."""
    key=str(tx_id or '')
    with _tx(path) as c:
        tx=c.execute("SELECT * FROM platega_tx WHERE tx_id=?",(key,)).fetchone()
        if tx is None:
            return IntakeResult('ignored',reason='unknown_transaction')
        uid,pid,rub,promo=tx['user_id'],tx['product_id'],tx['price'],tx['promo'] or '-'
        data=provider_details if isinstance(provider_details,dict) else {}
        if str(data.get('status') or '').upper()!='CONFIRMED':
            return IntakeResult('ignored',reason='provider_not_confirmed')
        amount_data=data.get('paymentDetails')
        amount=amount_data.get('amount') if isinstance(amount_data,dict) else None
        currency=amount_data.get('currency') if isinstance(amount_data,dict) else None
        provider_id=data.get('id',data.get('transactionId'))
        payload=data.get('payload')
        if (str(provider_id or '')!=key or currency!='RUB' or not _positive_int(rub)
            or not _same_amount(amount,rub) or (payload is not None and payload!=f'{uid}:{pid}')):
            return _manual(c,'platega',key,uid,amount,currency,'provider_identity_or_amount_mismatch')
        if tx['order_id'] is not None:
            o=_db_order(c,tx['order_id'])
            if o and o[1]==uid and o[2]==pid and o[4]==rub and tx['status']=='paid':
                return IntakeResult('duplicate',o[0],uid,pid,o[3],rub,promo)
            return _manual(c,'platega',key,uid,amount,currency,'existing_order_link_inconsistent')
        if tx['status']!='pending':
            # Legacy crash could have created a separate order prior to link.
            # Never guess that it is absent or make a second order.
            return _manual(c,'platega',key,uid,amount,currency,'legacy_or_nonpending_unlinked_transaction')
        details=_item_details(c,uid,pid)
        if not details:
            return _manual(c,'platega',key,uid,amount,currency,'stored_product_missing_or_wrong_owner')
        result=_commit_order(c,'platega',key,uid,pid,details[0],rub,rub,'RUB',promo,None,name_factory)
        c.execute("UPDATE platega_tx SET status='paid',order_id=? WHERE tx_id=? AND status='pending'",
                  (result.order_id,key))
        return result


def audit_legacy_unlinked(path):
    """Record preexisting paid-but-unlinked rows for reconciliation, never recreate."""
    with _tx(path) as c:
        rows=c.execute("SELECT tx_id,user_id,price FROM platega_tx WHERE status='paid' AND order_id IS NULL").fetchall()
        return sum(_manual(c,'platega',r[0],r[1],r[2],'RUB',
                           'legacy_or_nonpending_unlinked_transaction').new_review for r in rows)


def requires_review(path, provider, receipt_id):
    """Read durable queue status for a known owner-authenticated receipt."""
    with _tx(path) as c:
        return bool(c.execute("SELECT 1 FROM payment_intake_review WHERE provider=? AND receipt_id=? AND state='pending_manual_review' LIMIT 1",
                              (provider,str(receipt_id))).fetchone())
