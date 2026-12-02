"""Прайс, расписание и правила бронирования компьютерного клуба."""

from datetime import date, datetime, time, timedelta, timezone


CLUB_TZ = timezone(timedelta(hours=3), "МСК")
HALLS = {"vip": ("VIP-зал", 10), "general": ("общий зал", 20)}
PRICES = {
    "hourly": {"vip": 1200, "general": 800},
    "night": {"vip": 700, "general": 500},
    "day": {"vip": 1700, "general": 1700},
    "morning": {"general": 900},
}
TARIFFS = {
    "hourly": "Почасовой",
    "night": "Ночной пакет",
    "day": "Суточный пакет",
    "morning": "Утренний пакет",
}

KNOWLEDGE = """
Адрес клуба: ул. Варзоны, 7. Клуб работает круглосуточно, кроме 1 сентября.
Время клуба — московское. VIP-зал: 10 компьютеров. Общий зал: 20 компьютеров.
Ночной пакет: с 00:00 до 08:00. Утренний пакет: с 08:00 до 12:00, только общий зал.
Суточный пакет: 24 часа от начала бронирования.
Стоимость доступа указана за один компьютер. Для повторного посетителя скидка
10% на игровое время по его ответу. Пиво — 700 ₽, отдельно от брони.
При записи уточни, есть ли у гостя аккаунт Steam и был ли он в клубе раньше.
Ник, пароль или код Steam не нужны. Наличие игр, характеристики ПК и условия
предоставления клубного аккаунта уточняются в клубе: в базе этих сведений нет.
Отмена возможна не позднее чем за два часа до начала по коду из подтверждения.
""".strip()
KNOWLEDGE += "\n" + "\n".join(
    f"{TARIFFS[tariff]}, {HALLS[hall][0]} — {price} ₽"
    for tariff, halls in PRICES.items()
    for hall, price in halls.items()
)


def calculate_price(hall, tariff, hours, computers, returning):
    """Посчитать стоимость игрового времени целыми рублями."""
    if hall not in HALLS or tariff not in PRICES or hall not in PRICES[tariff]:
        raise ValueError("Этот тариф недоступен для выбранного зала.")
    if type(computers) is not int or not 1 <= computers <= HALLS[hall][1]:
        raise ValueError(f"В этом зале можно выбрать от 1 до {HALLS[hall][1]} ПК.")
    if type(returning) is not bool:
        raise ValueError("Уточните, были ли вы в клубе раньше.")
    if tariff == "hourly" and (type(hours) is not int or not 1 <= hours <= 24):
        raise ValueError("Для почасового тарифа укажите целое число часов от 1 до 24.")
    units = hours if tariff == "hourly" else 1
    subtotal = PRICES[tariff][hall] * computers * units
    discount = subtotal // 10 if returning else 0
    return {"subtotal": subtotal, "discount": discount, "total": subtotal - discount}


def make_booking(hall, tariff, hours, computers, returning, has_steam, day, start_time):
    """Проверить параметры и рассчитать интервал, цену и детали заявки."""
    quote = calculate_price(hall, tariff, hours, computers, returning)
    if type(has_steam) is not bool:
        raise ValueError("Уточните, есть ли у вас аккаунт Steam.")
    try:
        start = datetime.combine(date.fromisoformat(day), time.fromisoformat(start_time), CLUB_TZ)
    except (ValueError, TypeError):
        raise ValueError("Укажите дату и время по Москве.") from None
    if start <= datetime.now(CLUB_TZ) or start.second or start.microsecond:
        raise ValueError("Выберите будущее время с точностью до минуты по Москве.")
    if tariff == "night" and start.time() != time(0):
        raise ValueError("Ночной пакет начинается в 00:00. Укажите дату его начала.")
    if tariff == "morning" and start.time() != time(8):
        raise ValueError("Утренний пакет начинается в 08:00.")
    duration = hours if tariff == "hourly" else {"night": 8, "day": 24, "morning": 4}[tariff]
    end = start + timedelta(hours=duration)
    for year in {start.year, end.year}:
        closed = datetime(year, 9, 1, tzinfo=CLUB_TZ)
        if start < closed + timedelta(days=1) and closed < end:
            raise ValueError("Клуб закрыт 1 сентября. Выберите другой интервал.")
    return {
        "hall": hall, "tariff": tariff, "computers": computers, "returning": returning,
        "has_steam": has_steam, "start_at": start.isoformat(), "end_at": end.isoformat(),
        **quote,
    }


def booking_summary(booking):
    start = datetime.fromisoformat(booking["start_at"])
    end = datetime.fromisoformat(booking["end_at"])
    hall = HALLS[booking["hall"]][0]
    discount = f" Скидка — {booking['discount']} ₽." if booking["discount"] else ""
    return (
        f"{hall[0].upper() + hall[1:]}, {TARIFFS[booking['tariff']].lower()}, "
        f"{booking['computers']} ПК. {start:%d.%m.%Y %H:%M} — {end:%d.%m.%Y %H:%M} МСК. "
        f"Итого **{booking['total']} ₽**.{discount}"
    )
