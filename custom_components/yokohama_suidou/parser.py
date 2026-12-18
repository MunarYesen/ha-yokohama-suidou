"""Read the pages of the Yokohama Waterworks member site (WEB会員サイト).

There is no API. The readings come from the table on the 料金照会 page, which lists one row per
meter reading: usage period, usage in m³, water charge, sewer charge, total and payment date.
A page that does not read as expected raises `SiteChanged`; nothing is guessed.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser
from typing import Any

RATE_BUTTON = "料金照会"

_JSF_LINK = re.compile(r"jsfcljs\(\s*document\.getElementById\('([^']+)'\)\s*,\s*\{([^}]*)\}")
_JSF_PARAM = re.compile(r"'([^']+)'\s*:\s*'([^']*)'")
_CUSTOMER_NUMBER = re.compile(r"お客様番号\s*(\d{2}-\d{2}-\d{5})")
_DATE = re.compile(r"令和\s*(\d+|元)\s*年\s*(\d+)\s*月\s*(\d+)\s*日")
_REIWA_OFFSET = 2018


class SiteChanged(Exception):
    """A page did not look the way this integration expects."""


@dataclass(frozen=True, slots=True)
class Reading:
    """One meter reading and what it was billed at, in m³ and whole yen."""

    start: date
    end: date
    usage_m3: int
    water_yen: int
    sewer_yen: int
    total_yen: int
    paid_on: date | None = None

    @property
    def days(self) -> int:
        """Return the number of days between the two meter readings."""
        return (self.end - self.start).days

    @property
    def litres_per_day(self) -> float:
        """Return the average daily use over the period."""
        return self.usage_m3 * 1000 / self.days

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible copy for storage."""
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "usage_m3": self.usage_m3,
            "water_yen": self.water_yen,
            "sewer_yen": self.sewer_yen,
            "total_yen": self.total_yen,
            "paid_on": self.paid_on.isoformat() if self.paid_on else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Reading:
        """Rebuild a reading from storage."""
        return cls(
            start=date.fromisoformat(data["start"]),
            end=date.fromisoformat(data["end"]),
            usage_m3=data["usage_m3"],
            water_yen=data["water_yen"],
            sewer_yen=data["sewer_yen"],
            total_yen=data["total_yen"],
            paid_on=date.fromisoformat(data["paid_on"]) if data["paid_on"] else None,
        )


@dataclass(slots=True)
class Form:
    """A form's target and hidden fields."""

    action: str
    fields: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class Link:
    """A link, with the form it submits when it is a JSF command link."""

    text: str
    form: Form | None
    params: dict[str, str]


class Page(HTMLParser):
    """The text, forms, links and tables of one page."""

    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=True)
        self.has_login_form = False
        self.links: list[Link] = []
        self.tables: list[list[list[str]]] = []
        self._forms: dict[str, Form] = {}
        self._form: Form | None = None
        self._text: list[str] = []
        self._title: list[str] = []
        self._in_title = False
        self._skip = 0
        self._link: tuple[list[str], str] | None = None
        self._open_tables: list[list[list[str]]] = []
        self._cell: list[str] | None = None
        self.feed(html)
        self.close()
        self.text = _normalise(" ".join(self._text))
        self.title = _normalise("".join(self._title))

    @property
    def customer_numbers(self) -> list[str]:
        """Return the customer numbers shown, in page order."""
        return list(dict.fromkeys(_CUSTOMER_NUMBER.findall(self.text)))

    @property
    def rate_links(self) -> list[Link]:
        """Return the buttons that open the rate inquiry page."""
        return [link for link in self.links if RATE_BUTTON in link.text]

    @property
    def is_temporary_notice(self) -> bool:
        """Return whether this is a maintenance notice or the site's own error page."""
        return (
            "メンテナンスのお知らせ" in self.title
            or "システムエラー" in self.text
            or "画面の表示に失敗しました" in self.text
        )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value or "" for key, value in attrs}
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "form":
            self._form = Form(values.get("action", ""))
            self._forms[values.get("id") or values.get("name") or ""] = self._form
        elif tag == "input":
            name = values.get("name", "")
            if name in ("loginId", "password"):
                self.has_login_form = True
            if self._form is not None and name and values.get("type", "").lower() == "hidden":
                self._form.fields[name] = values.get("value", "")
        elif tag == "a":
            self._link = ([], values.get("onclick", ""))
        elif tag == "table":
            self._open_tables.append([])
        elif tag == "tr" and self._open_tables:
            self._open_tables[-1].append([])
        elif tag in ("td", "th") and self._open_tables and self._open_tables[-1]:
            self._cell = []

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._in_title:
            self._title.append(data)
            return
        self._text.append(data)
        if self._link is not None:
            self._link[0].append(data)
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag == "form":
            self._form = None
        elif tag == "a" and self._link is not None:
            parts, onclick = self._link
            self._link = None
            form, params = self._form, {}
            if match := _JSF_LINK.search(onclick):
                form = self._forms.get(match.group(1), form)
                params = dict(_JSF_PARAM.findall(match.group(2)))
            self.links.append(Link(_normalise("".join(parts)), form, params))
        elif tag in ("td", "th") and self._cell is not None:
            self._open_tables[-1][-1].append(_normalise("".join(self._cell)))
            self._cell = None
        elif tag == "table" and self._open_tables:
            self.tables.append(self._open_tables.pop())


