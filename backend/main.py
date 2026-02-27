from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
import threading
import time
import numpy as np
import json
import asyncio

try:
    from .database import SessionLocal, init_db, Trade, Settings
    from .engine import TradingEngine
except ImportError:
    from database import SessionLocal, init_db, Trade, Settings
    from engine import TradingEngine

class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: str):
        for connection in self.active_connections:
            try:
                await connection.send_text(message)
            except:
                pass

manager = ConnectionManager()
app = FastAPI(title="Trading Bot API")

init_db()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Helper to get DB session
def get_db_session():
    db = SessionLocal()
    try:
        return db
    finally:
        db.close()

# Initialize engine with saved keys if they exist
def get_initial_engine():
    db = SessionLocal()
    try:
        settings = db.query(Settings).first()
        if settings and settings.api_key_encrypted and settings.api_secret_encrypted:
            try:
                from .security import decrypt_key
            except ImportError:
                from security import decrypt_key
            
            try:
                key = decrypt_key(settings.api_key_encrypted)
                secret = decrypt_key(settings.api_secret_encrypted)
                print("Found saved Bybit keys. Initializing live mode.")
                return TradingEngine(api_key=key, api_secret=secret, is_simulation=False)
            except Exception as e:
                print(f"Error decrypting keys: {e}")
        return TradingEngine(is_simulation=True)
    finally:
        db.close()

# Global engine instance
bot_engine = get_initial_engine()
bot_thread = None
stop_event = threading.Event()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)

def broadcast_sync(message):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(manager.broadcast(json.dumps(message)))
    loop.close()

def run_bot():
    print("Bot loop started")
    symbols = ['BTC/USDT', 'ETH/USDT', 'SOL/USDT', 'BNB/USDT', 'ADA/USDT']
    while not stop_event.is_set():
        try:
            # 1. Scan for new opportunities
            suggestions = bot_engine.scan_markets(symbols)
            
            # Broadcast state
            state = {
                "bot_running": True,
                "balance": bot_engine.balance,
                "cumulative_profit": bot_engine.cumulative_profit,
                "active_trades": bot_engine.active_trades,
                "suggestions": suggestions
            }
            # Use threading to not block
            threading.Thread(target=broadcast_sync, args=(state,)).start()

            for s in suggestions:
                if len(bot_engine.active_trades) < bot_engine.risk_params['max_open_trades']:
                    if not any(t['symbol'] == s['symbol'] for t in bot_engine.active_trades):
                        amount = (bot_engine.balance * bot_engine.risk_params['max_loss_per_trade']) / s['price']
                        bot_engine.execute_trade(s['symbol'], amount, 'BUY')
                        bot_engine.active_trades.append({
                            'symbol': s['symbol'],
                            'entry_price': s['price'],
                            'amount': amount,
                            'timestamp': time.time()
                        })

            # 2. Monitor existing trades
            for trade in bot_engine.active_trades[:]:
                current_price = trade['entry_price'] * np.random.uniform(0.95, 1.05)
                pnl_pct = (current_price - trade['entry_price']) / trade['entry_price']

                if pnl_pct <= -bot_engine.risk_params['max_loss_per_trade'] or \
                   pnl_pct >= bot_engine.risk_params['target_profit_per_trade']:
                    
                    bot_engine.execute_trade(trade['symbol'], trade['amount'], 'SELL')
                    profit = (current_price - trade['entry_price']) * trade['amount']
                    bot_engine.cumulative_profit += profit
                    bot_engine.balance += profit
                    bot_engine.active_trades.remove(trade)

            if bot_engine.cumulative_profit >= 1000:
                stop_event.set()

        except Exception as e:
            print(f"Error in bot loop: {e}")
        
        time.sleep(5)

@app.get("/")
async def root():
    return {"message": "Trading Bot API is running"}

@app.post("/start")
async def start_bot():
    global bot_thread, stop_event
    if bot_thread and bot_thread.is_alive():
        return {"message": "Bot is already running"}
    
    stop_event.clear()
    bot_thread = threading.Thread(target=run_bot)
    bot_thread.start()
    return {"message": "Bot started"}

@app.post("/stop")
async def stop_bot():
    global stop_event
    stop_event.set()
    return {"message": "Bot stopped"}

@app.post("/withdraw")
async def withdraw(wallet_address: str = "default_wallet"):
    global stop_event
    # 1. Stop bot
    stop_event.set()
    
    # 2. Close all positions
    for trade in bot_engine.active_trades[:]:
        bot_engine.execute_trade(trade['symbol'], trade['amount'], 'SELL')
        # In mock, we just assume current price is entry price for simplicity of withdrawal demo
        bot_engine.active_trades.remove(trade)
    
    # 3. Initiation "withdrawal"
    return {
        "status": "success",
        "message": f"All positions closed. Withdrawing {bot_engine.balance} to {wallet_address}",
        "final_balance": bot_engine.balance
    }

@app.post("/settings/keys")
async def save_keys(keys: dict, db: Session = Depends(get_db)):
    global bot_engine
    try:
        from .security import encrypt_key
    except ImportError:
        from security import encrypt_key
        
    encrypted_key = encrypt_key(keys['key'])
    encrypted_secret = encrypt_key(keys['secret'])
    
    # Save to DB (simplified for now)
    db_settings = db.query(Settings).first()
    if not db_settings:
        db_settings = Settings()
        db.add(db_settings)
    
    db_settings.api_key_encrypted = encrypted_key
    db_settings.api_secret_encrypted = encrypted_secret
    db.commit()
    
    # Update current engine to live mode
    bot_engine = TradingEngine(
        api_key=keys['key'], 
        api_secret=keys['secret'], 
        is_simulation=False
    )
    
    return {"status": "success"}

@app.get("/status")
async def get_status():
    return {
        "bot_running": bot_thread.is_alive() if bot_thread else False,
        "mode": "simulation" if bot_engine.is_simulation else "live",
        "balance": bot_engine.balance,
        "active_trades": len(bot_engine.active_trades),
        "cumulative_profit": bot_engine.cumulative_profit
    }

@app.get("/suggestions")
async def get_suggestions():
    symbols = ['BTC/USDT', 'ETH/USDT', 'SOL/USDT', 'BNB/USDT', 'ADA/USDT']
    return bot_engine.scan_markets(symbols)

