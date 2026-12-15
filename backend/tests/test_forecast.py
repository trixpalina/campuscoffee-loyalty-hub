from datetime import date, timedelta

from app.forecast import build_demand_forecast


def test_forecast_uses_weekday_average_with_insufficient_history():
    today = date(2026, 12, 15)
    result = build_demand_forecast([today - timedelta(days=2)], today=today)
    assert result["model_ready"] is False
    assert result["method"] == "weekday_average"
    assert len(result["forecast"]) == 7


def test_forecast_trains_random_forest_with_sufficient_history():
    today = date(2026, 12, 15)
    history = []
    for offset in range(60):
        day = today - timedelta(days=59 - offset)
        # Repeatable example data for the unit test, not production seed data.
        history.extend([day] * (3 + day.weekday() % 4))
    result = build_demand_forecast(history, today=today)
    assert result["model_ready"] is True
    assert result["method"] == "RandomForestRegressor"
    assert result["mae"] is not None
    assert len(result["forecast"]) == 7
    assert all(item["orders"] >= 0 for item in result["forecast"])
