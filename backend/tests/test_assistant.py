from app.assistant import build_demo_answer


def test_demo_answer_uses_real_metrics_and_discloses_no_llm():
    metrics = {
        "orders_count": 12,
        "revenue": 3600,
        "average_check": 300,
        "previous_revenue": 4000,
        "popular_drinks": [{"name": "Капучино", "orders": 8, "revenue": 2400}],
        "peak_hours": [9, 10],
    }
    answer = build_demo_answer("Что происходит с продажами?", metrics)
    assert "не подключена" in answer
    assert "12 заказов" in answer
    assert "3 600 ₽" in answer
    assert "снизилась на 10.0%" in answer
    assert "Капучино" in answer
    assert "9:00" in answer


def test_demo_answer_does_not_invent_previous_period_comparison():
    metrics = {
        "orders_count": 0,
        "revenue": 0,
        "average_check": 0,
        "previous_revenue": 0,
        "popular_drinks": [],
        "peak_hours": [],
    }
    answer = build_demo_answer("Что посоветуешь?", metrics)
    assert "сравнение" in answer.lower()
    assert "недостаточно" in answer.lower()
