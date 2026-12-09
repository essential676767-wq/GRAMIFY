import asyncio, os, threading
import uvicorn
from app.bot import run_bot

def start_bot():
    asyncio.run(run_bot())

if __name__ == '__main__':
    threading.Thread(target=start_bot, daemon=True, name='gramify-bot').start()
    uvicorn.run('app.main:app', host=os.getenv('HOST', '0.0.0.0'), port=int(os.getenv('PORT', '8000')), reload=False)
