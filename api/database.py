import os
from datetime import datetime

from gigachat_client import _load_env
from sqlalchemy import create_engine, Column, Integer, String, Float, Text, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker


_load_env()
SQLALCHEMY_DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if not SQLALCHEMY_DATABASE_URL:
    raise RuntimeError("Не задан DATABASE_URL в api/.env")

engine = create_engine(SQLALCHEMY_DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class ItemDB(Base):
    __tablename__ = "items"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    shop_name = Column(String)
    price = Column(Float)
    product_url = Column(String, nullable=True)
    image_url = Column(String, nullable=True)
    rating = Column(Float, default=0.0)
    reviews_count = Column(Integer, default=0)
    seller_name = Column(String, default="")
    seller_rating = Column(Float, default=0.0)
    stock_count = Column(Integer, nullable=True)
    warranty = Column(String, default="")
    return_policy = Column(String, default="")
    category = Column(String, nullable=True)
    subcategory = Column(String, nullable=True)

class ProductSpecDB(Base):
    """Характеристики товара, собранные агентом. Одна запись на модель."""
    __tablename__ = "product_specs"

    id = Column(Integer, primary_key=True, index=True)
    product_key = Column(String, unique=True, index=True)
    title = Column(String)
    specs = Column(Text, default="[]")
    source = Column(String, default="deepseek")
    full_specs = Column(Text, default="[]")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


Base.metadata.create_all(bind=engine)
