"""Persistent Chrome runtime and Google sign-in primitives."""

import asyncio
import re
import shutil
import tempfile
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Optional
from urllib.parse import urlsplit

from playwright.async_api import BrowserContext, Page, Playwright, async_playwright

from app.config import Settings, get_settings
from app.services.google_profile_storage import GoogleProfileStorage
from app.services.google_url_security import validate_public_target_url


class GoogleActionRequired(RuntimeError):
    """The browser is safe to continue manually but automation cannot proceed."""


class GoogleSessionInvalid(RuntimeError):
    """The target did not accept the persisted authenticated session."""


class GoogleRuntimeConfigurationError(RuntimeError):
    """Google profile persistence or browser runtime is not configured."""


def normalize_origin(value: str) -> str:
    parsed = urlsplit(str(value))
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    if scheme not in {"http", "https"} or not host:
        raise ValueError("A valid HTTP(S) target URL is required")
    port = parsed.port
    default_port = (scheme == "http" and port == 80) or (
        scheme == "https" and port == 443
    )
    authority = host if not port or default_port else f"{host}:{port}"
    return f"{scheme}://{authority}"


def safe_url(value: str) -> str:
    """Return a UI-safe URL without credentials, query parameters, or fragments."""
    try:
        parsed = urlsplit(value)
        return f"{normalize_origin(value)}{parsed.path or '/'}"
    except (TypeError, ValueError):
        return ""


def is_google_credential_origin(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme == "https"
            and (parsed.hostname or "").lower() == "accounts.google.com"
        )
    except ValueError:
        return False


def mask_email(email: str) -> str:
    local, separator, domain = email.strip().partition("@")
    if not separator:
        return "***"
    visible = local[:1]
    return f"{visible}***@{domain}"


async def verify_target_page(page: Page, target_url: str) -> None:
    """Require the exact target navigation to remain on its origin and outside login flows."""
    target_origin = normalize_origin(target_url)
    current = page.url
    if normalize_origin(current) != target_origin or is_google_credential_origin(
        current
    ):
        raise GoogleSessionInvalid(
            "The saved Google session did not reach the requested target."
        )
    parsed = urlsplit(current)
    path = (parsed.path or "/").lower()
    if re.search(r"(?:^|/)(?:login|log-in|signin|sign-in|oauth|auth)(?:/|$)", path):
        raise GoogleSessionInvalid("The target redirected to a login flow.")
    query_keys = {
        item.partition("=")[0].lower() for item in parsed.query.split("&") if item
    }
    if query_keys.intersection({"login", "signin", "sign-in", "auth", "oauth"}):
        raise GoogleSessionInvalid("The target redirected to a login flow.")
    password_inputs = 0
    with suppress(Exception):
        password_inputs = await page.locator('input[type="password"]:visible').count()
    if password_inputs:
        raise GoogleSessionInvalid("The target still displays a login form.")


ProgressObserver = Callable[[Page, str], Awaitable[None]]

GOOGLE_BUTTON_NAME_PATTERN = re.compile(
    r"^\s*(?:(?:continue|sign\s*(?:in|up)|log\s*in|login|register)"
    r"(?:\s+(?:with|using))?\s+google|google(?:\s+(?:sign.?in|login))?)\s*$",
    re.IGNORECASE,
)

GOOGLE_BUTTON_SELECTORS = (
    ":is(button, a, [role='button'])[data-testid*='google' i]",
    ":is(button, a, [role='button'])[data-provider*='google' i]",
    ":is(button, a, [role='button'])[data-auth-provider*='google' i]",
    "button[aria-label*='google' i]",
    "a[aria-label*='google' i]",
    "[role='button'][aria-label*='google' i]",
    "button[title*='google' i]",
    "a[title*='google' i]",
    "a[href*='accounts.google.com' i]",
    "a[href*='oauth' i][href*='google' i]",
    "button:has-text('Google')",
    "a:has-text('Google')",
    "[role='button']:has-text('Google')",
    "button:has(img[alt*='google' i])",
    "a:has(img[alt*='google' i])",
    "[role='button']:has(img[alt*='google' i])",
    "button:has(img[src*='google' i])",
    "a:has(img[src*='google' i])",
    "[role='button']:has(img[src*='google' i])",
    "button:has(svg[aria-label*='google' i])",
    "a:has(svg[aria-label*='google' i])",
    "[role='button']:has(svg[aria-label*='google' i])",
    "button:has(svg title:text-is('Google'))",
    "a:has(svg title:text-is('Google'))",
    "[role='button']:has(svg title:text-is('Google'))",
    "button[class*='google' i]",
    "a[class*='google' i]",
    "[role='button'][class*='google' i]",
    "button[id*='google' i]",
    "a[id*='google' i]",
)


