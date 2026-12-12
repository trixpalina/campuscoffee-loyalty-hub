import secrets
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from .database import Base, engine, get_db
from .models import Cafe, Customer, Drink, Order
from .schemas import CafeOut, OrderCreate, OrderOut
from .seed import seed_database

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_database()
    yield

app = FastAPI(title="CampusCoffee API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/api/cafes", response_model=list[CafeOut])
def get_cafes(db: Session = Depends(get_db)):
    return db.scalars(select(Cafe).options(joinedload(Cafe.drinks))).unique().all()

@app.post("/api/orders", response_model=OrderOut)
def create_order(payload: OrderCreate, db: Session = Depends(get_db)):
    drink = db.get(Drink, payload.drink_id)
    if not drink:
        raise HTTPException(status_code=404, detail="Напиток не найден")
    customer = db.scalar(select(Customer).where(Customer.email == payload.customer_email))
    if not customer:
        customer = Customer(name=payload.customer_name, email=payload.customer_email, points=0)
        db.add(customer)
        db.flush()
    multiplier = {"Маленький": 0.85, "Средний": 1, "Большой": 1.2}.get(payload.size, 1)
    total = round(drink.price * multiplier, 2)
    earned = int(total // 10)
    customer.points += earned
    order = Order(customer_id=customer.id, drink_id=drink.id, size=payload.size, milk=payload.milk,
                  syrup=payload.syrup, total=total, pickup_code=secrets.token_hex(3).upper())
    db.add(order)
    db.commit()
    db.refresh(order)
    return OrderOut(id=order.id, status=order.status, pickup_code=order.pickup_code,
                    total=order.total, points_earned=earned, message=f"Заказ принят. Начислено {earned} бонусных баллов.")

@app.get("/api/orders/{order_id}")
def get_order(order_id: int, db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    return {"id": order.id, "status": order.status, "pickup_code": order.pickup_code, "total": order.total}

@app.patch("/api/orders/{order_id}/status")
def update_order_status(order_id: int, status: str, db: Session = Depends(get_db)):
    if status not in ["Принят", "Готовится", "Готов"]:
        raise HTTPException(status_code=400, detail="Недопустимый статус")
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    order.status = status
    db.commit()
    return {"id": order.id, "status": order.status}

@app.get("/api/customers/{email}/loyalty")
def get_loyalty(email: str, db: Session = Depends(get_db)):
    customer = db.scalar(select(Customer).where(Customer.email == email))
    points = customer.points if customer else 0
    return {"email": email, "points": points, "free_coffees": points // 600, "progress": points % 600}

@app.websocket("/ws/orders")
async def orders_socket(websocket: WebSocket):
    await websocket.accept()
    try:
        await websocket.send_json({"type": "connected", "message": "Live-канал заказов подключён"})
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
