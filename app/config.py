import os
from dotenv import load_dotenv
load_dotenv()

BOT_TOKEN = os.getenv('BOT_TOKEN', '').strip()
ADMIN_TELEGRAM_ID = os.getenv('ADMIN_TELEGRAM_ID', '').strip()
TON_RECEIVER_WALLET = os.getenv('TON_RECEIVER_WALLET', 'UQB9tk5Gzk4lFogGLS9aQjrY3rJ4SEtkwPxyAbMARYt-VvRx').strip()
TON_API_BASE = os.getenv('TON_API_BASE', 'https://toncenter.com/api/v2').rstrip('/')
TON_API_KEY = os.getenv('TON_API_KEY', '').strip()
APP_BASE_URL = os.getenv('APP_BASE_URL', 'http://127.0.0.1:8000').strip().rstrip('/')
APP_ENV = os.getenv('APP_ENV', 'development').lower()
DEV_TELEGRAM_ID = os.getenv('DEV_TELEGRAM_ID', ADMIN_TELEGRAM_ID).strip()
DB_PATH = os.getenv('DB_PATH', 'gramify.db')
