# -*- coding: utf-8 -*-
"""
inspired by:
https://github.com/sutoiku/formula.js/blob/master/lib/date-time.js
"""
from . import dispatcher
from . import error
from . import utils
import datetime
import calendar
from ..helper.date import date_1900, parse_date, parse_date_components, serialize_date
from ..helper.number import to_number


@dispatcher.register_for('DATE')
@utils.elementwise
@utils.propagate_errors()
def DATE(year, month, day):
    components = parse_date_components(year, month, day)
    if isinstance(components, error.XLError):
        return components
    year, month, day = components
    if not 0 <= year <= 9999:
        return error.NUM
    if year < 1900:
        year += 1900
    year_offset, month_index = divmod(month - 1, 12)
    year += year_offset
    if not 1900 <= year <= 9999:
        return error.NUM
    first = datetime.datetime(year, month_index + 1, 1)
    # Apply the day offset in serial days, including Excel's 1900 leap-year gap.
    return parse_date(int(serialize_date(first)) + day - 1)


@dispatcher.register_for('TIME')
@utils.elementwise
@utils.propagate_errors()
def TIME(hour, minute, second):
    components = parse_date_components(hour, minute, second)
    if isinstance(components, error.XLError):
        return components
    if any(not -32768 <= component <= 32767 for component in components):
        return error.NUM
    hour, minute, second = components
    seconds = (hour * 60 + minute) * 60 + second
    if seconds < 0:
        return error.NUM
    return date_1900 + datetime.timedelta(seconds=seconds % 86400)


def map_date(value, function):
    """Apply a function to parsed dates while preserving shape and cell errors."""
    if isinstance(value, (list, tuple)):
        return type(value)(map_date(item, function) for item in value)
    date = parse_date(value)
    if isinstance(date, error.XLError):
        return date
    return function(date)


@dispatcher.register_for('DATEVALUE')
def DATEVALUE(date):
    return map_date(date, lambda value: serialize_date(value.date()))


@dispatcher.register_for('TIMEVALUE')
def TIMEVALUE(time):
    def time_fraction(value):
        seconds = (value.hour * 60 + value.minute) * 60 + value.second
        # Round half a millisecond up, and wrap to zero if we reach midnight.
        milliseconds = seconds * 1000 + (value.microsecond + 500) // 1000
        return (milliseconds % 86_400_000) / 86_400_000

    return map_date(time, time_fraction)


def date_part(value, part):
    return map_date(value, lambda date: getattr(date, part))


@dispatcher.register_for('YEAR')
def YEAR(serial_number):
    return date_part(serial_number, 'year')


@dispatcher.register_for('MONTH')
def MONTH(serial_number):
    return date_part(serial_number, 'month')


@dispatcher.register_for('DAY')
def DAY(serial_number):
    return date_part(serial_number, 'day')


@dispatcher.register_for('HOUR')
def HOUR(serial_number):
    return date_part(serial_number, 'hour')


@dispatcher.register_for('MINUTE')
def MINUTE(serial_number):
    return date_part(serial_number, 'minute')


@dispatcher.register_for('SECOND')
def SECOND(serial_number):
    return date_part(serial_number, 'second')


@dispatcher.register_for('TODAY')
def TODAY():
    today = datetime.date.today()
    return datetime.datetime(today.year, today.month, today.day)


@dispatcher.register_for('DAYS')
@utils.elementwise
@utils.propagate_errors()
def DAYS(end_date, start_date):
    days = []
    for value in (end_date, start_date):
        value = to_number(0 if value is None else value)
        if not isinstance(value, (int, float)):
            value = serialize_date(value)
        if isinstance(value, error.XLError):
            return value
        # Serials must be before January 1, 10000, including fractional times.
        if not 0 <= value < 2958466:
            return error.NUM
        days.append(int(value))
    return days[0] - days[1]


@dispatcher.register_for('NOW')
def NOW():
    return datetime.datetime.now()


