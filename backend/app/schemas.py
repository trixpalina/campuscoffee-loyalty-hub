from pydantic import BaseModel, ConfigDict, Field, EmailStr

class DrinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str
    price: float

class CafeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    address: str
    description: str
    drinks: list[DrinkOut]

class OrderCreate(BaseModel):
    customer_name: str = Field(min_length=2, max_length=120)
    customer_email: str = Field(min_length=5, max_length=180)
    drink_id: int
    size: str = "Средний"
    milk: str = "Обычное"
    syrup: str = "Без сиропа"

class OrderOut(BaseModel):
    id: int
    status: str
    pickup_code: str
    total: float
    points_earned: int
    message: str
