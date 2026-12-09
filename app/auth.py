import hashlib, hmac, json, time
from urllib.parse import parse_qsl
from fastapi import Header, HTTPException
from app.config import BOT_TOKEN, APP_ENV, DEV_TELEGRAM_ID

def verify_init_data(init_data: str) -> str:
    if not BOT_TOKEN:
        raise HTTPException(503, 'Telegram bot token is not configured')
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop('hash')
        auth_date = int(pairs.get('auth_date', '0'))
        if abs(time.time() - auth_date) > 86400:
            raise ValueError('expired initData')
        data_check = '\n'.join(f'{k}={v}' for k, v in sorted(pairs.items()))
        secret = hmac.new(b'WebAppData', BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated, received_hash):
            raise ValueError('bad signature')
        user = json.loads(pairs['user'])
        return str(user['id'])
    except Exception:
        raise HTTPException(401, 'Invalid or expired Telegram session')

async def current_user(x_telegram_init_data: str = Header(default='')) -> str:
    if x_telegram_init_data:
        return verify_init_data(x_telegram_init_data)
    if APP_ENV == 'development' and DEV_TELEGRAM_ID:
        return DEV_TELEGRAM_ID
    raise HTTPException(401, 'Open GRAMIFY from its Telegram Mini App')
