"""Nepali calendar (Bikram Sambat) helpers. The database keeps normal dates; months on the
dashboard, and dates in downloads, follow the Nepali calendar."""

from datetime import date

import nepali_datetime

MONTHS_NP = ["बैशाख", "जेठ", "असार", "श्रावण", "भाद्र", "आश्विन", "कार्तिक", "मंसिर", "पौष", "माघ", "फाल्गुन", "चैत्र"]
_DIGITS = str.maketrans("0123456789", "०१२३४५६७८९")


def np_digits(value: object) -> str:
    return str(value).translate(_DIGITS)


def to_bs(day: date) -> nepali_datetime.date:
    return nepali_datetime.date.from_datetime_date(day)


def bs_month_start(day: date, shift: int = 0) -> date:
    """First day (as a normal date) of the Nepali month containing `day`, moved by `shift` months."""
    bs = to_bs(day)
    index = bs.year * 12 + (bs.month - 1) + shift
    return nepali_datetime.date(index // 12, index % 12 + 1, 1).to_datetime_date()


def bs_label(day: date) -> str:
    """'4 पौष 2083' in Nepali digits."""
    bs = to_bs(day)
    return f"{np_digits(bs.day)} {MONTHS_NP[bs.month - 1]} {np_digits(bs.year)}"


def bs_day_label(day: date) -> str:
    """'4 पौष' in Nepali digits."""
    bs = to_bs(day)
    return f"{np_digits(bs.day)} {MONTHS_NP[bs.month - 1]}"


def bs_month_label(day: date) -> str:
    bs = to_bs(day)
    return f"{MONTHS_NP[bs.month - 1]} {np_digits(bs.year)}"


def bs_month_key(day: date) -> str:
    bs = to_bs(day)
    return f"{bs.year}-{bs.month:02d}"


def bs_date_time_label(moment) -> str:
    local = moment
    return f"{bs_label(local.date())}, {np_digits(local.strftime('%H:%M'))}"
