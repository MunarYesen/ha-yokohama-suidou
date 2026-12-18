"""Reading the rate page, and refusing anything unexpected."""

from datetime import date

import pytest

from custom_components.yokohama_suidou.parser import Page, Reading, SiteChanged, parse_readings

from .site import MAINTENANCE, MIDDLE, NEWEST, ROWS, member_page, rate_page


def test_reads_every_row_oldest_first() -> None:
    readings = parse_readings(Page(rate_page()))
    assert [(r.end, r.usage_m3, r.total_yen) for r in readings] == [
        (date(2026, 7, 8), 11, 2400),
        (date(2026, 9, 7), 27, 6200),
        (date(2026, 11, 10), 24, 5500),
    ]
    assert readings[-1] == Reading(date(2026, 9, 7), date(2026, 11, 10), 24, 3300, 2200, 5500, None)
    assert readings[-1].days == 64
    assert readings[-1].litres_per_day == 375
    assert readings[0].paid_on == date(2026, 8, 21)


def test_readings_survive_storage() -> None:
    for reading in parse_readings(Page(rate_page())):
        assert Reading.from_dict(reading.as_dict()) == reading


@pytest.mark.parametrize(
    "row",
    [
        (NEWEST[0], "-", *NEWEST[2:]),
        (NEWEST[0], "24", "3,301", *NEWEST[3:]),
        ("令和8年11月10日", *NEWEST[1:]),
        ("令和8年11月10日 ～ 令和8年9月7日", *NEWEST[1:]),
        ("令和8年9月7日 ～ 令和8年13月4日", *NEWEST[1:]),
        NEWEST[:-1],
        MIDDLE,
    ],
    ids=["no usage", "bad sum", "one date", "backwards", "not a date", "short row", "duplicate"],
)
def test_refuses_rows_it_does_not_understand(row: tuple[str, ...]) -> None:
    with pytest.raises(SiteChanged):
        parse_readings(Page(rate_page(rows=[row, MIDDLE])))


@pytest.mark.parametrize(
    "html",
    [
        "<p>nothing here</p>",
        rate_page(rows=[]),
        rate_page().replace('(m<i class="rubi">3</i>)', "(L)"),
        rate_page().replace("使用水量", "数量"),
    ],
    ids=["no table", "no rows", "other unit", "renamed column"],
)
def test_refuses_pages_it_does_not_understand(html: str) -> None:
    with pytest.raises(SiteChanged):
        parse_readings(Page(html))


def test_member_page_links_and_numbers() -> None:
    page = Page(member_page(["12-34-56789", "98-76-54321"]))
    assert page.customer_numbers == ["12-34-56789", "98-76-54321"]
    assert [link.params for link in page.rate_links] == [{"rate0": "rate0"}, {"rate1": "rate1"}]
    assert page.rate_links[0].form is not None
    assert page.rate_links[0].form.fields == {"menu": "menu", "javax.faces.ViewState": "state"}


def test_maintenance_notice_is_temporary() -> None:
    assert Page(MAINTENANCE).is_temporary_notice
    assert not Page(rate_page(rows=ROWS)).is_temporary_notice
