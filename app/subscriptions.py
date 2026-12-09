from datetime import datetime, timedelta, timezone
from app.db import db

PLANS = {
    'STARTER': {'usd': 9, 'stores': 1, 'payments': 300, 'leads': 100},
    'PRO': {'usd': 19, 'stores': 5, 'payments': 3000, 'leads': 1000},
    'BUSINESS': {'usd': 49, 'stores': 20, 'payments': 15000, 'leads': 10000},
}

def activate_subscription(tg_id: str, plan: str, payment_id: int, tx_hash: str) -> bool:
    if plan not in PLANS or not tx_hash: return False
    now = datetime.now(timezone.utc)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        payment = c.execute('SELECT status,purpose,tx_hash FROM payments WHERE id=? AND telegram_id=?', (payment_id, str(tg_id))).fetchone()
        if not payment or payment['purpose'] != f'subscription:{plan}': return False
        if payment['status'] == 'paid': return payment['tx_hash'] == tx_hash
        cur = c.execute("UPDATE payments SET status='paid',tx_hash=?,verified_at=CURRENT_TIMESTAMP WHERE id=? AND telegram_id=? AND status='pending'", (tx_hash, payment_id, str(tg_id)))
        if cur.rowcount != 1: return False
        current = c.execute('SELECT expires_at FROM subscriptions WHERE telegram_id=?', (str(tg_id),)).fetchone()
        start = now
        if current:
            try:
                old = datetime.fromisoformat(current['expires_at'])
                if old > now: start = old
            except (TypeError, ValueError): pass
        expires = start + timedelta(days=30)
        c.execute('''INSERT INTO subscriptions(telegram_id,plan,status,starts_at,expires_at,last_payment_id)
                     VALUES(?,?,'active',?,?,?) ON CONFLICT(telegram_id) DO UPDATE SET
                     plan=excluded.plan,status='active',starts_at=excluded.starts_at,
                     expires_at=excluded.expires_at,last_payment_id=excluded.last_payment_id''',
                  (str(tg_id), plan, now.isoformat(), expires.isoformat(), payment_id))
        return True
