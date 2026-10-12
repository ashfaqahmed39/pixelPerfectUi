"""Figma design data extraction service."""

import requests
from typing import Dict, List, Optional, Any, Callable
import json
from pathlib import Path
import logging
import hashlib
import time
from datetime import datetime, timedelta

import os
import threading

logger = logging.getLogger(__name__)

# Global cache for Figma API responses
# Structure: {cache_key: {"data": response_data, "timestamp": datetime, "file_key": str}}
_figma_cache: Dict[str, Dict] = {}
CACHE_DURATION_MINUTES = 10080  # Cache responses for 7 days (60 * 24 * 7)
CACHE_DIR = Path("backend/cache/figma")
IMAGE_BINARY_CACHE_DIR = Path("backend/cache/figma_images")

# Token fetch cooldown to avoid rate-limit bursts on uncached requests.
# Structure: {token_hash: {"until": datetime, "last_request_key": str}}
_token_fetch_cooldowns: Dict[str, Dict[str, Any]] = {}
FORCE_REFRESH_COOLDOWN_SECONDS = 120
MAX_RATE_LIMIT_RETRY_DELAY_SECONDS = 120

# Track full-file cache warmups to avoid duplicate background fetches.
_master_cache_warmups_inflight: set[str] = set()
_master_cache_warmups_lock = threading.Lock()

# Ensure cache directory exists
CACHE_DIR.mkdir(parents=True, exist_ok=True)
IMAGE_BINARY_CACHE_DIR.mkdir(parents=True, exist_ok=True)


def get_cache_key(
    file_key: str, node_id: Optional[str] = None, endpoint: str = "file"
) -> str:
    """Generate a cache key for Figma API requests."""
    key_parts = [file_key, endpoint]
    if node_id:
        key_parts.append(node_id)
    return hashlib.md5(":".join(key_parts).encode()).hexdigest()


def normalize_node_id(node_id: Optional[str]) -> str:
    """Normalize node id for cache key compatibility."""
    if not node_id:
        return ""
    return node_id.strip().replace("-", ":")


def extract_node_id_from_url(figma_url: Optional[str]) -> str:
    """Extract node-id query param from Figma URL."""
    if not figma_url:
        return ""

    try:
        from urllib.parse import urlparse, parse_qs

        parsed = urlparse(figma_url)
        query_params = parse_qs(parsed.query)
        node_values = query_params.get("node-id") or []
        if not node_values:
            return ""
        return (node_values[0] or "").strip()
    except Exception:
        return ""


def get_effective_request_node_id(
    figma_url: Optional[str], node_id: Optional[str]
) -> str:
    """Resolve node id from explicit input first, then URL query param."""
    explicit = (node_id or "").strip()
    if explicit:
        return explicit
    return extract_node_id_from_url(figma_url)


def _node_exists_in_document(document: Dict, target_node_id: str) -> bool:
    """Check if a node id exists in a Figma document tree."""
    if not document or not target_node_id:
        return False

    if document.get("id") == target_node_id:
        return True

    for child in document.get("children", []):
        if _node_exists_in_document(child, target_node_id):
            return True

    return False


def _get_cache_path(cache_key: str) -> Path:
    """Get the file path for a cache key."""
    return CACHE_DIR / f"{cache_key}.json"


def _load_from_disk(cache_key: str) -> Optional[Dict]:
    """Load cached response from disk."""
    cache_path = _get_cache_path(cache_key)
    if not cache_path.exists():
        return None

    try:
        # Check file modification time
        mtime = datetime.fromtimestamp(cache_path.stat().st_mtime)
        if datetime.now() - mtime > timedelta(minutes=CACHE_DURATION_MINUTES):
            # Expired
            logger.info(f"Disk cache expired for key {cache_key[:8]}")
            return None

        with open(cache_path, "r") as f:
            data = json.load(f)
            return data
    except Exception as e:
        logger.error(f"Error loading cache from disk: {e}")
        return None


def _is_cache_file_fresh(cache_path: Path) -> bool:
    """Return True if cache file exists and is still within TTL."""
    if not cache_path.exists():
        return False

    try:
        mtime = datetime.fromtimestamp(cache_path.stat().st_mtime)
        return datetime.now() - mtime <= timedelta(minutes=CACHE_DURATION_MINUTES)
    except Exception:
        return False


def has_cached_response(cache_key: str) -> bool:
    """Fast existence check for cache without loading/parsing payload."""
    cached = _figma_cache.get(cache_key)
    if cached and datetime.now() - cached["timestamp"] < timedelta(
        minutes=CACHE_DURATION_MINUTES
    ):
        return True

    return _is_cache_file_fresh(_get_cache_path(cache_key))


def _save_to_disk(cache_key: str, data: Dict):
    """Save response to disk."""
    try:
        cache_path = _get_cache_path(cache_key)
        with open(cache_path, "w") as f:
            json.dump(data, f)
    except Exception as e:
        logger.error(f"Error saving cache to disk: {e}")


def get_cached_response(cache_key: str) -> Optional[Dict]:
    """Get cached response if valid (memory or disk)."""
    # 1. Check memory cache
    if cache_key in _figma_cache:
        cached = _figma_cache[cache_key]
        if datetime.now() - cached["timestamp"] < timedelta(
            minutes=CACHE_DURATION_MINUTES
        ):
            logger.info(f"Using memory cached Figma response (key: {cache_key[:8]}...)")
            return cached["data"]
        else:
            # Cache expired
            del _figma_cache[cache_key]

    # 2. Check disk cache
    disk_data = _load_from_disk(cache_key)
    if disk_data:
        logger.info(f"Using disk cached Figma response (key: {cache_key[:8]}...)")
        # Populate memory cache for next time
        _figma_cache[cache_key] = {
            "data": disk_data,
            "timestamp": datetime.now(),  # Update timestamp to now since we just read it
            "file_key": "unknown",  # flattened, doesn't matter for read
        }
        return disk_data

    return None


def set_cached_response(cache_key: str, data: Dict, file_key: str):
    """Cache a Figma API response to memory and disk."""
    # Memory
    _figma_cache[cache_key] = {
        "data": data,
        "timestamp": datetime.now(),
        "file_key": file_key,
    }

    # Disk
    _save_to_disk(cache_key, data)

    logger.info(
        f"Cached Figma response (key: {cache_key[:8]}..., expires in {CACHE_DURATION_MINUTES} min)"
    )


