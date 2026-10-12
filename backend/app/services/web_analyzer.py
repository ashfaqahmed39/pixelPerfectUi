"""Website analysis service using Playwright."""

from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from typing import Dict, List, Optional, Any, Callable, Awaitable
from pathlib import Path
from urllib.parse import urlparse, urlunparse
import asyncio
import json
import logging
import os
import re
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(os.environ.get("PROJECT_ROOT", Path.cwd())).resolve()


# Shared DOM extraction script. Used both by the standalone extract_dom_structure
# (which opens its own page) and by capture_screenshot (which reads the DOM off the
# same settled page the screenshot came from, so bounds match pixels).
_DOM_EXTRACTION_JS = """
    () => {
        // Tight bounding box of the glyphs an element renders directly, via a Range
        // over its own text nodes. A block-level <p>/<button> spans its container
        // (e.g. 320px) while the text inside may only be 95px wide — Figma TEXT
        // layers hug their glyphs, so comparing layout boxes against Figma text
        // boxes measures two different things and invents width mismatches.
        function glyphBounds(element, includeDescendants) {
            let box = null;

            function absorb(node) {
                if (!node.textContent || !node.textContent.trim()) return;
                const range = document.createRange();
                range.selectNodeContents(node);
                for (const r of Array.from(range.getClientRects())) {
                    if (r.width <= 0 || r.height <= 0) continue;
                    if (!box) {
                        box = { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
                    } else {
                        box.left = Math.min(box.left, r.left);
                        box.top = Math.min(box.top, r.top);
                        box.right = Math.max(box.right, r.right);
                        box.bottom = Math.max(box.bottom, r.bottom);
                    }
                }
            }

            function walk(el) {
                for (const node of el.childNodes) {
                    if (node.nodeType === Node.TEXT_NODE) {
                        absorb(node);
                    } else if (includeDescendants && node.nodeType === Node.ELEMENT_NODE) {
                        walk(node);
                    }
                }
            }

            walk(element);

            if (box) {
                return {
                    x: box.left,
                    y: box.top,
                    width: box.right - box.left,
                    height: box.bottom - box.top
                };
            }
            return includeDescendants ? null : measuredTextBounds(element);
        }

        function directTextBounds(element) {
            return glyphBounds(element, false);
        }

        // Glyphs of the element's ENTIRE text, descendants included. A logo authored
        // in Figma as one TEXT layer ("Kothon AI Suite") is often implemented as a
        // span containing a styled child span ("AI Suite"). The parent's *direct*
        // glyphs are then only "Kothon", so comparing that to the Figma layer's full
        // string measured two different strings and reported a width defect.
        function fullTextBounds(element) {
            return glyphBounds(element, true);
        }

        let _measureCtx = null;

        function measuredTextBounds(element) {
            const tag = element.tagName.toLowerCase();
            if (tag !== 'input' && tag !== 'textarea') return null;

            const text = element.value || element.getAttribute('placeholder') || '';
            if (!text.trim()) return null;

            const s = window.getComputedStyle(element);
            if (!_measureCtx) {
                _measureCtx = document.createElement('canvas').getContext('2d');
            }
            _measureCtx.font = s.font && s.font !== ''
                ? s.font
                : `${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;

            const width = _measureCtx.measureText(text).width;
            if (!(width > 0)) return null;

            const rect = element.getBoundingClientRect();
            const padLeft = parseFloat(s.paddingLeft) || 0;
            const padRight = parseFloat(s.paddingRight) || 0;
            const borderLeft = parseFloat(s.borderLeftWidth) || 0;
            const borderRight = parseFloat(s.borderRightWidth) || 0;
            const fontSize = parseFloat(s.fontSize) || 14;

            const contentLeft = rect.left + borderLeft + padLeft;
            const contentWidth = Math.max(
                0,
                rect.width - borderLeft - borderRight - padLeft - padRight
            );
            const drawn = Math.min(width, contentWidth || width);

            let x = contentLeft;
            const align = (s.textAlign || 'start').toLowerCase();
            if (align === 'center') {
                x = contentLeft + Math.max(0, (contentWidth - drawn) / 2);
            } else if (align === 'right' || align === 'end') {
                x = contentLeft + Math.max(0, contentWidth - drawn);
            }

            return {
                x: x,
                y: rect.top + (rect.height - fontSize) / 2,
                width: drawn,
                height: fontSize
            };
        }

        function extractElement(element) {
            if (element.nodeType !== Node.ELEMENT_NODE) {
                return null;
            }

            const computedStyle = window.getComputedStyle(element);
            const rect = element.getBoundingClientRect();

            return {
                tagName: element.tagName.toLowerCase(),
                id: element.id || null,
                ariaLabel: element.getAttribute('aria-label') || null,
                title: element.getAttribute('title') || null,
                // Inputs/images carry their visible text in attributes, not in
                // textContent. Without these, a Figma text layer matching a field's
                // placeholder can never be matched and is falsely reported missing.
                placeholder: element.getAttribute('placeholder') || null,
                alt: element.getAttribute('alt') || null,
                inputValue: (typeof element.value === 'string' && element.value) ? element.value : null,
                // Placeholder text is painted in the ::placeholder colour, not the
                // input's `color` (which styles typed text). Comparing a Figma
                // placeholder layer against `color` reported a colour defect on every
                // correctly-styled field.
                placeholderColor: (function () {
                    if (!element.getAttribute('placeholder')) return null;
                    try {
                        const ps = window.getComputedStyle(element, '::placeholder');
                        return (ps && ps.color) ? ps.color : null;
                    } catch (e) {
                        return null;
                    }
                })(),
                classes: Array.from(element.classList),
                bounds: {
                    x: rect.x,
                    y: rect.y,
                    width: rect.width,
                    height: rect.height
                },
                textBounds: directTextBounds(element),
                fullTextBounds: fullTextBounds(element),
                styles: {
                    color: computedStyle.color,
                    backgroundColor: computedStyle.backgroundColor,
                    backgroundImage: computedStyle.backgroundImage,
                    boxShadow: computedStyle.boxShadow,
                    fill: computedStyle.fill,
                    stroke: computedStyle.stroke,
                    fontSize: computedStyle.fontSize,
                    fontFamily: computedStyle.fontFamily,
                    fontWeight: computedStyle.fontWeight,
                    lineHeight: computedStyle.lineHeight,
                    letterSpacing: computedStyle.letterSpacing,
                    margin: {
                        top: computedStyle.marginTop,
                        right: computedStyle.marginRight,
                        bottom: computedStyle.marginBottom,
                        left: computedStyle.marginLeft
                    },
                    padding: {
                        top: computedStyle.paddingTop,
                        right: computedStyle.paddingRight,
                        bottom: computedStyle.paddingBottom,
                        left: computedStyle.paddingLeft
                    },
                    border: {
                        width: computedStyle.borderWidth,
                        style: computedStyle.borderStyle,
                        color: computedStyle.borderColor,
                        radius: computedStyle.borderRadius
                    },
                    display: computedStyle.display,
                    position: computedStyle.position,
                    flexDirection: computedStyle.flexDirection,
                    justifyContent: computedStyle.justifyContent,
                    alignItems: computedStyle.alignItems,
                    gap: computedStyle.gap
                },
                textContent: element.textContent ? element.textContent.trim().substring(0, 100) : null,
                children: Array.from(element.children).map(child => extractElement(child)).filter(Boolean)
            };
        }

        return extractElement(document.body);
    }
"""

def _safe_log_url(value: str) -> str:
    parsed = urlparse(value)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def convert_localhost_url(url: str) -> tuple[str, dict]:
    """
    Convert localhost URLs to host.docker.internal for Docker container access.
    This allows the backend running in Docker to access services on the host machine.
    
    Args:
        url: Original URL (may contain localhost or 127.0.0.1)
        
    Returns:
        Tuple of (converted_url, extra_headers) where extra_headers contains
        the Host header to spoof for dev servers that check the host header
    """
    extra_headers = {}
    
    # Check if we're running in Docker (container environment)
    is_docker = os.path.exists('/.dockerenv') or os.environ.get('DOCKER_CONTAINER', False)
    
    if not is_docker:
        return url, extra_headers
    
    parsed = urlparse(url)
    
    # Check if the host is localhost or 127.0.0.1
    if parsed.hostname in ('localhost', '127.0.0.1'):
        # Store original host for the Host header (to bypass "Invalid Host Header" errors)
        original_host = parsed.netloc  # includes port if present
        extra_headers['Host'] = original_host
        
        # Replace with host.docker.internal to access host machine
        new_netloc = parsed.netloc.replace(parsed.hostname, 'host.docker.internal')
        converted_url = urlunparse((
            parsed.scheme,
            new_netloc,
            parsed.path,
            parsed.params,
            parsed.query,
            parsed.fragment
        ))
        logger.info(
            "Converted localhost URL for Docker: %s -> %s (Host header: %s)",
            _safe_log_url(url), _safe_log_url(converted_url), original_host,
        )
        return converted_url, extra_headers
    
    return url, extra_headers


