"""System configuration service backed by database storage."""

from typing import Any, Dict, List
import logging
import os

from sqlalchemy.orm import Session

from ..db.base import SessionLocal
from ..db.repositories import SystemConfigRepository

logger = logging.getLogger(__name__)

FREE_COMPARISONS_FOR_NEW_USER_KEY = "free_comparisons_for_new_user"
DEFAULT_FREE_COMPARISONS_FOR_NEW_USER = 5
FREE_COMPARISONS_DESCRIPTION = "Default free comparisons assigned to newly signed-up users"

ADMIN_COMPARISON_LIMIT_KEY = "admin_comparison_limit"
DEFAULT_ADMIN_COMPARISON_LIMIT = int((os.getenv("ADMIN_COMPARISON_LIMIT") or "1000").strip() or "1000")
ADMIN_COMPARISON_LIMIT_DESCRIPTION = "Default comparison limit for bootstrap admin user"

FIGMA_REQUEST_COOLDOWN_SECONDS_KEY = "figma_request_cooldown_seconds"
DEFAULT_FIGMA_REQUEST_COOLDOWN_SECONDS = int((os.getenv("FIGMA_REQUEST_COOLDOWN_SECONDS") or "120").strip() or "120")
FIGMA_REQUEST_COOLDOWN_SECONDS_DESCRIPTION = "Cooldown window in seconds for uncached/force-refresh Figma requests per token"

MAX_ISSUE_PREVIEWS_KEY = "max_issue_previews"
DEFAULT_MAX_ISSUE_PREVIEWS = int((os.getenv("MAX_ISSUE_PREVIEWS") or "80").strip() or "80")
MAX_ISSUE_PREVIEWS_DESCRIPTION = "Maximum number of issue evidence previews generated per report"

DEFAULT_FIGMA_SOURCE_KEY = "default_figma_source"
DEFAULT_FIGMA_SOURCE = (os.getenv("DEFAULT_FIGMA_SOURCE") or "link").strip().lower() or "link"
DEFAULT_FIGMA_SOURCE_DESCRIPTION = "Default Figma input tab for comparison form"

DEFAULT_IMPLEMENTATION_TARGET_KEY = "default_implementation_target"
DEFAULT_IMPLEMENTATION_TARGET = (os.getenv("DEFAULT_IMPLEMENTATION_TARGET") or "website").strip().lower() or "website"
DEFAULT_IMPLEMENTATION_TARGET_DESCRIPTION = "Default implementation target tab for comparison form"

SHOW_CROP_SCREENSHOT_CONTROLS_KEY = "show_crop_screenshot_controls"
DEFAULT_SHOW_CROP_SCREENSHOT_CONTROLS = (os.getenv("SHOW_CROP_SCREENSHOT_CONTROLS") or "false").strip().lower() in {"1", "true", "yes", "on"}
SHOW_CROP_SCREENSHOT_CONTROLS_DESCRIPTION = "Whether app screenshot crop controls are visible in comparison form"

SHOW_CROP_FIGMA_STATUS_BAR_CONTROL_KEY = "show_crop_figma_status_bar_control"
DEFAULT_SHOW_CROP_FIGMA_STATUS_BAR_CONTROL = (os.getenv("SHOW_CROP_FIGMA_STATUS_BAR_CONTROL") or "false").strip().lower() in {"1", "true", "yes", "on"}
SHOW_CROP_FIGMA_STATUS_BAR_CONTROL_DESCRIPTION = "Whether Figma status bar crop controls are visible in comparison form"

COMPARISON_ENGINE_V2_KEY = "comparison_engine_v2"
DEFAULT_COMPARISON_ENGINE_V2 = (os.getenv("COMPARISON_ENGINE_V2") or "false").strip().lower() in {"1", "true", "yes", "on"}
COMPARISON_ENGINE_V2_DESCRIPTION = "Use the align-v1 comparison engine (geometric registration + pixel diff regions)"
DEFAULT_SELECT_ALL_CROP_CONTROLS_KEY = "default_select_all_crop_controls"
DEFAULT_SELECT_ALL_CROP_CONTROLS = (os.getenv("DEFAULT_SELECT_ALL_CROP_CONTROLS") or "false").strip().lower() in {"1", "true", "yes", "on"}
DEFAULT_SELECT_ALL_CROP_CONTROLS_DESCRIPTION = "Whether all visible Figma and app crop controls are selected by default"

