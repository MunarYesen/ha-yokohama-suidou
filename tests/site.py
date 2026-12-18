"""A stand-in for the member site, with the real page structure and made-up customer details."""

from typing import Any

from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

BASE = "https://www.web-suidou.city.yokohama.lg.jp"
LOGIN_PAGE = f"{BASE}/WaterReception/index.xhtml"
MEMBER_PAGE = f"{BASE}/WaterRate/inquiry/mypage.xhtml"
NUMBER = "12-34-56789"
OTHER_NUMBER = "98-76-54321"
LOGIN = {"login_id": "example", "password": "correct"}

NEWEST = ("令和8年9月7日 ～ 令和8年11月10日", "24", "3,300", "2,200", "5,500", "")
MIDDLE = ("令和8年7月8日 ～ 令和8年9月7日", "27", "3,700", "2,500", "6,200", "令和8年10月20日")
OLDEST = ("令和8年6月10日 ～ 令和8年7月8日", "11", "1,500", "900", "2,400", "令和8年8月21日")
ROWS = [NEWEST, MIDDLE, OLDEST]

LOGIN_FORM = """<title>WEB受付TOP</title><form id="login" method="post">
<input type="text" name="loginId"><input type="password" name="password"></form>"""
MAINTENANCE = "<title>横浜市水道局　メンテナンスのお知らせ</title><p>ご利用できません</p>"

NOTICE_PAGE = f"{BASE}/WaterReception/common/ysd03903.xhtml"
ADVANCE_NOTICE = """<title>横浜市水道局　メンテナンスのお知らせ</title>
<form id="j_idt12" method="post" action="/WaterReception/common/ysd03903.xhtml">
<input type="hidden" name="j_idt13" value="init"><p><a href="#" onclick="mojarra.jsfcljs(
document.getElementById('j_idt12'),{'j_idt15':'j_idt15'},'');return false">確認</a></p>
<input type="hidden" name="javax.faces.ViewState" value="notice"></form>"""


def member_page(numbers: list[str]) -> str:
    """Return the member page, with one 料金照会 button per customer number."""
    blocks = "".join(
        f"""<div>お客様番号 <b>{number}</b></div><a href="#" onclick="jsfcljs(
        document.getElementById('menu'),{{'rate{index}':'rate{index}'}},'');return false">
        <span>料金照会</span></a>"""
        for index, number in enumerate(numbers)
    )
    return f"""<title>マイページ</title><form id="menu" method="post"
    action="/WaterRate/inquiry/mypage.xhtml"><input type="hidden" name="menu" value="menu">
    <input type="hidden" name="javax.faces.ViewState" value="state">{blocks}</form>"""


def rate_page(number: str = NUMBER, rows: list[tuple[str, ...]] | None = None) -> str:
    """Return the 料金照会 page."""
    body = "".join(
        f"<tr><td>{index}</td>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
        for index, row in enumerate(ROWS if rows is None else rows, start=1)
    )
    return f"""<title>WEB料金照会</title><p>お客様番号 {number}</p>
    <table class="table-myrate"><caption>使用料金一覧</caption><tbody><tr><th></th>
    <th>使用期間<br>(前回検針日～今回検針日)</th>
    <th><span>使用水量</span><br> (m<i class="rubi">3</i>)</th>
    <th><span>水道料金（円）</span><br>(税込)</th><th><span>下水道使用料</span><br>（円）(税込)</th>
    <th><span>合計（円）</span><br>(税込)</th><th>お支払い日</th></tr>{body}</tbody></table>"""


class FakeSite:
    """Answer requests the way the site does, counting sign-ins."""

    def __init__(self) -> None:
        self.numbers = [NUMBER]
        self.rows = list(ROWS)
        self.maintenance = False
        self.advance_notice = False
        self.status = 200
        self.sign_ins = 0

    def answer(self, method: str, path: str, data: dict[str, Any] | None) -> str:
        if self.maintenance:
            return MAINTENANCE
        if method == "GET":
            return ADVANCE_NOTICE if self.advance_notice else LOGIN_FORM
        assert data is not None
        if path == "/WaterReception/common/ysd03903.xhtml":
            assert data == {
                "j_idt13": "init",
                "j_idt15": "j_idt15",
                "javax.faces.ViewState": "notice",
            }
            return LOGIN_FORM
        if "loginId" in data:
            self.sign_ins += 1
            return member_page(self.numbers) if data["password"] == "correct" else LOGIN_FORM
        assert data["javax.faces.ViewState"] == "state"
        for index, number in enumerate(self.numbers):
            if f"rate{index}" in data:
                return rate_page(number, self.rows)
        raise AssertionError("unknown request")

    async def mock(self, method: str, url: Any, data: Any) -> AiohttpClientMockResponse:
        return AiohttpClientMockResponse(
            method, url, status=self.status, text=self.answer(method.upper(), url.path, data)
        )