@dataclass
class GoogleBrowserRuntime:
    playwright: Playwright
    context: BrowserContext
    page: Page
    temporary_root: Path
    profile_directory: Path
    settings: Settings

    @classmethod
    async def launch(
        cls,
        *,
        viewport: dict,
        headless: bool,
        profile_id: Optional[str] = None,
        restore: bool = False,
        device_scale_factor: float = 1,
        storage: Optional[GoogleProfileStorage] = None,
        settings: Optional[Settings] = None,
    ) -> "GoogleBrowserRuntime":
        settings = settings or get_settings()
        storage = storage or GoogleProfileStorage(settings)
        temporary_root = Path(tempfile.mkdtemp(prefix="pixel-perfect-google-"))
        temporary_root.chmod(0o700)
        profile_directory = temporary_root / "chrome"
        profile_directory.mkdir(mode=0o700)
        work_directory = temporary_root / "work"
        work_directory.mkdir(mode=0o700)
        if restore:
            if not profile_id:
                raise ValueError(
                    "profile_id is required when restoring a Google profile"
                )
            await asyncio.to_thread(
                storage.restore, profile_id, profile_directory, work_directory
            )

        playwright = await async_playwright().start()
        launch_options = {
            "headless": headless,
            "viewport": viewport,
            "device_scale_factor": device_scale_factor,
            "ignore_https_errors": True,
            "args": [
                f"--window-size={viewport['width']},{viewport['height']}",
                "--disable-blink-features=AutomationControlled",
            ],
        }
        try:
            try:
                context = await playwright.chromium.launch_persistent_context(
                    str(profile_directory),
                    channel=settings.GOOGLE_SESSION_CHROME_CHANNEL or None,
                    **launch_options,
                )
            except Exception as channel_error:
                if not settings.GOOGLE_SESSION_ALLOW_BUNDLED_CHROMIUM_FALLBACK:
                    raise GoogleRuntimeConfigurationError(
                        "The configured Chrome channel is unavailable for Google profiles."
                    ) from channel_error
                try:
                    context = await playwright.chromium.launch_persistent_context(
                        str(profile_directory), **launch_options
                    )
                except Exception as fallback_error:
                    raise GoogleRuntimeConfigurationError(
                        "Chrome or bundled Playwright Chromium is unavailable for Google profiles."
                    ) from fallback_error
        except Exception:
            await playwright.stop()
            shutil.rmtree(temporary_root, ignore_errors=True)
            raise
        page = context.pages[0] if context.pages else await context.new_page()
        page.set_default_navigation_timeout(
            settings.GOOGLE_SESSION_LOGIN_TIMEOUT_SECONDS * 1000
        )
        runtime = cls(
            playwright, context, page, temporary_root, profile_directory, settings
        )
        await runtime._install_navigation_guard()
        return runtime

    async def _install_navigation_guard(self) -> None:
        async def guard(route) -> None:
            request = route.request
            if not request.is_navigation_request():
                await route.continue_()
                return
            if is_google_credential_origin(request.url):
                await route.continue_()
                return
            try:
                await validate_public_target_url(request.url)
            except ValueError:
                await route.abort("blockedbyclient")
                return
            await route.continue_()

        await self.context.route("**/*", guard)

    async def navigate_target(self, target_url: str, verify: bool = True) -> Page:
        await validate_public_target_url(target_url)
        await self.page.goto(target_url, wait_until="domcontentloaded")
        with suppress(Exception):
            await self.page.wait_for_load_state("networkidle", timeout=30_000)
        await validate_public_target_url(self.page.url)
        if verify:
            await verify_target_page(self.page, target_url)
        return self.page

    async def persist_and_close(
        self, profile_id: str, storage: GoogleProfileStorage
    ) -> Path:
        try:
            await self.context.close()
            work_directory = self.temporary_root / "work"
            return await asyncio.to_thread(
                storage.persist, profile_id, self.profile_directory, work_directory
            )
        finally:
            await self.playwright.stop()
            shutil.rmtree(self.temporary_root, ignore_errors=True)

    async def close(self) -> None:
        try:
            with suppress(Exception):
                await self.context.close()
            with suppress(Exception):
                await self.playwright.stop()
        finally:
            shutil.rmtree(self.temporary_root, ignore_errors=True)


