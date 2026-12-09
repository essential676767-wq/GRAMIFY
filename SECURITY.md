# Security notes

- Never collect wallet seed phrases or private keys. Wallet connection/payment is non-custodial.
- Keep `.env` out of source control and never expose `BOT_TOKEN` or `TON_API_KEY` in HTML or client JavaScript.
- Use `APP_ENV=production` on any public deployment. Development fallback identity is unsafe on public networks.
- Production API authentication uses Telegram Mini App `initData` HMAC validation. Configure HTTPS and the exact BotFather Mini App URL.
- All store, payment and lead reads/writes are scoped to the authenticated Telegram user. `/metan` checks the configured owner ID.
- TON transaction hashes are reserved uniquely in the local database to prevent one transaction from paying multiple invoices.
- Back up the database. SQLite is suitable for a single-instance MVP, not a horizontally scaled service.
- Before real-money use, independently audit TON transaction parsing, add cursor-based chain monitoring and reconciliation, rate limits, structured logs, alerting, backups, and security testing.
