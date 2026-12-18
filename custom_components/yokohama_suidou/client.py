"""Sign in to the member site and fetch the meter readings."""

from __future__ import annotations

from urllib.parse import urljoin, urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout

from .parser import Page, Reading, SiteChanged, parse_readings

BASE_URL = "https://www.web-suidou.city.yokohama.lg.jp"
_LOGIN_PAGE = "/WaterReception/index.xhtml"
_LOGIN_ACTION = "/WaterRate/inquiry/mypage.xhtml"
_CONFIRM_BUTTON = "確認"
_HEADERS = {"User-Agent": "HomeAssistant ha-yokohama-suidou", "Accept-Language": "ja"}
_TIMEOUT = ClientTimeout(total=30)


class SiteUnavailable(Exception):
    """The site could not be reached, or is down for maintenance."""


class LoginRejected(Exception):
    """The site refused the login ID and password."""


class SuidouClient:
    """One visit to the member site. The session must not be shared: it holds the cookies."""

    def __init__(
        self, session: ClientSession, login_id: str, password: str, base_url: str = BASE_URL
    ) -> None:
        self._session = session
        self._login_id = login_id
        self._password = password
        self._base_url = base_url

    async def async_sign_in(self) -> Page:
        """Sign in once and return the member page."""
        self._session.cookie_jar.clear()
        await self._async_open_login_form()
        page = await self._async_page(
            "POST", _LOGIN_ACTION, {"loginId": self._login_id, "password": self._password}
        )
        if page.has_login_form:
            raise LoginRejected("The login ID or password was not accepted")
        if not page.customer_numbers or not page.rate_links:
            raise SiteChanged("The member page did not look as expected")
        return page

    async def _async_open_login_form(self) -> None:
        """Start the site's session, and make sure it is ready for a login.

        Hours before planned maintenance the site already puts a notice in front of the login
        form, with a 確認 button to carry on. The password is only sent once the form appears.
        """
        page = await self._async_page("GET", _LOGIN_PAGE, allow_notice=True)
        if page.is_temporary_notice:
            link = next((link for link in page.links if link.text == _CONFIRM_BUTTON), None)
            if link is None or link.form is None or not link.params:
                raise SiteUnavailable("maintenance")
            page = await self._async_page(
                "POST", link.form.action or _LOGIN_PAGE, {**link.form.fields, **link.params}
            )
        if not page.has_login_form:
            raise SiteChanged("The login form was not shown")

    async def async_readings(self, customer_number: str) -> list[Reading]:
        """Return every reading the site lists for one customer number, oldest first."""
        page = await self.async_sign_in()
        numbers, links = page.customer_numbers, page.rate_links
        if customer_number not in numbers:
            raise SiteChanged("The customer number is no longer on this login")
        if len(numbers) != len(links):
            raise SiteChanged("The rate buttons could not be matched to customer numbers")
        link = links[numbers.index(customer_number)]
        if link.form is None or not link.params:
            raise SiteChanged("The rate button could not be followed")
        rate_page = await self._async_page(
            "POST", link.form.action or _LOGIN_ACTION, {**link.form.fields, **link.params}
        )
        if customer_number not in rate_page.customer_numbers:
            raise SiteChanged("The rate page was not for the expected customer number")
        return parse_readings(rate_page)

    async def _async_page(
        self,
        method: str,
        path: str,
        data: dict[str, str] | None = None,
        *,
        allow_notice: bool = False,
    ) -> Page:
        url = urljoin(self._base_url + _LOGIN_ACTION, path)
        if urlsplit(url)[:2] != urlsplit(self._base_url)[:2]:
            raise SiteChanged("A form pointed at another site")
        try:
            async with self._session.request(
                method, url, data=data, headers=_HEADERS, timeout=_TIMEOUT
            ) as response:
                status = response.status
                html = await response.text(encoding="utf-8", errors="replace")
        except (ClientError, TimeoutError) as err:
            # Only the error type: aiohttp messages can contain the session URL.
            raise SiteUnavailable(type(err).__name__) from None
        if status == 429 or status >= 500:
            raise SiteUnavailable(f"HTTP {status}")
        if status >= 400:
            raise SiteChanged(f"HTTP {status}")
        page = Page(html)
        if page.is_temporary_notice and not allow_notice:
            raise SiteUnavailable("maintenance or error page")
        return page
