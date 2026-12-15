import json
import httpx


def build_demo_answer(question: str, metrics: dict) -> str:
    orders = metrics["orders_count"]
    revenue = metrics["revenue"]
    average = metrics["average_check"]
    previous = metrics["previous_revenue"]
    top = metrics["popular_drinks"]
    peak = metrics["peak_hours"]
    change = None if previous == 0 else round((revenue - previous) / previous * 100, 1)

    lines = [
        "Сейчас AI-модель не подключена: показываю вывод по фактическим показателям кофейни.",
        "",
        f"За последние 30 дней: {orders} заказов, выручка {revenue:,.0f} ₽, средний чек {average:,.0f} ₽.".replace(",", " "),
    ]
    if change is None:
        lines.append("Сравнение с предыдущими 30 днями пока недоступно: в прошлом периоде не было выручки.")
    else:
        direction = "выросла" if change > 0 else "снизилась" if change < 0 else "не изменилась"
        lines.append(f"Выручка {direction} на {abs(change)}% относительно предыдущих 30 дней.")
    if top:
        lines.append(f"Самый популярный напиток — {top[0]['name']} ({top[0]['orders']} заказов).")
    if peak:
        hours = ", ".join(f"{hour}:00" for hour in peak)
        lines.append(f"Наибольшая нагрузка наблюдалась в часы: {hours}.")
    if orders < 10:
        lines.append("Рекомендация: пока рано делать устойчивые выводы. Накопите больше заказов и сравнивайте показатели по неделям.")
    elif change is not None and change < -10:
        lines.append("Рекомендация: проверьте динамику заказов по дням и популярность напитков; протестируйте короткую акцию на лидирующую позицию.")
    elif average and top:
        lines.append(f"Рекомендация: проверьте возможность дополнительной продажи к напитку «{top[0]['name']}» и измерьте изменение среднего чека.")
    lines.extend(["", "Это описательная аналитика, а не доказательство причин изменения показателей."])
    return "\n".join(lines)


async def generate_business_answer(question: str, metrics: dict, api_key: str | None, model: str) -> dict:
    if not api_key:
        return {"answer": build_demo_answer(question, metrics), "mode": "demo", "model": None}

    instructions = (
        "Ты — аналитический бизнес-помощник небольшой кофейни CampusCoffee. "
        "Отвечай по-русски, конкретно и понятно владельцу. Используй только факты из JSON с метриками. "
        "Не выдумывай цифры, причины, остатки ингредиентов или результаты экспериментов. "
        "Если данных недостаточно, прямо скажи об этом. Разделяй наблюдение и гипотезу. "
        "Предлагай 1–3 практических следующих шага. Не раскрывай персональные данные и не предлагай "
        "изменять базу, цены или меню автоматически. Денежные суммы указывай в рублях."
    )
    payload = {
        "model": model,
        "store": False,
        "instructions": instructions,
        "input": "Фактические агрегированные показатели одной кофейни (JSON):\n"
                 + json.dumps(metrics, ensure_ascii=False)
                 + "\n\nВопрос владельца:\n" + question,
        "max_output_tokens": 650,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=40.0) as client:
        response = await client.post("https://api.openai.com/v1/responses", headers=headers, json=payload)
    if response.status_code >= 400:
        raise RuntimeError(f"OpenAI API вернул ошибку {response.status_code}")
    body = response.json()
    parts = []
    for item in body.get("output", []):
        if item.get("type") == "message":
            for content in item.get("content", []):
                if content.get("type") == "output_text" and content.get("text"):
                    parts.append(content["text"])
    answer = "\n".join(parts).strip()
    if not answer:
        raise RuntimeError("Модель не вернула текстовый ответ")
    return {"answer": answer, "mode": "ai", "model": model}
