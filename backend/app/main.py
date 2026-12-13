import base64, hashlib, hmac, json, os, secrets
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, func
from sqlalchemy.orm import Session, joinedload
from .database import Base, engine, get_db, SessionLocal
from .models import Cafe, Customer, Drink, Order, User
from .schemas import CafeOut, OrderCreate, OrderOut, RegisterIn, LoginIn, UserOut
from .seed import seed_database

SECRET_KEY = os.getenv("SECRET_KEY", "local-development-secret-change-before-deployment")
TOKEN_TTL_HOURS = 12
bearer_scheme = HTTPBearer(auto_error=False)

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 310_000)
    return "pbkdf2_sha256$310000$" + _b64(salt) + "$" + _b64(digest)

def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_text, digest_text = stored.split("$")
        if algorithm != "pbkdf2_sha256": return False
        salt = base64.urlsafe_b64decode(salt_text + "=" * (-len(salt_text) % 4))
        expected = base64.urlsafe_b64decode(digest_text + "=" * (-len(digest_text) % 4))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

def create_token(user: User) -> str:
    header = _b64(json.dumps({"alg":"HS256","typ":"JWT"}, separators=(",",":")).encode())
    payload = _b64(json.dumps({"sub":str(user.id),"role":user.role,"exp":int((datetime.utcnow()+timedelta(hours=TOKEN_TTL_HOURS)).timestamp())}, separators=(",",":")).encode())
    signing_input = (header + "." + payload).encode("ascii")
    signature = hmac.new(SECRET_KEY.encode(), signing_input, hashlib.sha256).digest()
    return header + "." + payload + "." + _b64(signature)

def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme), db: Session = Depends(get_db)) -> User:
    unauthorized = HTTPException(status_code=401, detail="Войдите в аккаунт, чтобы продолжить", headers={"WWW-Authenticate":"Bearer"})
    if credentials is None: raise unauthorized
    try:
        header, payload, signature = credentials.credentials.split(".")
        signing_input = (header + "." + payload).encode("ascii")
        expected = hmac.new(SECRET_KEY.encode(), signing_input, hashlib.sha256).digest()
        supplied = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        if not hmac.compare_digest(expected, supplied): raise unauthorized
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if int(data["exp"]) < int(datetime.utcnow().timestamp()): raise unauthorized
        user = db.get(User, int(data["sub"]))
        if user is None: raise unauthorized
        return user
    except HTTPException: raise
    except Exception: raise unauthorized

def user_response(user: User, db: Session) -> UserOut:
    customer = db.scalar(select(Customer).where(Customer.email == user.email))
    return UserOut(id=user.id,name=user.name,email=user.email,role=user.role,points=customer.points if customer else 0)

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_database()
    # Локальная учётная запись бариста создаётся только при заданных переменных окружения.
    for role, prefix, default_name in [
        ("barista", "BARISTA", "Бариста"),
        ("owner", "OWNER", "Владелец кофейни"),
    ]:
        account_email = os.getenv(f"{prefix}_EMAIL", "").strip().lower()
        account_password = os.getenv(f"{prefix}_PASSWORD", "")
        if account_email and account_password:
            with SessionLocal() as db:
                existing = db.scalar(select(User).where(User.email == account_email))
                if existing is None:
                    db.add(User(
                        name=os.getenv(f"{prefix}_NAME", default_name),
                        email=account_email,
                        password_hash=hash_password(account_password),
                        role=role,
                    ))
                    db.commit()
                elif existing.role != role:
                    existing.role = role
                    db.commit()
    yield

