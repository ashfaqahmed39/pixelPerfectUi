"""Human-friendly report formatting service for the report User View."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Tuple

import httpx

from app.config import get_settings
from app.models.schemas import (
    DiffReport,
    UserViewIssue,
    UserViewReportResponse,
    UserViewSection,
    UserViewSeverity,
    UserViewSummary,
)

logger = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "user_view_formatter_prompt.txt"
HEX_COLOR_PATTERN = re.compile(r"#([0-9a-fA-F]{3,8})")
SUMMARY_LINE_PATTERNS = {
    "critical": re.compile(r"^Critical Issues:\s*(\d+)(?:\s*\((.+)\))?\s*$", re.MULTILINE),
    "warning": re.compile(r"^Warnings:\s*(\d+)(?:\s*\((.+)\))?\s*$", re.MULTILINE),
    "info": re.compile(r"^Info:\s*(\d+)(?:\s*\((.+)\))?\s*$", re.MULTILINE),
}
IMPACT_LINE_PATTERN = re.compile(r"^Impact:\s*(.+)$", re.MULTILINE)
SECTION_HEADER_PATTERNS = {
    "critical": re.compile(r"^🔴\s*Critical Issues\s*\((\d+)\)\s*$"),
    "warning": re.compile(r"^⚠️\s*Warnings\s*\((\d+)\)\s*$"),
    "info": re.compile(r"^ℹ️\s*Info\s*\((\d+)\)\s*$"),
}
ITEM_TITLE_PATTERN = re.compile(r"^\d+\.\s+(.+)$")
ITEM_FIELD_PATTERN = re.compile(r"^(Selector|Issue|Figma|Website):\s*(.+)$")
SEVERITY_ORDER = ["critical", "warning", "info"]
DEFAULT_GEMINI_MODELS = (
    "gemini-1.5-flash",
    "gemini-1.5-flash-latest",
    "gemini-2.0-flash",
)
DEFAULT_GEMINI_API_VERSIONS = ("v1beta", "v1")
MAX_FAILURE_DETAILS = 6
GENERIC_ELEMENT_NAME_PATTERN = re.compile(
    r"^(ellipse|vector|frame|group|rectangle|line|polygon|star|component|instance|text|path|shape|layer)(?:\s+\d+)?$",
    re.IGNORECASE,
)


@dataclass
class FormatterResult:
    """Result from a provider formatter call."""

    markdown: str
    provider: str


class ReportFormatterProvider(Protocol):
    """Provider contract for AI-powered report formatting."""

    async def format_report(self, raw_report: Dict[str, Any]) -> FormatterResult:
        ...


class GeminiReportFormatterProvider:
    """Gemini-based provider with API-key fallback support."""

    def __init__(self) -> None:
        cfg = get_settings()
        self._model = cfg.GEMINI_MODEL
        self._models = self._resolve_models(cfg)
        self._api_versions = self._resolve_api_versions(cfg)
        self._timeout = max(5, cfg.GEMINI_TIMEOUT_SECONDS)
        self._prompt = self._load_prompt()

    async def format_report(self, raw_report: Dict[str, Any]) -> FormatterResult:
        api_keys = self._get_api_keys()
        if not api_keys:
            raise RuntimeError("Gemini API keys are not configured.")

        request_text = (
            f"{self._prompt}\n\n"
            "Raw visual diff input:\n"
            f"{json.dumps(raw_report, ensure_ascii=False, indent=2)}"
        )

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": request_text}],
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
            },
        }

        failures: List[str] = []
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            for key_index, api_key in enumerate(api_keys, start=1):
                discovered_models = await self._discover_available_models(client, api_key)
                candidate_models = self._resolve_candidate_models(discovered_models)
                if not candidate_models:
                    failures.append(
                        f"key{key_index} no_model_candidates_found "
                        f"(configured={','.join(self._models) or 'none'})"
                    )
                    continue

                rotate_key = False
                for model in candidate_models:
                    if rotate_key:
                        break

                    for api_version in self._api_versions:
                        endpoint = (
                            f"https://generativelanguage.googleapis.com/{api_version}/models/"
                            f"{model}:generateContent?key={api_key}"
                        )
                        try:
                            response = await client.post(endpoint, json=payload)
                            response.raise_for_status()
                            markdown = self._extract_markdown(response.json())
                            if not markdown:
                                raise RuntimeError("Gemini returned an empty report.")

                            return FormatterResult(
                                markdown=markdown.strip(),
                                provider=f"gemini:key{key_index}:model:{model}",
                            )
                        except httpx.HTTPStatusError as exc:
                            failure = self._format_http_failure(
                                key_index=key_index,
                                model=model,
                                api_version=api_version,
                                response=exc.response,
                            )
                            failures.append(failure)
                            logger.warning(
                                "Gemini request failed for user-view formatting: %s",
                                failure,
                            )
                            if exc.response.status_code in {401, 403, 429}:
                                rotate_key = True
                                break
                        except httpx.RequestError as exc:
                            failure = (
                                f"key{key_index} model={model} api={api_version} "
                                f"network_error={type(exc).__name__}"
                            )
                            failures.append(failure)
                            logger.warning(
                                "Gemini request failed for user-view formatting: %s",
                                failure,
                            )
                        except Exception as exc:  # noqa: BLE001
                            failure = (
                                f"key{key_index} model={model} api={api_version} "
                                f"{type(exc).__name__}: {exc}"
                            )
                            failures.append(failure)
                            logger.warning(
                                "Gemini request failed for user-view formatting: %s",
                                failure,
                            )

        raise RuntimeError(self._summarize_failures(failures))

    @staticmethod
    def _resolve_models(cfg: Any) -> List[str]:
        configured_models: List[str] = []

        sources = [cfg.GEMINI_MODEL, cfg.GEMINI_MODELS, os.getenv("GEMINI_MODELS")]
        for source in sources:
            if not source:
                continue
            if isinstance(source, str):
                configured_models.extend(model.strip() for model in source.split(",") if model.strip())

        configured_models.extend(DEFAULT_GEMINI_MODELS)
        return list(dict.fromkeys(configured_models))

    @staticmethod
    def _resolve_api_versions(cfg: Any) -> List[str]:
        configured: List[str] = []
        sources = [cfg.GEMINI_API_VERSIONS, os.getenv("GEMINI_API_VERSIONS")]
        for source in sources:
            if source:
                configured.extend(version.strip() for version in source.split(",") if version.strip())

        if not configured:
            configured = list(DEFAULT_GEMINI_API_VERSIONS)

        return list(dict.fromkeys(configured))

    @staticmethod
    def _extract_error_message(response: httpx.Response) -> str:
        try:
            payload = response.json()
            error_obj = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(error_obj, dict):
                message = error_obj.get("message")
                if message:
                    first_line = str(message).splitlines()[0].strip()
                    return first_line[:240]
        except Exception:  # noqa: BLE001
            pass
        return (response.reason_phrase or "request failed")[:240]

    def _format_http_failure(
        self,
        key_index: int,
        model: str,
        api_version: str,
        response: httpx.Response,
    ) -> str:
        return (
            f"key{key_index} model={model} api={api_version} "
            f"status={response.status_code} error={self._extract_error_message(response)}"
        )

    def _resolve_candidate_models(self, discovered_models: List[str]) -> List[str]:
        if not discovered_models:
            return self._models

        configured_available = [model for model in self._models if model in discovered_models]
        if configured_available:
            return configured_available

        flash_models = [model for model in discovered_models if "flash" in model]
        if flash_models:
            return flash_models[:3]

        return discovered_models[:3]

    @staticmethod
    def _normalize_model_name(name: str) -> str:
        normalized = name.strip()
        if normalized.startswith("models/"):
            return normalized[len("models/"):]
        return normalized

    def _extract_models_from_list_response(self, payload: Dict[str, Any]) -> List[str]:
        items = payload.get("models")
        if not isinstance(items, list):
            return []

        discovered: List[str] = []
        for item in items:
            if not isinstance(item, dict):
                continue

            methods = item.get("supportedGenerationMethods") or []
            if not isinstance(methods, list) or "generateContent" not in methods:
                continue

            model_name = item.get("name")
            if not isinstance(model_name, str) or not model_name.strip():
                continue
            discovered.append(self._normalize_model_name(model_name))

        return list(dict.fromkeys(discovered))

    async def _discover_available_models(
        self,
        client: httpx.AsyncClient,
        api_key: str,
    ) -> List[str]:
        discovered: List[str] = []
        for api_version in self._api_versions:
            endpoint = f"https://generativelanguage.googleapis.com/{api_version}/models?key={api_key}"
            try:
                response = await client.get(endpoint)
                response.raise_for_status()
                payload = response.json()
                discovered.extend(self._extract_models_from_list_response(payload))
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in {401, 403}:
                    break
            except Exception:  # noqa: BLE001
                continue

        return list(dict.fromkeys(discovered))

    @staticmethod
    def _summarize_failures(failures: List[str]) -> str:
        if not failures:
            return "All Gemini keys failed."

        if len(failures) <= MAX_FAILURE_DETAILS:
            return "All Gemini keys failed. " + " | ".join(failures)

        shown = " | ".join(failures[:MAX_FAILURE_DETAILS])
        remaining = len(failures) - MAX_FAILURE_DETAILS
        return f"All Gemini keys failed. {shown} | ... ({remaining} more)"

    def _get_api_keys(self) -> List[str]:
        cfg = get_settings()
        keys = [
            cfg.GEMINI_API_KEY_1,
            cfg.GEMINI_API_KEY_2,
            cfg.GEMINI_API_KEY_3,
            os.getenv("GEMINI_API_KEY_1"),
            os.getenv("GEMINI_API_KEY_2"),
            os.getenv("GEMINI_API_KEY_3"),
            os.getenv("GEMINI_API_KEY"),
        ]
        configured = [key.strip() for key in keys if key and key.strip()]

        # Optional extension point for more providers/keys in future.
        extra_keys_sources = [cfg.GEMINI_API_KEYS, os.getenv("GEMINI_API_KEYS")]
        for source in extra_keys_sources:
            if source:
                configured.extend([key.strip() for key in source.split(",") if key.strip()])

        # Preserve insertion order while removing duplicates
        deduped = list(dict.fromkeys(configured))

        return deduped

    @staticmethod
    def _extract_markdown(payload: Dict[str, Any]) -> str:
        candidates = payload.get("candidates") or []
        if not candidates:
            raise RuntimeError("Gemini returned no candidates.")

        first_candidate = candidates[0]
        content = first_candidate.get("content") or {}
        parts = content.get("parts") or []
        collected: List[str] = []

        for part in parts:
            if isinstance(part, dict) and part.get("text"):
                collected.append(str(part["text"]))

        return "\n".join(collected).strip()

    @staticmethod
    def _load_prompt() -> str:
        if not PROMPT_PATH.exists():
            raise RuntimeError(f"Prompt file not found: {PROMPT_PATH}")
        return PROMPT_PATH.read_text(encoding="utf-8").strip()


class UserViewReportService:
    """Transforms raw diff reports into human-friendly user-view output."""

    def __init__(self) -> None:
        self._providers: Dict[str, ReportFormatterProvider] = {
            "gemini": GeminiReportFormatterProvider(),
        }
        self._cache: Dict[str, Tuple[str, UserViewReportResponse]] = {}

    async def generate_user_view_report(self, job_id: str, report: DiffReport) -> UserViewReportResponse:
        signature = self._compute_signature(report)
        cached = self._cache.get(job_id)
        if cached and cached[0] == signature:
            return cached[1]

        fallback_summary = self._build_summary_from_raw(report)
        fallback_sections = self._build_sections_from_raw(report)
        fallback_markdown = self._build_markdown(fallback_summary, fallback_sections)
        fallback_response = UserViewReportResponse(
            job_id=job_id,
            status="ready",
            markdown=fallback_markdown,
            summary=fallback_summary,
            sections=fallback_sections,
            error=None,
            provider="raw",
        )

        cfg = get_settings()
        provider_name = (cfg.REPORT_FORMATTER_PROVIDER or "gemini").strip().lower()
        if provider_name in {"none", "disabled", "off", "raw"}:
            self._cache[job_id] = (signature, fallback_response)
            return fallback_response

        provider = self._providers.get(provider_name)
        if not provider:
            logger.warning("Unsupported report formatter provider '%s'; using raw fallback", provider_name)
            self._cache[job_id] = (signature, fallback_response)
            return fallback_response

        try:
            raw_payload = self._build_ai_input_payload(report)
            formatted_result = await provider.format_report(raw_payload)
            parsed_summary, parsed_sections = self._parse_ai_markdown(
                markdown=formatted_result.markdown,
                report=report,
                fallback_summary=fallback_summary,
            )

            response = UserViewReportResponse(
                job_id=job_id,
                status="ready",
                markdown=formatted_result.markdown,
                summary=parsed_summary,
                sections=parsed_sections,
                error=None,
                provider=formatted_result.provider,
            )
            self._cache[job_id] = (signature, response)
            return response
        except RuntimeError as exc:
            logger.warning("User-view formatter failed for %s (%s); using raw fallback", job_id, exc)
            self._cache[job_id] = (signature, fallback_response)
            return fallback_response
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to build user-view report for %s: %s", job_id, exc, exc_info=True)
            self._cache[job_id] = (signature, fallback_response)
            return fallback_response

    @staticmethod
    def _compute_signature(report: DiffReport) -> str:
        payload = report.model_dump(mode="json")
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        return digest

    def _build_ai_input_payload(self, report: DiffReport) -> Dict[str, Any]:
        report_data = report.model_dump(mode="json")
        differences = []
        for diff in report_data.get("differences", []):
            differences.append(
                {
                    "id": diff.get("id"),
                    "type": diff.get("type"),
                    "severity": diff.get("severity"),
                    "element_selector": diff.get("element_selector"),
                    "element_name": diff.get("element_name"),
                    "description": diff.get("description"),
                    "figma_value": diff.get("figma_value"),
                    "website_value": diff.get("website_value"),
                    "delta": diff.get("delta"),
                }
            )

        return {
            "job_id": report_data.get("job_id"),
            "summary": report_data.get("summary", {}),
            "differences": differences,
        }

    def _parse_ai_markdown(
        self,
        markdown: str,
        report: DiffReport,
        fallback_summary: UserViewSummary,
    ) -> Tuple[UserViewSummary, List[UserViewSection]]:
        expected_counts = {
            "critical": report.summary.critical,
            "warning": report.summary.warnings,
            "info": report.summary.info,
        }

        parsed_summary_counts: Dict[str, Optional[int]] = {
            "critical": None,
            "warning": None,
            "info": None,
        }

        for severity, pattern in SUMMARY_LINE_PATTERNS.items():
            match = pattern.search(markdown)
            if match:
                parsed_summary_counts[severity] = int(match.group(1))

        for severity, count in parsed_summary_counts.items():
            if count is not None and count != expected_counts[severity]:
                raise ValueError(
                    f"AI summary count mismatch for {severity}: expected {expected_counts[severity]}, got {count}"
                )

        section_header_counts: Dict[str, Optional[int]] = {
            "critical": None,
            "warning": None,
            "info": None,
        }
        issue_buckets: Dict[str, List[Dict[str, Optional[str]]]] = {
            "critical": [],
            "warning": [],
            "info": [],
        }

        lines = [line.strip() for line in markdown.splitlines() if line.strip()]
        current_severity: Optional[str] = None
        current_issue: Optional[Dict[str, Optional[str]]] = None

        def flush_issue() -> None:
            nonlocal current_issue
            if not current_severity or not current_issue:
                return
            if not current_issue.get("issue"):
                current_issue["issue"] = current_issue.get("title") or "Issue detected"
            issue_buckets[current_severity].append(current_issue)
            current_issue = None

        for line in lines:
            matched_section = False
            for severity, pattern in SECTION_HEADER_PATTERNS.items():
                section_match = pattern.match(line)
                if section_match:
                    flush_issue()
                    current_severity = severity
                    section_header_counts[severity] = int(section_match.group(1))
                    matched_section = True
                    break
            if matched_section:
                continue

            item_match = ITEM_TITLE_PATTERN.match(line)
            if item_match and current_severity:
                flush_issue()
                current_issue = {
                    "title": item_match.group(1).strip(),
                    "selector": None,
                    "issue": None,
                    "figma": None,
                    "website": None,
                }
                continue

            field_match = ITEM_FIELD_PATTERN.match(line)
            if field_match and current_issue:
                key = field_match.group(1).lower()
                value = field_match.group(2).strip()
                if key == "selector":
                    current_issue["selector"] = value
                elif key == "issue":
                    current_issue["issue"] = self._normalize_hex_colors(value)
                elif key == "figma":
                    current_issue["figma"] = self._normalize_hex_colors(value)
                elif key == "website":
                    current_issue["website"] = self._normalize_hex_colors(value)

        flush_issue()

        for severity in SEVERITY_ORDER:
            if section_header_counts[severity] is not None and section_header_counts[severity] != expected_counts[severity]:
                raise ValueError(
                    f"AI section heading mismatch for {severity}: "
                    f"expected {expected_counts[severity]}, got {section_header_counts[severity]}"
                )

            actual_count = len(issue_buckets[severity])
            if actual_count != expected_counts[severity]:
                raise ValueError(
                    f"AI section issue count mismatch for {severity}: expected {expected_counts[severity]}, got {actual_count}"
                )

        impact = fallback_summary.impact
        impact_match = IMPACT_LINE_PATTERN.search(markdown)
        if impact_match:
            impact = impact_match.group(1).strip()

        summary = UserViewSummary(
            critical=expected_counts["critical"],
            warnings=expected_counts["warning"],
            info=expected_counts["info"],
            critical_breakdown=fallback_summary.critical_breakdown,
            warning_breakdown=fallback_summary.warning_breakdown,
            info_breakdown=fallback_summary.info_breakdown,
            impact=impact,
        )

        sections = [
            UserViewSection(
                severity=UserViewSeverity.CRITICAL,
                count=expected_counts["critical"],
                issues=[self._issue_from_parsed(item) for item in issue_buckets["critical"]],
            ),
            UserViewSection(
                severity=UserViewSeverity.WARNING,
                count=expected_counts["warning"],
                issues=[self._issue_from_parsed(item) for item in issue_buckets["warning"]],
            ),
            UserViewSection(
                severity=UserViewSeverity.INFO,
                count=expected_counts["info"],
                issues=[self._issue_from_parsed(item) for item in issue_buckets["info"]],
            ),
        ]

        return summary, sections

    def _build_summary_from_raw(self, report: DiffReport) -> UserViewSummary:
        breakdowns = {
            "critical": {},
            "warning": {},
            "info": {},
        }

        for diff in report.differences:
            severity = self._normalize_severity(self._read_diff(diff, "severity"))
            diff_type = self._normalize_label(self._read_diff(diff, "type"))
            bucket = breakdowns[severity]
            bucket[diff_type] = bucket.get(diff_type, 0) + 1

        return UserViewSummary(
            critical=report.summary.critical,
            warnings=report.summary.warnings,
            info=report.summary.info,
            critical_breakdown=breakdowns["critical"],
            warning_breakdown=breakdowns["warning"],
            info_breakdown=breakdowns["info"],
            impact=self._build_fallback_impact(report),
        )

    def _build_sections_from_raw(self, report: DiffReport) -> List[UserViewSection]:
        grouped: Dict[str, List[UserViewIssue]] = {
            "critical": [],
            "warning": [],
            "info": [],
        }

        for diff in report.differences:
            severity = self._normalize_severity(self._read_diff(diff, "severity"))
            grouped[severity].append(
                UserViewIssue(
                    title=self._build_issue_title(diff),
                    selector=self._optional_string(self._read_diff(diff, "element_selector")),
                    issue=self._normalize_hex_colors(
                        self._optional_string(self._read_diff(diff, "description")) or "Difference detected."
                    ),
                    figma=self._stringify_value(self._read_diff(diff, "figma_value")),
                    website=self._stringify_value(self._read_diff(diff, "website_value")),
                )
            )

        return [
            UserViewSection(
                severity=UserViewSeverity.CRITICAL,
                count=report.summary.critical,
                issues=grouped["critical"],
            ),
            UserViewSection(
                severity=UserViewSeverity.WARNING,
                count=report.summary.warnings,
                issues=grouped["warning"],
            ),
            UserViewSection(
                severity=UserViewSeverity.INFO,
                count=report.summary.info,
                issues=grouped["info"],
            ),
        ]

    def _build_markdown(self, summary: UserViewSummary, sections: List[UserViewSection]) -> str:
        lines = [
            "✅ Summary",
            f"Critical Issues: {summary.critical} ({self._format_breakdown(summary.critical_breakdown)})",
            f"Warnings: {summary.warnings} ({self._format_breakdown(summary.warning_breakdown)})",
            f"Info: {summary.info} ({self._format_breakdown(summary.info_breakdown)})",
            "",
            f"Impact: {summary.impact}",
            "",
        ]

        title_map = {
            UserViewSeverity.CRITICAL: "🔴 Critical Issues",
            UserViewSeverity.WARNING: "⚠️ Warnings",
            UserViewSeverity.INFO: "ℹ️ Info",
        }

        for section in sections:
            lines.append(f"{title_map[section.severity]} ({section.count})")
            for index, issue in enumerate(section.issues, start=1):
                lines.append(f"{index}. {issue.title}")
                if issue.selector:
                    lines.append(f"Selector: {issue.selector}")
                lines.append(f"Issue: {issue.issue}")
                if issue.figma:
                    lines.append(f"Figma: {issue.figma}")
                if issue.website:
                    lines.append(f"Website: {issue.website}")
                lines.append("")

        return "\n".join(lines).strip()

    @staticmethod
    def _issue_from_parsed(item: Dict[str, Optional[str]]) -> UserViewIssue:
        return UserViewIssue(
            title=item.get("title") or "Issue",
            selector=item.get("selector"),
            issue=item.get("issue") or "Issue detected",
            figma=item.get("figma"),
            website=item.get("website"),
        )

    @staticmethod
    def _build_fallback_impact(report: DiffReport) -> str:
        if report.summary.critical > 0:
            return "Critical visual inconsistencies are present and should be fixed before release."
        if report.summary.warnings > 0:
            return "The UI is mostly aligned, with warnings that should be addressed for polish."
        return "Only informational visual differences were found with low release risk."

    def _build_issue_title(self, diff: Any) -> str:
        description = self._normalize_hex_colors(
            self._optional_string(self._read_diff(diff, "description")) or ""
        )
        selector = self._optional_string(self._read_diff(diff, "element_selector"))
        element_name = self._optional_string(self._read_diff(diff, "element_name"))
        diff_type = self._normalize_label(self._read_diff(diff, "type"))
        figma_value = self._optional_string(self._stringify_value(self._read_diff(diff, "figma_value")))

        font_title = self._build_font_issue_title(description, figma_value)
        if font_title:
            return font_title

        aspect = self._aspect_from_issue(description, diff_type)
        element_subject = self._subject_from_element_name(element_name)
        selector_subject = self._subject_from_selector(selector, description)
        subject = element_subject or selector_subject

        if subject and aspect:
            if subject.lower().endswith(aspect.lower()):
                return subject
            return f"{subject} {aspect}"
        if subject:
            return subject

        if diff_type == "typography":
            return "Typography Issue"
        if diff_type == "color":
            return "Color Issue"
        return f"{diff_type.title()} Issue"

    def _build_font_issue_title(self, description: str, figma_value: Optional[str]) -> Optional[str]:
        if "font family" not in description.lower():
            return None

        quote_match = re.search(r"[\"']([^\"']+)[\"']", description)
        font_name = quote_match.group(1).strip() if quote_match else None
        if not font_name and figma_value:
            font_name = figma_value.strip()

        if font_name:
            return f"Missing Font - {font_name}"
        return "Missing Font"

    def _aspect_from_issue(self, description: str, diff_type: str) -> Optional[str]:
        desc = description.lower()
        if "border color" in desc:
            return "Border"
        if "background color" in desc:
            return "Background"
        if "text color" in desc:
            return "Text"
        if "spacing" in desc or diff_type == "spacing":
            return "Spacing"
        if "dimension" in desc or diff_type == "dimension":
            return "Dimensions"
        if "layout" in desc or diff_type == "layout":
            return "Layout"
        if diff_type == "typography":
            return "Typography"
        if diff_type == "color":
            return "Color"
        return None

    def _subject_from_selector(self, selector: Optional[str], description: str) -> Optional[str]:
        if not selector:
            return None

        selector_lower = selector.lower()
        desc_lower = description.lower()

        if "#email" in selector_lower:
            return "Email Input"
        if "min-h-screen" in selector_lower and "w-full" in selector_lower:
            return "Page Background"
        if re.search(r"(^|[\s>])h1([.#\[:\s]|$)", selector_lower):
            return "Page Title Text"
        if re.search(r"(^|[\s>])a([.#\[:\s]|$)", selector_lower):
            if "login" in desc_lower or "font-medium" in selector_lower:
                return "Login Link Text"
            return "Link Text"
        if re.search(r"(^|[\s>])input([.#\[:\s]|$)", selector_lower):
            return "Input Field"
        if re.search(r"(^|[\s>])span([.#\[:\s]|$)", selector_lower):
            if "prefix" in desc_lower:
                return "Input Prefix Text"
            if "icon" in desc_lower or "vector" in desc_lower or "leading" in desc_lower:
                return "Input Icon / Leading Vector"
            return "Input Text"

        id_match = re.search(r"#([A-Za-z][A-Za-z0-9_-]*)", selector)
        if id_match:
            return self._humanize_identifier(id_match.group(1))

        return None

    def _subject_from_element_name(self, element_name: Optional[str]) -> Optional[str]:
        clean_name = self._clean_element_name(element_name)
        if not clean_name:
            return None

        normalized = clean_name.lower()
        if normalized == "prefix":
            return "Input Prefix Text"
        if normalized in {"vector", "icon", "leading vector"}:
            return "Input Icon / Leading Vector"
        if self._is_generic_element_name(normalized):
            return None

        return self._humanize_identifier(clean_name)

    @staticmethod
    def _clean_element_name(element_name: Optional[str]) -> Optional[str]:
        if not element_name:
            return None
        short_name = element_name.split(">")[-1].strip()
        short_name = short_name.split("[")[0].strip()
        short_name = short_name.strip("()[]{} ")
        short_name = re.sub(r"\s+", " ", short_name)
        return short_name or None

    @staticmethod
    def _is_generic_element_name(name: str) -> bool:
        return bool(GENERIC_ELEMENT_NAME_PATTERN.match(name))

    @staticmethod
    def _humanize_identifier(value: str) -> str:
        text = value.replace("_", " ").replace("-", " ")
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return ""
        return " ".join(word[:1].upper() + word[1:] for word in text.split(" "))

    @staticmethod
    def _read_diff(diff: Any, field: str) -> Any:
        if isinstance(diff, dict):
            return diff.get(field)
        return getattr(diff, field, None)

    @staticmethod
    def _normalize_severity(value: Any) -> str:
        if value is None:
            return "info"
        severity = value.value if hasattr(value, "value") else str(value)
        severity = severity.lower().strip()
        if severity not in {"critical", "warning", "info"}:
            return "info"
        return severity

    @staticmethod
    def _normalize_label(value: Any) -> str:
        if value is None:
            return "unknown"
        raw = value.value if hasattr(value, "value") else str(value)
        normalized = raw.replace("_", " ").strip().lower()
        return normalized or "unknown"

    @staticmethod
    def _optional_string(value: Any) -> Optional[str]:
        if value is None:
            return None
        text = str(value).strip()
        return text if text else None

    def _stringify_value(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                return None
            return self._normalize_hex_colors(normalized)
        if isinstance(value, (dict, list)):
            return self._normalize_hex_colors(
                json.dumps(value, ensure_ascii=False, separators=(",", ": "))
            )
        return self._normalize_hex_colors(str(value))

    @staticmethod
    def _normalize_hex_colors(text: str) -> str:
        return HEX_COLOR_PATTERN.sub(lambda m: f"#{m.group(1).upper()}", text)

    @staticmethod
    def _format_breakdown(breakdown: Dict[str, int]) -> str:
        if not breakdown:
            return "none"
        return ", ".join(
            f"{issue_type}: {count}"
            for issue_type, count in sorted(
                breakdown.items(),
                key=lambda item: (-item[1], item[0]),
            )
        )


user_view_report_service = UserViewReportService()
