from datetime import date, timedelta
from collections import defaultdict
from statistics import mean

import numpy as np
from sklearn.ensemble import RandomForestRegressor


def _features(values: list[int], day: date, index: int) -> list[float]:
    recent7 = values[max(0, index - 7):index]
    recent28 = values[max(0, index - 28):index]
    return [
        day.weekday(),
        day.day,
        day.month,
        values[index - 1] if index >= 1 else 0,
        values[index - 7] if index >= 7 else 0,
        mean(recent7) if recent7 else 0,
        mean(recent28) if recent28 else 0,
        int(day.weekday() >= 5),
    ]


def build_demand_forecast(order_dates: list[date], today: date | None = None) -> dict:
    """Forecast daily order volume using only this cafe's real order history."""
    today = today or date.today()
    counts = defaultdict(int)
    for order_day in order_dates:
        counts[order_day] += 1

    start = today - timedelta(days=59)
    days = [start + timedelta(days=i) for i in range(60)]
    values = [counts[day] for day in days]
    total_orders = sum(values)
    distinct_order_days = sum(value > 0 for value in values)

    forecast_dates = [today + timedelta(days=i) for i in range(1, 8)]
    enough_history = len(days) >= 35 and total_orders >= 20 and distinct_order_days >= 10

    if enough_history:
        x, y = [], []
        for index in range(7, len(values)):
            x.append(_features(values, days[index], index))
            y.append(values[index])
        x_array, y_array = np.asarray(x), np.asarray(y, dtype=float)

        # Time-ordered holdout: last seven historical days are never used for fitting.
        split = max(7, len(y_array) - 7)
        evaluation_model = RandomForestRegressor(
            n_estimators=120, max_depth=5, min_samples_leaf=2, random_state=42
        )
        evaluation_model.fit(x_array[:split], y_array[:split])
        predictions = evaluation_model.predict(x_array[split:])
        mae = round(float(np.mean(np.abs(predictions - y_array[split:]))), 2)

        model = RandomForestRegressor(
            n_estimators=120, max_depth=5, min_samples_leaf=2, random_state=42
        )
        model.fit(x_array, y_array)
        rolling = values[:]
        output = []
        for day in forecast_dates:
            index = len(rolling)
            estimate = max(0, int(round(float(model.predict(
                np.asarray([_features(rolling, day, index)])
            )[0]))))
            output.append({"date": day.isoformat(), "orders": estimate})
            rolling.append(estimate)

        return {
            "model_ready": True,
            "method": "RandomForestRegressor",
            "method_label": "Random Forest",
            "message": "Модель обучена на истории заказов этой кофейни. Точность оценена на последних 7 днях, не участвовавших в обучении.",
            "history_days": len(days),
            "orders_in_history": total_orders,
            "active_days": distinct_order_days,
            "mae": mae,
            "forecast": output,
        }

    # Honest fallback until enough observations exist to train and validate ML.
    weekday_values = defaultdict(list)
    for day, value in zip(days, values):
        weekday_values[day.weekday()].append(value)
    output = []
    for day in forecast_dates:
        samples = weekday_values[day.weekday()]
        estimate = int(round(mean(samples))) if samples else 0
        output.append({"date": day.isoformat(), "orders": estimate})
    return {
        "model_ready": False,
        "method": "weekday_average",
        "method_label": "Среднее по дням недели",
        "message": "Пока недостаточно истории для надёжного ML-прогноза. Показан ориентир по среднему числу заказов в соответствующий день недели. Для обучения модели нужно накопить не менее 35 дней истории и 20 заказов.",
        "history_days": len(days),
        "orders_in_history": total_orders,
        "active_days": distinct_order_days,
        "mae": None,
        "forecast": output,
    }
