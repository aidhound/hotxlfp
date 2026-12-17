"""Convert dates and serials in Excel's 1900 date system."""

import datetime
import math
import re

from dateutil.parser import parse as to_date

from .._compat import string_types
from ..formulas import error
from .number import to_number


# Serial-zero baseline for Excel's 1900 date system.
date_1900 = datetime.datetime(1899, 12, 31)
epoch = datetime.datetime(1970, 1, 1)
BARE_CLOCK = re.compile(
    r'(?P<hour>[0-9]{1,2}):[0-9]{1,2}(?::[0-9]{1,2}(?:[.,][0-9]+)?)?(?:\s*(?P<meridiem>AM|PM))?',
    re.IGNORECASE,
)


def epoch_seconds(date):
    return (date - epoch).total_seconds()


def parse_date_components(*values):
    """Coerce date or time components to integers using Excel's floor rule."""
    components = []
    for value in values:
        number = to_number(value)
        if isinstance(number, error.XLError):
            return number
        if not isinstance(number, (int, float)):
            return error.VALUE
        components.append(math.floor(number))
    return components


def parse_date(date):
    if isinstance(date, error.XLError):
        return date
    if isinstance(date, datetime.datetime):
        return date
    if isinstance(date, datetime.date):
        return datetime.datetime(date.year, date.month, date.day)
    date = to_number(date)
    if isinstance(date, error.XLError):
        return date
    if isinstance(date, (int, float)):
        if date < 0:
            return error.NUM
        if date < 1:
            # Represent Excel's January 0 using the preceding real calendar day.
            return date_1900 + datetime.timedelta(days=date)
        if date <= 60:
            return epoch + datetime.timedelta(seconds=(epoch_seconds(date_1900) + date * 86400))
        try:
            return epoch + datetime.timedelta(seconds=(epoch_seconds(date_1900) + (date - 1) * 86400))
        except OverflowError:
            return error.NUM
    if isinstance(date, string_types):
        try:
            return to_date(date)
        except (ValueError, OverflowError):
            pass
    return error.VALUE


def parse_clock_fraction(text):
    """Convert bare clock text to a day fraction, or return None for other text."""
    text = text.strip()
    match = BARE_CLOCK.fullmatch(text)
    if match is None:
        return None
    if match['meridiem'] and not 1 <= int(match['hour']) <= 12:
        return error.VALUE
    try:
        clock = to_date(text, default=date_1900)
    except (ValueError, OverflowError):
        return error.VALUE
    return (clock - date_1900).total_seconds() / 86400


def serialize_date(date):
    """Return a 1900-system serial, reserving 60 for Excel's fictitious date."""
    date = parse_date(date)
    if isinstance(date, error.XLError):
        return date
    if not isinstance(date, datetime.datetime):
        return error.VALUE
    # Keep the clock time as written; converting to UTC could change the date.
    if date.tzinfo is not None:
        date = date.replace(tzinfo=None)
    days = (date - date_1900).total_seconds() / 86400
    # For Lotus 1-2-3 compatibility, Excel treats 1900 as a leap year.
    # Reserve serial 60 for the fictitious February 29, which datetime cannot represent.
    return days + (0 if date < datetime.datetime(1900, 3, 1) else 1)
