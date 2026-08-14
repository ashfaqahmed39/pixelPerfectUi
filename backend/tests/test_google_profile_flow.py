from datetime import datetime, timedelta
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.db.base import Base
from app.db.models import GoogleBrowserProfile, User
from app.models.schemas import ComparisonOptions
from app.services.google_browser_runtime import (
    GOOGLE_BUTTON_NAME_PATTERN,
    GOOGLE_BUTTON_SELECTORS,
    GoogleActionRequired,
    automatic_google_login,
    enter_google_credentials,
    normalize_origin,
    open_google_sign_in,
    verify_target_page,
)
from app.services.google_profile_storage import GoogleProfileStorage
from app.services.google_url_security import (
    UnsafeGoogleTargetError,
    validate_public_target_url,
)
from app.services.google_profile_service import (
    GoogleProfileAccessError,
    get_owned_profile,
    prepare_google_profile,
)
from app.services.google_setup_service import GoogleSetupService, GoogleSetupSession


@pytest.fixture
def profile_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    first = User(email="first@example.com", password_hash="hash")
    second = User(email="second@example.com", password_hash="hash")
    db.add_all([first, second])
    db.flush()
    profile = GoogleBrowserProfile(
        user_id=first.id,
        target_origin="https://example.com",
        masked_email="f***@example.com",
        status="ready",
    )
    db.add(profile)
    db.commit()
    yield db, first, second, profile
    db.close()


def test_profile_requires_owner_and_matching_normalized_origin(profile_db):
    db, owner, other, profile = profile_db
    assert (
        get_owned_profile(db, profile.id, owner.id, "https://EXAMPLE.com:443/path")
        is profile
    )
    with pytest.raises(GoogleProfileAccessError):
        get_owned_profile(db, profile.id, other.id, "https://example.com")
    with pytest.raises(GoogleProfileAccessError):
        get_owned_profile(db, profile.id, owner.id, "https://other.example")


@pytest.mark.asyncio
async def test_setup_ttl_cleanup_removes_plaintext_runtime(tmp_path):
    settings = Settings(
        GOOGLE_SESSION_STORAGE_DIR=str(tmp_path / "profiles"),
        GOOGLE_SESSION_SETUP_TTL_SECONDS=900,
    )
    service = GoogleSetupService(settings=settings)
    runtime = SimpleNamespace(closed=False)

    async def close():
        runtime.closed = True

    runtime.close = close
    setup = GoogleSetupSession(
        setup_id="setup",
        profile_id="profile",
        owner_id="owner",
        target_url="https://example.com/dashboard",
        target_origin="https://example.com",
        masked_email="u***@example.com",
        email="user@example.com",
        password="secret",
        runtime=runtime,
        expires_at=datetime.utcnow() - timedelta(seconds=1),
    )
    service.sessions[setup.setup_id] = setup

    assert await service.cleanup_expired() == 1
    assert runtime.closed
    assert setup.email is None and setup.password is None
    assert setup.setup_id not in service.sessions


@pytest.mark.asyncio
async def test_credentials_are_never_entered_on_non_google_origin():
    page = SimpleNamespace(url="https://evil.example/google-login")
    with pytest.raises(GoogleActionRequired):
        await enter_google_credentials(page, "user@example.com", "secret")


@pytest.mark.asyncio
async def test_ready_verification_rejects_login_and_accepts_target():
    valid = SimpleNamespace(url="https://example.com/dashboard")
    invalid = SimpleNamespace(url="https://example.com/login")
    await verify_target_page(valid, "https://example.com/dashboard")
    with pytest.raises(Exception, match="login flow"):
        await verify_target_page(invalid, "https://example.com/dashboard")


@pytest.mark.asyncio
async def test_prepare_returns_action_required_for_expired_session(
    monkeypatch, profile_db, tmp_path
):
    db, owner, _, profile = profile_db

    async def expired(*args, **kwargs):
        raise FileNotFoundError("missing archive")

    monkeypatch.setattr("app.services.google_profile_service._launch_profile", expired)
    monkeypatch.setattr(
        "app.services.google_profile_service.get_settings",
        lambda: Settings(GOOGLE_SESSION_STORAGE_DIR=str(tmp_path / "profiles")),
    )
    result = await prepare_google_profile(db, profile, "https://example.com/dashboard")
    assert result["ready"] is False
    assert result["action_required"] is True
    assert profile.status == "invalid"
    assert "expired" in result["message"].lower()


def test_google_profile_and_normal_login_are_mutually_exclusive():
    with pytest.raises(ValidationError):
        ComparisonOptions(
            google_profile_id="profile", login_script="await page.click('button')"
        )


