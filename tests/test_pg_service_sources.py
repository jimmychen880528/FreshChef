"""隔離 PostgreSQL 下測試維運匯入與密碼重設；無真實外部連線。"""
import os,secrets
from datetime import datetime,timezone,timedelta
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,delete
from backend.kernel.db import database_url, engine, transaction
from backend.main import create_app
from backend.models import PriceComparison,User,UserSession,PasswordReset,FamilySettings
from scripts.import_verified_prices import apply_rows

pytestmark=pytest.mark.skipif(os.getenv('FRESHCHEF_PG_TEST')!='1',reason='僅隔離 PostgreSQL 驗收')

def guard():
    url=database_url()
    assert (url.host,url.port,url.database,url.username)==('127.0.0.1',5434,'freshchef_test','freshchef_test')
    assert engine().url==url

def test_operator_price_import():
    guard()
    tag=secrets.token_hex(10);name='人工測試-'+tag
    base=dict(store='全聯',product_name=name,price=Decimal('1.23'),currency='TWD',package_quantity=Decimal('2'),
              unit='包',source_type='verified',source_url='https://example.invalid/test/'+tag,
              observed_at=datetime(2025,1,1,tzinfo=timezone.utc),availability='unknown')
    def read():
        with transaction() as s:
            return {r.source_type:(r.price,r.observed_at) for r in s.scalars(select(PriceComparison).where(PriceComparison.product_name==name))}
    try:
        with transaction() as s:s.add(PriceComparison(**{**base,'source_type':'demo','source_url':None,'observed_at':None}))
        assert apply_rows([base])=={'insert':1,'update':0,'unchanged':0}
        assert apply_rows([base])=={'insert':0,'update':0,'unchanged':1}
        up={**base,'price':Decimal('2.34'),'observed_at':base['observed_at']+timedelta(days=1)}
        assert apply_rows([up])=={'insert':0,'update':1,'unchanged':0}
        old=read();assert old['demo']==(Decimal('1.23'),None)
        with pytest.raises(ValueError):apply_rows([{**base,'product_name':name+'-other'},base])
        assert read()==old
        with transaction() as s:
            assert s.scalar(select(PriceComparison.id).where(PriceComparison.product_name==name+'-other')) is None
        with TestClient(create_app()) as c:
            res=c.get('/api/v1/shopping/prices',params={'keyword':name})
            assert res.status_code==200
            by_type={r['source_type']:r for r in res.json()['data']}
            assert by_type['verified']['price']==2.34 and by_type['demo']['price']==1.23
    finally:
        with transaction() as s:s.execute(delete(PriceComparison).where(PriceComparison.product_name.in_([name,name+'-other'])))

def test_password_reset_mock_delivery(monkeypatch):
    guard()
    monkeypatch.setenv('JWT_SECRET_KEY',secrets.token_hex(32))
    monkeypatch.setenv('SMTP_HOST','smtp.example.invalid')
    monkeypatch.setenv('SMTP_FROM','test@example.invalid')
    monkeypatch.setenv('SMTP_USER','')
    monkeypatch.setenv('SMTP_PASSWORD','')
    monkeypatch.setenv('SMTP_SECURITY','starttls')
    monkeypatch.setenv('SMTP_PORT','587')
    sent=[];monkeypatch.setattr('backend.identity.router.send_reset',lambda email,token:sent.append((email,token)))
    email='reset-'+secrets.token_hex(10)+'@example.invalid';password=secrets.token_urlsafe(22);new=password+'X'
    c=TestClient(create_app())
    def call(path,data,status=200):
        r=c.post('/api/v1'+path,json=data);assert r.status_code==status,(path,r.status_code)
        return r.json()
    try:
        call('/auth/register',{'email':email,'password':password,'display_name':'驗收'},201)
        token=call('/auth/login',{'email':email,'password':password})['data']['access_token']
        exist=call('/auth/forgot-password',{'email':email})
        missing=call('/auth/forgot-password',{'email':'missing-'+email})
        assert exist==missing and len(sent)==1 and sent[0][0]==email
        reset=sent[0][1]
        call('/auth/reset-password',{'reset_token':reset,'new_password':new})
        call('/auth/reset-password',{'reset_token':reset,'new_password':password},400)
        assert c.get('/api/v1/users/me',headers={'Authorization':'Bearer '+token}).status_code==401
        call('/auth/login',{'email':email,'password':password},401)
        call('/auth/login',{'email':email,'password':new})
    finally:
        with transaction() as s:
            uid=s.scalar(select(User.id).where(User.email==email))
            if uid is not None:
                for model in (PasswordReset,UserSession,FamilySettings):
                    s.execute(delete(model).where(model.user_id==uid))
                s.execute(delete(User).where(User.id==uid))
        c.close()