class WebsiteAnalyzer:
    """Analyze website structure, styles, and capture screenshots using Playwright."""
    
    def __init__(
        self,
        timeout: int = 30000,
        browser_context: Optional[BrowserContext] = None,
        page_validator: Optional[Callable[[Page, str], Awaitable[None]]] = None,
    ):
        """
        Initialize website analyzer.
        
        Args:
            timeout: Default timeout in milliseconds
        """
        self.timeout = timeout
        self.browser: Optional[Browser] = None
        self.browser_context = browser_context
        self.page_validator = page_validator
        self.playwright = None
    
    async def __aenter__(self):
        """Async context manager entry."""
        if self.browser_context is None:
            self.playwright = await async_playwright().start()
            self.browser = await self.playwright.chromium.launch(headless=True)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

    async def _new_page(self, viewport: Dict, device_scale_factor: int = 1) -> Page:
        if self.browser_context is not None:
            page = await self.browser_context.new_page()
            await page.set_viewport_size(viewport)
            return page
        return await self.browser.new_page(
            viewport=viewport,
            device_scale_factor=device_scale_factor,
        )
    
    async def _execute_login_script(self, page: Page, login_script: str) -> None:
        """
        Execute a login script with  raw Playwright code js .
        
        Or raw Playwright JavaScript code (e.g., await page.getByRole('textbox', { name: 'Email' }).fill('value');)
        
        Args:
            page: Playwright page object
            login_script: Multi-line string of commands or JavaScript code
        """
        logger.info("Entering _execute_login_script")
        
        # Always treat login_script as raw Playwright code only.
        lines = [line.strip().rstrip(';') for line in login_script.split('\n') if line.strip()]
        if not lines:
            raise ValueError("login_script is empty")

        logger.info("Detected raw Playwright code, executing as native commands")

        for idx, line in enumerate(lines, start=1):
            try:
                raw = re.sub(r'^await\s+', '', line)

                # Auto-detected login values are emitted with JSON string literals so
                # selectors and credentials keep quotes and backslashes intact.
                m_json_method = re.fullmatch(r"page\.(fill|click|waitForSelector)\((.*)\)", raw)
                if m_json_method:
                    method, raw_args = m_json_method.groups()
                    try:
                        args = json.loads(f"[{raw_args}]")
                    except json.JSONDecodeError:
                        args = None
                    if method == "fill" and isinstance(args, list) and len(args) == 2 and all(isinstance(value, str) for value in args):
                        await page.fill(args[0], args[1])
                        logger.info("[%s] Auto login fill selector", idx)
                        continue
                    if method == "click" and isinstance(args, list) and len(args) == 1 and isinstance(args[0], str):
                        await page.click(args[0])
                        logger.info("[%s] Auto login click selector", idx)
                        continue
                    if method == "waitForSelector" and isinstance(args, list) and len(args) == 1 and isinstance(args[0], str):
                        await page.wait_for_selector(args[0], timeout=30_000)
                        logger.info("[%s] Auto login post-login selector found", idx)
                        continue

                # getByRole with fill/click
                m_role = re.match(r"page\.getByRole\(['\"]([^'\"]+)['\"]\s*,\s*\{\s*name\s*:\s*['\"]([^'\"]+)['\"]\s*\}\s*\)\s*\.(fill|click)\(['\"]?(.*?)['\"]?\)$", raw)
                if m_role:
                    role, name, action, value = m_role.groups()
                    target = page.get_by_role(role, name=name)
                    if action == 'fill':
                        await target.fill(value)
                        logger.info("[%s] Raw role %s name %s fill", idx, role, name)
                    else:
                        await target.click()
                        logger.info(f"[{idx}] Raw role {role} name {name} click")
                    continue

                # generic page.fill / page.click
                m_method = re.match(r"page\.(fill|click)\(['\"](.+?)['\"](?:\s*,\s*['\"](.*)['\"])?\)$", raw)
                if m_method:
                    method, selector, value = m_method.groups()
                    if method == 'fill':
                        await page.fill(selector, value or '')
                        logger.info("[%s] Raw page.fill selector", idx)
                    else:
                        await page.click(selector)
                        logger.info(f"[{idx}] Raw page.click {selector}")
                    continue

                # waitForTimeout
                m_wait = re.match(r"page\.waitForTimeout\((\d+)\)", raw)
                if m_wait:
                    wait_ms = int(m_wait.group(1))
                    await page.wait_for_timeout(wait_ms)
                    logger.info(f"[{idx}] Raw waitForTimeout {wait_ms} ms")
                    continue

                # page.goto with JS options object (typical Playwright JS)
                m_goto = re.match(r"page\.goto\(['\"](.+?)['\"]\s*,\s*\{\s*waitUntil\s*:\s*['\"]([^'\"]+)['\"]\s*,\s*timeout\s*:\s*(\d+)\s*\}\)", raw)
                if m_goto:
                    url, wait_until, timeout = m_goto.groups()
                    await page.goto(url, wait_until=wait_until, timeout=int(timeout))
                    logger.info("[%s] Raw page.goto %s with waitUntil=%s timeout=%s", idx, _safe_log_url(url), wait_until, timeout)
                    continue

                # page.goto with Python-style kwargs in raw script
                m_goto_py = re.match(r"page\.goto\(['\"](.+?)['\"]\s*,\s*wait_until\s*=\s*['\"]([^'\"]+)['\"]\s*,\s*timeout\s*=\s*(\d+)\s*\)", raw)
                if m_goto_py:
                    url, wait_until, timeout = m_goto_py.groups()
                    await page.goto(url, wait_until=wait_until, timeout=int(timeout))
                    logger.info("[%s] Raw page.goto %s (pykw) wait_until=%s timeout=%s", idx, _safe_log_url(url), wait_until, timeout)
                    continue

                # page.goto simple
                m_goto_simple = re.match(r"page\.goto\(['\"](.+?)['\"]\)", raw)
                if m_goto_simple:
                    await page.goto(m_goto_simple.group(1), wait_until='networkidle', timeout=self.timeout)
                    logger.info(f"[{idx}] Raw page.goto {m_goto_simple.group(1)}")
                    continue

                raise ValueError(f"Unsupported raw command: {line}")

            except Exception as exc:
                logger.error(f"Error executing raw Playwright command '{line}' at line {idx}: {exc}")
                raise

        await page.wait_for_timeout(2000)
        logger.info("Waited 2000 ms after raw login script execution")

        # Use the repository root instead of process cwd, which may point at /app in Docker.
        # debug_path = PROJECT_ROOT / "after scriptss1.png"
        # await page.screenshot(path=str(debug_path), full_page=True)
        # logger.info(f"Debug screenshot after raw script saved: {debug_path}")

        logger.info("Exiting _execute_login_script")

    async def _prepare_page_state(
        self,
        page: Page,
        url: str,
        login_script: Optional[str] = None,
        wait_for_selector: Optional[str] = None,
        dismiss_cookies: bool = True,
    ) -> None:
        await page.goto(url, wait_until="networkidle", timeout=self.timeout)

        normalized_login_script = (login_script or "").strip()
        if normalized_login_script:
            logger.info("Login script provided; executing before analysis extraction.")
            await self._execute_login_script(page, normalized_login_script)
            await self._wait_for_spa_hydration(page)
            logger.info("Login complete; opening target URL in authenticated context.")
            await page.goto(url, wait_until="networkidle", timeout=self.timeout)
        else:
            logger.info("No login script provided; extracting default page state.")

        await self._wait_for_spa_hydration(page)
        if wait_for_selector:
            await page.wait_for_selector(wait_for_selector, timeout=self.timeout)
        await self._wait_for_dom_stable(page)

        if dismiss_cookies:
            await self._dismiss_cookie_banners(page)

        await page.wait_for_timeout(250)
        if self.page_validator:
            await self.page_validator(page, url)

    def _build_component_selector_candidates(self, raw_selector: str) -> List[str]:
        """
        Parse flexible selector input from frontend and return ordered selector candidates.

        Supported examples:
        - ID: id: section.knowledge-library
        - Class: class: swiper-slide swiper-slide-active
        - Aria label: aria-label: Tab navigation
        - Data slot: data-slot: card
        - Div/text selectors: div: div:has(div:has-text("Active Campaigns"))
        - Raw smart input (no prefix):
          - Tab navigation
          - grid grid-cols-3 gap-6
          - card
        """
        raw = (raw_selector or "").replace("\r", "\n").strip()
        if not raw:
            return []

        label_re = re.compile(
            r"^\s*(id|class|div|aria|aria-label|aria_label|slot|data-slot|data_slot|text)\s*:\s*(.*)$",
            re.IGNORECASE,
        )
        groups: List[tuple[str, List[str]]] = []
        current_kind = "raw"
        current_values: List[str] = []

        for line in raw.split("\n"):
            line = line.strip()
            if not line:
                continue
            match = label_re.match(line)
            if match:
                if current_values:
                    groups.append((current_kind, current_values))
                mapped = match.group(1).lower().replace("_", "-")
                if mapped == "aria":
                    mapped = "aria-label"
                elif mapped == "slot":
                    mapped = "data-slot"
                elif mapped == "data-slot":
                    mapped = "data-slot"
                elif mapped == "text":
                    mapped = "text"
                current_kind = mapped
                tail = match.group(2).strip()
                current_values = [tail] if tail else []
            else:
                current_values.append(line)
        if current_values:
            groups.append((current_kind, current_values))
        if not groups:
            groups = [("raw", [raw])]

        def clean(value: str) -> str:
            return value.strip().strip(",").strip().strip("'").strip('"').strip()

        def escape_attr(value: str) -> str:
            return value.replace("\\", "\\\\").replace('"', '\\"')

        def quote_for_has_text(value: str) -> str:
            return value.replace("\\", "\\\\").replace('"', '\\"')

        def looks_like_css_selector(value: str) -> bool:
            return (
                value.startswith((".", "#", "[", ":", ">", "+", "~", "*"))
                or any(ch in value for ch in ["[", "]", "(", ")", ">", "+", "~", ",", "#", "."])
            )

        def tokenize_classes(value: str) -> List[str]:
            return [tok.strip().lstrip(".") for tok in value.split() if tok.strip()]

        def is_simple_class_token(token: str) -> bool:
            return bool(re.fullmatch(r"[A-Za-z0-9_-]+", token))

        def looks_like_class_list(value: str) -> bool:
            tokens = tokenize_classes(value)
            if not tokens:
                return False
            # Treat as class list when every token is "class-like" and there are no obvious selector operators.
            has_selector_ops = any(op in value for op in [" > ", " + ", " ~ ", "="])
            # Human labels like "Tab navigation" should not be forced into class matching.
            has_uppercase = any(any(ch.isupper() for ch in token) for token in tokens)
            return not has_selector_ops and all(
                re.fullmatch(r"[^\s>+~=]+", token) for token in tokens
            ) and not has_uppercase

        def add_id_variants(id_value: str, out: List[str]) -> None:
            if not id_value:
                return
            escaped_attr = escape_attr(id_value)
            out.append(f'[id="{escaped_attr}"]')
            css_escaped = re.sub(r"([^\w-])", r"\\\1", id_value)
            out.append(f"#{css_escaped}")

        def add_class_variants(class_value: str, out: List[str]) -> None:
            selector = class_value.strip()
            if not selector:
                return

            tokens = tokenize_classes(selector)
            if not tokens:
                return

            # Robust token matching for Tailwind-like classes and special chars.
            attr_selector = "".join(f'[class~="{escape_attr(token)}"]' for token in tokens)
            out.append(attr_selector)

            # Simpler CSS class chain when tokens are safe.
            if all(is_simple_class_token(token) for token in tokens):
                out.append("".join(f".{token}" for token in tokens))

            # Relaxed class matching for practical inputs where one token may differ
            # between environments (e.g., p-4 vs py-4 px-5).
            if len(tokens) >= 3:
                # Drop one token at a time (limited to first 6 tokens to avoid explosion).
                drop_span = min(len(tokens), 6)
                for drop_idx in range(drop_span):
                    reduced = [tok for idx, tok in enumerate(tokens) if idx != drop_idx]
                    if len(reduced) < 2:
                        continue
                    out.append("".join(f'[class~="{escape_attr(token)}"]' for token in reduced))
                    if all(is_simple_class_token(token) for token in reduced):
                        out.append("".join(f".{token}" for token in reduced))

                # Prefix subset helps match when users pass extra trailing utility classes.
                prefix = tokens[:3]
                out.append("".join(f'[class~="{escape_attr(token)}"]' for token in prefix))
                if all(is_simple_class_token(token) for token in prefix):
                    out.append("".join(f".{token}" for token in prefix))

        def add_aria_label_variants(label_value: str, out: List[str]) -> None:
            if not label_value:
                return
            escaped = escape_attr(label_value)
            out.append(f'[aria-label="{escaped}"]')
            out.append(f'[aria-label="{escaped}" i]')
            out.append(f'[aria-label*="{escaped}" i]')
            out.append(f'nav[aria-label*="{escaped}" i]')

        def add_data_slot_variants(slot_value: str, out: List[str]) -> None:
            if not slot_value:
                return
            escaped = escape_attr(slot_value)
            out.append(f'[data-slot="{escaped}"]')
            out.append(f'[data-slot="{escaped}" i]')
            out.append(f'[data-slot*="{escaped}" i]')
            slug = re.sub(r"\s+", "-", slot_value.strip().lower())
            if slug and slug != slot_value:
                escaped_slug = escape_attr(slug)
                out.append(f'[data-slot="{escaped_slug}"]')
                out.append(f'[data-slot*="{escaped_slug}" i]')

        def add_text_variants(text_value: str, out: List[str]) -> None:
            if not text_value:
                return
            escaped = quote_for_has_text(text_value)
            out.append(f'nav:has-text("{escaped}")')
            out.append(f'div:has-text("{escaped}")')
            out.append(f'section:has-text("{escaped}")')

        candidates: List[str] = []

        for kind, values in groups:
            # Raw multi-line inputs are often a single selector split by newline in textarea.
            values_to_process = list(values)
            if kind == "raw" and len(values) > 1:
                merged = " ".join(v.strip() for v in values if v.strip())
                if merged:
                    values_to_process.insert(0, merged)

            for value in values_to_process:
                selector = clean(value)
                if not selector:
                    continue

                if kind == "id":
                    # Accept direct selector, plus robust ID fallbacks.
                    # Important: IDs may contain dots (e.g., "section.knowledge-library"),
                    # which require escaping in CSS ID selectors.
                    candidates.append(selector)
                    id_value = selector[1:] if selector.startswith("#") else selector
                    add_id_variants(id_value, candidates)
                    continue

                if kind == "class":
                    # Accept explicit CSS class selector or class token list.
                    if looks_like_css_selector(selector):
                        candidates.append(selector)
                    add_class_variants(selector, candidates)
                    continue

                if kind == "aria-label":
                    if looks_like_css_selector(selector):
                        candidates.append(selector)
                    add_aria_label_variants(selector, candidates)
                    add_text_variants(selector, candidates)
                    continue

                if kind == "data-slot":
                    if looks_like_css_selector(selector):
                        candidates.append(selector)
                    add_data_slot_variants(selector, candidates)
                    # In many codebases slot names mirror utility class names.
                    add_class_variants(selector, candidates)
                    continue

                if kind == "text":
                    add_text_variants(selector, candidates)
                    add_aria_label_variants(selector, candidates)
                    continue

                if kind == "div":
                    candidates.append(selector)
                    # If only text is provided, convert to Playwright text selector.
                    if not any(ch in selector for ch in [".", "#", ":", "[", ">", "+", "~", ","]):
                        candidates.append(f'div:has-text("{quote_for_has_text(selector)}")')
                    continue

                # Raw mode
                if looks_like_css_selector(selector):
                    candidates.append(selector)

                # Common frontend input case: raw "section.knowledge-library" is often
                # intended as literal id value, not "tag.class". Try id-safe variants too.
                selector_unescaped = re.sub(r"\\(.)", r"\1", selector)
                raw_looks_like_id_literal = (
                    " " not in selector_unescaped
                    and not selector_unescaped.startswith((".", "[", ":", ">", "+", "~"))
                    and not any(ch in selector_unescaped for ch in [",", "(", ")", "]"])
                    and "." in selector_unescaped
                )
                if raw_looks_like_id_literal:
                    add_id_variants(selector_unescaped.lstrip("#"), candidates)

                # Smart raw handling:
                # 1) class-like input (single or multiple classes)
                # 2) human label input (aria-label/text)
                if looks_like_class_list(selector):
                    add_class_variants(selector, candidates)
                    # Useful alias for inputs like "card"
                    add_data_slot_variants(selector, candidates)
                else:
                    add_aria_label_variants(selector, candidates)
                    add_data_slot_variants(selector, candidates)
                    add_text_variants(selector, candidates)

        # De-duplicate while preserving order.
        seen = set()
        unique_candidates: List[str] = []
        for candidate in candidates:
            if candidate not in seen:
                seen.add(candidate)
                unique_candidates.append(candidate)

        return unique_candidates

    async def _derive_disambiguated_selector(
        self,
        page: Page,
        element: Any,
        fallback_selector: str,
        fallback_index: int
    ) -> str:
        """
        Build a more specific selector for one matched element so users can retry
        component mode with an unambiguous value.
        """
        try:
            selector = await element.evaluate(
                """(node) => {
                    const escapeCss = (value) => {
                        if (window.CSS && typeof window.CSS.escape === 'function') {
                            return window.CSS.escape(value);
                        }
                        return String(value).replace(/([ !"#$%&'()*+,./:;<=>?@[\\]^`{|}~])/g, '\\\\$1');
                    };

                    const cleanAttr = (value) => String(value).replace(/"/g, '\\"');

                    const buildPath = (el) => {
                        const path = [];
                        let current = el;

                        while (current && current.nodeType === 1 && path.length < 7) {
                            let segment = current.tagName.toLowerCase();
                            const id = current.getAttribute('id');
                            const dataSlot = current.getAttribute('data-slot');
                            const aria = current.getAttribute('aria-label');
                            const classes = Array.from(current.classList || []).filter(Boolean);

                            if (id) {
                                segment += `#${escapeCss(id)}`;
                            } else if (dataSlot) {
                                segment += `[data-slot="${cleanAttr(dataSlot)}"]`;
                            } else if (aria) {
                                segment += `[aria-label="${cleanAttr(aria)}"]`;
                            } else if (classes.length) {
                                segment += classes
                                    .slice(0, 12)
                                    .map((name) => `.${escapeCss(name)}`)
                                    .join('');
                            }

                            let nth = 1;
                            let sibling = current;
                            while ((sibling = sibling.previousElementSibling)) {
                                if (sibling.tagName === current.tagName) nth += 1;
                            }
                            segment += `:nth-of-type(${nth})`;
                            path.unshift(segment);

                            const candidate = path.join(' > ');
                            try {
                                if (document.querySelectorAll(candidate).length === 1) {
                                    return candidate;
                                }
                            } catch (e) {
                                // Keep climbing if intermediate candidate is invalid.
                            }
                            current = current.parentElement;
                        }

                        return path.join(' > ');
                    };

                    if (!(node instanceof Element)) return '';
                    return buildPath(node) || '';
                }"""
            )
            if selector and isinstance(selector, str):
                trimmed = selector.strip()
                if trimmed:
                    return trimmed
        except Exception:
            pass

        return f"{fallback_selector} >> nth={fallback_index}"

    async def _find_fuzzy_component_options(self, page: Page, raw_input: str) -> List[str]:
        """
        Fuzzy-match component candidates for human-readable selector input.
        Useful when users pass plain labels such as "Tab navigation".
        """
        normalized = (raw_input or "").strip()
        if not normalized:
            return []

        token_matches = re.findall(r"[A-Za-z0-9_-]+", normalized.lower())
        tokens = [tok for tok in token_matches if tok]
        if not tokens:
            return []

        try:
            selectors = await page.evaluate(
                """(inputTokens) => {
                    const tokens = Array.isArray(inputTokens) ? inputTokens : [];
                    if (!tokens.length) return [];

                    const normalize = (value) =>
                        String(value || '')
                            .toLowerCase()
                            .replace(/[^a-z0-9_-]+/g, ' ')
                            .trim();

                    const isVisible = (el) => {
                        if (!(el instanceof Element)) return false;
                        const style = window.getComputedStyle(el);
                        if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') {
                            return false;
                        }
                        const rect = el.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                    };

                    const escapeCss = (value) => {
                        if (window.CSS && typeof window.CSS.escape === 'function') {
                            return window.CSS.escape(value);
                        }
                        return String(value).replace(/([ !"#$%&'()*+,./:;<=>?@[\\]^`{|}~])/g, '\\\\$1');
                    };

                    const cleanAttr = (value) => String(value).replace(/"/g, '\\"');

                    const buildPath = (el) => {
                        const path = [];
                        let current = el;

                        while (current && current.nodeType === 1 && path.length < 8) {
                            let segment = current.tagName.toLowerCase();
                            const id = current.getAttribute('id');
                            const dataSlot = current.getAttribute('data-slot');
                            const aria = current.getAttribute('aria-label');
                            const classes = Array.from(current.classList || []).filter(Boolean);

                            if (id) {
                                segment += `#${escapeCss(id)}`;
                            } else if (dataSlot) {
                                segment += `[data-slot="${cleanAttr(dataSlot)}"]`;
                            } else if (aria) {
                                segment += `[aria-label="${cleanAttr(aria)}"]`;
                            } else if (classes.length) {
                                segment += classes.slice(0, 12).map((name) => `.${escapeCss(name)}`).join('');
                            }

                            let nth = 1;
                            let sibling = current;
                            while ((sibling = sibling.previousElementSibling)) {
                                if (sibling.tagName === current.tagName) nth += 1;
                            }
                            segment += `:nth-of-type(${nth})`;
                            path.unshift(segment);

                            const candidate = path.join(' > ');
                            try {
                                if (document.querySelectorAll(candidate).length === 1) {
                                    return candidate;
                                }
                            } catch (e) {
                                // continue climbing
                            }
                            current = current.parentElement;
                        }

                        return path.join(' > ');
                    };

                    const nodes = Array.from(document.querySelectorAll('*'));
                    const scored = [];

                    for (const el of nodes) {
                        if (!isVisible(el)) continue;

                        const attrs = [
                            el.getAttribute('aria-label'),
                            el.getAttribute('data-slot'),
                            el.getAttribute('id'),
                            el.getAttribute('class'),
                            el.getAttribute('role'),
                            el.getAttribute('title'),
                            el.tagName.toLowerCase(),
                            el.textContent ? el.textContent.slice(0, 160) : ''
                        ];
                        const hay = normalize(attrs.join(' '));
                        if (!hay) continue;

                        let matched = 0;
                        for (const tok of tokens) {
                            if (hay.includes(tok)) matched += 1;
                        }
                        if (matched === 0) continue;

                        const selector = buildPath(el);
                        if (!selector) continue;

                        // Prefer exact token coverage, then smaller DOM footprint.
                        const score = matched * 100 - Math.min(hay.length, 200);
                        scored.push({ selector, score });
                    }

                    scored.sort((a, b) => b.score - a.score);
                    const deduped = [];
                    const seen = new Set();
                    for (const item of scored) {
                        if (!seen.has(item.selector)) {
                            seen.add(item.selector);
                            deduped.push(item.selector);
                        }
                        if (deduped.length >= 8) break;
                    }
                    return deduped;
                }""",
                tokens
            )
        except Exception:
            return []

        if not isinstance(selectors, list):
            return []
        return [s.strip() for s in selectors if isinstance(s, str) and s.strip()]

    async def _collect_generic_component_options(self, page: Page, limit: int = 8) -> List[str]:
        """
        Collect visible, likely-actionable component selectors when exact/fuzzy matching fails.
        This keeps UX recoverable by offering selector buttons to the user.
        """
        try:
            selectors = await page.evaluate(
                """(maxItems) => {
                    const limit = Number(maxItems) || 8;

                    const isVisible = (el) => {
                        if (!(el instanceof Element)) return false;
                        const style = window.getComputedStyle(el);
                        if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') {
                            return false;
                        }
                        const rect = el.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                    };

                    const escapeCss = (value) => {
                        if (window.CSS && typeof window.CSS.escape === 'function') {
                            return window.CSS.escape(value);
                        }
                        return String(value).replace(/([ !"#$%&'()*+,./:;<=>?@[\\]^`{|}~])/g, '\\\\$1');
                    };

                    const cleanAttr = (value) => String(value).replace(/"/g, '\\"');

                    const buildPath = (el) => {
                        const path = [];
                        let current = el;

                        while (current && current.nodeType === 1 && path.length < 8) {
                            let segment = current.tagName.toLowerCase();
                            const id = current.getAttribute('id');
                            const dataSlot = current.getAttribute('data-slot');
                            const aria = current.getAttribute('aria-label');
                            const classes = Array.from(current.classList || []).filter(Boolean);

                            if (id) {
                                segment += `#${escapeCss(id)}`;
                            } else if (dataSlot) {
                                segment += `[data-slot="${cleanAttr(dataSlot)}"]`;
                            } else if (aria) {
                                segment += `[aria-label="${cleanAttr(aria)}"]`;
                            } else if (classes.length) {
                                segment += classes.slice(0, 12).map((name) => `.${escapeCss(name)}`).join('');
                            }

                            let nth = 1;
                            let sibling = current;
                            while ((sibling = sibling.previousElementSibling)) {
                                if (sibling.tagName === current.tagName) nth += 1;
                            }
                            segment += `:nth-of-type(${nth})`;
                            path.unshift(segment);

                            const candidate = path.join(' > ');
                            try {
                                if (document.querySelectorAll(candidate).length === 1) {
                                    return candidate;
                                }
                            } catch (e) {
                                // continue climbing
                            }
                            current = current.parentElement;
                        }

                        return path.join(' > ');
                    };

                    const prioritySelectors = [
                        '[aria-label]',
                        '[data-slot]',
                        '[role="tablist"]',
                        '[role="tab"]',
                        'nav',
                        'section',
                        '[class*="card"]',
                        '[class*="tab"]',
                        'main'
                    ];

                    const out = [];
                    const seen = new Set();
                    for (const query of prioritySelectors) {
                        const nodes = Array.from(document.querySelectorAll(query));
                        for (const el of nodes) {
                            if (!isVisible(el)) continue;
                            const selector = buildPath(el);
                            if (!selector || seen.has(selector)) continue;
                            seen.add(selector);
                            out.push(selector);
                            if (out.length >= limit) {
                                return out;
                            }
                        }
                    }
                    return out;
                }""",
                limit
            )
        except Exception:
            return []

        if not isinstance(selectors, list):
            return []
        return [s.strip() for s in selectors if isinstance(s, str) and s.strip()]
    
    async def capture_screenshot(self, url: str, output_path: str,
                                 viewport: Optional[Dict] = None,
                                 wait_for_selector: Optional[str] = None,
                                 full_page: bool = True,
                                 scroll_to_load: bool = True,
                                 wait_for_animations: bool = True,
                                 dismiss_cookies: bool = True,
                                 login_script: Optional[str] = None,
                                 screenshot_mode: str = "fullpage",
                                 component_selector: Optional[str] = None,
                                 selector_resolution_callback: Optional[Callable[[List[str]], Awaitable[Optional[str]]]] = None) -> Dict[str, Any]:
        """
        Capture screenshot of a webpage with full content loading.
        
        Args:
            url: Website URL
            output_path: Path to save screenshot
            viewport: Viewport dimensions {width, height}
            wait_for_selector: CSS selector to wait for before screenshot
            full_page: Capture full page or just viewport
            scroll_to_load: Scroll through page to trigger lazy loading
            wait_for_animations: Wait for CSS animations/transitions to complete
            dismiss_cookies: Attempt to dismiss cookie consent banners
            
        Returns:
            Screenshot capture metadata including path and coordinate context
        """
        # Convert localhost URLs for Docker container access
        url, extra_headers = convert_localhost_url(url)
        
        # Use higher DPR for full-page/component captures so text/images stay sharp
        # when compared against Figma exports (typically scale=2).
        capture_dpr = 2 if (screenshot_mode == "component" or full_page) else 1
        page = await self._new_page(
            viewport or {"width": 1440, "height": 1024}, capture_dpr
        )
        
        # Set extra headers (e.g., Host header for localhost dev servers)
        if extra_headers:
            await page.set_extra_http_headers(extra_headers)
        
        try:
            await self._prepare_page_state(
                page,
                url,
                login_script=login_script,
                wait_for_selector=wait_for_selector,
                dismiss_cookies=dismiss_cookies,
            )
            
            # Scroll through the page to trigger lazy loading (only for full page captures)
            # For viewport-only captures, we still do a quick scroll to trigger any above-fold lazy content
            if scroll_to_load:
                if full_page:
                    await self._scroll_to_load_content(page)
                else:
                    # For viewport-only, just trigger any lazy content in the visible area
                    await self._trigger_viewport_lazy_content(page)
            await self._wait_for_fonts(page)
            # Wait for all images to load
            await self._wait_for_images(page)
            
            # Wait for iframes to load
            await self._wait_for_iframes(page)
            
            # Wait for animations/transitions to complete
            if wait_for_animations:
                await self._wait_for_animations(page)
            
            # Wait for any lazy-loaded/intersection observer content
            await self._wait_for_lazy_components(page)
            
            # Final wait for any remaining renders
            await page.wait_for_timeout(1000)

            page_metrics = await page.evaluate("""
                () => ({
                    viewport_width: window.innerWidth || 0,
                    viewport_height: window.innerHeight || 0,
                    page_width: Math.max(
                        document.documentElement?.scrollWidth || 0,
                        document.body?.scrollWidth || 0,
                        document.documentElement?.clientWidth || 0,
                        window.innerWidth || 0
                    ),
                    page_height: Math.max(
                        document.documentElement?.scrollHeight || 0,
                        document.body?.scrollHeight || 0,
                        document.documentElement?.clientHeight || 0,
                        window.innerHeight || 0
                    ),
                    scroll_x: window.scrollX || 0,
                    scroll_y: window.scrollY || 0,
                    device_pixel_ratio: window.devicePixelRatio || 1
                })
            """)

            # Component-based screenshot mode
            if screenshot_mode == "component":
                async def _resolve_user_selected_option(options: List[str]) -> Optional[str]:
                    if not selector_resolution_callback:
                        return None
                    deduped_options = list(dict.fromkeys(opt.strip() for opt in options if opt and opt.strip()))
                    if not deduped_options:
                        return None

                    try:
                        selected = await selector_resolution_callback(deduped_options)
                    except Exception:
                        logger.exception("Selector resolution callback failed")
                        return None

                    normalized = (selected or "").strip()
                    if not normalized:
                        return None
                    if normalized not in deduped_options:
                        return None
                    return normalized

                async def _resolve_visible_element(candidate_selector: str) -> Optional[Any]:
                    try:
                        locator = page.locator(candidate_selector)
                        count = await locator.count()
                    except Exception:
                        return None
                    if count <= 0:
                        return None

                    max_scan = min(count, 80)
                    for idx in range(max_scan):
                        current = locator.nth(idx)
                        try:
                            if not await current.is_visible():
                                continue
                        except Exception:
                            continue

                        try:
                            await current.scroll_into_view_if_needed(timeout=3000)
                        except Exception:
                            pass

                        await page.wait_for_timeout(40)
                        box = await current.bounding_box()
                        if box and box.get("width", 0) > 0 and box.get("height", 0) > 0:
                            return current
                    return None

                selector_input = (component_selector or "").strip()
                if not selector_input:
                    raise ValueError("Component selector is required when screenshot mode is 'component'.")

                selector_candidates = self._build_component_selector_candidates(selector_input)
                if not selector_candidates:
                    raise ValueError(f"Invalid component selector input: {selector_input}")

                element = None
                resolved_selector = None
                ambiguous_options: List[str] = []
                candidate_wait_ms = min(self.timeout, 1200)
                max_visible_scan = 30
                visibility_settle_ms = 15

                for candidate in selector_candidates:
                    try:
                        # Use attached instead of visible so we can still diagnose hidden/template matches.
                        await page.wait_for_selector(
                            candidate,
                            timeout=candidate_wait_ms,
                            state="attached"
                        )
                        locator = page.locator(candidate)
                        count = await locator.count()
                        if count <= 0:
                            continue

                        # Some pages render hidden/template duplicates first in DOM.
                        # Scan a small prefix and pick the first element with a real box.
                        max_scan = min(count, max_visible_scan)
                        visible_matches: List[tuple[Any, int]] = []
                        await self._trigger_viewport_lazy_content(page)
                        for idx in range(max_scan):
                            current = locator.nth(idx)
                            try:
                                if not await current.is_visible():
                                    continue
                            except Exception:
                                continue

                            try:
                                await current.scroll_into_view_if_needed(timeout=3000)
                            except Exception:
                                # If scrolling fails, still try bbox check below.
                                pass

                            await page.wait_for_timeout(visibility_settle_ms)
                            box = await current.bounding_box()
                            if box and box.get("width", 0) > 0 and box.get("height", 0) > 0:
                                visible_matches.append((current, idx))

                        if len(visible_matches) == 1:
                            element = visible_matches[0][0]
                            resolved_selector = candidate
                            break

                        if len(visible_matches) > 1 and not ambiguous_options:
                            # Keep first ambiguous option group so UI can offer picker buttons.
                            for match, idx in visible_matches[:6]:
                                option = await self._derive_disambiguated_selector(page, match, candidate, idx)
                                if option:
                                    ambiguous_options.append(option)
                            # We already have actionable selector options; avoid scanning
                            # more candidates to keep response time low.
                            break
                    except Exception:
                        continue

                if not element:
                    if ambiguous_options:
                        deduped_options = list(dict.fromkeys(opt.strip() for opt in ambiguous_options if opt and opt.strip()))
                        resolved_by_user = await _resolve_user_selected_option(deduped_options[:8])
                        if resolved_by_user:
                            resolved_element = await _resolve_visible_element(resolved_by_user)
                            if resolved_element:
                                element = resolved_element
                                resolved_selector = resolved_by_user

                        if not element:
                            options_json = json.dumps(deduped_options[:8])
                            raise ValueError(
                                "Component selector matched multiple visible elements. "
                                f"Please choose one selector and retry. SELECTOR_OPTIONS_JSON={options_json}"
                            )

                if not element:
                    fuzzy_options = await self._find_fuzzy_component_options(page, selector_input)
                    if fuzzy_options:
                        if len(fuzzy_options) == 1:
                            fallback_locator = page.locator(fuzzy_options[0])
                            if await fallback_locator.count() > 0:
                                fallback = fallback_locator.first
                                try:
                                    await fallback.scroll_into_view_if_needed(timeout=3000)
                                except Exception:
                                    pass
                                box = await fallback.bounding_box()
                                if box and box.get("width", 0) > 0 and box.get("height", 0) > 0:
                                    element = fallback
                                    resolved_selector = fuzzy_options[0]
                        else:
                            resolved_by_user = await _resolve_user_selected_option(fuzzy_options[:8])
                            if resolved_by_user:
                                resolved_element = await _resolve_visible_element(resolved_by_user)
                                if resolved_element:
                                    element = resolved_element
                                    resolved_selector = resolved_by_user
                            if not element:
                                options_json = json.dumps(fuzzy_options[:8])
                                raise ValueError(
                                    "Component selector matched multiple visible elements. "
                                    f"Please choose one selector and retry. SELECTOR_OPTIONS_JSON={options_json}"
                                )

                if not element:
                    generic_options = await self._collect_generic_component_options(page, limit=8)
                    if generic_options:
                        options_json = json.dumps(generic_options[:8])
                        raise ValueError(
                            "Component selector did not match exactly, but similar visible components were found. "
                            f"Please choose one selector and retry. SELECTOR_OPTIONS_JSON={options_json}"
                        )
                    tried = " | ".join(selector_candidates[:8])
                    raise ValueError(
                        "Component selector not found or not visible. "
                        "Try using id:, aria-label:, data-slot:, or a shorter class list. "
                        f"Tried: {tried}"
                    )

                component_box = await element.bounding_box()
                if self.page_validator:
                    await self.page_validator(page, url)
                await element.screenshot(path=output_path, scale="device")
                logger.info(f"Component screenshot saved: {output_path} (resolved selector: {resolved_selector})")
                dom_structure = await self._extract_dom_from_page(page)
                return {
                    "path": output_path,
                    "capture_dpr": capture_dpr,
                    "mode": "component",
                    "full_page": False,
                    "component_selector": resolved_selector,
                    "component_box_css": component_box,
                    "page_metrics": page_metrics,
                    "dom_structure": dom_structure,
                }

            # Default full-page screenshot mode
            if self.page_validator:
                await self.page_validator(page, url)
            await page.screenshot(path=output_path, full_page=full_page, scale="device")

            logger.info(f"Screenshot saved: {output_path}")
            # Read the DOM off THIS page, in the exact state the screenshot captured,
            # so element bounds line up with pixels. A separate page load can settle
            # at a different height (login-gated pages especially) and throw markers
            # thousands of pixels off.
            dom_structure = await self._extract_dom_from_page(page)
            return {
                "path": output_path,
                "capture_dpr": capture_dpr,
                "mode": "fullpage" if full_page else "viewport",
                "full_page": full_page,
                "component_selector": None,
                "component_box_css": None,
                "page_metrics": page_metrics,
                "dom_structure": dom_structure,
            }

        finally:
            await page.close()
    
    async def _wait_for_spa_hydration(self, page: Page, timeout_ms: int = 10000):
        """
        Wait for client-side JavaScript frameworks to fully hydrate and render.
        Handles React, Vue, Next.js, Nuxt, Angular, Svelte, and other SPAs.
        """
        try:
            await page.evaluate("""
                () => {
                    return new Promise((resolve) => {
                        // Check for common SPA framework indicators
                        const checkFrameworkReady = () => {
                            // React: Check for React root and hydration
                            const reactRoot = document.querySelector('[data-reactroot], #__next, #root, #app');
                            if (reactRoot) {
                                // Check if React has hydrated (no data-reactid on server-rendered)
                                const hasHydrated = !document.querySelector('[data-reactid]') || 
                                                   document.querySelector('[data-react-checksum]') === null;
                                if (!hasHydrated) return false;
                            }
                            
                            // Next.js: Check for Next.js specific indicators
                            if (window.__NEXT_DATA__ || document.querySelector('#__next')) {
                                // Wait for Next.js to be ready
                                if (document.querySelector('[data-nextjs-scroll-focus-boundary]') === null &&
                                    document.readyState === 'complete') {
                                    return true;
                                }
                            }
                            
                            // Vue/Nuxt: Check for Vue instance
                            if (window.__NUXT__ || document.querySelector('[data-v-app], [data-server-rendered]')) {
                                return document.readyState === 'complete';
                            }
                            
                            // Angular: Check for Angular app
                            if (document.querySelector('[ng-version], [_nghost], [_ngcontent]')) {
                                return document.readyState === 'complete';
                            }
                            
                            // Generic SPA check: Look for common loading indicators being hidden
                            const loadingIndicators = document.querySelectorAll(
                                '[class*="loading"], [class*="spinner"], [class*="skeleton"], ' +
                                '[data-loading], [aria-busy="true"]'
                            );
                            
                            for (const indicator of loadingIndicators) {
                                const style = window.getComputedStyle(indicator);
                                if (style.display !== 'none' && style.visibility !== 'hidden' && 
                                    style.opacity !== '0' && indicator.offsetParent !== null) {
                                    return false; // Still loading
                                }
                            }
                            
                            return true;
                        };
                        
                        // Poll for framework readiness
                        let attempts = 0;
                        const maxAttempts = 50; // 50 * 200ms = 10 seconds max
                        
                        const poll = () => {
                            attempts++;
                            if (checkFrameworkReady() || attempts >= maxAttempts) {
                                resolve();
                            } else {
                                setTimeout(poll, 200);
                            }
                        };
                        
                        // Start polling after a short initial delay
                        setTimeout(poll, 500);
                    });
                }
            """)
            logger.info("SPA hydration check completed")
        except Exception as e:
            logger.warning(f"SPA hydration check failed: {e}")
            await page.wait_for_timeout(2000)
    async def _wait_for_fonts(self, page: Page, timeout_ms: int = 3000):
            """
            Wait until web fonts are loaded to stabilize text metrics and line breaks.
            """
            try:
                await page.evaluate(
                    """(timeoutMs) => {
                        return new Promise((resolve) => {
                            if (!document.fonts || typeof document.fonts.ready?.then !== 'function') {
                                resolve();
                                return;
                            }

                            let settled = false;
                            const done = () => {
                                if (settled) return;
                                settled = true;
                                // Allow one extra frame for layout after font swap.
                                requestAnimationFrame(() => requestAnimationFrame(resolve));
                            };

                            const timer = setTimeout(done, timeoutMs);
                            document.fonts.ready.then(() => {
                                clearTimeout(timer);
                                done();
                            }).catch(() => {
                                clearTimeout(timer);
                                done();
                            });
                        });
                    }""",
                    timeout_ms
                )
            except Exception as e:
                logger.warning(f"Font readiness check failed: {e}")
    async def _wait_for_lazy_components(self, page: Page, timeout_ms: int = 5000):
        """
        Wait for lazy-loaded components triggered by Intersection Observer.
        This handles components that load when scrolled into view.
        """
        try:
            await page.evaluate("""
                () => {
                    return new Promise((resolve) => {
                        // Trigger all intersection observers by making elements "visible"
                        const triggerIntersectionObservers = () => {
                            // Find elements that might be lazy-loaded
                            const lazySelectors = [
                                '[data-src]', '[data-lazy]', '[data-load]',
                                '[class*="lazy"]', '[class*="defer"]',
                                'img[loading="lazy"]', 'iframe[loading="lazy"]',
                                '[data-component]', '[data-module]',
                                '[class*="placeholder"]', '[class*="skeleton"]'
                            ];
                            
                            const lazyElements = document.querySelectorAll(lazySelectors.join(', '));
                            
                            // Force load by triggering a fake intersection
                            lazyElements.forEach(el => {
                                // Dispatch a custom event that some frameworks listen to
                                el.dispatchEvent(new Event('load', { bubbles: true }));
                                el.dispatchEvent(new CustomEvent('lazyload', { bubbles: true }));
                                
                                // For images with data-src, copy to src
                                if (el.tagName === 'IMG' && el.dataset.src && !el.src) {
                                    el.src = el.dataset.src;
                                }
                                
                                // Remove lazy class to trigger CSS-based lazy loading
                                el.classList.remove('lazy', 'lazyload', 'lazyloading');
                                el.classList.add('lazyloaded');
                            });
                        };
                        
                        // Wait for any pending dynamic imports
                        const waitForDynamicImports = () => {
                            return new Promise((res) => {
                                // Check if there are any pending script loads
                                const scripts = document.querySelectorAll('script[src]');
                                const pendingScripts = Array.from(scripts).filter(s => !s.async && !s.defer);
                                
                                if (pendingScripts.length === 0) {
                                    res();
                                    return;
                                }
                                
                                let loaded = 0;
                                const checkComplete = () => {
                                    loaded++;
                                    if (loaded >= pendingScripts.length) res();
                                };
                                
                                pendingScripts.forEach(script => {
                                    if (script.complete) {
                                        checkComplete();
                                    } else {
                                        script.addEventListener('load', checkComplete);
                                        script.addEventListener('error', checkComplete);
                                    }
                                });
                                
                                // Timeout after 3 seconds
                                setTimeout(res, 3000);
                            });
                        };
                        
                        triggerIntersectionObservers();
                        
                        // Wait a bit for lazy content to render
                        setTimeout(async () => {
                            await waitForDynamicImports();
                            
                            // Final check for any remaining lazy elements
                            triggerIntersectionObservers();
                            
                            setTimeout(resolve, 500);
                        }, 1000);
                    });
                }
            """)
            logger.info("Lazy component loading completed")
        except Exception as e:
            logger.warning(f"Lazy component loading failed: {e}")
            await page.wait_for_timeout(1000)
    
    async def _wait_for_iframes(self, page: Page, timeout_ms: int = 10000):
        """
        Wait for all iframes to load their content.
        Handles both same-origin and cross-origin iframes.
        """
        try:
            # First, wait for all iframe elements to be present
            await page.evaluate("""
                () => {
                    return new Promise((resolve) => {
                        const iframes = document.querySelectorAll('iframe');
                        if (iframes.length === 0) {
                            resolve();
                            return;
                        }
                        
                        let loadedCount = 0;
                        const totalIframes = iframes.length;
                        
                        const checkComplete = () => {
                            loadedCount++;
                            if (loadedCount >= totalIframes) {
                                resolve();
                            }
                        };
                        
                        iframes.forEach(iframe => {
                            // Check if iframe is already loaded
                            try {
                                if (iframe.contentDocument && iframe.contentDocument.readyState === 'complete') {
                                    checkComplete();
                                    return;
                                }
                            } catch (e) {
                                // Cross-origin iframe, can't access contentDocument
                            }
                            
                            // For lazy-loaded iframes, trigger loading
                            if (iframe.loading === 'lazy') {
                                iframe.loading = 'eager';
                            }
                            if (iframe.dataset.src && !iframe.src) {
                                iframe.src = iframe.dataset.src;
                            }
                            
                            // Wait for load event
                            iframe.addEventListener('load', checkComplete);
                            iframe.addEventListener('error', checkComplete);
                            
                            // Timeout for this iframe after 5 seconds
                            setTimeout(checkComplete, 5000);
                        });
                        
                        // Global timeout
                        setTimeout(resolve, 10000);
                    });
                }
            """)
            
            # Wait for iframe content to render
            await page.wait_for_timeout(500)
            
            # Try to wait for content inside each iframe frame
            frames = page.frames
            for frame in frames:
                if frame != page.main_frame:
                    try:
                        # Wait for the frame to have content
                        await frame.wait_for_load_state("domcontentloaded", timeout=3000)
                    except Exception:
                        pass  # Cross-origin or timeout, continue
            
            logger.info(f"Iframe loading completed ({len(frames) - 1} iframes found)")
        except Exception as e:
            logger.warning(f"Iframe loading failed: {e}")
            await page.wait_for_timeout(1000)
    
    async def _wait_for_dom_stable(self, page: Page, timeout_ms: int = 5000):
        """
        Wait for DOM to stabilize (no more mutations).
        """
        try:
            await page.evaluate("""
                () => {
                    return new Promise((resolve) => {
                        let timeout;
                        let lastMutationTime = Date.now();
                        
                        const observer = new MutationObserver(() => {
                            lastMutationTime = Date.now();
                        });
                        
                        observer.observe(document.body, {
                            childList: true,
                            subtree: true,
                            attributes: true
                        });
                        
                        // Check every 100ms if DOM has been stable for 300ms
                        const checkStable = () => {
                            if (Date.now() - lastMutationTime > 300) {
                                observer.disconnect();
                                resolve();
                            } else {
                                timeout = setTimeout(checkStable, 100);
                            }
                        };
                        
                        // Start checking after initial delay
                        setTimeout(checkStable, 200);
                        
                        // Timeout after 5 seconds
                        setTimeout(() => {
                            observer.disconnect();
                            clearTimeout(timeout);
                            resolve();
                        }, 5000);
                    });
                }
            """)
        except Exception as e:
            logger.warning(f"DOM stability check failed: {e}")
            await page.wait_for_timeout(1000)
    
    async def _trigger_viewport_lazy_content(self, page: Page):
        """
        Trigger lazy-loaded content within the current viewport without scrolling.
        This is used for viewport-only captures to ensure above-fold content is loaded.
        """
        try:
            await page.evaluate("""
                () => {
                    return new Promise((resolve) => {
                        // Find all elements in the viewport that might be lazy-loaded
                        const viewportHeight = window.innerHeight;
                        const viewportWidth = window.innerWidth;
                        
                        // Trigger intersection observers for visible elements
                        const lazySelectors = [
                            '[data-src]', '[data-lazy]', '[data-load]',
                            '[class*="lazy"]', 'img[loading="lazy"]',
                            '[data-component]', '[class*="placeholder"]'
                        ];
                        
                        document.querySelectorAll(lazySelectors.join(', ')).forEach(el => {
                            const rect = el.getBoundingClientRect();
                            // Check if element is in viewport
                            if (rect.top < viewportHeight && rect.bottom > 0 &&
                                rect.left < viewportWidth && rect.right > 0) {
                                // Trigger load events
                                el.dispatchEvent(new Event('load', { bubbles: true }));
                                el.dispatchEvent(new CustomEvent('lazyload', { bubbles: true }));
                                
                                // For images with data-src
                                if (el.tagName === 'IMG' && el.dataset.src && !el.src) {
                                    el.src = el.dataset.src;
                                }
                                
                                el.classList.remove('lazy', 'lazyload', 'lazyloading');
                                el.classList.add('lazyloaded');
                            }
                        });
                        
                        // Wait for any triggered content to render
                        setTimeout(resolve, 500);
                    });
                }
            """)
            logger.info("Viewport lazy content triggered")
        except Exception as e:
            logger.warning(f"Viewport lazy content trigger failed: {e}")
            await page.wait_for_timeout(300)
    
    async def _dismiss_cookie_banners(self, page: Page):
        """
        Attempt to dismiss cookie consent banners using common selectors and patterns.
        """
        try:
            # Common cookie consent button selectors (Accept/Allow/OK buttons)
            cookie_accept_selectors = [
                # Common button text patterns
                'button:has-text("Accept")',
                'button:has-text("Accept All")',
                'button:has-text("Accept all")',
                'button:has-text("Accept Cookies")',
                'button:has-text("Accept cookies")',
                'button:has-text("Allow")',
                'button:has-text("Allow All")',
                'button:has-text("Allow all")',
                'button:has-text("Allow Cookies")',
                'button:has-text("I Accept")',
                'button:has-text("I agree")',
                'button:has-text("I Agree")',
                'button:has-text("Agree")',
                'button:has-text("OK")',
                'button:has-text("Got it")',
                'button:has-text("Got It")',
                'button:has-text("Understood")',
                'button:has-text("Continue")',
                'button:has-text("Close")',
                'button:has-text("Dismiss")',
                # Common class/id patterns
                '[id*="cookie"] button',
                '[id*="Cookie"] button',
                '[id*="consent"] button',
                '[id*="Consent"] button',
                '[id*="gdpr"] button',
                '[id*="GDPR"] button',
                '[class*="cookie"] button',
                '[class*="Cookie"] button',
                '[class*="consent"] button',
                '[class*="Consent"] button',
                '[class*="gdpr"] button',
                '.cookie-banner button',
                '.cookie-consent button',
                '.cookie-notice button',
                '.cookie-popup button',
                '.consent-banner button',
                '.consent-popup button',
                '#cookie-banner button',
                '#cookie-consent button',
                '#cookie-notice button',
                '#cookieConsent button',
                '#gdpr-banner button',
                '#onetrust-accept-btn-handler',
                '#accept-cookies',
                '#acceptCookies',
                '.accept-cookies',
                '.acceptCookies',
                '[data-testid="cookie-accept"]',
                '[data-testid="accept-cookies"]',
                '[aria-label*="cookie" i] button',
                '[aria-label*="consent" i] button',
                # CookieBot
                '#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll',
                '#CybotCookiebotDialogBodyButtonAccept',
                # OneTrust
                '.onetrust-accept-btn-handler',
                '#onetrust-accept-btn-handler',
                # Quantcast
                '.qc-cmp2-summary-buttons button:first-child',
                # TrustArc
                '.truste-consent-button',
                # Didomi
                '#didomi-notice-agree-button',
                # Klaro
                '.klaro .cm-btn-accept',
                # Generic close buttons on overlays
                '[class*="cookie"] [class*="close"]',
                '[class*="cookie"] [class*="dismiss"]',
                '[id*="cookie"] [class*="close"]',
            ]
            
            # Try each selector
            for selector in cookie_accept_selectors:
                try:
                    button = await page.query_selector(selector)
                    if button:
                        is_visible = await button.is_visible()
                        if is_visible:
                            await button.click()
                            logger.info(f"Dismissed cookie banner using selector: {selector}")
                            await page.wait_for_timeout(500)  # Wait for banner to disappear
                            return
                except Exception:
                    continue
            
            # Try to hide cookie banners via JavaScript if clicking didn't work
            await page.evaluate("""
                () => {
                    // Common cookie banner container selectors
                    const bannerSelectors = [
                        '[id*="cookie"]',
                        '[id*="Cookie"]',
                        '[id*="consent"]',
                        '[id*="Consent"]',
                        '[id*="gdpr"]',
                        '[id*="GDPR"]',
                        '[class*="cookie-banner"]',
                        '[class*="cookie-consent"]',
                        '[class*="cookie-notice"]',
                        '[class*="cookie-popup"]',
                        '[class*="consent-banner"]',
                        '[class*="consent-popup"]',
                        '[class*="gdpr"]',
                        '.cc-window',
                        '.cc-banner',
                        '#onetrust-consent-sdk',
                        '#onetrust-banner-sdk',
                        '.qc-cmp2-container',
                        '#truste-consent-track',
                        '#didomi-host',
                        '.klaro',
                        '[aria-label*="cookie" i]',
                        '[aria-label*="consent" i]',
                        '[role="dialog"][aria-modal="true"]'
                    ];
                    
                    bannerSelectors.forEach(selector => {
                        document.querySelectorAll(selector).forEach(el => {
                            // Check if it looks like a cookie banner (fixed/sticky position, overlay)
                            const style = window.getComputedStyle(el);
                            const isOverlay = style.position === 'fixed' || style.position === 'sticky' || 
                                             style.position === 'absolute' || parseInt(style.zIndex) > 1000;
                            
                            if (isOverlay) {
                                el.style.display = 'none';
                                el.remove();
                            }
                        });
                    });
                    
                    // Also remove any overlay/backdrop elements
                    document.querySelectorAll('[class*="overlay"], [class*="backdrop"], [class*="modal-backdrop"]').forEach(el => {
                        const style = window.getComputedStyle(el);
                        if (style.position === 'fixed' && parseFloat(style.opacity) < 1) {
                            el.style.display = 'none';
                        }
                    });
                    
                    // Reset body overflow if it was locked
                    document.body.style.overflow = '';
                    document.documentElement.style.overflow = '';
                }
            """)
            
            logger.info("Applied JavaScript cookie banner removal")
            await page.wait_for_timeout(300)
            
        except Exception as e:
            logger.warning(f"Cookie banner dismissal failed: {e}")
    
    async def _scroll_to_load_content(self, page: Page):
        """
        Scroll through the entire page to trigger lazy loading.
        """
        try:
            await page.evaluate("""
                async () => {
                    const scrollHeight = document.body.scrollHeight;
                    const viewportHeight = window.innerHeight;
                    const scrollStep = viewportHeight * 0.8;
                    let currentPosition = 0;
                    
                    // Scroll down through the page
                    while (currentPosition < scrollHeight) {
                        window.scrollTo(0, currentPosition);
                        await new Promise(r => setTimeout(r, 150));
                        currentPosition += scrollStep;
                        
                        // Check if page height increased (infinite scroll)
                        const newScrollHeight = document.body.scrollHeight;
                        if (newScrollHeight > scrollHeight + viewportHeight) {
                            break; // Stop if page keeps growing
                        }
                    }
                    
                    // Scroll to bottom
                    window.scrollTo(0, document.body.scrollHeight);
                    await new Promise(r => setTimeout(r, 300));
                    
                    // Scroll back to top
                    window.scrollTo(0, 0);
                    await new Promise(r => setTimeout(r, 200));
                }
            """)
        except Exception as e:
            logger.warning(f"Scroll to load failed: {e}")
    
    async def _wait_for_images(self, page: Page):
        """
        Wait for all images to be fully loaded, including lazy-loaded images.
        """
        try:
            await page.evaluate("""
                () => {
                    // Force load lazy-loaded images (WordPress, etc.)
                    const lazyImages = document.querySelectorAll('img[loading="lazy"], img[data-src], img[data-lazy-src], img[data-srcset]');
                    lazyImages.forEach(img => {
                        if (img.dataset.src) {
                            img.src = img.dataset.src;
                        }
                        if (img.dataset.lazySrc) {
                            img.src = img.dataset.lazySrc;
                        }
                        if (img.dataset.srcset) {
                            img.srcset = img.dataset.srcset;
                        }
                        img.loading = 'eager';
                    });
                    
                    return Promise.all(
                        Array.from(document.images)
                            .filter(img => !img.complete)
                            .map(img => new Promise((resolve) => {
                                img.onload = resolve;
                                img.onerror = resolve;
                                // Timeout for individual images
                                setTimeout(resolve, 5000);
                            }))
                    );
                }
            """)
            
            # Also wait for background images in CSS
            await page.evaluate("""
                () => {
                    const elements = document.querySelectorAll('*');
                    const bgImages = [];
                    
                    elements.forEach(el => {
                        const style = window.getComputedStyle(el);
                        const bgImage = style.backgroundImage;
                        if (bgImage && bgImage !== 'none' && bgImage.includes('url(')) {
                            const urlMatch = bgImage.match(/url\\(["']?([^"')]+)["']?\\)/);
                            if (urlMatch && urlMatch[1]) {
                                bgImages.push(urlMatch[1]);
                            }
                        }
                    });
                    
                    return Promise.all(
                        bgImages.map(url => new Promise((resolve) => {
                            const img = new Image();
                            img.onload = resolve;
                            img.onerror = resolve;
                            img.src = url;
                            setTimeout(resolve, 3000);
                        }))
                    );
                }
            """)
        except Exception as e:
            logger.warning(f"Wait for images failed: {e}")
            await page.wait_for_timeout(1000)
    
    async def _wait_for_animations(self, page: Page):
        """
        Wait for CSS animations and transitions to complete.
        """
        try:
            await page.evaluate("""
                () => {
                    return new Promise((resolve) => {
                        // Get all elements with animations or transitions
                        const elements = document.querySelectorAll('*');
                        const animatedElements = [];
                        
                        elements.forEach(el => {
                            const style = window.getComputedStyle(el);
                            const animDuration = parseFloat(style.animationDuration) || 0;
                            const transDuration = parseFloat(style.transitionDuration) || 0;
                            
                            if (animDuration > 0 || transDuration > 0) {
                                animatedElements.push({
                                    element: el,
                                    duration: Math.max(animDuration, transDuration) * 1000
                                });
                            }
                        });
                        
                        if (animatedElements.length === 0) {
                            resolve();
                            return;
                        }
                        
                        // Wait for the longest animation (max 3 seconds)
                        const maxWait = Math.min(
                            Math.max(...animatedElements.map(a => a.duration)),
                            3000
                        );
                        
                        setTimeout(resolve, maxWait + 100);
                    });
                }
            """)
        except Exception as e:
            logger.warning(f"Wait for animations failed: {e}")
            await page.wait_for_timeout(500)
    
    async def extract_dom_structure(
        self,
        url: str,
        viewport: Optional[Dict] = None,
        login_script: Optional[str] = None,
        wait_for_selector: Optional[str] = None,
    ) -> Dict:
        """
        Extract DOM structure and computed styles.
        
        Args:
            url: Website URL
            viewport: Viewport dimensions
            
        Returns:
            DOM structure with computed styles
        """
        # Convert localhost URLs for Docker container access
        url, extra_headers = convert_localhost_url(url)
        
        page = await self._new_page(viewport or {"width": 1440, "height": 1024})
        
        # Set extra headers (e.g., Host header for localhost dev servers)
        if extra_headers:
            await page.set_extra_http_headers(extra_headers)
        
        try:
            await self._prepare_page_state(
                page,
                url,
                login_script=login_script,
                wait_for_selector=wait_for_selector,
                dismiss_cookies=True,
            )

            return await self._extract_dom_from_page(page)

        finally:
            await page.close()

    async def _extract_dom_from_page(self, page: Page) -> Dict:
        """Extract the DOM tree + computed styles from an ALREADY-SETTLED page.

        Element bounds (``getBoundingClientRect``) are only meaningful relative to
        the render they were measured in. Capturing them from a *different* page
        load than the screenshot was the root of misplaced markers: the two loads
        settled at different heights (login-gated pages especially), so a matched
        element's DOM box could land tens of thousands of pixels away from where it
        actually is in the screenshot. Callers that already have the screenshot's
        page must read the DOM from that same page via this helper.
        """
        return await page.evaluate(_DOM_EXTRACTION_JS)
    
    async def extract_colors(
        self,
        url: str,
        viewport: Optional[Dict] = None,
        login_script: Optional[str] = None,
        wait_for_selector: Optional[str] = None,
    ) -> List[str]:
        """
        Extract all colors used on the page.
        
        Args:
            url: Website URL
            viewport: Viewport dimensions
            
        Returns:
            List of unique colors (hex format)
        """
        # Convert localhost URLs for Docker container access
        url, extra_headers = convert_localhost_url(url)
        
        page = await self._new_page(viewport or {"width": 1440, "height": 1024})
        
        # Set extra headers (e.g., Host header for localhost dev servers)
        if extra_headers:
            await page.set_extra_http_headers(extra_headers)
        
        try:
            await self._prepare_page_state(
                page,
                url,
                login_script=login_script,
                wait_for_selector=wait_for_selector,
                dismiss_cookies=True,
            )
            
            colors = await page.evaluate("""
                () => {
                    const colors = new Set();
                    
                    function rgbToHex(rgb) {
                        const match = rgb.match(/^rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*[\\d.]+)?\\)$/);
                        if (!match) return rgb;
                        
                        const r = parseInt(match[1]);
                        const g = parseInt(match[2]);
                        const b = parseInt(match[3]);
                        
                        return '#' + [r, g, b].map(x => {
                            const hex = x.toString(16);
                            return hex.length === 1 ? '0' + hex : hex;
                        }).join('');
                    }
                    
                    document.querySelectorAll('*').forEach(element => {
                        const style = window.getComputedStyle(element);
                        
                        // Extract color
                        if (style.color && style.color !== 'rgba(0, 0, 0, 0)') {
                            colors.add(rgbToHex(style.color));
                        }
                        
                        // Extract background color
                        if (style.backgroundColor && style.backgroundColor !== 'rgba(0, 0, 0, 0)') {
                            colors.add(rgbToHex(style.backgroundColor));
                        }
                        
                        // Extract border color
                        if (style.borderColor && style.borderColor !== 'rgba(0, 0, 0, 0)') {
                            colors.add(rgbToHex(style.borderColor));
                        }
                    });
                    
                    return Array.from(colors).filter(c => c.startsWith('#'));
                }
            """)
            
            return colors
            
        finally:
            await page.close()
    
    async def extract_colors_with_elements(
        self,
        url: str,
        viewport: Optional[Dict] = None,
        login_script: Optional[str] = None,
        wait_for_selector: Optional[str] = None,
    ) -> List[Dict]:
        """
        Extract all colors with their element information.
        
        Args:
            url: Website URL
            viewport: Viewport dimensions
            
        Returns:
            List of color info with element details
        """
        # Convert localhost URLs for Docker container access
        url, extra_headers = convert_localhost_url(url)
        
        page = await self._new_page(viewport or {"width": 1440, "height": 1024})
        
        # Set extra headers (e.g., Host header for localhost dev servers)
        if extra_headers:
            await page.set_extra_http_headers(extra_headers)
        
        try:
            await self._prepare_page_state(
                page,
                url,
                login_script=login_script,
                wait_for_selector=wait_for_selector,
                dismiss_cookies=True,
            )
            
            color_elements = await page.evaluate("""
                () => {
                    const colorMap = new Map();
                    
                    function rgbToHex(rgb) {
                        const match = rgb.match(/^rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*[\\d.]+)?\\)$/);
                        if (!match) return rgb;
                        
                        const r = parseInt(match[1]);
                        const g = parseInt(match[2]);
                        const b = parseInt(match[3]);
                        
                        return '#' + [r, g, b].map(x => {
                            const hex = x.toString(16);
                            return hex.length === 1 ? '0' + hex : hex;
                        }).join('');
                    }
                    
                    function getSelector(element) {
                        if (element.id) return '#' + element.id;
                        
                        let selector = element.tagName.toLowerCase();
                        if (element.className && typeof element.className === 'string') {
                            const classes = element.className.trim().split(/\\s+/).filter(c => c).slice(0, 2);
                            if (classes.length > 0) {
                                selector += '.' + classes.join('.');
                            }
                        }
                        return selector;
                    }
                    
                    function getElementName(element) {
                        // Try to get a meaningful name
                        if (element.id) return element.id;
                        if (element.getAttribute('aria-label')) return element.getAttribute('aria-label');
                        if (element.getAttribute('name')) return element.getAttribute('name');
                        if (element.getAttribute('alt')) return element.getAttribute('alt');
                        
                        // Use text content if short
                        const text = element.textContent?.trim();
                        if (text && text.length <= 30) return text;
                        if (text && text.length > 30) return text.substring(0, 30) + '...';
                        
                        // Fall back to tag + class
                        const classes = element.className && typeof element.className === 'string' 
                            ? element.className.trim().split(/\\s+/).filter(c => c).slice(0, 2).join(' ')
                            : '';
                        return element.tagName.toLowerCase() + (classes ? ' (' + classes + ')' : '');
                    }
                    
                    document.querySelectorAll('*').forEach(element => {
                        const style = window.getComputedStyle(element);
                        const rect = element.getBoundingClientRect();
                        
                        // Skip invisible elements
                        if (rect.width === 0 || rect.height === 0) return;
                        if (style.display === 'none' || style.visibility === 'hidden') return;
                        
                        const selector = getSelector(element);
                        const elementName = getElementName(element);
                        const coords = { x: Math.round(rect.x), y: Math.round(rect.y) };
                        
                        // Extract text color
                        if (style.color && style.color !== 'rgba(0, 0, 0, 0)') {
                            const hex = rgbToHex(style.color);
                            if (hex.startsWith('#')) {
                                const key = hex + '|text';
                                if (!colorMap.has(key)) {
                                    colorMap.set(key, {
                                        color: hex,
                                        type: 'text',
                                        elements: []
                                    });
                                }
                                colorMap.get(key).elements.push({
                                    selector: selector,
                                    name: elementName,
                                    coordinates: coords
                                });
                            }
                        }
                        
                        // Extract background color
                        if (style.backgroundColor && style.backgroundColor !== 'rgba(0, 0, 0, 0)') {
                            const hex = rgbToHex(style.backgroundColor);
                            if (hex.startsWith('#')) {
                                const key = hex + '|background';
                                if (!colorMap.has(key)) {
                                    colorMap.set(key, {
                                        color: hex,
                                        type: 'background',
                                        elements: []
                                    });
                                }
                                colorMap.get(key).elements.push({
                                    selector: selector,
                                    name: elementName,
                                    coordinates: coords
                                });
                            }
                        }
                        
                        // Extract border color
                        if (style.borderColor && style.borderColor !== 'rgba(0, 0, 0, 0)' && 
                            style.borderWidth !== '0px') {
                            const hex = rgbToHex(style.borderColor);
                            if (hex.startsWith('#')) {
                                const key = hex + '|border';
                                if (!colorMap.has(key)) {
                                    colorMap.set(key, {
                                        color: hex,
                                        type: 'border',
                                        elements: []
                                    });
                                }
                                colorMap.get(key).elements.push({
                                    selector: selector,
                                    name: elementName,
                                    coordinates: coords
                                });
                            }
                        }
                    });
                    
                    return Array.from(colorMap.values());
                }
            """)
            
            return color_elements
            
        finally:
            await page.close()
    
    async def extract_fonts(
        self,
        url: str,
        viewport: Optional[Dict] = None,
        login_script: Optional[str] = None,
        wait_for_selector: Optional[str] = None,
    ) -> List[Dict]:
        """
        Extract all fonts used on the page.
        
        Args:
            url: Website URL
            viewport: Viewport dimensions
            
        Returns:
            List of font information
        """
        # Convert localhost URLs for Docker container access
        url, extra_headers = convert_localhost_url(url)
        
        page = await self._new_page(viewport or {"width": 1440, "height": 1024})
        
        # Set extra headers (e.g., Host header for localhost dev servers)
        if extra_headers:
            await page.set_extra_http_headers(extra_headers)
        
        try:
            await self._prepare_page_state(
                page,
                url,
                login_script=login_script,
                wait_for_selector=wait_for_selector,
                dismiss_cookies=True,
            )
            
            fonts = await page.evaluate("""
                () => {
                    const fontMap = new Map();
                    
                    document.querySelectorAll('*').forEach(element => {
                        const style = window.getComputedStyle(element);
                        const fontFamily = style.fontFamily;
                        const fontSize = style.fontSize;
                        const fontWeight = style.fontWeight;
                        
                        if (fontFamily) {
                            const key = `${fontFamily}|${fontSize}|${fontWeight}`;
                            if (!fontMap.has(key)) {
                                fontMap.set(key, {
                                    family: fontFamily,
                                    size: fontSize,
                                    weight: fontWeight,
                                    count: 0
                                });
                            }
                            fontMap.get(key).count++;
                        }
                    });
                    
                    return Array.from(fontMap.values())
                        .sort((a, b) => b.count - a.count);
                }
            """)
            
            return fonts
            
        finally:
            await page.close()
    
    async def capture_element_screenshot(self, url: str, selector: str,
                                        output_path: str,
                                        viewport: Optional[Dict] = None) -> Optional[str]:
        """
        Capture screenshot of a specific element.
        
        Args:
            url: Website URL
            selector: CSS selector for the element
            output_path: Path to save screenshot
            viewport: Viewport dimensions
            
        Returns:
            Path to saved screenshot or None if element not found
        """
        # Convert localhost URLs for Docker container access
        url, extra_headers = convert_localhost_url(url)
        
        page = await self._new_page(viewport or {"width": 1440, "height": 1024}, 2)
        
        # Set extra headers (e.g., Host header for localhost dev servers)
        if extra_headers:
            await page.set_extra_http_headers(extra_headers)
        
        try:
            await page.goto(url, wait_until="networkidle", timeout=self.timeout)
            
            element = await page.query_selector(selector)
            if not element:
                logger.warning(f"Element not found: {selector}")
                return None
            
            await element.screenshot(path=output_path, scale="device")
            logger.info(f"Element screenshot saved: {output_path}")
            return output_path
            
        finally:
            await page.close()
    
    async def analyze_website(self, url: str,
                             output_dir: Path,
                             viewport: Optional[Dict] = None,
                             wait_for_selector: Optional[str] = None,
                             login_script: Optional[str] = None,
                             screenshot_mode: str = "fullpage",
                             component_selector: Optional[str] = None,
                             selector_resolution_callback: Optional[Callable[[List[str]], Awaitable[Optional[str]]]] = None) -> Dict:
        """
        Complete website analysis pipeline.
        
        Args:
            url: Website URL
            output_dir: Directory for outputs
            viewport: Viewport dimensions
            wait_for_selector: Selector to wait for
            
        Returns:
            Complete analysis results
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        viewport = viewport or {"width": 1440, "height": 1024}
        
        logger.info("Analyzing website: %s with viewport %s", _safe_log_url(url), viewport)
        
        # Capture screenshot with full page to get all scrollable content
        # The viewport width is used for responsive layout, full_page captures the entire height
        screenshot_path = output_dir / "website_screenshot.png"
        capture_result = await self.capture_screenshot(
            url, 
            str(screenshot_path), 
            viewport=viewport,
            wait_for_selector=wait_for_selector,
            full_page=screenshot_mode != "component",
            scroll_to_load=screenshot_mode != "component",
            login_script=login_script,
            screenshot_mode=screenshot_mode,
            component_selector=component_selector,
            selector_resolution_callback=selector_resolution_callback,
        )

        screenshot_metadata: Dict[str, Any] = {}
        if isinstance(capture_result, dict):
            screenshot_metadata = capture_result
        else:
            screenshot_metadata = {"path": str(capture_result)}

        # Prefer the DOM captured from the screenshot's own page — its bounds match
        # the pixels. Only fall back to a fresh load if that is somehow missing.
        dom_from_capture = screenshot_metadata.pop("dom_structure", None)

        extraction_start = asyncio.get_event_loop().time()
        if dom_from_capture is not None:
            colors, colors_with_elements, fonts = await asyncio.gather(
                self.extract_colors(
                    url,
                    viewport=viewport,
                    login_script=login_script,
                    wait_for_selector=wait_for_selector,
                ),
                self.extract_colors_with_elements(
                    url,
                    viewport=viewport,
                    login_script=login_script,
                    wait_for_selector=wait_for_selector,
                ),
                self.extract_fonts(
                    url,
                    viewport=viewport,
                    login_script=login_script,
                    wait_for_selector=wait_for_selector,
                ),
            )
            dom_structure = dom_from_capture
        else:
            logger.warning(
                "Screenshot page returned no DOM; falling back to a separate load. "
                "Marker coordinates may not align with the screenshot."
            )
            dom_structure, colors, colors_with_elements, fonts = await asyncio.gather(
                self.extract_dom_structure(
                    url,
                    viewport=viewport,
                    login_script=login_script,
                    wait_for_selector=wait_for_selector,
                ),
                self.extract_colors(
                    url,
                    viewport=viewport,
                    login_script=login_script,
                    wait_for_selector=wait_for_selector,
                ),
                self.extract_colors_with_elements(
                    url,
                    viewport=viewport,
                    login_script=login_script,
                    wait_for_selector=wait_for_selector,
                ),
                self.extract_fonts(
                    url,
                    viewport=viewport,
                    login_script=login_script,
                    wait_for_selector=wait_for_selector,
                ),
            )
        logger.info(
            "WebsiteTiming stage=post_capture_extraction_parallel elapsed_ms=%d",
            int((asyncio.get_event_loop().time() - extraction_start) * 1000),
        )
        
        # Save analysis data
        analysis_data = {
            "url": url,
            "viewport": viewport,
            "screenshot": str(screenshot_path),
            "screenshot_metadata": screenshot_metadata,
            "dom_structure": dom_structure,
            "colors": colors,
            "colors_with_elements": colors_with_elements,
            "fonts": fonts,
            "metadata": {
                "total_elements": self._count_elements(dom_structure),
                "unique_colors": len(colors),
                "unique_fonts": len(fonts),
                "screenshot_mode": screenshot_mode,
                "component_selector": component_selector
            }
        }
        
        # Save to JSON
        json_path = output_dir / "website_analysis.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(analysis_data, f, indent=2)
        
        logger.info(f"Website analysis complete. Results saved to {output_dir}")
        
        return analysis_data
    
    def _count_elements(self, node: Dict) -> int:
        """Recursively count DOM elements."""
        if not node:
            return 0
        count = 1
        for child in node.get("children", []):
            count += self._count_elements(child)
        return count


async def analyze_website_async(url: str, output_dir: Path,
                               viewport: Optional[Dict] = None,
                               wait_for_selector: Optional[str] = None,
                               timeout: int = 30000,
                               login_script: Optional[str] = None,
                               screenshot_mode: str = "fullpage",
                               component_selector: Optional[str] = None,
                               selector_resolution_callback: Optional[Callable[[List[str]], Awaitable[Optional[str]]]] = None) -> Dict:
    """
    Async helper function to analyze a website.
    
    Args:
        url: Website URL
        output_dir: Output directory
        viewport: Viewport configuration
        wait_for_selector: Selector to wait for
        timeout: Timeout in milliseconds
        
    Returns:
        Analysis results
    """
    async with WebsiteAnalyzer(timeout=timeout) as analyzer:
        return await analyzer.analyze_website(
            url, 
            output_dir, 
            viewport=viewport,
            wait_for_selector=wait_for_selector,
            login_script=login_script,
            screenshot_mode=screenshot_mode,
            component_selector=component_selector,
            selector_resolution_callback=selector_resolution_callback,
        )
