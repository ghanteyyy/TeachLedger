from calendar import SATURDAY, SUNDAY
from datetime import timedelta

import nepali_datetime


BS_MIN = nepali_datetime.date.min.to_datetime_date()
BS_MAX = nepali_datetime.date.max.to_datetime_date()


def bs_date(day):
    if BS_MIN <= day <= BS_MAX:
        return nepali_datetime.date.from_datetime_date(day)
    return None


def bs_label(day):
    converted = bs_date(day)
    return f"{converted.day} {converted.strftime('%B %Y')} BS" if converted else ""


def calendar_month(day, system="ad"):
    notice = ""

    if system == "bs" and not bs_date(day):
        notice = f"BS dates are available from {nepali_datetime.MINYEAR} to {nepali_datetime.MAXYEAR} BS. This date is shown in AD."
        system = "ad"

    if system == "bs":
        converted = bs_date(day)
        start = converted.replace(day=1).to_datetime_date()

        if converted.month == 12 and converted.year == nepali_datetime.MAXYEAR:
            end = BS_MAX + timedelta(days=1)
            following = None

        else:
            following_bs = nepali_datetime.date(
                converted.year + (converted.month == 12), converted.month % 12 + 1, 1
            )

            end = following = following_bs.to_datetime_date()

        previous = bs_date(start - timedelta(days=1))
        previous = previous.replace(day=1).to_datetime_date() if previous else None

        heading = converted.strftime("%B %Y") + " BS"
        selected_label = day.strftime("%A, ") + bs_label(day)

        secondary_label = ""

    else:
        start = day.replace(day=1)
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)

        previous = (start - timedelta(days=1)).replace(day=1)
        following = end

        heading = day.strftime("%B %Y AD")

        selected_label = day.strftime("%A, %d %B %Y AD")
        secondary_label = bs_label(day)

    grid_start = start - timedelta(days=(start.weekday() - SUNDAY) % 7)
    grid_end = end + timedelta(days=(SUNDAY - end.weekday()) % 7)
    weeks = []
    cursor = grid_start

    while cursor < grid_end:
        week = []

        for _ in range(7):
            converted = bs_date(cursor) if system == "bs" else None
            number = converted.day if converted else cursor.day

            available = system == "ad" or converted is not None
            label = bs_label(cursor) if system == "bs" else f"{cursor.day} {cursor.strftime('%B %Y')}"

            week.append({
                "date": cursor, "number": number, "label": label, "available": available,
                "in_month": start <= cursor < end, "is_holiday": cursor.weekday() in (SATURDAY, SUNDAY),
            })

            cursor += timedelta(days=1)

        weeks.append(week)

    return {
        "system": system, "calendar_notice": notice, "month_heading": heading,
        "selected_label": selected_label, "secondary_label": secondary_label,
        "start": start, "end": end, "previous_month": previous, "next_month": following, "weeks": weeks,
    }