SHOW_CONTINUE_WITH_GOOGLE_KEY = "show_continue_with_google"
DEFAULT_SHOW_CONTINUE_WITH_GOOGLE = (os.getenv("SHOW_CONTINUE_WITH_GOOGLE") or "true").strip().lower() in {"1", "true", "yes", "on"}
SHOW_CONTINUE_WITH_GOOGLE_DESCRIPTION = "Whether Continue with Google is available for private page login"

REPORT_VIEW_MODES = ("split", "sideBySide", "overlay", "difference")
DEFAULT_REPORT_VIEW_ORDER = ",".join(REPORT_VIEW_MODES)

WEBSITE_REPORT_VIEW_ORDER_KEY = "website_report_view_order"
WEBSITE_REPORT_VIEW_ORDER_DESCRIPTION = "Serialized visual comparison tab order for website reports"
WEBSITE_REPORT_DEFAULT_VIEW_KEY = "website_report_default_view"
WEBSITE_REPORT_DEFAULT_VIEW_DESCRIPTION = "Default visual comparison tab for website reports"

APP_REPORT_VIEW_ORDER_KEY = "app_report_view_order"
APP_REPORT_VIEW_ORDER_DESCRIPTION = "Serialized visual comparison tab order for app reports"
APP_REPORT_DEFAULT_VIEW_KEY = "app_report_default_view"
APP_REPORT_DEFAULT_VIEW_DESCRIPTION = "Default visual comparison tab for app reports"

WEBSITE_DIFFERENCE_HEIGHT_MODE_KEY = "website_difference_height_mode"
WEBSITE_DIFFERENCE_HEIGHT_MODE_DESCRIPTION = "Difference result height mode for website reports"
APP_DIFFERENCE_HEIGHT_MODE_KEY = "app_difference_height_mode"
APP_DIFFERENCE_HEIGHT_MODE_DESCRIPTION = "Difference result height mode for app reports"