app = FastAPI(title="CampusCoffee API", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.get("/health")
def health(): return {"status":"ok"}

@app.post("/api/auth/register", status_code=201)
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.rsplit("@",1)[-1]: raise HTTPException(status_code=422,detail="Укажи корректный email")
    if db.scalar(select(User).where(User.email == email)): raise HTTPException(status_code=409,detail="Аккаунт с таким email уже существует")
    user = User(name=payload.name.strip(),email=email,password_hash=hash_password(payload.password),role="customer")
    db.add(user)
    if db.scalar(select(Customer).where(Customer.email == email)) is None: db.add(Customer(name=payload.name.strip(),email=email,points=0))
    db.commit(); db.refresh(user)
    return {"access_token":create_token(user),"token_type":"bearer","user":user_response(user,db).model_dump()}

@app.post("/api/auth/login")
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if user is None or not verify_password(payload.password,user.password_hash): raise HTTPException(status_code=401,detail="Неверный email или пароль")
    return {"access_token":create_token(user),"token_type":"bearer","user":user_response(user,db).model_dump()}

@app.get("/api/auth/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)): return user_response(user,db)

@app.get("/api/cafes", response_model=list[CafeOut])
def get_cafes(db: Session = Depends(get_db)): return db.scalars(select(Cafe).options(joinedload(Cafe.drinks))).unique().all()

@app.post("/api/orders", response_model=OrderOut)
def create_order(payload: OrderCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    drink = db.get(Drink,payload.drink_id)
    if not drink: raise HTTPException(status_code=404,detail="Напиток не найден")
    customer = db.scalar(select(Customer).where(Customer.email == user.email))
    if not customer:
        customer = Customer(name=user.name,email=user.email,points=0); db.add(customer); db.flush()
    multiplier = {"Маленький":0.85,"Средний":1,"Большой":1.2}.get(payload.size,1)
    total = round(drink.price*multiplier,2); earned = int(total//10); customer.points += earned
    order = Order(customer_id=customer.id,drink_id=drink.id,size=payload.size,milk=payload.milk,syrup=payload.syrup,total=total,pickup_code=secrets.token_hex(3).upper())
    db.add(order); db.commit(); db.refresh(order)
    return OrderOut(id=order.id,status=order.status,pickup_code=order.pickup_code,total=order.total,points_earned=earned,message=f"Заказ принят. Начислено {earned} бонусных баллов.")

@app.get("/api/orders/my")
def get_my_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    customer = db.scalar(select(Customer).where(Customer.email == user.email))
    if customer is None:
        return []
    rows = db.execute(
        select(Order, Drink.name)
        .join(Drink, Order.drink_id == Drink.id)
        .where(Order.customer_id == customer.id)
        .order_by(Order.created_at.desc())
    ).all()
    return [
        {
            "id": order.id,
            "drink_name": drink_name,
            "status": order.status,
            "size": order.size,
            "milk": order.milk,
            "syrup": order.syrup,
            "pickup_code": order.pickup_code,
            "total": order.total,
            "created_at": order.created_at.isoformat() if order.created_at else None,
        }
        for order, drink_name in rows
    ]

@app.get("/api/orders/{order_id}")
def get_order(order_id: int, db: Session = Depends(get_db)):
    order=db.get(Order,order_id)
    if not order: raise HTTPException(status_code=404,detail="Заказ не найден")
    return {"id":order.id,"status":order.status,"pickup_code":order.pickup_code,"total":order.total}

@app.get("/api/barista/orders")
def get_barista_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in ["barista", "admin"]:
        raise HTTPException(status_code=403, detail="Доступ только для сотрудников кофейни")
    rows = db.execute(
        select(Order, Drink.name, Customer.name, Customer.email)
        .join(Drink, Order.drink_id == Drink.id)
        .join(Customer, Order.customer_id == Customer.id)
        .order_by(Order.created_at.desc())
    ).all()
    return [
        {
            "id": order.id,
            "drink_name": drink_name,
            "customer_name": customer_name,
            "customer_email": customer_email,
            "status": order.status,
            "size": order.size,
            "milk": order.milk,
            "syrup": order.syrup,
            "pickup_code": order.pickup_code,
            "total": order.total,
            "created_at": order.created_at.isoformat() if order.created_at else None,
        }
        for order, drink_name, customer_name, customer_email in rows
    ]

@app.patch("/api/orders/{order_id}/status")
def update_order_status(order_id: int, status: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in ["barista", "admin"]:
        raise HTTPException(status_code=403, detail="Изменять статусы может только сотрудник кофейни")
    if status not in ["Принят", "Готовится", "Готов"]:
        raise HTTPException(status_code=400, detail="Недопустимый статус")
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    order.status = status
    db.commit()
    return {"id": order.id, "status": order.status}

@app.get("/api/owner/analytics")
def get_owner_analytics(
    days: int = Query(default=30, ge=7, le=90),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ["owner", "admin"]:
        raise HTTPException(status_code=403, detail="Доступ только для владельца кофейни")
    since = datetime.utcnow() - timedelta(days=days)
    base = select(Order).where(Order.created_at >= since)
    orders = db.scalars(base).all()
    total_orders = len(orders)
    revenue = round(sum(float(order.total) for order in orders), 2)
    average_check = round(revenue / total_orders, 2) if total_orders else 0

    drink_rows = db.execute(
        select(Drink.name, func.count(Order.id), func.coalesce(func.sum(Order.total), 0))
        .join(Order, Order.drink_id == Drink.id)
        .where(Order.created_at >= since)
        .group_by(Drink.id, Drink.name)
        .order_by(func.count(Order.id).desc())
    ).all()
    daily_rows = db.execute(
        select(func.date(Order.created_at), func.count(Order.id), func.coalesce(func.sum(Order.total), 0))
        .where(Order.created_at >= since)
        .group_by(func.date(Order.created_at))
        .order_by(func.date(Order.created_at))
    ).all()
    hourly_rows = db.execute(
        select(func.extract("hour", Order.created_at), func.count(Order.id))
        .where(Order.created_at >= since)
        .group_by(func.extract("hour", Order.created_at))
        .order_by(func.extract("hour", Order.created_at))
    ).all()
    status_rows = db.execute(
        select(Order.status, func.count(Order.id))
        .where(Order.created_at >= since)
        .group_by(Order.status)
    ).all()
    return {
        "period_days": days,
        "orders_count": total_orders,
        "revenue": revenue,
        "average_check": average_check,
        "popular_drinks": [
            {"name": name, "orders": count, "revenue": round(float(amount), 2)}
            for name, count, amount in drink_rows
        ],
        "daily": [
            {"date": str(day), "orders": count, "revenue": round(float(amount), 2)}
            for day, count, amount in daily_rows
        ],
        "hourly": [
            {"hour": int(hour), "orders": count}
            for hour, count in hourly_rows
        ],
        "statuses": [{"status": status, "orders": count} for status, count in status_rows],
    }


@app.get("/api/customers/{email}/loyalty")
def get_loyalty(email: str,db: Session=Depends(get_db)):
    customer=db.scalar(select(Customer).where(Customer.email==email.lower())); points=customer.points if customer else 0
    return {"email":email,"points":points,"free_coffees":points//600,"progress":points%600}

@app.websocket("/ws/orders")
async def orders_socket(websocket: WebSocket):
    await websocket.accept()
    try:
        await websocket.send_json({"type":"connected","message":"Live-канал заказов подключён"})
        while True: await websocket.receive_text()
    except WebSocketDisconnect: pass
