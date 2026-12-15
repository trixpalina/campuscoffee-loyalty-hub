import base64, hashlib, hmac, json, os, secrets
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect\nimport httpx
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, func, inspect, text
from sqlalchemy.orm import Session, joinedload
from .database import Base, engine, get_db, SessionLocal
from .models import Cafe, CafeAddon, Customer, Drink, Order, User
from .schemas import CafeOut, OrderCreate, OrderOut, RegisterIn, LoginIn, UserOut, DrinkManageIn, AddonManageIn, AssistantQuestionIn
from .seed import seed_database
from .forecast import build_demand_forecast\nfrom .assistant import generate_business_answer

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
    cafe = db.get(Cafe, user.cafe_id) if user.cafe_id else None
    return UserOut(id=user.id,name=user.name,email=user.email,role=user.role,points=customer.points if customer else 0,cafe_id=user.cafe_id,cafe_name=cafe.name if cafe else None)

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    # Add the staff cafe assignment to databases created by earlier versions.
    if "cafe_id" not in {column["name"] for column in inspect(engine).get_columns("users")}:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE users ADD COLUMN cafe_id INTEGER REFERENCES cafes(id)"))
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
                        cafe_id=int(os.getenv(f"{prefix}_CAFE_ID", "1")),
                    ))
                    db.commit()
                else:
                    existing.role = role
                    existing.cafe_id = int(os.getenv(f"{prefix}_CAFE_ID", "1"))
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
    milk_option = db.scalar(select(CafeAddon).where(CafeAddon.cafe_id == drink.cafe_id, CafeAddon.category == "milk", CafeAddon.name == payload.milk, CafeAddon.active.is_(True)))
    syrup_option = db.scalar(select(CafeAddon).where(CafeAddon.cafe_id == drink.cafe_id, CafeAddon.category == "syrup", CafeAddon.name == payload.syrup, CafeAddon.active.is_(True)))
    if milk_option is None or syrup_option is None:
        raise HTTPException(status_code=422, detail="Выбранное молоко или сироп недоступны в этой кофейне")
    total = round(drink.price*multiplier + milk_option.price + syrup_option.price, 2); earned = int(total//10); customer.points += earned
    order = Order(customer_id=customer.id,drink_id=drink.id,size=payload.size,milk=payload.milk,syrup=payload.syrup,total=total,pickup_code=secrets.token_hex(3).upper())
    db.add(order); db.commit(); db.refresh(order)
    return OrderOut(id=order.id,status=order.status,pickup_code=order.pickup_code,total=order.total,points_earned=earned,message=f"Заказ принят. Начислено {earned} бонусных баллов.")

@app.get("/api/orders/my")
def get_my_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    customer = db.scalar(select(Customer).where(Customer.email == user.email))
    if customer is None:
        return []
    rows = db.execute(
        select(Order, Drink.name, Cafe.name)
        .join(Drink, Order.drink_id == Drink.id)
        .join(Cafe, Drink.cafe_id == Cafe.id)
        .where(Order.customer_id == customer.id)
        .order_by(Order.created_at.desc())
    ).all()
    return [
        {
            "id": order.id,
            "drink_name": drink_name,
            "cafe_name": cafe_name,
            "status": order.status,
            "size": order.size,
            "milk": order.milk,
            "syrup": order.syrup,
            "pickup_code": order.pickup_code,
            "total": order.total,
            "created_at": order.created_at.isoformat() if order.created_at else None,
        }
        for order, drink_name, cafe_name in rows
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
    rows_query = (
        select(Order, Drink.name, Customer.name, Customer.email, Cafe.name)
        .join(Drink, Order.drink_id == Drink.id)
        .join(Cafe, Drink.cafe_id == Cafe.id)
        .join(Customer, Order.customer_id == Customer.id)
        .order_by(Order.created_at.desc())
    )
    if user.cafe_id is not None:
        rows_query = rows_query.where(Drink.cafe_id == user.cafe_id)
    rows = db.execute(rows_query).all()
    return [
        {
            "id": order.id,
            "drink_name": drink_name,
            "customer_name": customer_name,
            "customer_email": customer_email,
            "cafe_name": cafe_name,
            "status": order.status,
            "size": order.size,
            "milk": order.milk,
            "syrup": order.syrup,
            "pickup_code": order.pickup_code,
            "total": order.total,
            "created_at": order.created_at.isoformat() if order.created_at else None,
        }
        for order, drink_name, customer_name, customer_email, cafe_name in rows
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
    drink = db.get(Drink, order.drink_id)
    if user.cafe_id is not None and drink.cafe_id != user.cafe_id:
        raise HTTPException(status_code=403, detail="Заказ относится к другой кофейне")
    order.status = status
    db.commit()
    return {"id": order.id, "status": order.status}



def require_cafe_owner(user: User, db: Session) -> Cafe:
    if user.role not in ["owner", "admin"]:
        raise HTTPException(status_code=403, detail="Управлять меню может только владелец кофейни")
    if user.cafe_id is None:
        raise HTTPException(status_code=400, detail="Для аккаунта не назначена кофейня")
    cafe = db.get(Cafe, user.cafe_id)
    if cafe is None:
        raise HTTPException(status_code=404, detail="Назначенная кофейня не найдена")
    return cafe


@app.get("/api/owner/menu")
def get_owner_menu(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cafe = require_cafe_owner(user, db)
    drinks = db.scalars(select(Drink).where(Drink.cafe_id == cafe.id).order_by(Drink.id)).all()
    return {"cafe_id": cafe.id, "cafe_name": cafe.name, "drinks": [
        {"id": d.id, "name": d.name, "description": d.description, "price": d.price}
        for d in drinks
    ]}


@app.post("/api/owner/menu", status_code=201)
def create_menu_drink(payload: DrinkManageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cafe = require_cafe_owner(user, db)
    drink = Drink(cafe_id=cafe.id, name=payload.name.strip(), description=payload.description.strip(), price=payload.price)
    db.add(drink)
    db.commit()
    db.refresh(drink)
    return {"id": drink.id, "name": drink.name, "description": drink.description, "price": drink.price}


@app.patch("/api/owner/menu/{drink_id}")
def update_menu_drink(drink_id: int, payload: DrinkManageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cafe = require_cafe_owner(user, db)
    drink = db.get(Drink, drink_id)
    if drink is None or drink.cafe_id != cafe.id:
        raise HTTPException(status_code=404, detail="Напиток не найден в меню вашей кофейни")
    drink.name = payload.name.strip()
    drink.description = payload.description.strip()
    drink.price = payload.price
    db.commit()
    return {"id": drink.id, "name": drink.name, "description": drink.description, "price": drink.price}


@app.delete("/api/owner/menu/{drink_id}")
def delete_menu_drink(drink_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cafe = require_cafe_owner(user, db)
    drink = db.get(Drink, drink_id)
    if drink is None or drink.cafe_id != cafe.id:
        raise HTTPException(status_code=404, detail="Напиток не найден в меню вашей кофейни")
    if db.scalar(select(Order.id).where(Order.drink_id == drink.id).limit(1)) is not None:
        raise HTTPException(status_code=409, detail="Нельзя удалить напиток, по которому уже есть заказы. Измените его название или цену.")
    db.delete(drink)
    db.commit()
    return {"deleted": True, "id": drink_id}



@app.get("/api/cafes/{cafe_id}/addons")
def get_cafe_addons(cafe_id: int, db: Session = Depends(get_db)):
    if db.get(Cafe, cafe_id) is None:
        raise HTTPException(status_code=404, detail="Кофейня не найдена")
    rows = db.scalars(select(CafeAddon).where(CafeAddon.cafe_id == cafe_id, CafeAddon.active.is_(True)).order_by(CafeAddon.category, CafeAddon.id)).all()
    return [{"id": a.id, "category": a.category, "name": a.name, "price": a.price} for a in rows]


@app.get("/api/owner/addons")
def get_owner_addons(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cafe = require_cafe_owner(user, db)
    rows = db.scalars(select(CafeAddon).where(CafeAddon.cafe_id == cafe.id).order_by(CafeAddon.category, CafeAddon.id)).all()
    return {"cafe_id": cafe.id, "cafe_name": cafe.name, "addons": [
        {"id": a.id, "category": a.category, "name": a.name, "price": a.price, "active": a.active}
        for a in rows
    ]}


@app.post("/api/owner/addons", status_code=201)
def create_owner_addon(payload: AddonManageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cafe = require_cafe_owner(user, db)
    name = payload.name.strip()
    if db.scalar(select(CafeAddon).where(CafeAddon.cafe_id == cafe.id, CafeAddon.category == payload.category, CafeAddon.name == name)):
        raise HTTPException(status_code=409, detail="Такая опция уже существует")
    addon = CafeAddon(cafe_id=cafe.id, category=payload.category, name=name, price=payload.price, active=True)
    db.add(addon); db.commit(); db.refresh(addon)
    return {"id": addon.id, "category": addon.category, "name": addon.name, "price": addon.price, "active": addon.active}


@app.patch("/api/owner/addons/{addon_id}")
def update_owner_addon(addon_id: int, payload: AddonManageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cafe = require_cafe_owner(user, db)
    addon = db.get(CafeAddon, addon_id)
    if addon is None or addon.cafe_id != cafe.id:
        raise HTTPException(status_code=404, detail="Опция не найдена в вашей кофейне")
    if addon.category != payload.category:
        raise HTTPException(status_code=400, detail="Нельзя менять категорию существующей опции")
    addon.name = payload.name.strip(); addon.price = payload.price
    db.commit()
    return {"id": addon.id, "category": addon.category, "name": addon.name, "price": addon.price, "active": addon.active}


@app.delete("/api/owner/addons/{addon_id}")
def delete_owner_addon(addon_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cafe = require_cafe_owner(user, db)
    addon = db.get(CafeAddon, addon_id)
    if addon is None or addon.cafe_id != cafe.id:
        raise HTTPException(status_code=404, detail="Опция не найдена в вашей кофейне")
    active_count = db.scalar(select(func.count(CafeAddon.id)).where(
        CafeAddon.cafe_id == cafe.id,
        CafeAddon.category == addon.category,
        CafeAddon.active.is_(True),
    )) or 0
    if active_count <= 1:
        raise HTTPException(status_code=409, detail="Нельзя убрать последнюю доступную опцию этой категории")
    addon.active = False
    db.commit()
    return {"deleted": True, "id": addon_id}

@app.get("/api/owner/analytics")
def get_owner_analytics(
    days: int = Query(default=30, ge=7, le=90),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ["owner", "admin"]:
        raise HTTPException(status_code=403, detail="Доступ только для владельца кофейни")
    if user.cafe_id is None:
        raise HTTPException(status_code=400, detail="Для владельца не назначена кофейня")
    cafe = db.get(Cafe, user.cafe_id)
    since = datetime.utcnow() - timedelta(days=days)
    base = select(Order).join(Drink, Order.drink_id == Drink.id).where(Order.created_at >= since, Drink.cafe_id == user.cafe_id)
    orders = db.scalars(base).all()
    total_orders = len(orders)
    revenue = round(sum(float(order.total) for order in orders), 2)
    average_check = round(revenue / total_orders, 2) if total_orders else 0

    drink_rows = db.execute(
        select(Drink.name, func.count(Order.id), func.coalesce(func.sum(Order.total), 0))
        .join(Order, Order.drink_id == Drink.id)
        .where(Order.created_at >= since, Drink.cafe_id == user.cafe_id)
        .group_by(Drink.id, Drink.name)
        .order_by(func.count(Order.id).desc())
    ).all()
    daily_rows = db.execute(
        select(func.date(Order.created_at), func.count(Order.id), func.coalesce(func.sum(Order.total), 0))
        .join(Drink, Order.drink_id == Drink.id)
        .where(Order.created_at >= since, Drink.cafe_id == user.cafe_id)
        .group_by(func.date(Order.created_at))
        .order_by(func.date(Order.created_at))
    ).all()
    hourly_rows = db.execute(
        select(func.extract("hour", Order.created_at), func.count(Order.id))
        .join(Drink, Order.drink_id == Drink.id)
        .where(Order.created_at >= since, Drink.cafe_id == user.cafe_id)
        .group_by(func.extract("hour", Order.created_at))
        .order_by(func.extract("hour", Order.created_at))
    ).all()
    status_rows = db.execute(
        select(Order.status, func.count(Order.id))
        .join(Drink, Order.drink_id == Drink.id)
        .where(Order.created_at >= since, Drink.cafe_id == user.cafe_id)
        .group_by(Order.status)
    ).all()
    return {
        "period_days": days,
        "cafe_id": cafe.id,
        "cafe_name": cafe.name,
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


@app.get("/api/owner/forecast")
def get_owner_forecast(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cafe = require_cafe_owner(user, db)
    since = datetime.utcnow() - timedelta(days=60)
    order_rows = db.scalars(
        select(Order)
        .join(Drink, Order.drink_id == Drink.id)
        .where(Drink.cafe_id == cafe.id, Order.created_at >= since)
    ).all()
    order_dates = [item.created_at.date() for item in order_rows if item.created_at]
    result = build_demand_forecast(order_dates)
    return {"cafe_id": cafe.id, "cafe_name": cafe.name, **result}


@app.post("/api/owner/assistant")
async def ask_owner_assistant(
    payload: AssistantQuestionIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cafe = require_cafe_owner(user, db)
    now = datetime.utcnow()
    current_start = now - timedelta(days=30)
    previous_start = now - timedelta(days=60)

    rows = db.execute(
        select(Order, Drink.name)
        .join(Drink, Order.drink_id == Drink.id)
        .where(Drink.cafe_id == cafe.id, Order.created_at >= previous_start)
    ).all()
    current_rows = [(order, name) for order, name in rows if order.created_at and order.created_at >= current_start]
    previous_rows = [(order, name) for order, name in rows if order.created_at and previous_start <= order.created_at < current_start]

    revenue = round(sum(float(order.total) for order, _ in current_rows), 2)
    previous_revenue = round(sum(float(order.total) for order, _ in previous_rows), 2)
    drink_stats = {}
    hour_stats = {}
    milk_stats = {}
    syrup_stats = {}
    for order, drink_name in current_rows:
        stat = drink_stats.setdefault(drink_name, {"name": drink_name, "orders": 0, "revenue": 0.0})
        stat["orders"] += 1
        stat["revenue"] += float(order.total)
        hour = order.created_at.hour
        hour_stats[hour] = hour_stats.get(hour, 0) + 1
        milk_stats[order.milk] = milk_stats.get(order.milk, 0) + 1
        syrup_stats[order.syrup] = syrup_stats.get(order.syrup, 0) + 1

    top_drinks = sorted(drink_stats.values(), key=lambda item: item["orders"], reverse=True)[:5]
    for item in top_drinks:
        item["revenue"] = round(item["revenue"], 2)
    peak_hours = [hour for hour, _ in sorted(hour_stats.items(), key=lambda item: item[1], reverse=True)[:3]]
    history_dates = [order.created_at.date() for order, _ in rows if order.created_at]
    forecast = build_demand_forecast(history_dates)

    metrics = {
        "cafe_name": cafe.name,
        "period": "последние 30 дней",
        "orders_count": len(current_rows),
        "revenue": revenue,
        "average_check": round(revenue / len(current_rows), 2) if current_rows else 0,
        "previous_revenue": previous_revenue,
        "previous_orders_count": len(previous_rows),
        "popular_drinks": top_drinks,
        "peak_hours": peak_hours,
        "milk_options": sorted(
            [{"name": name, "orders": count} for name, count in milk_stats.items()],
            key=lambda item: item["orders"], reverse=True
        )[:5],
        "syrup_options": sorted(
            [{"name": name, "orders": count} for name, count in syrup_stats.items()],
            key=lambda item: item["orders"], reverse=True
        )[:5],
        "demand_forecast_next_7_days": forecast["forecast"],
        "forecast_method": forecast["method_label"],
        "forecast_is_ml": forecast["model_ready"],
    }

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_MODEL", "gpt-5.4-mini").strip() or "gpt-5.4-mini"
    try:
        result = await generate_business_answer(payload.question.strip(), metrics, api_key or None, model)
    except (RuntimeError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=502, detail="Не удалось получить ответ от AI-провайдера. Проверьте API-ключ и попробуйте ещё раз.") from exc
    return {
        **result,
        "cafe_name": cafe.name,
        "data_period_days": 30,
        "metrics": {
            "orders_count": metrics["orders_count"],
            "revenue": metrics["revenue"],
            "average_check": metrics["average_check"],
        },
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