SYSTEM_CONFIG_DEFAULTS: Dict[str, Dict[str, str]] = {
    FREE_COMPARISONS_FOR_NEW_USER_KEY: {
        "value": str(DEFAULT_FREE_COMPARISONS_FOR_NEW_USER),
        "description": FREE_COMPARISONS_DESCRIPTION,
    },
    ADMIN_COMPARISON_LIMIT_KEY: {
        "value": str(DEFAULT_ADMIN_COMPARISON_LIMIT),
        "description": ADMIN_COMPARISON_LIMIT_DESCRIPTION,
    },
    FIGMA_REQUEST_COOLDOWN_SECONDS_KEY: {
        "value": str(max(DEFAULT_FIGMA_REQUEST_COOLDOWN_SECONDS, 0)),
        "description": FIGMA_REQUEST_COOLDOWN_SECONDS_DESCRIPTION,
    },
    MAX_ISSUE_PREVIEWS_KEY: {
        "value": str(max(DEFAULT_MAX_ISSUE_PREVIEWS, 1)),
        "description": MAX_ISSUE_PREVIEWS_DESCRIPTION,
    },
    DEFAULT_FIGMA_SOURCE_KEY: {
        "value": DEFAULT_FIGMA_SOURCE if DEFAULT_FIGMA_SOURCE in {"link", "upload"} else "link",
        "description": DEFAULT_FIGMA_SOURCE_DESCRIPTION,
    },
    DEFAULT_IMPLEMENTATION_TARGET_KEY: {
        "value": DEFAULT_IMPLEMENTATION_TARGET if DEFAULT_IMPLEMENTATION_TARGET in {"website", "app"} else "website",
        "description": DEFAULT_IMPLEMENTATION_TARGET_DESCRIPTION,
    },
    SHOW_CROP_SCREENSHOT_CONTROLS_KEY: {
        "value": "true" if DEFAULT_SHOW_CROP_SCREENSHOT_CONTROLS else "false",
        "description": SHOW_CROP_SCREENSHOT_CONTROLS_DESCRIPTION,
    },
    SHOW_CROP_FIGMA_STATUS_BAR_CONTROL_KEY: {
        "value": "true" if DEFAULT_SHOW_CROP_FIGMA_STATUS_BAR_CONTROL else "false",
        "description": SHOW_CROP_FIGMA_STATUS_BAR_CONTROL_DESCRIPTION,
    },
    COMPARISON_ENGINE_V2_KEY: {
        "value": "true" if DEFAULT_COMPARISON_ENGINE_V2 else "false",
        "description": COMPARISON_ENGINE_V2_DESCRIPTION,
    },
    DEFAULT_SELECT_ALL_CROP_CONTROLS_KEY: {
        "value": "true" if DEFAULT_SELECT_ALL_CROP_CONTROLS else "false",
        "description": DEFAULT_SELECT_ALL_CROP_CONTROLS_DESCRIPTION,
    },
    SHOW_CONTINUE_WITH_GOOGLE_KEY: {
        "value": "true" if DEFAULT_SHOW_CONTINUE_WITH_GOOGLE else "false",
        "description": SHOW_CONTINUE_WITH_GOOGLE_DESCRIPTION,
    },
    WEBSITE_REPORT_VIEW_ORDER_KEY: {
        "value": DEFAULT_REPORT_VIEW_ORDER,
        "description": WEBSITE_REPORT_VIEW_ORDER_DESCRIPTION,
    },
    WEBSITE_REPORT_DEFAULT_VIEW_KEY: {
        "value": "split",
        "description": WEBSITE_REPORT_DEFAULT_VIEW_DESCRIPTION,
    },
    APP_REPORT_VIEW_ORDER_KEY: {
        "value": DEFAULT_REPORT_VIEW_ORDER,
        "description": APP_REPORT_VIEW_ORDER_DESCRIPTION,
    },
    APP_REPORT_DEFAULT_VIEW_KEY: {
        "value": "split",
        "description": APP_REPORT_DEFAULT_VIEW_DESCRIPTION,
    },
    WEBSITE_DIFFERENCE_HEIGHT_MODE_KEY: {
        "value": "expected",
        "description": WEBSITE_DIFFERENCE_HEIGHT_MODE_DESCRIPTION,
    },
    APP_DIFFERENCE_HEIGHT_MODE_KEY: {
        "value": "expected",
        "description": APP_DIFFERENCE_HEIGHT_MODE_DESCRIPTION,
    },
}