def parse_readings(page: Page) -> list[Reading]:
    """Return every meter reading on the 料金照会 page, oldest first."""
    for table in page.tables:
        for index, header in enumerate(table):
            columns = _columns(header)
            if columns is not None:
                return _readings(table[index + 1 :], columns, len(header))
    raise SiteChanged("The rate page did not contain the usage table")


def _columns(header: list[str]) -> dict[str, int] | None:
    """Locate the needed columns by their headings, or None if this is another table."""
    flat = [cell.replace(" ", "") for cell in header]
    found: dict[str, int] = {}
    for key, label in {
        "period": "使用期間",
        "usage": "使用水量",
        "sewer": "下水道使用料",
        "total": "合計",
        "paid": "お支払い日",
    }.items():
        matches = [index for index, cell in enumerate(flat) if label in cell]
        if len(matches) != 1:
            return None
        found[key] = matches[0]
    water = [index for index, cell in enumerate(flat) if cell.startswith("水道料金")]
    if len(water) != 1:
        return None
    if "m3" not in flat[found["usage"]]:
        raise SiteChanged("The usage column is no longer in m3")
    return {**found, "water": water[0]}


def _readings(rows: list[list[str]], columns: dict[str, int], width: int) -> list[Reading]:
    readings: dict[date, Reading] = {}
    for row in rows:
        if not any(row):
            continue
        if len(row) != width:
            raise SiteChanged("A row of the usage table had an unexpected shape")
        dates = _dates(row[columns["period"]])
        if len(dates) != 2:
            raise SiteChanged("A usage period did not contain two dates")
        paid = _dates(row[columns["paid"]])
        reading = Reading(
            start=dates[0],
            end=dates[1],
            usage_m3=_number(row[columns["usage"]]),
            water_yen=_number(row[columns["water"]]),
            sewer_yen=_number(row[columns["sewer"]]),
            total_yen=_number(row[columns["total"]]),
            paid_on=paid[0] if paid else None,
        )
        if reading.days <= 0:
            raise SiteChanged("A usage period ended before it started")
        if reading.water_yen + reading.sewer_yen != reading.total_yen:
            raise SiteChanged("Water and sewer charges did not add up to the total")
        if reading.end in readings:
            raise SiteChanged("The same meter reading was listed twice")
        readings[reading.end] = reading
    if not readings:
        raise SiteChanged("The usage table was empty")
    return [readings[end] for end in sorted(readings)]


def _dates(text: str) -> list[date]:
    try:
        return [
            date(_REIWA_OFFSET + (1 if year == "元" else int(year)), int(month), int(day))
            for year, month, day in _DATE.findall(text)
        ]
    except ValueError as err:
        raise SiteChanged("A date was not a real date") from err


def _number(text: str) -> int:
    digits = text.replace(",", "").replace(" ", "")
    if re.fullmatch(r"\d+", digits) is None:
        raise SiteChanged("A usage or charge was not a whole number")
    return int(digits)


def _normalise(text: str) -> str:
    """Collapse whitespace and turn full-width characters into ASCII."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()
