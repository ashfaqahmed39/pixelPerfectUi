"""Owner-bound live Google profile setup sessions."""

import asyncio
import secrets
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import GoogleBrowserProfile
from app.services.google_browser_runtime import (
    GoogleActionRequired,
    GoogleBrowserRuntime,
    GoogleRuntimeConfigurationError,
    automatic_google_login,
    google_runtime_capability,
    is_google_credential_origin,
    mask_email,
    normalize_origin,
    safe_url,
    verify_target_page,
)
from app.services.google_profile_storage import GoogleProfileStorage
from app.services.google_url_security import validate_public_target_url


class GoogleSetupNotFound(KeyError):
    pass


@dataclass
class GoogleSetupSession:
    setup_id: str
    profile_id: str
    owner_id: str
    target_url: str
    target_origin: str
    masked_email: str
    email: Optional[str] = field(repr=False)
    password: Optional[str] = field(repr=False)
    status: str = "starting"
    stage: str = "Starting Chrome"
    ready: bool = False
    auth_flow_started: bool = False
    error: Optional[str] = None
    runtime: Optional[GoogleBrowserRuntime] = None
    task: Optional[asyncio.Task] = None
    expires_at: datetime = field(default_factory=datetime.utcnow)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    @property
    def current_url(self) -> str:
        return safe_url(self.runtime.page.url) if self.runtime else ""


