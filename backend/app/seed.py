from sqlalchemy import select
from .database import SessionLocal
from .models import Cafe, Drink, CafeAddon

def seed_database():
    with SessionLocal() as db:
        existing_names = set(db.scalars(select(Cafe.name)).all())
        cafes_to_add = []
        if "Campus Coffee" not in existing_names:
            cafes_to_add.append(
            Cafe(name="Campus Coffee", address="Университетский кампус, корпус 1", description="Кофейня рядом с учебными аудиториями", drinks=[
                Drink(name="Капучино", description="Эспрессо и нежная молочная пена", price=220),
                Drink(name="Латте", description="Мягкий кофейный вкус", price=240),
                Drink(name="Американо", description="Классический чёрный кофе", price=170),
                Drink(name="Матча латте", description="Японский чай матча с молоком", price=260)]))
        if "Study Break" not in existing_names:
            cafes_to_add.append(Cafe(name="Study Break", address="Библиотека, первый этаж", description="Короткий перерыв между парами", drinks=[
                Drink(name="Флэт уайт", description="Двойной эспрессо с молоком", price=250),
                Drink(name="Раф ванильный", description="Сливочный напиток с ванилью", price=280)]))
        if "Tiffany Coffee" not in existing_names:
            cafes_to_add.append(Cafe(name="Tiffany Coffee", address="Бизнес-центр, центральный холл", description="Кофейня для продуктивных встреч и рабочих пауз", drinks=[
                Drink(name="Эспрессо-тоник", description="Освежающий кофе с тоником", price=230),
                Drink(name="Какао", description="Насыщенный какао с молоком", price=210),
                Drink(name="Капучино с фисташкой", description="Капучино с фисташковым сиропом", price=290)]))
        if cafes_to_add:
            db.add_all(cafes_to_add)
            db.commit()

        # Default customizations are created separately for every cafe.
        defaults = {
            "milk": [("Обычное", 0), ("Безлактозное", 20), ("Овсяное", 40), ("Кокосовое", 40)],
            "syrup": [("Без сиропа", 0), ("Ваниль", 30), ("Карамель", 30), ("Фундук", 35)],
        }
        for cafe in db.scalars(select(Cafe)).all():
            for category, options in defaults.items():
                for name, price in options:
                    exists = db.scalar(select(CafeAddon).where(
                        CafeAddon.cafe_id == cafe.id,
                        CafeAddon.category == category,
                        CafeAddon.name == name,
                    ))
                    if exists is None:
                        db.add(CafeAddon(cafe_id=cafe.id, category=category, name=name, price=price))
        db.commit()