class SystemConfigService:
    """Service for reading and updating system config values."""

    def _get_db(self) -> Session:
        return SessionLocal()

    def _ensure_defaults(self, repo: SystemConfigRepository):
        for key, cfg in SYSTEM_CONFIG_DEFAULTS.items():
            if repo.get_by_key(key) is None:
                repo.set_value(key, cfg["value"], cfg["description"])

    @staticmethod
    def _parse_int(value: str, default: int) -> int:
        try:
            return int(value)
        except Exception:  # noqa: BLE001
            return default

    @staticmethod
    def _parse_bool(value: str, default: bool = False) -> bool:
        normalized = str(value or "").strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
        return default

    @staticmethod
    def _parse_report_view_order(value: str) -> List[str]:
        modes = [item.strip() for item in str(value or "").split(",") if item.strip()]
        if len(modes) != len(REPORT_VIEW_MODES) or set(modes) != set(REPORT_VIEW_MODES):
            return list(REPORT_VIEW_MODES)
        return modes

    @staticmethod
    def _validate_report_view_order(value: Any, field_name: str) -> List[str]:
        if not isinstance(value, list):
            raise ValueError(f"{field_name} must be a list")
        modes = [str(item) for item in value]
        if len(modes) != len(REPORT_VIEW_MODES) or set(modes) != set(REPORT_VIEW_MODES):
            raise ValueError(f"{field_name} must contain each report view exactly once")
        return modes

    @staticmethod
    def _parse_report_default_view(value: Any) -> str:
        mode = str(value or "split")
        return mode if mode in REPORT_VIEW_MODES else "split"

    @staticmethod
    def _validate_report_default_view(value: Any, field_name: str) -> str:
        mode = str(value or "")
        if mode not in REPORT_VIEW_MODES:
            raise ValueError(f"{field_name} must be a valid report view")
        return mode

    @staticmethod
    def _parse_difference_height_mode(value: Any) -> str:
        mode = str(value or "expected")
        return mode if mode in {"expected", "full"} else "expected"

    @staticmethod
    def _validate_difference_height_mode(value: Any, field_name: str) -> str:
        mode = str(value or "")
        if mode not in {"expected", "full"}:
            raise ValueError(f"{field_name} must be 'expected' or 'full'")
        return mode

    def get_free_comparisons_for_new_user(self) -> int:
        """Read free comparison default for new signups from DB."""
        try:
            db = self._get_db()
            try:
                repo = SystemConfigRepository(db)
                self._ensure_defaults(repo)
                value = repo.get_value(FREE_COMPARISONS_FOR_NEW_USER_KEY)

                parsed = self._parse_int(value or "", DEFAULT_FREE_COMPARISONS_FOR_NEW_USER)
                if parsed < 0:
                    repo.set_value(
                        FREE_COMPARISONS_FOR_NEW_USER_KEY,
                        str(DEFAULT_FREE_COMPARISONS_FOR_NEW_USER),
                        FREE_COMPARISONS_DESCRIPTION,
                    )
                    return DEFAULT_FREE_COMPARISONS_FOR_NEW_USER

                return parsed
            finally:
                db.close()
        except Exception as exc:
            logger.error("Failed to read free comparisons config: %s", exc)
            return DEFAULT_FREE_COMPARISONS_FOR_NEW_USER

    def update_free_comparisons_for_new_user(self, value: int) -> int:
        """Update free comparison default for future signups."""
        if value < 0:
            raise ValueError("free_comparisons_for_new_user must be non-negative")

        db = self._get_db()
        try:
            repo = SystemConfigRepository(db)
            self._ensure_defaults(repo)
            repo.set_value(
                FREE_COMPARISONS_FOR_NEW_USER_KEY,
                str(value),
                FREE_COMPARISONS_DESCRIPTION,
            )
            return value
        finally:
            db.close()

    def get_admin_comparison_limit(self) -> int:
        """Read default admin comparison limit from DB config."""
        db = self._get_db()
        try:
            repo = SystemConfigRepository(db)
            self._ensure_defaults(repo)
            value = repo.get_value(ADMIN_COMPARISON_LIMIT_KEY, str(DEFAULT_ADMIN_COMPARISON_LIMIT))
            parsed = self._parse_int(value or "", DEFAULT_ADMIN_COMPARISON_LIMIT)
            return max(parsed, 0)
        finally:
            db.close()

    def get_figma_request_cooldown_seconds(self) -> int:
        """Read Figma cooldown window in seconds from DB config."""
        db = self._get_db()
        try:
            repo = SystemConfigRepository(db)
            self._ensure_defaults(repo)
            value = repo.get_value(FIGMA_REQUEST_COOLDOWN_SECONDS_KEY, str(max(DEFAULT_FIGMA_REQUEST_COOLDOWN_SECONDS, 0)))
            parsed = self._parse_int(value or "", max(DEFAULT_FIGMA_REQUEST_COOLDOWN_SECONDS, 0))
            return max(parsed, 0)
        finally:
            db.close()

    def get_max_issue_previews(self) -> int:
        """Read max issue evidence preview count from DB config."""
        db = self._get_db()
        try:
            repo = SystemConfigRepository(db)
            self._ensure_defaults(repo)
            value = repo.get_value(MAX_ISSUE_PREVIEWS_KEY, str(max(DEFAULT_MAX_ISSUE_PREVIEWS, 1)))
            parsed = self._parse_int(value or "", max(DEFAULT_MAX_ISSUE_PREVIEWS, 1))
            return max(parsed, 1)
        finally:
            db.close()

    def get_comparison_engine_v2(self) -> bool:
        """Whether the align-v1 engine is enabled, without needing a redeploy."""
        db = self._get_db()
        try:
            repo = SystemConfigRepository(db)
            self._ensure_defaults(repo)
            value = repo.get_value(
                COMPARISON_ENGINE_V2_KEY,
                "true" if DEFAULT_COMPARISON_ENGINE_V2 else "false",
            )
            return self._parse_bool(value or "", DEFAULT_COMPARISON_ENGINE_V2)
        finally:
            db.close()

    def get_admin_config(self) -> Dict[str, Any]:
        """Return admin-editable config values."""
        db = self._get_db()
        try:
            repo = SystemConfigRepository(db)
            self._ensure_defaults(repo)

            free_limit = self._parse_int(
                repo.get_value(FREE_COMPARISONS_FOR_NEW_USER_KEY, str(DEFAULT_FREE_COMPARISONS_FOR_NEW_USER)) or "",
                DEFAULT_FREE_COMPARISONS_FOR_NEW_USER,
            )
            admin_limit = self._parse_int(
                repo.get_value(ADMIN_COMPARISON_LIMIT_KEY, str(DEFAULT_ADMIN_COMPARISON_LIMIT)) or "",
                DEFAULT_ADMIN_COMPARISON_LIMIT,
            )
            figma_request_cooldown_seconds = self._parse_int(
                repo.get_value(FIGMA_REQUEST_COOLDOWN_SECONDS_KEY, str(max(DEFAULT_FIGMA_REQUEST_COOLDOWN_SECONDS, 0))) or "",
                max(DEFAULT_FIGMA_REQUEST_COOLDOWN_SECONDS, 0),
            )
            max_issue_previews = self._parse_int(
                repo.get_value(MAX_ISSUE_PREVIEWS_KEY, str(max(DEFAULT_MAX_ISSUE_PREVIEWS, 1))) or "",
                max(DEFAULT_MAX_ISSUE_PREVIEWS, 1),
            )
            default_figma_source = str(repo.get_value(DEFAULT_FIGMA_SOURCE_KEY, "link") or "link").strip().lower()
            if default_figma_source not in {"link", "upload"}:
                default_figma_source = "link"
            default_implementation_target = str(repo.get_value(DEFAULT_IMPLEMENTATION_TARGET_KEY, "website") or "website").strip().lower()
            if default_implementation_target not in {"website", "app"}:
                default_implementation_target = "website"
            show_crop_screenshot_controls = self._parse_bool(
                repo.get_value(SHOW_CROP_SCREENSHOT_CONTROLS_KEY, "false") or "false",
                False,
            )
            show_crop_figma_status_bar_control = self._parse_bool(
                repo.get_value(SHOW_CROP_FIGMA_STATUS_BAR_CONTROL_KEY, "false") or "false",
                False,
            )
            comparison_engine_v2 = self._parse_bool(
                repo.get_value(
                    COMPARISON_ENGINE_V2_KEY,
                    "true" if DEFAULT_COMPARISON_ENGINE_V2 else "false",
                )
                or "false",
                DEFAULT_COMPARISON_ENGINE_V2,
            )
            default_select_all_crop_controls = self._parse_bool(
                repo.get_value(DEFAULT_SELECT_ALL_CROP_CONTROLS_KEY, "false") or "false",
                False,
            ) and show_crop_screenshot_controls and show_crop_figma_status_bar_control
            show_continue_with_google = self._parse_bool(
                repo.get_value(SHOW_CONTINUE_WITH_GOOGLE_KEY, "true") or "true",
                True,
            )
            website_report_view_order = self._parse_report_view_order(
                repo.get_value(WEBSITE_REPORT_VIEW_ORDER_KEY, DEFAULT_REPORT_VIEW_ORDER) or DEFAULT_REPORT_VIEW_ORDER
            )
            website_report_default_view = self._parse_report_default_view(
                repo.get_value(WEBSITE_REPORT_DEFAULT_VIEW_KEY, "split")
            )
            app_report_view_order = self._parse_report_view_order(
                repo.get_value(APP_REPORT_VIEW_ORDER_KEY, DEFAULT_REPORT_VIEW_ORDER) or DEFAULT_REPORT_VIEW_ORDER
            )
            app_report_default_view = self._parse_report_default_view(
                repo.get_value(APP_REPORT_DEFAULT_VIEW_KEY, "split")
            )
            website_difference_height_mode = self._parse_difference_height_mode(
                repo.get_value(WEBSITE_DIFFERENCE_HEIGHT_MODE_KEY, "expected")
            )
            app_difference_height_mode = self._parse_difference_height_mode(
                repo.get_value(APP_DIFFERENCE_HEIGHT_MODE_KEY, "expected")
            )

            return {
                "free_comparisons_for_new_user": max(free_limit, 0),
                "admin_comparison_limit": max(admin_limit, 0),
                "figma_request_cooldown_seconds": max(figma_request_cooldown_seconds, 0),
                "max_issue_previews": max(max_issue_previews, 1),
                "default_figma_source": default_figma_source,
                "default_implementation_target": default_implementation_target,
                "show_crop_screenshot_controls": show_crop_screenshot_controls,
                "show_crop_figma_status_bar_control": show_crop_figma_status_bar_control,
                "comparison_engine_v2": comparison_engine_v2,
                "default_select_all_crop_controls": default_select_all_crop_controls,
                "show_continue_with_google": show_continue_with_google,
                "website_report_view_order": website_report_view_order,
                "website_report_default_view": website_report_default_view,
                "website_difference_height_mode": website_difference_height_mode,
                "app_report_view_order": app_report_view_order,
                "app_report_default_view": app_report_default_view,
                "app_difference_height_mode": app_difference_height_mode,
            }
        finally:
            db.close()

    def get_comparison_form_defaults(self) -> Dict[str, Any]:
        config = self.get_admin_config()
        return {
            "default_figma_source": config["default_figma_source"],
            "default_implementation_target": config["default_implementation_target"],
            "show_crop_screenshot_controls": config["show_crop_screenshot_controls"],
            "show_crop_figma_status_bar_control": config["show_crop_figma_status_bar_control"],
            "default_select_all_crop_controls": config["default_select_all_crop_controls"],
            "show_continue_with_google": config["show_continue_with_google"],
        }

    def get_report_view_defaults(self) -> Dict[str, Any]:
        config = self.get_admin_config()
        return {
            "website": {
                "order": config["website_report_view_order"],
                "default_view": config["website_report_default_view"],
                "difference_height_mode": config["website_difference_height_mode"],
            },
            "app": {
                "order": config["app_report_view_order"],
                "default_view": config["app_report_default_view"],
                "difference_height_mode": config["app_difference_height_mode"],
            },
        }

    def update_admin_config(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Update admin-editable configuration values."""
        free_limit = payload["free_comparisons_for_new_user"]
        if free_limit < 0:
            raise ValueError("free_comparisons_for_new_user must be non-negative")

        admin_comparison_limit = payload["admin_comparison_limit"]
        if admin_comparison_limit < 0:
            raise ValueError("admin_comparison_limit must be non-negative")

        figma_request_cooldown_seconds = payload["figma_request_cooldown_seconds"]
        if figma_request_cooldown_seconds < 0:
            raise ValueError("figma_request_cooldown_seconds must be non-negative")

        max_issue_previews = payload["max_issue_previews"]
        if max_issue_previews < 1:
            raise ValueError("max_issue_previews must be at least 1")

        default_figma_source = str(payload.get("default_figma_source") or "link").strip().lower()
        if default_figma_source not in {"link", "upload"}:
            raise ValueError("default_figma_source must be 'link' or 'upload'")

        default_implementation_target = str(payload.get("default_implementation_target") or "website").strip().lower()
        if default_implementation_target not in {"website", "app"}:
            raise ValueError("default_implementation_target must be 'website' or 'app'")

        show_crop_screenshot_controls = bool(payload.get("show_crop_screenshot_controls", False))
        show_crop_figma_status_bar_control = bool(payload.get("show_crop_figma_status_bar_control", False))
        # None/absent means "leave alone", not "disable" -- an older admin client that
        # does not know about this key must not silently turn the engine off.
        engine_v2 = payload.get("comparison_engine_v2")
        default_select_all_crop_controls = (
            bool(payload.get("default_select_all_crop_controls", False))
            and show_crop_screenshot_controls
            and show_crop_figma_status_bar_control
        )
        show_continue_with_google = bool(payload.get("show_continue_with_google", True))
        website_report_view_order = self._validate_report_view_order(
            payload.get("website_report_view_order"),
            "website_report_view_order",
        )
        website_report_default_view = self._validate_report_default_view(
            payload.get("website_report_default_view"),
            "website_report_default_view",
        )
        app_report_view_order = self._validate_report_view_order(
            payload.get("app_report_view_order"),
            "app_report_view_order",
        )
        app_report_default_view = self._validate_report_default_view(
            payload.get("app_report_default_view"),
            "app_report_default_view",
        )
        website_difference_height_mode = self._validate_difference_height_mode(
            payload.get("website_difference_height_mode"),
            "website_difference_height_mode",
        )
        app_difference_height_mode = self._validate_difference_height_mode(
            payload.get("app_difference_height_mode"),
            "app_difference_height_mode",
        )

        db = self._get_db()
        try:
            repo = SystemConfigRepository(db)
            self._ensure_defaults(repo)

            repo.set_value(FREE_COMPARISONS_FOR_NEW_USER_KEY, str(free_limit), FREE_COMPARISONS_DESCRIPTION)
            repo.set_value(ADMIN_COMPARISON_LIMIT_KEY, str(admin_comparison_limit), ADMIN_COMPARISON_LIMIT_DESCRIPTION)
            repo.set_value(
                FIGMA_REQUEST_COOLDOWN_SECONDS_KEY,
                str(figma_request_cooldown_seconds),
                FIGMA_REQUEST_COOLDOWN_SECONDS_DESCRIPTION,
            )
            repo.set_value(
                MAX_ISSUE_PREVIEWS_KEY,
                str(max_issue_previews),
                MAX_ISSUE_PREVIEWS_DESCRIPTION,
            )
            repo.set_value(DEFAULT_FIGMA_SOURCE_KEY, default_figma_source, DEFAULT_FIGMA_SOURCE_DESCRIPTION)
            repo.set_value(DEFAULT_IMPLEMENTATION_TARGET_KEY, default_implementation_target, DEFAULT_IMPLEMENTATION_TARGET_DESCRIPTION)
            repo.set_value(
                SHOW_CROP_SCREENSHOT_CONTROLS_KEY,
                "true" if show_crop_screenshot_controls else "false",
                SHOW_CROP_SCREENSHOT_CONTROLS_DESCRIPTION,
            )
            repo.set_value(
                SHOW_CROP_FIGMA_STATUS_BAR_CONTROL_KEY,
                "true" if show_crop_figma_status_bar_control else "false",
                SHOW_CROP_FIGMA_STATUS_BAR_CONTROL_DESCRIPTION,
            )
            if engine_v2 is not None:
                repo.set_value(
                    COMPARISON_ENGINE_V2_KEY,
                    "true" if bool(engine_v2) else "false",
                    COMPARISON_ENGINE_V2_DESCRIPTION,
                )
            repo.set_value(
                DEFAULT_SELECT_ALL_CROP_CONTROLS_KEY,
                "true" if default_select_all_crop_controls else "false",
                DEFAULT_SELECT_ALL_CROP_CONTROLS_DESCRIPTION,
            )
            repo.set_value(
                SHOW_CONTINUE_WITH_GOOGLE_KEY,
                "true" if show_continue_with_google else "false",
                SHOW_CONTINUE_WITH_GOOGLE_DESCRIPTION,
            )
            repo.set_value(
                WEBSITE_REPORT_VIEW_ORDER_KEY,
                ",".join(website_report_view_order),
                WEBSITE_REPORT_VIEW_ORDER_DESCRIPTION,
            )
            repo.set_value(
                WEBSITE_REPORT_DEFAULT_VIEW_KEY,
                website_report_default_view,
                WEBSITE_REPORT_DEFAULT_VIEW_DESCRIPTION,
            )
            repo.set_value(
                APP_REPORT_VIEW_ORDER_KEY,
                ",".join(app_report_view_order),
                APP_REPORT_VIEW_ORDER_DESCRIPTION,
            )
            repo.set_value(
                APP_REPORT_DEFAULT_VIEW_KEY,
                app_report_default_view,
                APP_REPORT_DEFAULT_VIEW_DESCRIPTION,
            )
            repo.set_value(
                WEBSITE_DIFFERENCE_HEIGHT_MODE_KEY,
                website_difference_height_mode,
                WEBSITE_DIFFERENCE_HEIGHT_MODE_DESCRIPTION,
            )
            repo.set_value(
                APP_DIFFERENCE_HEIGHT_MODE_KEY,
                app_difference_height_mode,
                APP_DIFFERENCE_HEIGHT_MODE_DESCRIPTION,
            )
            return self.get_admin_config()
        finally:
            db.close()


system_config_service = SystemConfigService()
