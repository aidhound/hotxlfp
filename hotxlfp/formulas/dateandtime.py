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
import math
from ..helper.number import to_number


def parse_date_components(*values):
    components = []
    for value in values:
        number = utils.parse_number(value)
        if isinstance(number, error.XLError):
            return number
        if isinstance(number, complex):
            return error.VALUE
        components.append(math.floor(number))
    return components


@utils.propagate_errors()
def make_date(year, month, day):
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
    return utils.parse_date(int(utils.serialize_date(first)) + day - 1)


@dispatcher.register_for('DATE')
def DATE(year, month, day):
    return utils.map_arrays(make_date, year, month, day)


@utils.propagate_errors()
def make_time(hour, minute, second):
    components = parse_date_components(hour, minute, second)
    if isinstance(components, error.XLError):
        return components
    if any(not -32768 <= component <= 32767 for component in components):
        return error.NUM
    hour, minute, second = components
    seconds = (hour * 60 + minute) * 60 + second
    if seconds < 0:
        return error.NUM
    return utils.date_1900 + datetime.timedelta(seconds=seconds % 86400)


@dispatcher.register_for('TIME')
def TIME(hour, minute, second):
    return utils.map_arrays(make_time, hour, minute, second)


def map_date(value, function):
    """Apply a function to parsed dates while preserving shape and cell errors."""
    if isinstance(value, (list, tuple)):
        return type(value)(map_date(item, function) for item in value)
    date = utils.parse_date(value)
    if isinstance(date, error.XLError):
        return date
    return function(date)


@dispatcher.register_for('DATEVALUE')
def DATEVALUE(date):
    return map_date(date, lambda value: utils.serialize_date(value.date()))


@dispatcher.register_for('TIMEVALUE')
def TIMEVALUE(time):
    return map_date(time, lambda value: utils.serialize_date(
        datetime.datetime.combine(utils.date_1900, value.time())))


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


@utils.propagate_errors()
def days_between(end_date, start_date):
    days = []
    for value in (end_date, start_date):
        value = to_number(0 if value is None else value)
        if not isinstance(value, (int, float)):
            value = utils.serialize_date(value)
        if isinstance(value, error.XLError):
            return value
        # Serials must be before January 1, 10000, including fractional times.
        if not 0 <= value < 2958466:
            return error.NUM
        days.append(int(value))
    return days[0] - days[1]


@dispatcher.register_for('DAYS')
def DAYS(end_date, start_date):
    return utils.map_arrays(days_between, end_date, start_date)


@dispatcher.register_for('NOW')
def NOW():
    return datetime.datetime.now()


@utils.propagate_errors()
def date_difference(start_date, end_date, unit):
    start_date = utils.parse_date(start_date)
    if isinstance(start_date, error.XLError):
        return start_date
    end_date = utils.parse_date(end_date)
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
            return int(utils.serialize_date(end_date) - utils.serialize_date(start_date))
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
            return int(utils.serialize_date(end_date) - utils.serialize_date(anniversary))
    return error.NUM


@dispatcher.register_for('DATEDIF')
def DATEDIF(start_date, end_date, unit):
    return utils.map_arrays(date_difference, start_date, end_date, unit)


@utils.propagate_errors()
def shift_months(start_date, month):
    if isinstance(start_date, bool) or isinstance(month, bool):
        return error.VALUE
    start_date = utils.parse_date(0 if start_date is None else start_date)
    if isinstance(start_date, error.XLError):
        return start_date
    zero_day = start_date.date() == utils.date_1900.date()
    month = utils.parse_number(0 if month is None else month)
    if isinstance(month, error.XLError):
        return month
    if isinstance(month, complex):
        return error.VALUE
    month = int(month)
    if zero_day:
        if month < 0:
            return error.NUM
        if month == 0:
            return utils.date_1900
    year = start_date.year + (month // 12)
    month = start_date.month + (month % 12)
    if month > 12:
        month -= 12
        year += 1
    elif month < 1:
        month += 12
        year -= 1
    if year > 9999 or year < 1900:
        return error.NUM
    last_day = calendar.monthrange(year, month)[1]
    day = min(start_date.day, last_day)
    return datetime.datetime(year, month, day)


@dispatcher.register_for('EDATE')
def EDATE(start_date, month):
    return utils.map_arrays(shift_months, start_date, month)


@utils.propagate_errors()
def weekday_number(date, return_type):
    date = utils.parse_date(date)
    if isinstance(date, error.XLError):
        return date
    weekday = date.weekday()
    if return_type == 3:
        # Day of the week, with numbers 0 (Monday) through 6 (Sunday) (3)
        return weekday
    if return_type == 2:
        # Day of the week, with numbers 1 (Monday) through 7 (Sunday) (4)
        return weekday + 1
    if return_type == 1:
        # # Day of the week, with numbers 1 (Sunday) through 7 (Saturday)
        if weekday == 6:
            return 1
        return weekday + 2
    return error.NUM


@dispatcher.register_for('WEEKDAY')
def WEEKDAY(date, return_type=1):
    return utils.map_arrays(weekday_number, date, return_type)
