from sqlalchemy import select
from .database import SessionLocal
from .models import Cafe, Drink

def seed_database():
    with SessionLocal() as db:
        if db.scalar(select(Cafe.id).limit(1)):
            return
        db.add_all([
            Cafe(name="Campus Coffee", address="Университетский кампус, корпус 1", description="Кофейня рядом с учебными аудиториями", drinks=[
                Drink(name="Капучино", description="Эспрессо и нежная молочная пена", price=220),
                Drink(name="Латте", description="Мягкий кофейный вкус", price=240),
                Drink(name="Американо", description="Классический чёрный кофе", price=170),
                Drink(name="Матча латте", description="Японский чай матча с молоком", price=260)]),
            Cafe(name="Study Break", address="Библиотека, первый этаж", description="Короткий перерыв между парами", drinks=[
                Drink(name="Флэт уайт", description="Двойной эспрессо с молоком", price=250),
                Drink(name="Раф ванильный", description="Сливочный напиток с ванилью", price=280)])
        ])
        db.commit()
