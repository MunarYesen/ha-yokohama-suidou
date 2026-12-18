"""The client against a real local web server, so cookies and form posts are genuine."""

import pytest
from aiohttp import ClientSession, CookieJar, web

from custom_components.yokohama_suidou.client import (
    LoginRejected,
    SiteUnavailable,
    SuidouClient,
)
from custom_components.yokohama_suidou.parser import SiteChanged

from .site import NUMBER, OTHER_NUMBER, FakeSite


@pytest.fixture
async def visit(socket_enabled, aiohttp_server):
    """Return a fake site and a function that makes clients for it."""
    fake = FakeSite()
    sessions = []

    async def handler(request: web.Request) -> web.Response:
        if request.method == "POST":
            assert request.cookies.get("JSESSIONID") == "abc"
        data = dict(await request.post()) if request.method == "POST" else None
        response = web.Response(
            status=fake.status,
            text=fake.answer(request.method, request.path, data),
            content_type="text/html",
        )
        response.set_cookie("JSESSIONID", "abc", httponly=True, path="/")
        return response

    app = web.Application()
    app.router.add_route("*", "/{path:.*}", handler)
    server = await aiohttp_server(app)

    def client(password: str = "correct") -> SuidouClient:
        session = ClientSession(cookie_jar=CookieJar(unsafe=True))
        sessions.append(session)
        return SuidouClient(session, "example", password, str(server.make_url("")).rstrip("/"))

    yield fake, client
    for session in sessions:
        await session.close()


async def test_signs_in_and_reads(visit) -> None:
    fake, client = visit
    assert [r.usage_m3 for r in await client().async_readings(NUMBER)] == [11, 27, 24]
    assert fake.sign_ins == 1


async def test_follows_the_button_of_the_right_account(visit) -> None:
    fake, client = visit
    fake.numbers = [OTHER_NUMBER, NUMBER]
    assert len(await client().async_readings(NUMBER)) == 3


async def test_wrong_password_is_tried_once(visit) -> None:
    fake, client = visit
    with pytest.raises(LoginRejected):
        await client("wrong").async_readings(NUMBER)
    assert fake.sign_ins == 1


async def test_password_is_not_sent_during_maintenance(visit) -> None:
    fake, client = visit
    fake.maintenance = True
    with pytest.raises(SiteUnavailable):
        await client().async_readings(NUMBER)
    assert fake.sign_ins == 0


async def test_confirms_an_advance_maintenance_notice(visit) -> None:
    fake, client = visit
    fake.advance_notice = True
    assert len(await client().async_readings(NUMBER)) == 3
    assert fake.sign_ins == 1


async def test_password_is_not_sent_without_a_login_form(visit) -> None:
    fake, client = visit
    real = fake.answer
    fake.answer = lambda method, path, data: (
        "<p>new page</p>" if method == "GET" else real(method, path, data)
    )
    with pytest.raises(SiteChanged):
        await client().async_readings(NUMBER)
    assert fake.sign_ins == 0


@pytest.mark.parametrize(
    ("status", "error"), [(503, SiteUnavailable), (429, SiteUnavailable), (404, SiteChanged)]
)
async def test_http_errors(visit, status: int, error: type[Exception]) -> None:
    fake, client = visit
    fake.status = status
    with pytest.raises(error):
        await client().async_readings(NUMBER)


async def test_missing_account_is_refused(visit) -> None:
    _, client = visit
    with pytest.raises(SiteChanged):
        await client().async_readings(OTHER_NUMBER)
