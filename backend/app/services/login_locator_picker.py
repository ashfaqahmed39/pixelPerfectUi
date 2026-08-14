from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse, urlunparse
from uuid import uuid4
import asyncio

from fastapi import HTTPException
from playwright.async_api import async_playwright


FIELDS = ("username_css", "password_css", "submit_css", "post_login_css")
REQUIRED_FIELDS = ("username_css", "password_css", "submit_css")
SESSION_TTL = timedelta(minutes=15)
LABELS = {
    "username_css": "username/email input",
    "password_css": "password input",
    "submit_css": "submit button",
    "post_login_css": "post-login element",
}

SELECTOR_AT_POINT_SCRIPT = r"""
({ x, y }) => {
  const cssEscape = window.CSS && window.CSS.escape
    ? window.CSS.escape.bind(window.CSS)
    : (value) => String(value).replace(/[^a-zA-Z0-9_-]/g, '\\$&');
  const selector = (el) => {
    if (!el) return '';
    if (el.id) return `#${cssEscape(el.id)}`;
    const attrs = ['name', 'data-testid', 'data-test', 'aria-label', 'placeholder', 'autocomplete', 'type'];
    for (const attr of attrs) {
      const value = el.getAttribute(attr);
      if (value) return `${el.tagName.toLowerCase()}[${attr}=${JSON.stringify(value)}]`;
    }
    const cls = Array.from(el.classList || []).filter(Boolean).slice(0, 2).map(cssEscape).join('.');
    if (cls) return `${el.tagName.toLowerCase()}.${cls}`;
    const parent = el.parentElement;
    if (!parent) return el.tagName.toLowerCase();
    const siblings = Array.from(parent.children).filter((child) => child.tagName === el.tagName);
    return `${el.tagName.toLowerCase()}:nth-of-type(${siblings.indexOf(el) + 1})`;
  };
  return selector(document.elementFromPoint(x, y));
}
"""


@dataclass
class LoginLocatorSession:
    owner_id: str
    playwright: object
    browser: object
    context: object
    page: object
    expires_at: datetime
    username: str = ""
    password: str = ""
    submit_wait_done: bool = False
    locators: dict[str, str] = field(default_factory=dict)


_sessions: dict[str, LoginLocatorSession] = {}


def _browser_url(target_url: str) -> str:
    parsed = urlparse(target_url)
    if parsed.hostname not in {"localhost", "127.0.0.1", "0.0.0.0"} or not Path("/.dockerenv").exists():
        return target_url
    netloc = "host.docker.internal"
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"
    return urlunparse(parsed._replace(netloc=netloc))


def _current_step(session: LoginLocatorSession) -> str:
    for field_name in REQUIRED_FIELDS:
        if not session.locators.get(field_name):
            return field_name
    if not session.submit_wait_done:
        return "submit_css"
    if not session.locators.get("post_login_css"):
        return "post_login_css"
    return "complete"


def _can_complete(session: LoginLocatorSession) -> bool:
    return session.submit_wait_done and all(session.locators.get(name) for name in REQUIRED_FIELDS)


async def _close_session(session: LoginLocatorSession) -> None:
    with suppress(Exception):
        await session.context.close()
    with suppress(Exception):
        await session.browser.close()
    with suppress(Exception):
        await session.playwright.stop()


async def _expire_session(session_id: str) -> None:
    while True:
        session = _sessions.get(session_id)
        if not session:
            return
        remaining = (session.expires_at - datetime.now(timezone.utc)).total_seconds()
        if remaining > 0:
            await asyncio.sleep(remaining)
            continue
        _sessions.pop(session_id, None)
        await _close_session(session)
        return


async def _get_session(session_id: str, owner_id: str) -> LoginLocatorSession:
    session = _sessions.get(session_id)
    if not session or session.owner_id != owner_id:
        raise HTTPException(status_code=404, detail="Locator picker session was not found or already completed")
    if session.expires_at <= datetime.now(timezone.utc):
        _sessions.pop(session_id, None)
        await _close_session(session)
        raise HTTPException(status_code=410, detail="Locator picker session expired")
    session.expires_at = datetime.now(timezone.utc) + SESSION_TTL
    return session