@dispatcher.register_for('DATEDIF')
@utils.elementwise
@utils.propagate_errors()
def DATEDIF(start_date, end_date, unit):
    start_date = parse_date(start_date)
    if isinstance(start_date, error.XLError):
        return start_date
    end_date = parse_date(end_date)
    if isinstance(end_date, error.XLError):
        return end_date
    # DATEDIF compares calendar days, discarding each operand's time first.
    start_date = start_date.date()
    end_date = end_date.date()
    if type(unit) != str:
        return error.NUM
    unit = unit.lower()
    if unit not in ('y', 'm', 'd', 'md', 'ym', 'yd'):
        return error.NUM
    if start_date == end_date:
        return 0
    if start_date < end_date:
        if unit == 'y':
            return end_date.year - start_date.year - (1 if (end_date.month < start_date.month or (end_date.month == start_date.month and end_date.day < start_date.day)) else 0)
        if unit == 'm':
            return (end_date.year - start_date.year) * 12 + end_date.month - start_date.month - (1 if end_date.day < start_date.day else 0)
        if unit == 'd':
            return int(serialize_date(end_date) - serialize_date(start_date))
        if unit == 'md':
            start_day = start_date.day
            end_day = end_date.day
            if end_day >= start_day:
                return end_day - start_day
            else:
                prev_month = end_date.month - 1
                prev_month_days = 30 if prev_month in {4, 6, 9, 11} else 31 if prev_month != 2 else 29 if calendar.isleap(end_date.year) else 28
                return prev_month_days - start_day + end_day
        if unit == 'ym':
            start_month = start_date.month
            end_month = end_date.month
            year_diff = end_date.year - start_date.year
            month_diff = (year_diff * 12 + end_month - start_month)
            if end_date.day < start_date.day:
                month_diff -= 1
            return int(month_diff % 12)
        if unit == 'yd':
            if (end_date.month, end_date.day) < (start_date.month, start_date.day):
                year = end_date.year - 1
                # Excel clamps a prior-year Feb 29 anniversary to Feb 28.
                day = min(start_date.day, calendar.monthrange(year, start_date.month)[1])
                anniversary = datetime.datetime(year, start_date.month, day)
            else:
                # In the end year, Feb 29 instead rolls forward to March 1.
                anniversary = datetime.datetime(end_date.year, start_date.month, 1)
                anniversary += datetime.timedelta(days=start_date.day - 1)
            return int(serialize_date(end_date) - serialize_date(anniversary))
    return error.NUM


def shift_months(start_date, month, *, end_of_month=False):
    if isinstance(start_date, bool) or isinstance(month, bool):
        return error.VALUE
    start_date = parse_date(0 if start_date is None else start_date)
    if isinstance(start_date, error.XLError):
        return start_date
    zero_day = start_date.date() == date_1900.date()
    month = utils.parse_number(0 if month is None else month)
    if isinstance(month, error.XLError):
        return month
    if isinstance(month, complex):
        return error.VALUE
    month = int(month)
    if zero_day:
        if month < 0:
            return error.NUM
        if end_of_month:
            # Serial zero belongs to January for EOMONTH, even though its
            # Python placeholder is in December.
            month += 1
        elif month == 0:
            return date_1900
    year_offset, month_index = divmod(start_date.month - 1 + month, 12)
    year = start_date.year + year_offset
    if year > 9999 or year < 1900:
        return error.NUM
    month = month_index + 1
    last_day = calendar.monthrange(year, month)[1]
    day = last_day if end_of_month else min(start_date.day, last_day)
    return datetime.datetime(year, month, day)


@dispatcher.register_for('EDATE')
@utils.elementwise
@utils.propagate_errors()
def EDATE(start_date, month):
    return shift_months(start_date, month)


@dispatcher.register_for('EOMONTH')
@utils.elementwise
@utils.propagate_errors()
def EOMONTH(start_date, months):
    """Return the last day of the month at the given offset."""
    return shift_months(start_date, months, end_of_month=True)


@dispatcher.register_for('WEEKDAY')
@utils.elementwise
@utils.propagate_errors()
def WEEKDAY(date, return_type=1):
    date = parse_date(date)
    if isinstance(date, error.XLError):
        return date
    weekday = date.weekday()
    if return_type == 3:
        return weekday  # Monday is already zero in Python.
    if return_type == 1:
        start_day = 6  # Sunday
    elif return_type == 2:
        start_day = 0  # Monday
    elif isinstance(return_type, (int, float)) and return_type in range(11, 18):
        start_day = int(return_type) - 11  # 11 starts on Monday, 17 on Sunday.
    else:
        return error.NUM
    return (weekday - start_day) % 7 + 1