def test_normal_login_options_remain_compatible():
    options = ComparisonOptions(login_script="await page.click('button')")
    assert options.login_script
    assert options.google_profile_id is None
    assert (
        normalize_origin("https://Example.com:443/path?q=sensitive")
        == "https://example.com"
    )


@pytest.mark.parametrize(
    "name",
    [
        "Continue with Google",
        "Sign in Google",
        "Sign in using Google",
        "Google",
        "Google Sign-In",
    ],
)
def test_google_button_name_variants_are_detected(name):
    assert GOOGLE_BUTTON_NAME_PATTERN.search(name)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "visible_selector",
    [
        "button:has(img[alt*='google' i])",
        "button:has(img[src*='google' i])",
        "button:has(svg[aria-label*='google' i])",
        "button:has(svg title:text-is('Google'))",
    ],
)
async def test_google_icon_button_variants_are_detected(visible_selector):
    class Locator:
        def __init__(self, page, selector):
            self.page = page
            self.selector = selector

        @property
        def first(self):
            return self

        async def is_visible(self):
            return self.selector == visible_selector

        async def click(self):
            self.page.clicked_selector = self.selector

    class Context:
        def __init__(self, popup):
            self.popup = popup

        async def wait_for_event(self, *args, **kwargs):
            return self.popup

    class Page:
        def __init__(self):
            self.clicked_selector = None
            self.popup = SimpleNamespace(wait_for_load_state=self.wait_for_load_state)
            self.context = Context(self.popup)

        def get_by_role(self, *args, **kwargs):
            return Locator(self, "role")

        def locator(self, selector):
            return Locator(self, selector)

        async def wait_for_load_state(self, *args, **kwargs):
            return None

    page = Page()
    result = await open_google_sign_in(page)

    assert visible_selector in GOOGLE_BUTTON_SELECTORS
    assert page.clicked_selector == visible_selector
    assert result is page.popup


@pytest.mark.asyncio
async def test_automatic_google_login_does_not_repeatedly_reload_target(monkeypatch):
    target_page = SimpleNamespace(
        url="https://example.com/dashboard", is_closed=lambda: False
    )
    google_page = SimpleNamespace(
        url="https://accounts.google.com/signin", is_closed=lambda: False
    )
    runtime = SimpleNamespace(
        page=target_page,
        context=SimpleNamespace(pages=[target_page, google_page]),
        settings=SimpleNamespace(GOOGLE_SESSION_LOGIN_TIMEOUT_SECONDS=1),
        navigation_count=0,
    )

    async def navigate_target(*args, **kwargs):
        runtime.navigation_count += 1
        runtime.page = target_page
        return target_page

    async def open_sign_in(*args, **kwargs):
        return google_page

    async def enter_credentials(*args, **kwargs):
        return None

    runtime.navigate_target = navigate_target
    monkeypatch.setattr(
        "app.services.google_browser_runtime.open_google_sign_in", open_sign_in
    )
    monkeypatch.setattr(
        "app.services.google_browser_runtime.enter_google_credentials",
        enter_credentials,
    )

    await automatic_google_login(
        runtime, "https://example.com/dashboard", "user@example.com", "secret"
    )

    assert runtime.navigation_count == 1
    assert runtime.page is target_page


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/path",
        "http://service.localhost/path",
        "http://127.0.0.1/path",
        "http://10.0.0.1/path",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/path",
        "http://224.0.0.1/path",
        "http://0.0.0.0/path",
        "ftp://93.184.216.34/file",
    ],
)
async def test_google_target_ssrf_validation_rejects_non_public_urls(url):
    with pytest.raises(UnsafeGoogleTargetError):
        await validate_public_target_url(url)


@pytest.mark.asyncio
async def test_google_target_ssrf_validation_accepts_public_literal():
    assert (
        await validate_public_target_url("https://93.184.216.34/path")
        == "https://93.184.216.34/path"
    )


@pytest.mark.asyncio
async def test_google_target_ssrf_validation_rejects_mixed_dns_answers(monkeypatch):
    monkeypatch.setattr(
        "app.services.google_url_security.socket.getaddrinfo",
        lambda *args, **kwargs: [
            (2, 1, 6, "", ("93.184.216.34", 443)),
            (2, 1, 6, "", ("127.0.0.1", 443)),
        ],
    )
    with pytest.raises(UnsafeGoogleTargetError):
        await validate_public_target_url("https://example.test/path")


