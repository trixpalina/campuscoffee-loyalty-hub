# CampusCoffee & Loyalty Hub

Платформа для предзаказа напитков и единой программы лояльности небольших кофеен рядом с кампусом.

## Возможности MVP
- каталог кофеен и меню;
- предзаказ с настройкой объёма, молока и сиропа;
- статусы заказа: Принят → Готовится → Готов;
- бонусный баланс: 1 балл за каждые 10 ₽;
- Swagger API, PostgreSQL, Docker Compose и тесты backend.

## Стек
**Backend:** Python 3.12, FastAPI, SQLAlchemy, PostgreSQL.  
**Frontend:** React, TypeScript, Vite.  
**Инфраструктура:** Docker Compose.

## Запуск
1. Установите Docker Desktop.
2. Скопируйте `.env.example` в `.env`.
3. В корне проекта выполните `docker compose up --build`.
4. Откройте http://localhost:5173. Документация API: http://localhost:8000/docs.

## Структура
- `backend/app` — API, модели и бизнес-логика.
- `backend/tests` — тесты.
- `frontend` — интерфейс клиента.
- `docker-compose.yml` — запуск сервисов.

Проект учебный: онлайн-оплата не подключена, код выдачи показывается после оформления заказа.
