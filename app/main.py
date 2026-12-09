import csv, io
from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field
from app.db import init_db, db
from app.config import TON_RECEIVER_WALLET, ADMIN_TELEGRAM_ID
from app.auth import current_user
from app.payments import create_payment, stats, verify_payment
from app.subscriptions import activate_subscription, PLANS
import httpx

app = FastAPI(title='GRAMIFY', version='0.2.0')
@app.on_event('startup')
def startup(): init_db()

class StoreIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    wallet: str = Field(min_length=20, max_length=120)
class PaymentIn(BaseModel):
    purpose: str = Field(min_length=1, max_length=120)
    amount_ton: float = Field(gt=0, le=100000)
    merchant_id: int | None = None
class LeadIn(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    contact: str = Field(default='', max_length=160)
    website: str = Field(default='', max_length=240)
    notes: str = Field(default='', max_length=2000)

@app.get('/health')
def health(): return {'ok': True, 'service': 'GRAMIFY', 'version': app.version}
@app.get('/api/config')
def config():
    return {'subscription_wallet': TON_RECEIVER_WALLET, 'plans': [{'name':'STARTER','usd':9},{'name':'PRO','usd':19},{'name':'BUSINESS','usd':49}], 'payment_verification_configured': bool(__import__('app.config', fromlist=['TON_API_KEY']).TON_API_KEY)}
@app.get('/api/me')
async def me(user=Depends(current_user)):
    return {'telegram_id': user, 'is_admin': user == ADMIN_TELEGRAM_ID}

@app.get('/api/plans')
def plans(): return PLANS

@app.post('/api/subscription/invoice/{plan}')
async def subscription_invoice(plan: str, user=Depends(current_user)):
    plan = plan.upper()
    if plan not in PLANS: raise HTTPException(404, 'Unknown plan')
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            r = await client.get('https://api.coingecko.com/api/v3/simple/price', params={'ids':'the-open-network','vs_currencies':'usd'})
            r.raise_for_status(); ton_usd = float(r.json()['the-open-network']['usd'])
        if ton_usd <= 0: raise ValueError('Invalid TON rate')
        usd = PLANS[plan]['usd']; amount = round(usd / ton_usd, 4)
        invoice = create_payment(user, f'subscription:{plan}', amount, TON_RECEIVER_WALLET)
        return {**invoice, 'usd':usd, 'ton_usd':ton_usd, 'duration_days':30}
    except HTTPException: raise
    except Exception: raise HTTPException(503, 'Could not get TON/USD rate or create invoice; retry shortly')

@app.get('/api/subscription')
async def subscription(user=Depends(current_user)):
    with db() as c:
        row = c.execute('SELECT plan,status,starts_at,expires_at,last_payment_id FROM subscriptions WHERE telegram_id=?', (user,)).fetchone()
        if not row: return {'plan': None, 'status': 'inactive'}
        data = dict(row)
        from datetime import datetime, timezone
        try:
            if datetime.fromisoformat(data['expires_at']) <= datetime.now(timezone.utc): data['status'] = 'expired'
        except Exception: data['status'] = 'expired'
        return data
@app.get('/api/dashboard')
async def dashboard(user=Depends(current_user)):
    with db() as c:
        return {
          'stores': c.execute('SELECT COUNT(*) FROM merchants WHERE telegram_id=?',(user,)).fetchone()[0],
          'payments': c.execute('SELECT COUNT(*) FROM payments WHERE telegram_id=?',(user,)).fetchone()[0],
          'pending': c.execute("SELECT COUNT(*) FROM payments WHERE telegram_id=? AND status='pending'",(user,)).fetchone()[0],
          'paid': c.execute("SELECT COUNT(*) FROM payments WHERE telegram_id=? AND status='paid'",(user,)).fetchone()[0],
          'leads': c.execute('SELECT COUNT(*) FROM leads WHERE telegram_id=?',(user,)).fetchone()[0]}
@app.get('/api/stores')
async def list_stores(user=Depends(current_user)):
    with db() as c: return [dict(r) for r in c.execute('SELECT id,name,wallet,created_at FROM merchants WHERE telegram_id=? ORDER BY id DESC',(user,))]
@app.post('/api/stores')
async def add_store(x:StoreIn,user=Depends(current_user)):
    with db() as c:
        cur=c.execute('INSERT INTO merchants(telegram_id,name,wallet) VALUES(?,?,?)',(user,x.name.strip(),x.wallet.strip()))
        return {'id':cur.lastrowid,'saved':True}
@app.delete('/api/stores/{store_id}')
async def delete_store(store_id:int,user=Depends(current_user)):
    with db() as c:
        cur=c.execute('DELETE FROM merchants WHERE id=? AND telegram_id=?',(store_id,user))
        if not cur.rowcount: raise HTTPException(404,'Store not found')
    return {'deleted':True}
@app.get('/api/payments')
async def list_payments(user=Depends(current_user)):
    with db() as c: return [dict(r) for r in c.execute('SELECT id,purpose,amount_ton,wallet,memo,status,tx_hash,created_at FROM payments WHERE telegram_id=? ORDER BY id DESC',(user,))]
@app.post('/api/payments')
async def add_payment(x:PaymentIn,user=Depends(current_user)):
    wallet=TON_RECEIVER_WALLET
    if x.merchant_id:
        with db() as c: row=c.execute('SELECT wallet FROM merchants WHERE id=? AND telegram_id=?',(x.merchant_id,user)).fetchone()
        if not row: raise HTTPException(404,'Store not found')
        wallet=row['wallet']
    try: return create_payment(user,x.purpose.strip(),x.amount_ton,wallet,x.merchant_id)
    except ValueError as e: raise HTTPException(400,str(e))
@app.post('/api/payments/{payment_id}/check')
async def check_payment(payment_id:int,user=Depends(current_user)):
    with db() as c:
        row=c.execute('SELECT * FROM payments WHERE id=? AND telegram_id=?',(payment_id,user)).fetchone()
        if not row: raise HTTPException(404,'Payment not found')
        payment=dict(row)
    if payment['status']=='paid': return {'status':'paid','tx_hash':payment['tx_hash']}
    ok, detail=await verify_payment(payment)
    if ok:
        if payment['purpose'].startswith('subscription:'):
            plan = payment['purpose'].split(':',1)[1]
            if not activate_subscription(user, plan, payment_id, detail):
                raise HTTPException(409, 'Payment was already used or subscription could not be activated')
        else:
            with db() as c:
                cur = c.execute("UPDATE payments SET status='paid',tx_hash=?,verified_at=CURRENT_TIMESTAMP WHERE id=? AND telegram_id=? AND status='pending'",(detail,payment_id,user))
                if cur.rowcount != 1: raise HTTPException(409, 'Payment status changed; refresh the page')
        return {'status':'paid','tx_hash':detail}
    return {'status':'pending','detail':detail}
@app.get('/api/leads')
async def list_leads(user=Depends(current_user)):
    with db() as c: return [dict(r) for r in c.execute('SELECT id,company,contact,website,notes,created_at FROM leads WHERE telegram_id=? ORDER BY id DESC',(user,))]
@app.post('/api/leads')
async def add_lead(x:LeadIn,user=Depends(current_user)):
    with db() as c:
        cur=c.execute('INSERT INTO leads(telegram_id,company,contact,website,notes) VALUES(?,?,?,?,?)',(user,x.company.strip(),x.contact.strip(),x.website.strip(),x.notes.strip()))
        return {'id':cur.lastrowid,'saved':True}
@app.delete('/api/leads/{lead_id}')
async def delete_lead(lead_id:int,user=Depends(current_user)):
    with db() as c:
        cur=c.execute('DELETE FROM leads WHERE id=? AND telegram_id=?',(lead_id,user))
        if not cur.rowcount: raise HTTPException(404,'Lead not found')
    return {'deleted':True}
@app.get('/api/leads/export')
async def export_leads(user=Depends(current_user)):
    with db() as c: rows=c.execute('SELECT company,contact,website,notes,created_at FROM leads WHERE telegram_id=? ORDER BY id DESC',(user,)).fetchall()
    s=io.StringIO(); w=csv.writer(s); w.writerow(['company','contact','website','notes','created_at'])
    for r in rows: w.writerow(list(r))
    s.seek(0)
    return StreamingResponse(iter([s.getvalue()]),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename=gramify-leads.csv'})
@app.get('/api/analytics')
async def analytics(user=Depends(current_user)):
    with db() as c:
        rows=c.execute("SELECT substr(created_at,1,10) day,COUNT(*) count FROM payments WHERE telegram_id=? GROUP BY day ORDER BY day DESC LIMIT 14",(user,)).fetchall()
        return {'payments_by_day':[dict(r) for r in reversed(rows)],'totals':awaitable_stats(c,user)}
def awaitable_stats(c,user):
    return {'created':c.execute('SELECT COUNT(*) FROM payments WHERE telegram_id=?',(user,)).fetchone()[0], 'paid':c.execute("SELECT COUNT(*) FROM payments WHERE telegram_id=? AND status='paid'",(user,)).fetchone()[0]}
@app.get('/api/admin/stats')
async def admin_stats(user=Depends(current_user)):
    if user != ADMIN_TELEGRAM_ID: raise HTTPException(403,'Admin only')
    return stats()
@app.get('/',response_class=HTMLResponse)
def home():
    with open('web/index.html',encoding='utf-8') as f: return f.read()
