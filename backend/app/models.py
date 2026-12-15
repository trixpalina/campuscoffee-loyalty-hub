from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Integer, String, Float
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base

class Cafe(Base):
    __tablename__ = "cafes"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    address: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(String(300), default="")
    drinks: Mapped[list["Drink"]] = relationship(back_populates="cafe", cascade="all, delete-orphan")

class Drink(Base):
    __tablename__ = "drinks"
    id: Mapped[int] = mapped_column(primary_key=True)
    cafe_id: Mapped[int] = mapped_column(ForeignKey("cafes.id"))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(250), default="")
    price: Mapped[float] = mapped_column(Float, nullable=False)
    cafe: Mapped[Cafe] = relationship(back_populates="drinks")

class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    points: Mapped[int] = mapped_column(Integer, default=0)

class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    drink_id: Mapped[int] = mapped_column(ForeignKey("drinks.id"))
    status: Mapped[str] = mapped_column(String(30), default="Принят")
    size: Mapped[str] = mapped_column(String(20), default="Средний")
    milk: Mapped[str] = mapped_column(String(40), default="Обычное")
    syrup: Mapped[str] = mapped_column(String(40), default="Без сиропа")
    pickup_code: Mapped[str] = mapped_column(String(12), nullable=False)
    total: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(300), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="customer", nullable=False)
    cafe_id: Mapped[int | None] = mapped_column(ForeignKey("cafes.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CafeAddon(Base):
    __tablename__ = "cafe_addons"
    id: Mapped[int] = mapped_column(primary_key=True)
    cafe_id: Mapped[int] = mapped_column(ForeignKey("cafes.id"), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(20), nullable=False)  # milk | syrup
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    price: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    active: Mapped[bool] = mapped_column(default=True, nullable=False)