async def google_runtime_capability(settings: Optional[Settings] = None) -> dict:
    """Return a public-safe readiness result without failing application startup."""
    settings = settings or get_settings()
    storage = GoogleProfileStorage(settings)
    errors = []
    try:
        storage._age_executable()
        storage._recipient()
        storage._identity_file()
    except Exception as exc:
        errors.append(str(exc))

    playwright = None
    try:
        playwright = await async_playwright().start()
        bundled_available = Path(playwright.chromium.executable_path).is_file()
        known_channels = {
            "chrome": ("google-chrome", "google-chrome-stable"),
            "chromium": ("chromium", "chromium-browser"),
        }
        channel = (settings.GOOGLE_SESSION_CHROME_CHANNEL or "").lower()
        channel_available = not channel or any(
            shutil.which(executable)
            for executable in known_channels.get(channel, (channel,))
        )
        if not channel_available and not (
            settings.GOOGLE_SESSION_ALLOW_BUNDLED_CHROMIUM_FALLBACK
            and bundled_available
        ):
            errors.append(
                "The configured Chrome channel and bundled Chromium are unavailable."
            )
    except Exception:
        errors.append("Playwright Chromium availability could not be verified.")
    finally:
        if playwright:
            await playwright.stop()
    return {"available": not errors, "errors": errors}


async def _observe(
    observer: Optional[ProgressObserver], page: Page, stage: str
) -> None:
    if observer and not page.is_closed():
        with suppress(Exception):
            await observer(page, stage)


async def open_google_sign_in(
    page: Page, observer: Optional[ProgressObserver] = None
) -> Page:
    await _observe(observer, page, "Looking for Continue with Google")
    candidates = [
        page.get_by_role("button", name=GOOGLE_BUTTON_NAME_PATTERN),
        page.get_by_role("link", name=GOOGLE_BUTTON_NAME_PATTERN),
        *(page.locator(selector) for selector in GOOGLE_BUTTON_SELECTORS),
    ]
    button = None
    deadline = asyncio.get_running_loop().time() + 30
    while button is None and asyncio.get_running_loop().time() < deadline:
        for candidate in candidates:
            with suppress(Exception):
                if await candidate.first.is_visible():
                    button = candidate.first
                    break
        if button is None:
            await asyncio.sleep(0.25)
    if button is None:
        raise GoogleActionRequired(
            "Continue with Google was not detected. Continue in the live browser."
        )

    popup_task = asyncio.create_task(
        page.context.wait_for_event("page", timeout=10_000)
    )
    await button.click()
    try:
        google_page = await popup_task
        await google_page.wait_for_load_state("domcontentloaded")
    except Exception:
        popup_task.cancel()
        google_page = page
    await _observe(observer, google_page, "Google account sign-in")
    return google_page


async def enter_google_credentials(
    page: Page,
    email: str,
    password: str,
    observer: Optional[ProgressObserver] = None,
) -> None:
    if not is_google_credential_origin(page.url):
        raise GoogleActionRequired(
            "Credentials were not entered because the page is not Google Accounts."
        )
    email_input = page.locator(
        'input#identifierId, input[name="identifier"], input[type="email"]'
    ).first
    try:
        await email_input.wait_for(state="visible", timeout=15_000)
        if not is_google_credential_origin(page.url):
            raise GoogleActionRequired(
                "Google sign-in changed origin before email entry."
            )
        await _observe(observer, page, "Entering Google account")
        await email_input.fill(email)
        await page.get_by_role("button", name=re.compile(r"^next$", re.I)).click()
        password_input = page.locator('input[type="password"]:visible').first
        await password_input.wait_for(state="visible", timeout=60_000)
        if not is_google_credential_origin(page.url):
            raise GoogleActionRequired(
                "Google sign-in changed origin before password entry."
            )
        await _observe(observer, page, "Entering Google password")
        await password_input.fill(password)
        await page.get_by_role("button", name=re.compile(r"^next$", re.I)).click()
    except GoogleActionRequired:
        raise
    except Exception as exc:
        raise GoogleActionRequired(
            "Google requires manual sign-in or account verification."
        ) from exc


async def automatic_google_login(
    runtime: GoogleBrowserRuntime,
    target_url: str,
    email: str,
    password: str,
    observer: Optional[ProgressObserver] = None,
) -> None:
    await runtime.navigate_target(target_url, verify=False)
    google_page = await open_google_sign_in(runtime.page, observer)
    await enter_google_credentials(google_page, email, password, observer)
    deadline = (
        asyncio.get_running_loop().time()
        + runtime.settings.GOOGLE_SESSION_LOGIN_TIMEOUT_SECONDS
    )
    while asyncio.get_running_loop().time() < deadline:
        for candidate in list(runtime.context.pages):
            if candidate.is_closed() or is_google_credential_origin(candidate.url):
                continue
            with suppress(Exception):
                runtime.page = candidate
                await verify_target_page(candidate, target_url)
                await _observe(observer, runtime.page, "Authenticated target ready")
                return
        await asyncio.sleep(0.5)
    raise GoogleActionRequired(
        "Google sign-in needs manual confirmation in the live browser."
    )