class GoogleSetupService:
    def __init__(
        self,
        settings: Optional[Settings] = None,
        storage: Optional[GoogleProfileStorage] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.storage = storage or GoogleProfileStorage(self.settings)
        self.sessions: dict[str, GoogleSetupSession] = {}

    def _touch(self, setup: GoogleSetupSession) -> None:
        setup.expires_at = datetime.utcnow() + timedelta(
            seconds=self.settings.GOOGLE_SESSION_SETUP_TTL_SECONDS
        )

    async def start(
        self, db: Session, owner_id: str, target_url: str, email: str, password: str
    ) -> GoogleSetupSession:
        target_url = await validate_public_target_url(str(target_url))
        capability = await google_runtime_capability(self.settings)
        if not capability["available"]:
            raise GoogleRuntimeConfigurationError(" ".join(capability["errors"]))
        target_origin = normalize_origin(target_url)
        existing = db.query(GoogleBrowserProfile).filter_by(
            user_id=owner_id, target_origin=target_origin
        ).first()
        if existing is None:
            existing = GoogleBrowserProfile(
                id=str(uuid4()),
                user_id=owner_id,
                target_origin=target_origin,
                masked_email=mask_email(email),
                status="pending",
            )
            db.add(existing)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                existing = db.query(GoogleBrowserProfile).filter_by(
                    user_id=owner_id, target_origin=target_origin
                ).one()
        profile_id = existing.id
        db.rollback()
        setup = GoogleSetupSession(
            setup_id=secrets.token_urlsafe(24),
            profile_id=profile_id,
            owner_id=owner_id,
            target_url=target_url,
            target_origin=target_origin,
            masked_email=mask_email(email),
            email=email,
            password=password,
        )
        self._touch(setup)
        self.sessions[setup.setup_id] = setup
        setup.task = asyncio.create_task(self._run(setup))
        return setup

    async def _run(self, setup: GoogleSetupSession) -> None:
        try:
            setup.runtime = await GoogleBrowserRuntime.launch(
                viewport={
                    "width": self.settings.GOOGLE_SESSION_SETUP_VIEWPORT_WIDTH,
                    "height": self.settings.GOOGLE_SESSION_SETUP_VIEWPORT_HEIGHT,
                },
                headless=self.settings.GOOGLE_SESSION_SETUP_HEADLESS,
                settings=self.settings,
                storage=self.storage,
            )
            def record_google_navigation(request) -> None:
                if request.is_navigation_request() and is_google_credential_origin(request.url):
                    setup.auth_flow_started = True

            setup.runtime.context.on("request", record_google_navigation)
            setup.status = "active"

            async def observe(page, stage: str) -> None:
                setup.runtime.page = page
                setup.stage = stage
                await self._scan_auth_flow(setup)

            try:
                await automatic_google_login(
                    setup.runtime,
                    setup.target_url,
                    setup.email or "",
                    setup.password or "",
                    observe,
                )
                setup.ready = await self._detect_ready(setup)
                if setup.ready:
                    setup.stage = "Authenticated target ready"
            except GoogleActionRequired as exc:
                setup.stage = str(exc)
                setup.ready = await self._detect_ready(setup)
        except asyncio.CancelledError:
            raise
        except Exception:
            setup.status = "failed"
            setup.stage = "Google setup could not start"
            setup.error = "The browser session could not be started."
            if setup.runtime:
                await setup.runtime.close()
                setup.runtime = None
        finally:
            setup.email = None
            setup.password = None

    async def _detect_ready(self, setup: GoogleSetupSession) -> bool:
        if not setup.runtime or not setup.auth_flow_started:
            return False
        for page in reversed(setup.runtime.context.pages):
            if page.is_closed():
                continue
            with suppress(Exception):
                await validate_public_target_url(page.url)
                await verify_target_page(page, setup.target_url)
                setup.runtime.page = page
                return True
        return False

    async def _scan_auth_flow(self, setup: GoogleSetupSession) -> None:
        if not setup.runtime or setup.auth_flow_started:
            return
        for page in list(setup.runtime.context.pages):
            if not page.is_closed() and is_google_credential_origin(page.url):
                setup.auth_flow_started = True
                return

    async def _refresh_readiness(self, setup: GoogleSetupSession) -> None:
        await self._scan_auth_flow(setup)
        setup.ready = await self._detect_ready(setup)
        if setup.ready:
            setup.stage = "Authenticated target ready"

    async def get(self, setup_id: str, owner_id: str, touch: bool = True) -> GoogleSetupSession:
        await self.cleanup_expired()
        setup = self.sessions.get(setup_id)
        if not setup or setup.owner_id != owner_id:
            raise GoogleSetupNotFound(setup_id)
        if touch:
            self._touch(setup)
        if setup.status == "active":
            await self._refresh_readiness(setup)
        return setup

    async def frame(self, setup_id: str, owner_id: str) -> bytes:
        setup = await self.get(setup_id, owner_id)
        if not setup.runtime or setup.runtime.page.is_closed():
            raise RuntimeError("Browser frame is not ready")
        if not is_google_credential_origin(setup.runtime.page.url):
            await validate_public_target_url(setup.runtime.page.url)
        return await setup.runtime.page.screenshot(type="jpeg", quality=78)

    async def click(
        self, setup_id: str, owner_id: str, x: float, y: float,
        display_width: float, display_height: float,
    ) -> GoogleSetupSession:
        setup = await self.get(setup_id, owner_id)
        page = self._page(setup)
        viewport = page.viewport_size or {
            "width": self.settings.GOOGLE_SESSION_SETUP_VIEWPORT_WIDTH,
            "height": self.settings.GOOGLE_SESSION_SETUP_VIEWPORT_HEIGHT,
        }
        await page.mouse.click(x * viewport["width"] / display_width, y * viewport["height"] / display_height)
        await self._refresh_readiness(setup)
        return setup

    async def type(self, setup_id: str, owner_id: str, text: str) -> GoogleSetupSession:
        setup = await self.get(setup_id, owner_id)
        await self._page(setup).keyboard.type(text)
        await self._refresh_readiness(setup)
        return setup

    async def key(self, setup_id: str, owner_id: str, key: str) -> GoogleSetupSession:
        setup = await self.get(setup_id, owner_id)
        await self._page(setup).keyboard.press(key)
        await self._refresh_readiness(setup)
        return setup

    async def scroll(
        self, setup_id: str, owner_id: str, delta_x: float, delta_y: float
    ) -> GoogleSetupSession:
        setup = await self.get(setup_id, owner_id)
        await self._page(setup).mouse.wheel(delta_x, delta_y)
        await self._refresh_readiness(setup)
        return setup

    @staticmethod
    def _page(setup: GoogleSetupSession):
        if not setup.runtime or setup.runtime.page.is_closed():
            raise RuntimeError("Google setup browser is unavailable")
        return setup.runtime.page

    async def complete(self, db: Session, setup_id: str, owner_id: str) -> GoogleBrowserProfile:
        setup = await self.get(setup_id, owner_id)
        async with setup.lock:
            if not setup.runtime:
                raise RuntimeError("Google setup browser is unavailable")
            await self._refresh_readiness(setup)
            if not setup.auth_flow_started:
                raise RuntimeError("Google Accounts was not observed during this setup")
            if setup.task and setup.task is not asyncio.current_task() and not setup.task.done():
                setup.task.cancel()
                with suppress(asyncio.CancelledError):
                    await setup.task
            canonical = db.query(GoogleBrowserProfile).filter_by(
                id=setup.profile_id,
                user_id=owner_id,
                target_origin=setup.target_origin,
            ).first()
            if canonical is None:
                db.rollback()
                raise RuntimeError("The canonical Google profile no longer exists")
            db.rollback()
            async with self.storage.operation_lock(setup.profile_id):
                await setup.runtime.navigate_target(setup.target_url, verify=True)
                try:
                    archive = await setup.runtime.persist_and_close(setup.profile_id, self.storage)
                finally:
                    setup.runtime = None
            now = datetime.utcnow()
            profile = db.query(GoogleBrowserProfile).filter_by(
                id=setup.profile_id,
                user_id=owner_id,
                target_origin=setup.target_origin,
            ).first()
            if profile is None:
                db.rollback()
                raise RuntimeError("The canonical Google profile changed while setup completed")
            profile.login_url = setup.target_url
            profile.masked_email = setup.masked_email
            profile.status = "ready"
            profile.encrypted_profile_path = str(archive)
            profile.last_saved_at = now
            profile.last_verified_at = now
            profile.last_error = None
            db.commit()
            db.refresh(profile)
            setup.status = "completed"
            self.sessions.pop(setup_id, None)
            return profile

    async def cancel(self, setup_id: str, owner_id: str) -> None:
        setup = self.sessions.get(setup_id)
        if not setup or setup.owner_id != owner_id:
            raise GoogleSetupNotFound(setup_id)
        self.sessions.pop(setup_id, None)
        await self._cleanup(setup, "cancelled")

    async def _cleanup(self, setup: GoogleSetupSession, status: str) -> None:
        setup.status = status
        if setup.task and setup.task is not asyncio.current_task() and not setup.task.done():
            setup.task.cancel()
            with suppress(asyncio.CancelledError):
                await setup.task
        if setup.runtime:
            await setup.runtime.close()
            setup.runtime = None
        setup.email = None
        setup.password = None

    async def cleanup_expired(self) -> int:
        now = datetime.utcnow()
        expired = [item for item in self.sessions.values() if item.expires_at <= now]
        for setup in expired:
            self.sessions.pop(setup.setup_id, None)
            await self._cleanup(setup, "expired")
        return len(expired)

    async def cleanup_loop(self) -> None:
        while True:
            await asyncio.sleep(min(60, max(1, self.settings.GOOGLE_SESSION_SETUP_TTL_SECONDS // 2)))
            await self.cleanup_expired()

    async def close_all(self) -> None:
        sessions = list(self.sessions.values())
        self.sessions.clear()
        for setup in sessions:
            await self._cleanup(setup, "cancelled")


google_setup_service = GoogleSetupService()