def clear_cache_for_file(file_key: str):
    """Clear all cached responses for a specific file (memory only for now as we don't index files on disk)."""
    # Memory
    keys_to_delete = [
        k for k, v in _figma_cache.items() if v.get("file_key") == file_key
    ]
    for key in keys_to_delete:
        del _figma_cache[key]

        # Try to delete from disk too if we find it
        try:
            cache_path = _get_cache_path(key)
            if cache_path.exists():
                os.remove(cache_path)
        except Exception as e:
            logger.error(f"Error deleting disk cache: {e}")

    logger.info(f"Cleared cached responses for file {file_key}")


def _token_hash(access_token: str) -> str:
    """Generate a stable hash key for token-based cooldown tracking."""
    return hashlib.sha256(access_token.strip().encode()).hexdigest()


def build_request_key(file_key: Optional[str], node_id: Optional[str]) -> str:
    """Build normalized request signature for file/node combination."""
    normalized_file_key = (file_key or "").strip()
    normalized_node_id = normalize_node_id(node_id)
    return f"{normalized_file_key}::{normalized_node_id or '__full__'}"


def get_token_request_cooldown_remaining(
    access_token: str,
    request_key: Optional[str],
    *,
    force_refresh: bool = False,
    can_use_cache: bool = False,
) -> int:
    """Get remaining cooldown seconds for token requests.

    Rules:
    - force_refresh=True: always enforce cooldown by token
    - force_refresh=False + cache-hit: allow (no Figma API call)
    - force_refresh=False + uncached request: enforce cooldown
    """
    token = (access_token or "").strip()
    if not token:
        return 0

    key = _token_hash(token)
    state = _token_fetch_cooldowns.get(key)
    if not state:
        return 0

    until = state.get("until")
    if not until:
        _token_fetch_cooldowns.pop(key, None)
        return 0

    remaining = int((until - datetime.now()).total_seconds())
    if remaining <= 0:
        _token_fetch_cooldowns.pop(key, None)
        return 0

    if not force_refresh and can_use_cache:
        return 0

    return remaining


def register_token_request(
    access_token: str,
    request_key: Optional[str],
    cooldown_seconds: int = FORCE_REFRESH_COOLDOWN_SECONDS,
):
    """Register a token request and start/refresh cooldown window."""
    token = (access_token or "").strip()
    if not token:
        return

    window_seconds = max(int(cooldown_seconds), 0)
    if window_seconds <= 0:
        return

    key = _token_hash(token)
    _token_fetch_cooldowns[key] = {
        "until": datetime.now() + timedelta(seconds=window_seconds),
        "last_request_key": (request_key or "").strip(),
    }


def will_figma_request_use_cache(
    file_key: str, node_id: Optional[str] = None, force_refresh: bool = False
) -> bool:
    """Check whether file/node metadata request can use cache."""
    if force_refresh:
        return False

    if not file_key:
        return False

    normalized_node_id = normalize_node_id(node_id)
    raw_node_id = (node_id or "").strip()

    # Check direct node cache variants first.
    node_cache_candidates = [normalized_node_id] if normalized_node_id else []
    if raw_node_id and raw_node_id not in node_cache_candidates:
        node_cache_candidates.append(raw_node_id)

    for candidate in node_cache_candidates:
        for endpoint in ("node", "file"):
            node_cache_key = get_cache_key(
                file_key, node_id=candidate, endpoint=endpoint
            )
            if get_cached_response(node_cache_key) is not None:
                return True

    master_cache_key = get_cache_key(file_key, endpoint="file")
    master_cached = get_cached_response(master_cache_key)
    if not master_cached:
        return False

    # If no specific node requested, full file metadata cache is enough.
    if not normalized_node_id:
        return True

    # For node-scoped requests, master cache only helps if that node exists in the cached document.
    return _node_exists_in_document(
        master_cached.get("document", {}), normalized_node_id
    )


def will_figma_image_export_use_cache(
    file_key: str,
    node_id: Optional[str] = None,
    scale: int = 2,
    image_format: str = "png",
    force_refresh: bool = False,
) -> bool:
    """Check whether Figma image export call can use cache."""
    if force_refresh:
        return False

    if not file_key:
        return False

    normalized_node_id = normalize_node_id(node_id)
    raw_node_id = (node_id or "").strip()
    image_endpoint = f"images_{scale}_{image_format}"

    if normalized_node_id:
        candidates = [normalized_node_id]
        if raw_node_id and raw_node_id not in candidates:
            candidates.append(raw_node_id)

        for candidate in candidates:
            cache_key = get_cache_key(
                file_key,
                node_id=",".join(sorted([candidate])),
                endpoint=image_endpoint,
            )
            if get_cached_response(cache_key) is not None:
                return True
        return False

    # Full-document requests export all top-level frame ids together.
    master_cache_key = get_cache_key(file_key, endpoint="file")
    master_cached = get_cached_response(master_cache_key)
    if not master_cached:
        return False

    document = master_cached.get("document", {})
    export_ids = [
        (child.get("id") or "").strip()
        for child in document.get("children", [])
        if (child.get("id") or "").strip()
    ]
    if not export_ids:
        return False

    normalized_export_ids = sorted(
        id_value.replace("-", ":") for id_value in export_ids
    )
    cache_key = get_cache_key(
        file_key,
        node_id=",".join(normalized_export_ids),
        endpoint=image_endpoint,
    )
    return get_cached_response(cache_key) is not None


def will_figma_extraction_use_cache(
    file_key: str, node_id: Optional[str] = None, force_refresh: bool = False
) -> bool:
    """Check whether full Figma extraction can run without hitting Figma API."""
    metadata_cached = will_figma_request_use_cache(
        file_key, node_id=node_id, force_refresh=force_refresh
    )
    image_cached = will_figma_image_export_use_cache(
        file_key, node_id=node_id, force_refresh=force_refresh
    )
    return metadata_cached and image_cached