async def start_login_locator_picker(target_url: str, owner_id: str, username: str = "", password: str = "") -> dict:
    playwright = browser = context = None
    try:
        playwright = await async_playwright().start()
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(ignore_https_errors=True, viewport={"width": 1366, "height": 768})
        page = await context.new_page()
        response = await page.goto(_browser_url(target_url), wait_until="domcontentloaded", timeout=30_000)
        if response and response.status >= 400:
            raise HTTPException(status_code=422, detail=f"Target URL returned HTTP {response.status}")
        with suppress(Exception):
            await page.wait_for_load_state("networkidle", timeout=20_000)
        await page.wait_for_timeout(500)
        session_id = str(uuid4())
        _sessions[session_id] = LoginLocatorSession(
            owner_id=owner_id,
            playwright=playwright,
            browser=browser,
            context=context,
            page=page,
            expires_at=datetime.now(timezone.utc) + SESSION_TTL,
            username=username,
            password=password,
        )
        asyncio.create_task(_expire_session(session_id))
        return {"session_id": session_id, "step": "username_css", "can_complete": False}
    except HTTPException:
        if context:
            with suppress(Exception):
                await context.close()
        if browser:
            with suppress(Exception):
                await browser.close()
        if playwright:
            with suppress(Exception):
                await playwright.stop()
        raise
    except Exception as exc:
        if context:
            with suppress(Exception):
                await context.close()
        if browser:
            with suppress(Exception):
                await browser.close()
        if playwright:
            with suppress(Exception):
                await playwright.stop()
        raise HTTPException(status_code=422, detail=f"Could not open locator picker: {exc}") from exc


async def login_locator_screenshot(session_id: str, owner_id: str) -> bytes:
    session = await _get_session(session_id, owner_id)
    return await session.page.screenshot(type="png", full_page=False)


async def update_login_locator_values(session_id: str, owner_id: str, username: str | None, password: str | None) -> dict:
    session = await _get_session(session_id, owner_id)
    if username is not None:
        session.username = username
        if session.locators.get("username_css"):
            with suppress(Exception):
                await session.page.fill(session.locators["username_css"], username, timeout=10_000)
    if password is not None:
        session.password = password
        if session.locators.get("password_css"):
            with suppress(Exception):
                await session.page.fill(session.locators["password_css"], password, timeout=10_000)
    step = _current_step(session)
    return {"step": step, "selector": "", "locators": dict(session.locators), "can_complete": _can_complete(session), "complete": step == "complete"}


async def click_login_locator_picker(
    session_id: str,
    owner_id: str,
    x: float,
    y: float,
    image_width: float,
    image_height: float,
    field_name: str | None,
    username: str | None,
    password: str | None,
) -> dict:
    session = await _get_session(session_id, owner_id)
    if username is not None:
        session.username = username
    if password is not None:
        session.password = password
    step = field_name or _current_step(session)
    if step not in FIELDS:
        raise HTTPException(status_code=422, detail="Unsupported locator field")
    if step == "post_login_css" and not _can_complete(session):
        raise HTTPException(status_code=422, detail="Submit login before selecting the optional post-login locator")

    viewport = session.page.viewport_size or {"width": 1366, "height": 768}
    page_x = x * float(viewport["width"]) / image_width
    page_y = y * float(viewport["height"]) / image_height
    try:
        selector = str(await session.page.evaluate(SELECTOR_AT_POINT_SCRIPT, {"x": page_x, "y": page_y}) or "")
        if not selector:
            raise HTTPException(status_code=422, detail=f"No element found for {LABELS[step]} at that position")
        session.locators[step] = selector
        if step == "username_css" and session.username:
            await session.page.fill(selector, session.username, timeout=10_000)
        elif step == "password_css" and session.password:
            await session.page.fill(selector, session.password, timeout=10_000)
        elif step == "submit_css":
            before_url = session.page.url
            await session.page.mouse.click(page_x, page_y)
            with suppress(Exception):
                await session.page.wait_for_url(lambda url: url != before_url, timeout=8_000)
            with suppress(Exception):
                await session.page.wait_for_load_state("domcontentloaded", timeout=8_000)
            with suppress(Exception):
                await session.page.wait_for_load_state("networkidle", timeout=20_000)
            session.submit_wait_done = True
            await session.page.wait_for_timeout(500)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not capture {LABELS[step]}: {exc}") from exc

    next_step = _current_step(session)
    return {"step": next_step, "selector": selector, "locators": dict(session.locators), "can_complete": _can_complete(session), "complete": next_step == "complete"}


async def complete_login_locator_picker(session_id: str, owner_id: str, overrides: dict[str, str]) -> dict[str, str]:
    session = await _get_session(session_id, owner_id)
    locators = {key: overrides.get(key) or session.locators.get(key, "") for key in FIELDS}
    missing = [key for key in REQUIRED_FIELDS if not locators[key]]
    if not session.submit_wait_done:
        missing.append("submit_login")
    if missing:
        raise HTTPException(status_code=422, detail=f"Complete required locator selections: {', '.join(missing)}")
    _sessions.pop(session_id, None)
    await _close_session(session)
    return locators


async def close_login_locator_picker(session_id: str, owner_id: str) -> None:
    session = _sessions.get(session_id)
    if not session or session.owner_id != owner_id:
        return
    _sessions.pop(session_id, None)
    await _close_session(session)
