import base64, uuid, zlib
from urllib.parse import quote
from app.db import db
from app.config import TON_RECEIVER_WALLET, TON_API_BASE, TON_API_KEY

NANO = 1_000_000_000

def normalize_ton_address(address: str) -> str:
    """Normalize TON raw/friendly addresses to workchain:hex; reject malformed values."""
    value = (address or '').strip()
    if ':' in value:
        wc, account = value.split(':', 1)
        if len(account) != 64:
            raise ValueError('Invalid TON raw address')
        int(account, 16)
        return f'{int(wc)}:{account.lower()}'
    padded = value.replace('-', '+').replace('_', '/')
    padded += '=' * ((4 - len(padded) % 4) % 4)
    raw = base64.b64decode(padded, validate=True)
    if len(raw) != 36:
        raise ValueError('Invalid TON friendly address')
    payload, crc = raw[:34], raw[34:]
    expected = (zlib.crc32(payload) & 0xffffffff).to_bytes(4, 'big')
    # TON uses CRC16-CCITT, not CRC32; verify with a small local implementation.
    def crc16(data):
        c = 0
        for b in data:
            c ^= b << 8
            for _ in range(8): c = ((c << 1) ^ 0x1021) & 0xffff if c & 0x8000 else (c << 1) & 0xffff
        return c.to_bytes(2, 'big')
    if crc16(payload) != crc:
        raise ValueError('Invalid TON friendly address checksum')
    wc = int.from_bytes(payload[1:2], 'big', signed=True)
    return f'{wc}:{payload[2:34].hex()}'

def create_payment(tg_id, purpose, amount, wallet=None, merchant_id=None):
    if amount <= 0: raise ValueError('amount must be positive')
    wallet = wallet or TON_RECEIVER_WALLET
    normalize_ton_address(wallet)
    memo = 'GRAMIFY-' + uuid.uuid4().hex[:20].upper()
    nanotons = round(amount * NANO)
    if nanotons <= 0: raise ValueError('amount is below TON precision')
    with db() as c:
        cur = c.execute('INSERT INTO payments(telegram_id,merchant_id,purpose,amount_ton,wallet,memo) VALUES(?,?,?,?,?,?)',
                        (str(tg_id), merchant_id, purpose, nanotons / NANO, wallet, memo))
        pid = cur.lastrowid
    return {'id': pid, 'memo': memo, 'wallet': wallet, 'amount_ton': nanotons / NANO,
            'status': 'pending', 'payment_link': f'ton://transfer/{wallet}?amount={nanotons}&text={quote(memo)}'}

def stats():
    with db() as c:
        return {k: c.execute(q).fetchone()[0] for k,q in {
            'merchants':'SELECT COUNT(*) FROM merchants', 'payments':'SELECT COUNT(*) FROM payments',
            'pending':"SELECT COUNT(*) FROM payments WHERE status='pending'", 'paid':"SELECT COUNT(*) FROM payments WHERE status='paid'",
            'leads':'SELECT COUNT(*) FROM leads'}.items()}

async def verify_payment(payment):
    """Check a real inbound TON transaction: exact destination, memo, amount and non-aborted tx."""
    if not TON_API_KEY: return False, 'TON_API_KEY is not configured'
    import httpx
    try:
        expected_wallet = normalize_ton_address(payment['wallet'])
        headers = {'X-API-Key': TON_API_KEY}
        params = {'address': payment['wallet'], 'limit': 100, 'archival': 'true'}
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(f'{TON_API_BASE}/getTransactions', params=params, headers=headers)
            response.raise_for_status(); payload = response.json()
        if not payload.get('ok'): return False, 'TON provider did not return ok'
        target = round(float(payment['amount_ton']) * NANO)
        for tx in payload.get('result', []):
            if tx.get('aborted') is True: continue
            msg = tx.get('in_msg') or {}
            try: destination = normalize_ton_address(msg.get('destination', ''))
            except Exception: continue
            if destination != expected_wallet: continue
            if (msg.get('message') or '').strip() != payment['memo']: continue
            try: value = int(msg.get('value') or 0)
            except (TypeError, ValueError): continue
            if value < target: continue
            txid = (tx.get('transaction_id') or {}).get('hash')
            if not txid: continue
            # Reserve the transaction globally to prevent one chain transfer paying multiple invoices.
            with db() as c:
                try:
                    c.execute('INSERT INTO used_transactions(tx_hash,payment_id) VALUES(?,?)', (txid, payment['id']))
                except Exception:
                    row = c.execute('SELECT payment_id FROM used_transactions WHERE tx_hash=?', (txid,)).fetchone()
                    if row and row['payment_id'] == payment['id']:
                        return True, txid
                    continue
            return True, txid
        return False, 'Matching confirmed inbound transaction not found yet'
    except Exception as e:
        return False, f'TON provider error: {type(e).__name__}'
