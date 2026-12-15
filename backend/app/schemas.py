from pydantic import BaseModel, ConfigDict, Field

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


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=8, max_length=128)

class LoginIn(BaseModel):
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=8, max_length=128)

class UserOut(BaseModel):
    id: int
    name: str
    email: str
    role: str
    points: int = 0
    cafe_id: int | None = None
    cafe_name: str | None = None


class DrinkManageIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=250)
    price: float = Field(gt=0, le=10000)


class AddonManageIn(BaseModel):
    category: str = Field(pattern="^(milk|syrup)$")
    name: str = Field(min_length=2, max_length=80)
    price: float = Field(ge=0, le=3000)


class AssistantQuestionIn(BaseModel):
    question: str = Field(min_length=3, max_length=700)