@pytest.mark.asyncio
async def test_setup_target_is_not_ready_until_google_origin_was_observed(monkeypatch):
    service = GoogleSetupService()
    target_page = SimpleNamespace(
        url="https://example.com/dashboard", is_closed=lambda: False
    )
    context = SimpleNamespace(pages=[target_page])
    runtime = SimpleNamespace(context=context, page=target_page)
    setup = GoogleSetupSession(
        setup_id="setup",
        profile_id="profile",
        owner_id="owner",
        target_url="https://example.com/dashboard",
        target_origin="https://example.com",
        masked_email="u***@example.com",
        email=None,
        password=None,
        runtime=runtime,
        status="active",
    )

    async def verify(page, target_url):
        if page.url != target_url:
            raise RuntimeError("not target")

    async def valid(value):
        return value

    monkeypatch.setattr("app.services.google_setup_service.verify_target_page", verify)
    monkeypatch.setattr(
        "app.services.google_setup_service.validate_public_target_url", valid
    )
    await service._refresh_readiness(setup)
    assert setup.ready is False

    google_page = SimpleNamespace(
        url="https://accounts.google.com/signin", is_closed=lambda: False
    )
    context.pages.append(google_page)
    await service._refresh_readiness(setup)
    assert setup.auth_flow_started is True
    assert setup.ready is True


@pytest.mark.asyncio
async def test_setup_reuses_reserved_canonical_profile_id(monkeypatch, profile_db):
    db, owner, _, profile = profile_db
    service = GoogleSetupService()

    async def valid(value):
        return value

    async def capable(settings):
        return {"available": True, "errors": []}

    async def no_browser(setup):
        return None

    monkeypatch.setattr(
        "app.services.google_setup_service.validate_public_target_url", valid
    )
    monkeypatch.setattr(
        "app.services.google_setup_service.google_runtime_capability", capable
    )
    monkeypatch.setattr(service, "_run", no_browser)
    setup = await service.start(
        db, owner.id, "https://example.com/dashboard", "user@example.com", "secret"
    )
    await setup.task
    assert setup.profile_id == profile.id
    assert (
        db.query(GoogleBrowserProfile)
        .filter_by(user_id=owner.id, target_origin="https://example.com")
        .count()
        == 1
    )


@pytest.mark.asyncio
async def test_profile_operation_lock_serializes_concurrent_users(tmp_path):
    storage = GoogleProfileStorage(
        settings=Settings(GOOGLE_SESSION_STORAGE_DIR=str(tmp_path / "profiles"))
    )
    entered = asyncio.Event()
    order = []

    async def first():
        async with storage.operation_lock("profile"):
            order.append("first-enter")
            entered.set()
            await asyncio.sleep(0.05)
            order.append("first-exit")

    async def second():
        await entered.wait()
        async with storage.operation_lock("profile"):
            order.append("second-enter")

    await asyncio.gather(first(), second())
    assert order == ["first-enter", "first-exit", "second-enter"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("profile_status", "archive_path"),
    [("pending", None), ("ready", "/profiles/profile/profile.tar.age")],
)
async def test_compare_rejects_unready_google_profile_before_credit(
    monkeypatch, profile_status, archive_path
):
    from fastapi import BackgroundTasks, HTTPException
    from app.api.comparison_endpoints import create_comparison
    from app.models.schemas import ComparisonRequest

    request = ComparisonRequest(
        figma_input={"type": "file", "value": "design.png"},
        website_input={"type": "url", "value": "https://example.com"},
        options={"google_profile_id": "profile"},
    )
    profile = SimpleNamespace(
        id="profile", status=profile_status, encrypted_profile_path=archive_path
    )
    db = SimpleNamespace(rollback=lambda: None)
    credit_called = False

    async def valid(value):
        return value

    def consume(user_id):
        nonlocal credit_called
        credit_called = True
        return {"ok": True}

    monkeypatch.setattr(
        "app.api.comparison_endpoints.validate_public_target_url", valid
    )
    monkeypatch.setattr(
        "app.api.comparison_endpoints.get_owned_profile", lambda *args: profile
    )
    monkeypatch.setattr(
        "app.api.comparison_endpoints.GoogleProfileStorage.archive_path",
        lambda *args: Path("/definitely/missing/profile.tar.age"),
    )
    monkeypatch.setattr(
        "app.api.comparison_endpoints.user_db.consume_comparison_credit", consume
    )

    with pytest.raises(HTTPException) as exc:
        await create_comparison(
            request,
            BackgroundTasks(),
            SimpleNamespace(id="owner", role="user"),
            db,
        )
    assert exc.value.status_code == 409
    assert credit_called is False
