import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json

import money_intake as mi


class IntakeTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"test.sqlite"
        with sqlite3.connect(self.path) as c:
            c.executescript("""
              CREATE TABLE products(product_id INTEGER PRIMARY KEY,name TEXT,price INTEGER,stock INTEGER);
              CREATE TABLE orders(order_id INTEGER PRIMARY KEY,user_id INTEGER,product_id INTEGER,product_name TEXT,price INTEGER,status TEXT,delivered INTEGER DEFAULT 0);
              CREATE TABLE cart_snaps(snap_id INTEGER PRIMARY KEY,user_id INTEGER,name TEXT,price INTEGER,items TEXT);
              CREATE TABLE cart(user_id INTEGER,product_id INTEGER,qty INTEGER,PRIMARY KEY(user_id,product_id));
              CREATE TABLE platega_tx(tx_id TEXT PRIMARY KEY,user_id INTEGER,product_id INTEGER,price INTEGER,promo TEXT,status TEXT,order_id INTEGER);
              INSERT INTO products VALUES(1,'Pass',200,15),(2,'Товар',500,-1);
              INSERT INTO cart VALUES(10,1,3),(10,2,1);
            """)
            c.execute("INSERT INTO cart_snaps VALUES(2,10,'Pass ×3',600,?)",(json.dumps([[1,'Pass',200,3]]),))
    def tearDown(self):
        self.temp.cleanup()
    def sql(self,q,args=()):
        with sqlite3.connect(self.path) as c:
            rows=c.execute(q,args).fetchall()
            return rows
    def add_pg(self,tx='a',status='pending',pid=-2,uid=10,price=600,oid=None):
        self.sql("INSERT INTO platega_tx VALUES(?,?,?,?,?,?,?)",(tx,uid,pid,price,'-',status,oid))
    def details(self,tx='a',amount=600,payload='10:-2',currency='RUB',status='CONFIRMED'):
        return {'id':tx,'status':status,'paymentDetails':{'amount':amount,'currency':currency},'payload':payload}
    def issue(self,uid=10,pid=1,rub=200,stars=100):
        return mi.issue_stars(self.path,uid,pid,rub,stars)
    def accept(self,payload,uid=10,amt=100,charge='ch1',curr='XTR'):
        return mi.accept_stars(self.path,payload,uid,curr,amt,charge)
    def test_platega_atomic_concurrent_duplicate(self):
        self.add_pg()
        with ThreadPoolExecutor(max_workers=8) as pool:
            result=list(pool.map(lambda _:mi.accept_platega(self.path,'a',self.details()),range(12)))
        self.assertEqual(sum(r.state=='created' for r in result),1)
        self.assertEqual(sum(r.state=='duplicate' for r in result),11)
        self.assertEqual(self.sql("SELECT count(*) FROM orders"),[(1,)])
        self.assertEqual(self.sql("SELECT count(*) FROM payment_intake_receipts"),[(1,)])
        self.assertEqual(self.sql("SELECT status,order_id FROM platega_tx"),[('paid',1)])
        self.assertEqual(self.sql("SELECT stock FROM products WHERE product_id=1"),[(12,)])
        self.assertFalse(self.sql("SELECT user_id FROM cart WHERE user_id=10"))
    def test_platega_reject_wrong_identity_currency_amount(self):
        self.add_pg()
        for details in (self.details(tx='b'),self.details(amount=601),self.details(currency='USD'),self.details(payload='11:-2')):
            self.assertEqual(mi.accept_platega(self.path,'a',details).state,'review')
        self.assertFalse(self.sql("SELECT * FROM orders"))
        self.assertEqual(self.sql("SELECT status FROM platega_tx"),[('pending',)])
        self.assertTrue(mi.requires_review(self.path,'platega','a'))
        self.assertEqual(len(self.sql("SELECT * FROM payment_intake_review")),1)
    def test_provider_not_confirmed(self):
        self.add_pg()
        self.assertEqual(mi.accept_platega(self.path,'a',self.details(status='PENDING')).state,'ignored')
        self.assertFalse(self.sql("SELECT * FROM orders"))
    def test_snapshot_owner_mismatch(self):
        self.add_pg(uid=11)
        self.assertEqual(mi.accept_platega(self.path,'a',self.details(payload='11:-2')).reason,'stored_product_missing_or_wrong_owner')
        self.assertFalse(self.sql("SELECT * FROM orders"))
        with self.assertRaises(ValueError):self.issue(uid=11,pid=-2,rub=600)
    def test_legacy_paid_unlinked_never_reissued(self):
        self.add_pg(status='paid')
        self.sql("INSERT INTO orders(user_id,product_id,product_name,price,status) VALUES(10,-2,'Pass ×3',600,'confirmed')")
        self.assertEqual(mi.audit_legacy_unlinked(self.path),1)
        self.assertEqual(mi.audit_legacy_unlinked(self.path),0)
        self.assertEqual(mi.accept_platega(self.path,'a',self.details()).state,'review')
        self.assertEqual(self.sql("SELECT count(*) FROM orders"),[(1,)])
    def test_legacy_paid_linked_idempotent(self):
        self.sql("INSERT INTO orders(user_id,product_id,product_name,price,status) VALUES(10,-2,'Pass ×3',600,'confirmed')")
        self.add_pg(status='paid',oid=1)
        self.assertEqual(mi.accept_platega(self.path,'a',self.details()).state,'duplicate')
        self.assertEqual(self.sql("SELECT count(*) FROM orders"),[(1,)])
    def test_stars_intent_owner_amount_currency_and_query(self):
        payload=self.issue()
        self.assertTrue(payload.startswith("order2:"))
        self.assertFalse(mi.reserve_stars(self.path,payload,11,'XTR',100,'q'))
        self.assertFalse(mi.reserve_stars(self.path,payload,10,'USD',100,'q'))
        self.assertFalse(mi.reserve_stars(self.path,payload,10,'XTR',101,'q'))
        self.assertTrue(mi.reserve_stars(self.path,payload,10,'XTR',100,'q'))
        self.assertTrue(mi.reserve_stars(self.path,payload,10,'XTR',100,'q'))
        self.assertFalse(mi.reserve_stars(self.path,payload,10,'XTR',100,'other'))
        self.assertEqual(self.accept(payload,uid=11,charge='wrong').state,'review')
        self.assertEqual(self.accept(payload,amt=101,charge='wrong2').state,'review')
        self.assertFalse(self.sql("SELECT * FROM orders"))
    def test_stars_atomic_duplicate_and_second_charge_review(self):
        payload=self.issue()
        self.assertTrue(mi.reserve_stars(self.path,payload,10,'XTR',100,'q'))
        with ThreadPoolExecutor(max_workers=8) as pool:
            result=list(pool.map(lambda _:self.accept(payload),range(12)))
        self.assertEqual(sum(r.state=='created' for r in result),1)
        self.assertEqual(sum(r.state=='duplicate' for r in result),11)
        self.assertEqual(self.accept(payload,charge='other').reason,'invoice_already_consumed')
        self.assertEqual(self.sql("SELECT count(*) FROM orders"),[(1,)])
        self.assertEqual(self.sql("SELECT count(*) FROM payment_intake_receipts"),[(1,)])
        self.assertEqual(self.sql("SELECT stock FROM products WHERE product_id=1"),[(14,)])
    def test_legacy_stars_no_order_or_precheckout(self):
        p='order:1:200:-'
        self.assertFalse(mi.reserve_stars(self.path,p,10,'XTR',100,'q'))
        self.assertEqual(self.accept(p).state,'review')
        self.assertEqual(self.accept(p).new_review,False)
        self.assertFalse(self.sql("SELECT * FROM orders"))
    def test_unreserved_intent_no_order(self):
        payload=self.issue()
        self.assertEqual(self.accept(payload).state,'review')
        self.assertFalse(self.sql("SELECT * FROM orders"))
    def test_rollback_name_failure(self):
        self.add_pg()
        def bad(_):raise RuntimeError('simulated before order transaction commit')
        with self.assertRaises(RuntimeError):mi.accept_platega(self.path,'a',self.details(),bad)
        self.assertFalse(self.sql("SELECT * FROM orders"))
        self.assertEqual(self.sql("SELECT status FROM platega_tx"),[('pending',)])
        self.assertEqual(mi.accept_platega(self.path,'a',self.details()).state,'created')


if __name__ == '__main__': unittest.main()
