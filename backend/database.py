from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
import datetime

SQLALCHEMY_DATABASE_URL = "sqlite:///./trading_bot.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String)
    side = Column(String)  # buy or sell
    entry_price = Column(Float)
    exit_price = Column(Float, nullable=True)
    amount = Column(Float)
    profit_loss = Column(Float, default=0.0)
    status = Column(String)  # open, closed
    strategy = Column(String)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow)
    closed_at = Column(DateTime, nullable=True)

class Settings(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True, index=True)
    max_loss_pct = Column(Float, default=2.0)
    target_profit_pct = Column(Float, default=3.0)
    total_profit_goal = Column(Float, default=100.0)
    is_simulation = Column(Boolean, default=True)
    api_key_encrypted = Column(String, nullable=True)
    api_secret_encrypted = Column(String, nullable=True)

def init_db():
    Base.metadata.create_all(bind=engine)
