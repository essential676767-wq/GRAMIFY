import sqlite3
from app.config import DB_PATH

def db():
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c

def init_db():
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS merchants (
          id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id TEXT NOT NULL,
          name TEXT NOT NULL, wallet TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS payments (
          id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id TEXT NOT NULL,
          merchant_id INTEGER, purpose TEXT NOT NULL, amount_ton REAL NOT NULL,
          wallet TEXT NOT NULL, memo TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT 'pending',
          tx_hash TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, verified_at TEXT,
          FOREIGN KEY(merchant_id) REFERENCES merchants(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS subscriptions (
          telegram_id TEXT PRIMARY KEY, plan TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
          starts_at TEXT NOT NULL, expires_at TEXT NOT NULL, last_payment_id INTEGER
        );
        CREATE TABLE IF NOT EXISTS used_transactions (
          tx_hash TEXT PRIMARY KEY, payment_id INTEGER NOT NULL UNIQUE, used_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS leads (
          id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id TEXT NOT NULL,
          company TEXT NOT NULL, contact TEXT DEFAULT '', website TEXT DEFAULT '',
          notes TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        ''')
        # Lightweight migrations for databases created by the earlier starter ZIP.
        def add_column(table, column, declaration):
            existing = {row['name'] for row in c.execute(f'PRAGMA table_info({table})')}
            if column not in existing:
                c.execute(f'ALTER TABLE {table} ADD COLUMN {column} {declaration}')
        add_column('merchants', 'created_at', 'TEXT')
        add_column('payments', 'merchant_id', 'INTEGER')
        add_column('payments', 'tx_hash', 'TEXT')
        add_column('payments', 'created_at', 'TEXT')
        add_column('payments', 'verified_at', 'TEXT')
        add_column('leads', 'created_at', 'TEXT')
        c.executescript('''
        CREATE INDEX IF NOT EXISTS idx_merchants_user ON merchants(telegram_id);
        CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(telegram_id);
        CREATE INDEX IF NOT EXISTS idx_leads_user ON leads(telegram_id);
        CREATE INDEX IF NOT EXISTS idx_subscriptions_expiry ON subscriptions(status, expires_at);
        ''')