class FigmaExtractor:
    """Extract design data from Figma using the Figma API."""

    def __init__(
        self,
        api_base_url: str = "https://api.figma.com/v1",
        cancel_check: Optional[Callable[[], bool]] = None,
        rate_limit_retry_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        """
        Initialize Figma extractor.

        Args:
            api_base_url: Base URL for Figma API
        """
        self.api_base_url = api_base_url
        self.session = requests.Session()
        self.use_cache = True  # Enable caching by default
        self.timeout = 120  # 2 minute timeout for large files
        self.cancel_check = cancel_check
        self.rate_limit_retry_callback = rate_limit_retry_callback

    def _is_cancelled(self) -> bool:
        return bool(self.cancel_check and self.cancel_check())

    def _sleep_with_cancel(self, delay_seconds: float):
        """Sleep in short intervals and abort early if cancelled."""
        deadline = time.time() + max(delay_seconds, 0)
        while time.time() < deadline:
            if self._is_cancelled():
                raise RuntimeError("Comparison stopped by user")
            time.sleep(min(0.5, max(0.0, deadline - time.time())))

    @staticmethod
    def _elapsed_ms(start_time: float) -> int:
        """Convert a perf_counter start time to elapsed milliseconds."""
        return int((time.perf_counter() - start_time) * 1000)

    @staticmethod
    def _parse_retry_after_seconds(retry_after: Optional[str]) -> Optional[int]:
        """Parse Retry-After header value as seconds when possible."""
        if not retry_after:
            return None
        try:
            seconds = int(retry_after)
            return seconds if seconds > 0 else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _is_figma_rate_limited_error(error: Exception) -> bool:
        """Return True when exception represents an HTTP 429 from Figma."""
        if isinstance(error, requests.exceptions.HTTPError) and error.response is not None:
            return error.response.status_code == 429
        return "429" in str(error)

    def _emit_rate_limit_retry(
        self,
        *,
        attempt: int,
        max_retries: int,
        delay_seconds: int,
        retry_after_seconds: Optional[int],
        was_capped: bool,
    ):
        """Publish rate-limit retry event to observers (if configured)."""
        if not self.rate_limit_retry_callback:
            return

        payload = {
            "attempt": attempt,
            "max_retries": max_retries,
            "delay_seconds": delay_seconds,
            "retry_after_seconds": retry_after_seconds,
            "was_capped": was_capped,
        }
        try:
            self.rate_limit_retry_callback(payload)
        except Exception as callback_error:
            logger.warning("Rate-limit retry callback failed: %s", callback_error)

    def _get_rate_limit_delay_seconds(
        self,
        response: requests.Response,
        *,
        attempt: int,
        base_delay: float,
    ) -> tuple[int, Optional[int], bool]:
        """Compute delay for 429 retries with sane cap for UX."""
        retry_after_seconds = self._parse_retry_after_seconds(
            response.headers.get("Retry-After")
        )
        default_delay = int(max(1, base_delay * (2**attempt)))
        raw_delay = retry_after_seconds if retry_after_seconds is not None else default_delay
        capped_delay = min(raw_delay, MAX_RATE_LIMIT_RETRY_DELAY_SECONDS)
        return capped_delay, retry_after_seconds, raw_delay > capped_delay

    def set_access_token(self, token: str):
        """Set the Figma API access token."""
        self.session.headers.update({"X-Figma-Token": token})

    def extract_file_key(self, figma_url: str) -> Optional[str]:
        """
        Extract file key from Figma URL.

        Supports both old and new Figma URL formats:
        - https://www.figma.com/file/ABC123/Design-Name -> ABC123
        - https://www.figma.com/design/ABC123/Design-Name -> ABC123
        """
        try:
            # Handle both /file/ and /design/ URL formats
            if "/file/" in figma_url:
                parts = figma_url.split("/file/")[1].split("/")
                return parts[0]
            elif "/design/" in figma_url:
                parts = figma_url.split("/design/")[1].split("/")
                return parts[0]
        except Exception as e:
            logger.error(f"Error extracting file key from URL: {e}")
        return None

    def get_file_data(self, file_key: str, force_refresh: bool = False) -> Dict:
        """
        Fetch file data from Figma API with caching.

        Args:
            file_key: Figma file key
            force_refresh: If True, bypass cache and fetch fresh data

        Returns:
            Complete file data from Figma API
        """
        # Check cache first
        cache_key = get_cache_key(file_key, endpoint="file")
        if self.use_cache and not force_refresh:
            cached = get_cached_response(cache_key)
            if cached:
                return cached

        url = f"{self.api_base_url}/files/{file_key}"

        try:
            response = self._make_request_with_retry(url)
            data = response.json()

            # Cache the response
            if self.use_cache:
                set_cached_response(cache_key, data, file_key)

            return data
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 429:
                logger.error(
                    "Figma API rate limit exceeded. Please wait a minute and try again."
                )
                raise ValueError(
                    "Figma API rate limit exceeded. Please wait 1-2 minutes and try again. Personal tokens are limited to 2 requests per minute. TIP: The same design is cached for 30 minutes - try again with the same URL!"
                )
            logger.error(f"HTTP error fetching Figma file: {e}")
            raise
        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching Figma file: {e}")
            raise

    def get_node_data(
        self, file_key: str, node_id: str, force_refresh: bool = False
    ) -> Dict:
        """
        Fetch specific node data from Figma API with caching.

        Args:
            file_key: Figma file key
            node_id: Node ID to fetch
            force_refresh: If True, bypass cache

        Returns:
            Node data
        """
        # Check cache first
        cache_key = get_cache_key(file_key, node_id=node_id, endpoint="node")
        if self.use_cache and not force_refresh:
            cached = get_cached_response(cache_key)
            if cached:
                return cached

        url = f"{self.api_base_url}/files/{file_key}/nodes"
        params = {"ids": node_id}

        try:
            response = self._make_request_with_retry(url, params=params)
            data = response.json()

            # Cache the response
            if self.use_cache:
                set_cached_response(cache_key, data, file_key)

            return data
        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching Figma node: {e}")
            raise

    def _make_request_with_retry(
        self,
        url: str,
        params: Optional[Dict] = None,
        max_retries: int = 2,
        base_delay: float = 30.0,
    ) -> requests.Response:
        """
        Make a request with exponential backoff retry on rate limit.

        Args:
            url: Request URL
            params: Query parameters
            max_retries: Maximum number of retries
            base_delay: Base delay in seconds (will be multiplied for each retry)

        Returns:
            Response object
        """
        last_exception = None

        for attempt in range(max_retries + 1):
            try:
                if self._is_cancelled():
                    raise RuntimeError("Comparison stopped by user")

                response = self.session.get(url, params=params, timeout=self.timeout)

                if response.status_code == 429:
                    if attempt < max_retries:
                        delay, retry_after_seconds, was_capped = self._get_rate_limit_delay_seconds(
                            response,
                            attempt=attempt,
                            base_delay=base_delay,
                        )
                        logger.warning(
                            "Rate limited. Waiting %ds before retry %d/%d%s",
                            delay,
                            attempt + 1,
                            max_retries,
                            " (Retry-After capped)" if was_capped else "",
                        )
                        self._emit_rate_limit_retry(
                            attempt=attempt + 1,
                            max_retries=max_retries,
                            delay_seconds=delay,
                            retry_after_seconds=retry_after_seconds,
                            was_capped=was_capped,
                        )
                        self._sleep_with_cancel(delay)
                        continue
                    else:
                        response.raise_for_status()

                response.raise_for_status()
                return response

            except requests.exceptions.HTTPError as e:
                last_exception = e
                if e.response is not None and e.response.status_code == 429 and attempt < max_retries:
                    delay, retry_after_seconds, was_capped = self._get_rate_limit_delay_seconds(
                        e.response,
                        attempt=attempt,
                        base_delay=base_delay,
                    )
                    logger.warning(
                        "Rate limited. Waiting %ds before retry %d/%d%s",
                        delay,
                        attempt + 1,
                        max_retries,
                        " (Retry-After capped)" if was_capped else "",
                    )
                    self._emit_rate_limit_retry(
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        delay_seconds=delay,
                        retry_after_seconds=retry_after_seconds,
                        was_capped=was_capped,
                    )
                    self._sleep_with_cancel(delay)
                else:
                    raise

        raise last_exception

    def export_image(
        self,
        file_key: str,
        node_ids: List[str],
        scale: int = 2,
        format: str = "png",
        output_dir: Optional[Path] = None,
    ) -> Dict[str, str]:
        """
        Export images for specific nodes with caching.

        Args:
            file_key: Figma file key
            node_ids: List of node IDs to export
            scale: Export scale (1x, 2x, etc.)
            format: Image format (png, jpg, svg, pdf)
            output_dir: Directory to save images (if None, returns URLs only)

        Returns:
            Dictionary mapping node IDs to image URLs or paths
        """
        export_start = time.perf_counter()

        # Check cache for image URLs
        cache_key = get_cache_key(
            file_key,
            node_id=",".join(sorted(node_ids)),
            endpoint=f"images_{scale}_{format}",
        )

        cached_urls = None
        if self.use_cache:
            cached_urls = get_cached_response(cache_key)

        if cached_urls:
            image_urls = cached_urls
            logger.info(
                "FigmaTiming stage=image_export_api elapsed_ms=0 file_key=%s node_count=%d scale=%s format=%s source=cache",
                file_key,
                len(node_ids),
                scale,
                format,
            )
        else:
            url = f"{self.api_base_url}/images/{file_key}"
            params = {"ids": ",".join(node_ids), "scale": scale, "format": format}

            try:
                api_start = time.perf_counter()
                response = self._make_request_with_retry(url, params=params)
                data = response.json()
                image_urls = data.get("images", {})
                logger.info(
                    "FigmaTiming stage=image_export_api elapsed_ms=%d file_key=%s node_count=%d scale=%s format=%s source=api",
                    self._elapsed_ms(api_start),
                    file_key,
                    len(node_ids),
                    scale,
                    format,
                )

                # Cache the URLs
                if self.use_cache:
                    set_cached_response(cache_key, image_urls, file_key)

            except requests.exceptions.RequestException as e:
                logger.error(f"Error exporting Figma images: {e}")
                raise

        # Download images if output directory specified
        if output_dir:
            output_dir = Path(output_dir)
            output_dir.mkdir(parents=True, exist_ok=True)

            result = {}
            download_total_start = time.perf_counter()
            downloaded_count = 0
            local_cache_hit_count = 0
            binary_cache_hit_count = 0
            for node_id, img_url in image_urls.items():
                if img_url:
                    # Check if image already exists locally
                    safe_id = node_id.replace(":", "_").replace(";", "_")
                    img_path = output_dir / f"{safe_id}.{format}"
                    normalized_node_id = normalize_node_id(node_id)
                    binary_cache_key = get_cache_key(
                        file_key,
                        node_id=normalized_node_id,
                        endpoint=f"image_binary_{scale}_{format}",
                    )
                    binary_cache_path = (
                        IMAGE_BINARY_CACHE_DIR / f"{binary_cache_key}.{format}"
                    )

                    if img_path.exists():
                        logger.info(f"Using cached image: {img_path}")
                        logger.info(
                            "FigmaTiming stage=image_download elapsed_ms=0 file_key=%s node_id=%s source=local_cache path=%s",
                            file_key,
                            node_id,
                            img_path,
                        )
                        result[node_id] = str(img_path)
                        local_cache_hit_count += 1
                        continue

                    if _is_cache_file_fresh(binary_cache_path):
                        cache_copy_start = time.perf_counter()
                        try:
                            with open(binary_cache_path, "rb") as src, open(
                                img_path, "wb"
                            ) as dst:
                                dst.write(src.read())
                            logger.info(
                                "FigmaTiming stage=image_download elapsed_ms=%d file_key=%s node_id=%s source=binary_cache bytes=%d path=%s",
                                self._elapsed_ms(cache_copy_start),
                                file_key,
                                node_id,
                                binary_cache_path.stat().st_size,
                                img_path,
                            )
                            result[node_id] = str(img_path)
                            binary_cache_hit_count += 1
                            continue
                        except Exception as cache_copy_error:
                            logger.warning(
                                "Failed to copy binary image cache for file_key=%s node_id=%s: %s",
                                file_key,
                                node_id,
                                cache_copy_error,
                            )

                    download_start = time.perf_counter()
                    img_response = requests.get(img_url, timeout=60)
                    img_response.raise_for_status()
                    image_bytes = len(img_response.content)

                    with open(img_path, "wb") as f:
                        f.write(img_response.content)

                    try:
                        with open(binary_cache_path, "wb") as cache_file:
                            cache_file.write(img_response.content)
                    except Exception as cache_write_error:
                        logger.warning(
                            "Failed to persist binary image cache for file_key=%s node_id=%s: %s",
                            file_key,
                            node_id,
                            cache_write_error,
                        )

                    logger.info(
                        "FigmaTiming stage=image_download elapsed_ms=%d file_key=%s node_id=%s source=network bytes=%d path=%s",
                        self._elapsed_ms(download_start),
                        file_key,
                        node_id,
                        image_bytes,
                        img_path,
                    )
                    downloaded_count += 1

                    result[node_id] = str(img_path)

            logger.info(
                "FigmaTiming stage=image_download_total elapsed_ms=%d file_key=%s total_nodes=%d downloaded=%d local_cache_hits=%d binary_cache_hits=%d",
                self._elapsed_ms(download_total_start),
                file_key,
                len(image_urls),
                downloaded_count,
                local_cache_hit_count,
                binary_cache_hit_count,
            )

            logger.info(
                "FigmaTiming stage=image_export_total elapsed_ms=%d file_key=%s node_count=%d",
                self._elapsed_ms(export_start),
                file_key,
                len(node_ids),
            )

            return result

        logger.info(
            "FigmaTiming stage=image_export_total elapsed_ms=%d file_key=%s node_count=%d",
            self._elapsed_ms(export_start),
            file_key,
            len(node_ids),
        )

        return image_urls

    def extract_design_tokens(self, node: Dict, parent_path: str = "") -> Dict:
        """
        Extract design tokens (colors, typography, spacing) from a Figma node.

        Args:
            node: Figma node object
            parent_path: Path of parent elements for context

        Returns:
            Extracted design tokens
        """
        node_name = node.get("name", "")
        node_type = node.get("type", "")

        # Build full path for better identification
        if parent_path:
            full_path = f"{parent_path} > {node_name}"
        else:
            full_path = node_name

        # Create a descriptive element name
        element_description = self._get_element_description(node)

        tokens = {
            "type": node_type,
            "name": node_name,
            "full_path": full_path,
            "element_description": element_description,
            "component_properties": self._extract_component_properties(node),
            "bounds": self._extract_bounds(node),
            "text_bounds": self._extract_text_bounds(node),
            "fills": self._extract_fills(node),
            "strokes": self._extract_strokes(node),
            "effects": self._extract_effects(node),
            "typography": self._extract_typography(node),
            "layout": self._extract_layout(node),
        }

        return tokens

    def _extract_component_properties(self, node: Dict) -> Dict[str, str]:
        """Extract component variant/property values for semantic matching."""
        raw = node.get("componentProperties") or {}
        if not isinstance(raw, dict):
            return {}

        extracted: Dict[str, str] = {}
        for key, value in raw.items():
            if not isinstance(value, dict):
                continue
            val = value.get("value")
            if val is None:
                continue
            extracted[str(key)] = str(val)
        return extracted

    def _get_element_description(self, node: Dict) -> str:
        """Generate a human-readable description of the element."""
        node_type = node.get("type", "").lower()
        node_name = node.get("name", "Unknown")

        # Map Figma types to readable descriptions
        type_descriptions = {
            "frame": "Container/Section",
            "group": "Group",
            "rectangle": "Rectangle/Box",
            "ellipse": "Circle/Oval",
            "text": "Text",
            "vector": "Icon/Shape",
            "instance": "Component Instance",
            "component": "Component",
            "line": "Line",
            "boolean_operation": "Combined Shape",
        }

        type_desc = type_descriptions.get(node_type, node_type.capitalize())

        # Check for common naming patterns
        name_lower = node_name.lower()
        if any(x in name_lower for x in ["button", "btn"]):
            return f"Button: {node_name}"
        elif any(x in name_lower for x in ["header", "nav", "navigation"]):
            return f"Navigation: {node_name}"
        elif any(x in name_lower for x in ["footer"]):
            return f"Footer: {node_name}"
        elif any(x in name_lower for x in ["card"]):
            return f"Card: {node_name}"
        elif any(x in name_lower for x in ["icon", "ico"]):
            return f"Icon: {node_name}"
        elif any(x in name_lower for x in ["image", "img", "photo"]):
            return f"Image: {node_name}"
        elif any(x in name_lower for x in ["input", "field", "textfield"]):
            return f"Input Field: {node_name}"
        elif any(x in name_lower for x in ["link", "anchor"]):
            return f"Link: {node_name}"
        elif any(x in name_lower for x in ["title", "heading", "h1", "h2", "h3"]):
            return f"Heading: {node_name}"
        elif any(x in name_lower for x in ["paragraph", "text", "body", "description"]):
            return f"Text: {node_name}"
        elif any(x in name_lower for x in ["background", "bg"]):
            return f"Background: {node_name}"
        elif any(x in name_lower for x in ["container", "wrapper", "section"]):
            return f"Section: {node_name}"

        return f"{type_desc}: {node_name}"

    def _extract_bounds(self, node: Dict) -> Optional[Dict]:
        """Extract bounding box information."""
        absolute_bounds = node.get("absoluteBoundingBox")
        if absolute_bounds:
            return {
                "x": absolute_bounds.get("x", 0),
                "y": absolute_bounds.get("y", 0),
                "width": absolute_bounds.get("width", 0),
                "height": absolute_bounds.get("height", 0),
            }
        return None

    def _extract_text_bounds(self, node: Dict) -> Optional[Dict]:
        """Tight box around the glyphs a TEXT node actually renders.

        A Figma TEXT layer's ``absoluteBoundingBox`` is its *text frame*, which for
        auto-width-off layers is as wide as the designer dragged it (often the full
        column, e.g. 320px) regardless of how short the string is.
        ``absoluteRenderBounds`` is the inked area — the real glyph extent.

        Comparing frame width against a browser's glyph width reported defects like
        "320px vs 98px" on text that renders correctly. Only meaningful for TEXT.
        """
        if str(node.get("type") or "").upper() != "TEXT":
            return None

        render = node.get("absoluteRenderBounds")
        if not isinstance(render, dict):
            return None

        width = render.get("width")
        height = render.get("height")
        if not width or not height:
            return None

        return {
            "x": render.get("x", 0),
            "y": render.get("y", 0),
            "width": width,
            "height": height,
        }

    def _extract_fills(self, node: Dict) -> List[Dict]:
        """Extract fill information (colors, gradients, images)."""
        fills = node.get("fills", [])
        extracted = []

        for fill in fills:
            if not fill.get("visible", True):
                continue

            fill_data = {"type": fill.get("type"), "opacity": fill.get("opacity", 1.0)}

            if fill.get("type") == "SOLID":
                color = fill.get("color", {})
                fill_data["color"] = self._rgba_to_hex(
                    color.get("r", 0),
                    color.get("g", 0),
                    color.get("b", 0),
                    color.get("a", 1.0),
                )
            elif fill.get("type") == "GRADIENT_LINEAR":
                fill_data["gradient_type"] = "linear"
                stops = []
                for stop in fill.get("gradientStops", []):
                    color = stop.get("color", {})
                    stops.append({
                        "position": stop.get("position", 0),
                        "color": self._rgba_to_hex(
                            color.get("r", 0),
                            color.get("g", 0),
                            color.get("b", 0),
                            color.get("a", 1.0),
                        ),
                    })
                fill_data["stops"] = stops

            extracted.append(fill_data)

        return extracted

    def _extract_strokes(self, node: Dict) -> List[Dict]:
        """Extract stroke information."""
        strokes = node.get("strokes", [])
        extracted = []

        for stroke in strokes:
            if not stroke.get("visible", True):
                continue

            stroke_data = {
                "type": stroke.get("type"),
                "weight": node.get("strokeWeight", 0),
                "opacity": stroke.get("opacity", 1.0),
            }

            if stroke.get("type") == "SOLID":
                color = stroke.get("color", {})
                stroke_data["color"] = self._rgba_to_hex(
                    color.get("r", 0),
                    color.get("g", 0),
                    color.get("b", 0),
                    color.get("a", 1.0),
                )

            extracted.append(stroke_data)

        return extracted

    def _extract_effects(self, node: Dict) -> List[Dict]:
        """Extract effects (shadows, blurs, etc.)."""
        effects = node.get("effects", [])
        extracted = []

        for effect in effects:
            if not effect.get("visible", True):
                continue

            extracted.append(
                {
                    "type": effect.get("type"),
                    "radius": effect.get("radius", 0),
                    "offset": effect.get("offset", {}),
                    "color": effect.get("color", {}),
                }
            )

        return extracted

    def _extract_typography(self, node: Dict) -> Optional[Dict]:
        """Extract typography information for text nodes."""
        if node.get("type") != "TEXT":
            return None

        style = node.get("style", {})
        return {
            "font_family": style.get("fontFamily"),
            "font_size": style.get("fontSize"),
            "font_weight": style.get("fontWeight"),
            "line_height": style.get("lineHeightPx"),
            "letter_spacing": style.get("letterSpacing"),
            "text_align": style.get("textAlignHorizontal"),
            "text_content": node.get("characters", ""),
        }

    def _extract_layout(self, node: Dict) -> Dict:
        """Extract layout information (auto-layout, constraints)."""
        return {
            "layout_mode": node.get("layoutMode"),
            "padding_left": node.get("paddingLeft", 0),
            "padding_right": node.get("paddingRight", 0),
            "padding_top": node.get("paddingTop", 0),
            "padding_bottom": node.get("paddingBottom", 0),
            "item_spacing": node.get("itemSpacing", 0),
            "constraints": node.get("constraints", {}),
        }

    def _rgba_to_hex(self, r: float, g: float, b: float, a: float = 1.0) -> str:
        """Convert RGBA (0-1) to hex color."""
        r_int = int(r * 255)
        g_int = int(g * 255)
        b_int = int(b * 255)

        if a < 1.0:
            a_int = int(a * 255)
            return f"#{r_int:02x}{g_int:02x}{b_int:02x}{a_int:02x}"
        else:
            return f"#{r_int:02x}{g_int:02x}{b_int:02x}"

    # Below this a layer contributes nothing to the render.
    _MIN_VISIBLE_OPACITY = 0.01

    def _is_hidden_node(self, node: Dict) -> bool:
        """True when a node does not render, so neither do its descendants.

        Figma omits ``visible`` when a layer is shown, so only an explicit ``False``
        means hidden. Same for ``opacity``: absent means fully opaque.

        This matters because hidden layers are still returned by the API. A designer's
        toggled-off frame ("Seamless PBX Integration…", alternate sign-in variants)
        would otherwise be extracted, compared, and reported as content the website is
        missing — when it is missing from the *design's own render* too, and never
        appears in the exported PNG we compare against.
        """
        if node.get("visible") is False:
            return True

        opacity = node.get("opacity")
        if opacity is not None:
            try:
                if float(opacity) <= self._MIN_VISIBLE_OPACITY:
                    return True
            except (TypeError, ValueError):
                pass

        return False

    def traverse_and_extract(
        self, node: Dict, depth: int = 0, max_depth: int = 10, parent_path: str = ""
    ) -> List[Dict]:
        """
        Recursively traverse Figma node tree and extract design tokens.

        Hidden subtrees are skipped entirely: they are absent from the exported image,
        so comparing them against the implementation can only produce phantom
        "missing" findings.

        Args:
            node: Starting node
            depth: Current depth
            max_depth: Maximum traversal depth
            parent_path: Path of parent elements for context

        Returns:
            List of extracted design tokens for all nodes
        """
        if depth > max_depth:
            return []

        if self._is_hidden_node(node):
            logger.debug(
                "Skipping hidden Figma subtree: %s (%s)",
                node.get("name"),
                node.get("type"),
            )
            return []

        tokens = []

        # Extract current node with parent path
        node_tokens = self.extract_design_tokens(node, parent_path)
        tokens.append(node_tokens)

        # Build path for children
        node_name = node.get("name", "")
        current_path = f"{parent_path} > {node_name}" if parent_path else node_name

        # Traverse children
        children = node.get("children", [])
        for child in children:
            child_tokens = self.traverse_and_extract(
                child, depth + 1, max_depth, current_path
            )
            tokens.extend(child_tokens)

        return tokens

    def get_node_data(
        self, file_key: str, node_id: str, force_refresh: bool = False
    ) -> Dict:
        """
        Fetch node data from Figma API with caching.
        Attempts to find node in full file cache first (Master Cache).
        """
        lookup_start = time.perf_counter()

        # 1. Check specific node cache first
        # Correct cache key for specific node
        normalized_node_id = normalize_node_id(node_id)
        node_cache_key = get_cache_key(
            file_key, node_id=normalized_node_id, endpoint="node"
        )

        if self.use_cache and not force_refresh:
            # Check for exact node cache match
            cached = get_cached_response(node_cache_key)
            if cached:
                logger.info(
                    "FigmaTiming stage=node_lookup elapsed_ms=%d file_key=%s node_id=%s source=node_cache",
                    self._elapsed_ms(lookup_start),
                    file_key,
                    normalized_node_id,
                )
                return cached

            # 2. Check Master Cache (Full File)
            # This is the optimization: Reuse full file cache for individual nodes
            master_cache_key = get_cache_key(file_key, endpoint="file")
            master_cached_data = get_cached_response(master_cache_key)

            if master_cached_data:
                logger.info(
                    f"Found master cache for file {file_key}. Searching for node {node_id}..."
                )

                # Check directly if node is at root (unlikely for specific node but possible if it's the document)
                # Normalize node_id for search (Figma uses : internally)
                search_node_id = node_id.replace("-", ":")
                found_node = self.find_node_in_document(
                    master_cached_data.get("document", {}), search_node_id
                )

                if found_node:
                    logger.info(
                        f"Found node {node_id} in master cache! Saving API call."
                    )

                    # Construct a response structure similar to what /v1/files/:key/nodes params={ids: node_id} returns
                    # The API returns: {"name": "File Name", "lastModified": "...", "thumbnailUrl": "...", "nodes": {"NODE_ID": {"document": {...}, "components": {}, ...}}}

                    # We need to mimic this structure for compatibility
                    result = {
                        "name": master_cached_data.get("name"),
                        "lastModified": master_cached_data.get("lastModified"),
                        "thumbnailUrl": master_cached_data.get("thumbnailUrl"),
                        "version": master_cached_data.get("version"),
                        "nodes": {
                            node_id.replace("-", ":"): {
                                "document": found_node,
                                "components": {},  # We might miss component definitions if we don't scan for them, but for visual comparison usually document is enough
                                "styles": {},
                            }
                        },
                    }

                    # Store this derived result in node cache for even faster access next time
                    set_cached_response(node_cache_key, result, file_key)
                    logger.info(
                        "FigmaTiming stage=node_lookup elapsed_ms=%d file_key=%s node_id=%s source=master_cache",
                        self._elapsed_ms(lookup_start),
                        file_key,
                        normalized_node_id,
                    )
                    return result
                else:
                    logger.info(
                        f"Node {node_id} NOT found in master cache. Falling back to API."
                    )

        # 3. Fallback to API if not found
        api_node_id = node_id.replace("-", ":")
        url = f"{self.api_base_url}/files/{file_key}/nodes"
        params = {"ids": api_node_id}

        try:
            logger.info(f"Fetching specific node from API: {node_id}")
            api_start = time.perf_counter()
            response = self._make_request_with_retry(url, params=params)
            data = response.json()
            logger.info(
                "FigmaTiming stage=node_lookup elapsed_ms=%d file_key=%s node_id=%s source=api",
                self._elapsed_ms(api_start),
                file_key,
                normalized_node_id,
            )

            # Cache the response
            if self.use_cache:
                set_cached_response(node_cache_key, data, file_key)

            return data
        except requests.exceptions.HTTPError as e:
            logger.error(f"Error fetching node data: {e}")
            raise

    def find_node_in_document(
        self, document: Dict, target_node_id: str
    ) -> Optional[Dict]:
        """
        Recursively search the JSON tree of the full document for the target_node_id.

        Args:
            document: The document or node to search within.
            target_node_id: The ID of the node to find.

        Returns:
            The found node dictionary, or None.
        """
        if document.get("id") == target_node_id:
            return document

        if "children" in document:
            for child in document["children"]:
                found = self.find_node_in_document(child, target_node_id)
                if found:
                    return found

        return None

    def extract_from_url(
        self,
        figma_url: str,
        access_token: str,
        node_id: Optional[str] = None,
        output_dir: Optional[Path] = None,
        force_refresh: bool = False,
        include_images: bool = True,
    ) -> Dict:
        """
        Complete extraction pipeline from Figma URL.

        Args:
            figma_url: Figma file URL
            access_token: Figma API token
            node_id: Specific node to extract (optional)
            output_dir: Directory for exported images
            force_refresh: If True, bypass cache
            include_images: If False, skip image export/download step

        Returns:
            Complete extraction result
        """
        extraction_start = time.perf_counter()

        # Set access token
        self.set_access_token(access_token)

        # Extract file key
        file_key = self.extract_file_key(figma_url)
        if not file_key:
            raise ValueError(f"Could not extract file key from URL: {figma_url}")

        file_data = None
        target_node_id = get_effective_request_node_id(figma_url, node_id)
        if target_node_id:
            logger.info("Using target node for extraction: %s", target_node_id)

        # Fast path for node-scoped comparisons:
        # fetch only requested node first, then warm full-file cache in background.
        if target_node_id:
            node_resolution_start = time.perf_counter()
            try:
                node_data = self.get_node_data(
                    file_key, target_node_id, force_refresh=force_refresh
                )
                api_node_id = target_node_id.replace("-", ":")
                target_node = (
                    node_data.get("nodes", {}).get(api_node_id, {}).get("document", {})
                )
                if not target_node:
                    raise ValueError(
                        f"Node {target_node_id} not found in Figma response"
                    )

                nodes_to_process = [target_node]
                export_ids = [api_node_id]
                file_name = node_data.get("name", "Unknown")
                file_version = node_data.get("version")
                last_modified = node_data.get("lastModified")

                # Non-blocking cache warmup for future requests.
                if not force_refresh and not self._has_master_cache(file_key):
                    self._start_master_cache_warmup(file_key, access_token)

                logger.info(
                    "FigmaTiming stage=extract_node_resolution elapsed_ms=%d file_key=%s node_id=%s mode=node_first",
                    self._elapsed_ms(node_resolution_start),
                    file_key,
                    target_node_id.replace("-", ":"),
                )

            except Exception as node_error:
                if self._is_figma_rate_limited_error(node_error):
                    raise ValueError(
                        "Figma API rate limit exceeded. Please wait 1-2 minutes and try again. Personal tokens are limited to 2 requests per minute. TIP: The same design is cached for 30 minutes - try again with the same URL!"
                    ) from node_error
                logger.warning(
                    "Node-first extraction failed, falling back to full-file path: %s",
                    node_error,
                )
                fallback_start = time.perf_counter()
                file_data = self.get_file_data(file_key, force_refresh=force_refresh)
                document = file_data.get("document", {})
                search_node_id = target_node_id.replace("-", ":")
                found_node = self.find_node_in_document(document, search_node_id)
                if not found_node:
                    raise ValueError(f"Node {target_node_id} not found in Figma file")

                target_node = found_node
                nodes_to_process = [target_node]
                export_ids = [search_node_id]
                file_name = file_data.get("name", "Unknown File")
                file_version = file_data.get("version")
                last_modified = file_data.get("lastModified")
                logger.info(
                    "FigmaTiming stage=extract_node_resolution elapsed_ms=%d file_key=%s node_id=%s mode=fallback_full_file",
                    self._elapsed_ms(fallback_start),
                    file_key,
                    search_node_id,
                )

        else:
            # Full-file request path (no node selected)
            full_file_fetch_start = time.perf_counter()
            logger.info(
                "Fetching full file data to populate/use Master Cache: %s", file_key
            )
            file_data = self.get_file_data(file_key, force_refresh=force_refresh)
            document = file_data.get("document", {})
            nodes_to_process = document.get("children", [])
            export_ids = [node.get("id") for node in nodes_to_process if node.get("id")]
            target_node = document
            file_name = file_data.get("name", "Unknown File")
            file_version = file_data.get("version")
            last_modified = file_data.get("lastModified")
            logger.info(
                "FigmaTiming stage=extract_node_resolution elapsed_ms=%d file_key=%s mode=full_file children=%d",
                self._elapsed_ms(full_file_fetch_start),
                file_key,
                len(nodes_to_process),
            )

        # Extract design tokens from all nodes
        token_extract_start = time.perf_counter()
        all_tokens = []
        for node in nodes_to_process:
            tokens = self.traverse_and_extract(node)
            all_tokens.extend(tokens)
        logger.info(
            "FigmaTiming stage=token_extraction elapsed_ms=%d file_key=%s token_count=%d node_count=%d",
            self._elapsed_ms(token_extract_start),
            file_key,
            len(all_tokens),
            len(nodes_to_process),
        )

        # Export images
        export_scale = 2
        export_format = "png"
        image_paths = {}
        if include_images and output_dir and export_ids:
            logger.info(f"Exporting {len(export_ids)} images")
            image_export_start = time.perf_counter()
            image_paths = self.export_image(
                file_key,
                export_ids,
                scale=export_scale,
                format=export_format,
                output_dir=output_dir,
            )
            logger.info(
                "FigmaTiming stage=extract_image_export elapsed_ms=%d file_key=%s export_count=%d",
                self._elapsed_ms(image_export_start),
                file_key,
                len(export_ids),
            )
        elif not include_images:
            logger.info(
                "FigmaTiming stage=extract_image_export elapsed_ms=0 file_key=%s export_count=0 source=disabled",
                file_key,
            )

        logger.info(
            "FigmaTiming stage=extract_total elapsed_ms=%d file_key=%s node_scope=%s token_count=%d image_count=%d",
            self._elapsed_ms(extraction_start),
            file_key,
            target_node_id.replace("-", ":") if target_node_id else "full_file",
            len(all_tokens),
            len(image_paths),
        )

        selected_node_bounds = self._extract_bounds(target_node) if isinstance(target_node, dict) else None

        return {
            "file_key": file_key,
            "file_name": file_name,
            "design_tokens": all_tokens,
            "image_exports": image_paths,
            "_export_ids": export_ids,
            "selected_node_id": target_node_id.replace("-", ":") if target_node_id else None,
            "selected_node_bounds": selected_node_bounds,
            "image_export_settings": {
                "scale": export_scale,
                "format": export_format,
            },
            "metadata": {"version": file_version, "last_modified": last_modified},
        }

    def _find_node_by_id(self, node: Dict, target_id: str) -> Optional[Dict]:
        """Recursively find a node by ID."""
        if node.get("id") == target_id:
            return node

        for child in node.get("children", []):
            result = self._find_node_by_id(child, target_id)
            if result:
                return result

        return None

    def _has_master_cache(self, file_key: str) -> bool:
        """Check whether full-file (master) cache exists."""
        master_cache_key = get_cache_key(file_key, endpoint="file")
        return has_cached_response(master_cache_key)

    def _start_master_cache_warmup(self, file_key: str, access_token: str):
        """Warm full-file cache in background for future requests."""
        if not file_key or not access_token:
            return

        with _master_cache_warmups_lock:
            if file_key in _master_cache_warmups_inflight:
                return
            _master_cache_warmups_inflight.add(file_key)

        def _warmup():
            try:
                if self._has_master_cache(file_key):
                    return

                logger.info(
                    "Starting background master-cache warmup for file %s", file_key
                )
                bg_extractor = FigmaExtractor(api_base_url=self.api_base_url)
                bg_extractor.set_access_token(access_token)
                warmup_url = f"{bg_extractor.api_base_url}/files/{file_key}"
                response = bg_extractor._make_request_with_retry(warmup_url)
                data = response.json()
                master_cache_key = get_cache_key(file_key, endpoint="file")
                set_cached_response(master_cache_key, data, file_key)
                logger.info(
                    "Completed background master-cache warmup for file %s", file_key
                )
            except Exception as e:
                logger.warning(
                    "Background master-cache warmup failed for file %s: %s", file_key, e
                )
            finally:
                with _master_cache_warmups_lock:
                    _master_cache_warmups_inflight.discard(file_key)

        threading.Thread(target=_warmup, daemon=True).start()
