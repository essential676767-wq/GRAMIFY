# GRAMIFY — Telegram bot + Mini App MVP

This package contains a FastAPI backend, SQLite persistence, an aiogram Telegram bot and a responsive dark Mini App.

## Included

- Telegram bot `/start` menu: plans, account, help, and Mini App button (shown only for an HTTPS `APP_BASE_URL`).
- `/metan` owner-only stats command, restricted to `ADMIN_TELEGRAM_ID`.
- STARTER ($9), PRO ($19), BUSINESS ($49) subscription invoices, denominated in USD and converted to TON using a spot quote when the invoice is created.
- TON Center v2 inbound transaction lookup. It checks destination address, memo, amount, and aborted status; a chain transaction hash can only be assigned to one invoice in the local database.
- Subscription activation after a matching on-chain payment is found; renewals add 30 days to an unexpired subscription. There is no automatic wallet debit.
- Merchant stores with their own receiving wallets; merchant sales invoices are directed to that store wallet. GRAMIFY subscription invoices use the platform owner wallet.
- Leads CRUD and CSV export, dashboard counters, analytics, and per-Telegram-user database filtering.

## Local Windows setup

1. Install Python 3.11 or newer.
2. Extract this folder. Copy `.env.example` to `.env` and fill in `BOT_TOKEN`, `ADMIN_TELEGRAM_ID`, and `TON_API_KEY`. Keep `.env` private.
3. In PowerShell, from this folder:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python run.py
   ```

4. Open `http://127.0.0.1:8000`. Send `/start` and `/metan` to your bot.
5. For local browser development only, `APP_ENV=development` and `DEV_TELEGRAM_ID` allow a single local test identity. Do not expose this mode publicly.

## Telegram Mini App deployment

- Deploy the server at a public HTTPS URL and set `APP_BASE_URL` to that exact URL.
- Set `APP_ENV=production`; remove `DEV_TELEGRAM_ID` or leave it empty. Production API calls require Telegram-signed `initData` and validate its HMAC against `BOT_TOKEN`.
- Configure the Mini App URL in BotFather. The app button is hidden when `APP_BASE_URL` is not HTTPS.
- Use persistent disk storage for SQLite or migrate to PostgreSQL before scaling. Run one polling bot instance only.

## Important limitations before real-money production

This is an MVP, not a financial or security audit. TON Center v2 recent-transaction lookup is not a substitute for an independent indexer or a full transaction proof. The current matcher requires the exact memo, recipient and at-least-invoice amount; it checks `aborted` but does not independently validate every TON execution/message edge case, bounce path, or finality policy. Test with small amounts and a dedicated wallet before accepting customer funds. Use a webhook/indexer with cursor-based scanning, monitoring, reconciliation, alerting and an audited transaction parser for production.

The Lead Parser is manual lead management only; it does not scrape websites. Team seats, public merchant API/webhooks, subscription-enforced quotas, refunds, invoices/accounting, and production-grade rate limiting are not included. Do not describe those features as live until implemented.

Never request or store seed phrases/private keys. TON API keys and bot tokens belong only in server-side `.env` variables.
