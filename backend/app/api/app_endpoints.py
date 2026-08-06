"""App device capture endpoints for native app comparison."""

from __future__ import annotations

import subprocess
import uuid
import os
import json
import shutil
import tempfile
import zipfile
import time
from pathlib import Path
from typing import Dict, List, Optional

import httpx
from fastapi import APIRouter, File, HTTPException, UploadFile
from PIL import Image
from pydantic import BaseModel, Field

from app.config import get_settings


settings = get_settings()
router = APIRouter(prefix="/app", tags=["📱 App Capture"])


SYSTEM_ANDROID_DEVICE_PRESETS = [
    {"id": "android-375", "name": "Android 375", "platform": "android", "width": 375, "height": 812, "density": 420, "preinstalled": True},
    {"id": "android-393", "name": "Android 393", "platform": "android", "width": 393, "height": 852, "density": 420, "preinstalled": True},
    {"id": "android-412", "name": "Android 412", "platform": "android", "width": 412, "height": 915, "density": 440, "preinstalled": True},
    {"id": "android-430", "name": "Android 430", "platform": "android", "width": 430, "height": 932, "density": 460, "preinstalled": False},
]

_system_installed_apps: Dict[str, dict] = {}
_system_last_installed_by_device: Dict[str, str] = {}
_local_last_installed_by_device: Dict[str, str] = {}
_system_sessions: Dict[str, dict] = {}


class LaunchRequest(BaseModel):
    platform: str = Field(..., pattern="^android$")
    device_id: Optional[str] = None
    package_name: Optional[str] = None


class CaptureRequest(BaseModel):
    platform: str = Field(..., pattern="^android$")
    device_id: Optional[str] = None


class LocalLaunchRequest(BaseModel):
    platform: str = Field(..., pattern="^(android|ios)$")
    device_id: Optional[str] = None
    app_id: Optional[str] = None
    package_name: Optional[str] = None
    bundle_id: Optional[str] = None


class LocalCaptureRequest(BaseModel):
    platform: str = Field(..., pattern="^(android|ios)$")
    device_id: Optional[str] = None


class AutoSystemBarsCropRequest(BaseModel):
    relative_path: str
    status_bar_height: Optional[int] = Field(None, ge=1, le=500)
    bottom_bar_height: Optional[int] = Field(None, ge=1, le=500)


class SystemSessionStartRequest(BaseModel):
    preset_id: str = Field("android-375")
    width: Optional[int] = Field(None, ge=240, le=3840)
    height: Optional[int] = Field(None, ge=240, le=3840)


class SystemSessionActionRequest(BaseModel):
    session_id: str
    package_name: Optional[str] = None


class SystemImageInstallRequest(BaseModel):
    preset_id: str = Field("android-375")


def _command_candidates(command: str) -> List[str]:
    if command == "adb":
        return [
            os.environ.get("ADB_PATH", ""),
            "adb",
            str(Path.home() / "Library" / "Android" / "sdk" / "platform-tools" / "adb"),
            str(Path.home() / "Android" / "Sdk" / "platform-tools" / "adb"),
            "/opt/android-sdk/platform-tools/adb",
        ]
    if command == "emulator":
        sdk_root = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or Path.home() / "Library" / "Android" / "sdk")
        return [
            os.environ.get("ANDROID_EMULATOR_PATH", ""),
            "emulator",
            str(sdk_root / "emulator" / "emulator"),
            "/opt/android-sdk/emulator/emulator",
        ]
    if command in {"aapt", "apkanalyzer"}:
        candidates = [command]
        sdk_root = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or Path.home() / "Library" / "Android" / "sdk")
        build_tools = sdk_root / "build-tools"
        if build_tools.exists():
            for version_dir in sorted(build_tools.iterdir(), reverse=True):
                candidates.append(str(version_dir / command))
        return candidates
    return [command]


def _run_command(command: List[str], timeout: int = 60) -> subprocess.CompletedProcess[str]:
    candidates = _command_candidates(command[0])
    last_error: Optional[Exception] = None
    for executable in [item for item in candidates if item]:
        try:
            return subprocess.run(
                [executable, *command[1:]],
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            last_error = exc
            continue
        except subprocess.TimeoutExpired as exc:
            raise HTTPException(status_code=504, detail=f"Command timed out: {' '.join(command)}") from exc

    raise HTTPException(status_code=503, detail=f"Required command not found: {command[0]}") from last_error


def _run_binary_command(command: List[str], timeout: int = 60) -> subprocess.CompletedProcess[bytes]:
    candidates = _command_candidates(command[0])
    last_error: Optional[Exception] = None
    for executable in [item for item in candidates if item]:
        try:
            return subprocess.run(
                [executable, *command[1:]],
                check=False,
                capture_output=True,
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            last_error = exc
            continue
        except subprocess.TimeoutExpired as exc:
            raise HTTPException(status_code=504, detail=f"Command timed out: {' '.join(command)}") from exc

    raise HTTPException(status_code=503, detail=f"Required command not found: {command[0]}") from last_error


def _infer_android_package_name(apk_path: Path) -> str:
    try:
        result = _run_command(["aapt", "dump", "badging", str(apk_path)], timeout=30)
        if result.returncode == 0:
            import re

            match = re.search(r"package:\s+name='([^']+)'", result.stdout or "")
            if match:
                return match.group(1)
    except HTTPException:
        pass

    try:
        result = _run_command(["apkanalyzer", "manifest", "application-id", str(apk_path)], timeout=30)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip().split()[0]
    except HTTPException:
        pass

    return ""


def _find_app_bundle(directory: Path) -> Optional[Path]:
    for child in directory.iterdir():
        if child.is_dir() and child.name.endswith(".app"):
            return child
        if child.is_dir():
            nested = _find_app_bundle(child)
            if nested:
                return nested
    return None


def _infer_ios_bundle_id(app_path: Path) -> str:
    info_plist = app_path / "Info.plist"
    if not info_plist.exists():
        return ""
    try:
        result = _run_command(["plutil", "-extract", "CFBundleIdentifier", "raw", str(info_plist)], timeout=30)
        if result.returncode == 0:
            return result.stdout.strip()
    except HTTPException:
        return ""
    return ""


def _list_android_devices() -> List[dict]:
    result = _run_command(["adb", "devices"], timeout=10)
    if result.returncode != 0:
        return []

    devices: List[dict] = []
    for line in result.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append({"id": parts[0], "name": parts[0], "platform": "android", "source": "adb"})
    return devices


def _list_ios_simulators() -> List[dict]:
    result = _run_command(["xcrun", "simctl", "list", "devices", "available", "--json"], timeout=30)
    if result.returncode != 0:
        return []

    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError:
        return []

    devices: List[dict] = []
    for runtime_devices in (data.get("devices") or {}).values():
        for device in runtime_devices or []:
            if device.get("isAvailable"):
                devices.append({
                    "id": device.get("udid"),
                    "name": device.get("name"),
                    "platform": "ios",
                    "state": device.get("state"),
                    "source": "simctl",
                })
    return devices


def _adb_base(device_id: Optional[str]) -> List[str]:
    command = ["adb"]
    if device_id:
        command.extend(["-s", device_id])
    return command


def _preset_by_id(preset_id: str) -> dict:
    if preset_id == "custom":
        return {"id": "custom", "name": "Custom Android", "platform": "android", "width": 375, "height": 812}
    for preset in SYSTEM_ANDROID_DEVICE_PRESETS:
        if preset["id"] == preset_id:
            return preset
    raise HTTPException(status_code=400, detail="Unknown Android device preset")


def _parse_adb_devices(output: str) -> List[str]:
    devices: List[str] = []
    for line in output.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    return devices


def _first_android_device() -> Optional[str]:
    result = _run_command(["adb", "devices"], timeout=10)
    if result.returncode != 0:
        return None
    devices = _parse_adb_devices(result.stdout or "")
    return devices[0] if devices else None


def _wait_for_android_device(device_id: Optional[str], timeout: int = 120) -> str:
    deadline = time.time() + timeout
    selected_device = device_id or ""

    while time.time() < deadline:
        if not selected_device:
            selected_device = _first_android_device() or ""
        if selected_device:
            state = _run_command([*_adb_base(selected_device), "get-state"], timeout=10)
            if state.returncode == 0 and state.stdout.strip() == "device":
                booted = _run_command([*_adb_base(selected_device), "shell", "getprop", "sys.boot_completed"], timeout=10)
                if booted.returncode == 0 and booted.stdout.strip() == "1":
                    return selected_device
        time.sleep(2)

    raise HTTPException(status_code=504, detail="Timed out waiting for Android emulator to boot")


def _start_system_emulator(width: int, height: int) -> str:
    existing_device = _first_android_device()
    if existing_device:
        device_id = _wait_for_android_device(existing_device, timeout=30)
        _run_command([*_adb_base(device_id), "shell", "wm", "size", f"{width}x{height}"], timeout=15)
        return device_id

    avd_name = os.environ.get("SYSTEM_ANDROID_AVD") or os.environ.get("ANDROID_AVD_NAME") or "Pixel_Perfect_System"
    emulator_command = [
        "emulator",
        "-avd",
        avd_name,
        "-no-snapshot-load",
        "-no-boot-anim",
    ]

    candidates = _command_candidates("emulator")
    launched = False
    last_error: Optional[Exception] = None
    for executable in [item for item in candidates if item]:
        try:
            subprocess.Popen(
                [executable, *emulator_command[1:]],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            launched = True
            break
        except FileNotFoundError as exc:
            last_error = exc

    if not launched:
        raise HTTPException(status_code=503, detail="Required command not found: emulator") from last_error

    device_id = _wait_for_android_device(None, timeout=180)
    _run_command([*_adb_base(device_id), "shell", "wm", "size", f"{width}x{height}"], timeout=15)
    return device_id


def _stream_url_for_session(session_id: str, device_id: str) -> str:
    template = os.environ.get("SYSTEM_ANDROID_STREAM_URL_TEMPLATE", "").strip()
    if template:
        return template.format(session_id=session_id, device_id=device_id)
    return os.environ.get("SYSTEM_ANDROID_STREAM_URL", "").strip()


def _get_system_session(session_id: str) -> dict:
    session = _system_sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="System Android session not found")
    return session


def _system_android_daemon_url() -> str:
    return os.environ.get("SYSTEM_ANDROID_DAEMON_URL", "").rstrip("/")


def _system_android_daemon_headers() -> Dict[str, str]:
    token = os.environ.get("SYSTEM_ANDROID_DAEMON_TOKEN", "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


async def _request_system_android_daemon(
    method: str,
    path: str,
    *,
    json_body: Optional[dict] = None,
    content: Optional[bytes] = None,
    params: Optional[dict] = None,
    timeout: float = 60,
) -> httpx.Response:
    base_url = _system_android_daemon_url()
    if not base_url:
        raise HTTPException(status_code=503, detail="System Android daemon is not configured")

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(
                method,
                f"{base_url}{path}",
                json=json_body,
                content=content,
                params=params,
                headers=_system_android_daemon_headers(),
            )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail="System Android daemon is unavailable") from exc

    if response.status_code >= 400:
        detail = "System Android daemon request failed"
        try:
            detail = response.json().get("detail") or detail
        except ValueError:
            detail = response.text or detail
        raise HTTPException(status_code=response.status_code, detail=detail)
    return response


@router.get("/local/health")
async def get_local_device_bridge_health() -> dict:
    """Check host-level Android/iOS device bridge availability."""
    android_available = False
    ios_available = False
    android_error = None
    ios_error = None

    try:
        android_available = _run_command(["adb", "devices"], timeout=10).returncode == 0
    except HTTPException as exc:
        android_error = exc.detail

    try:
        ios_available = _run_command(["xcrun", "simctl", "list", "devices", "available", "--json"], timeout=10).returncode == 0
    except HTTPException as exc:
        ios_error = exc.detail

    return {
        "success": True,
        "service": "backend-local-device-bridge",
        "android_available": android_available,
        "ios_available": ios_available,
        "android_error": android_error,
        "ios_error": ios_error,
    }


@router.get("/local/devices")
async def list_local_devices() -> dict:
    """List locally connected Android devices/emulators and iOS simulators."""
    devices: List[dict] = []
    errors: Dict[str, str] = {}

    try:
        devices.extend(_list_android_devices())
    except HTTPException as exc:
        errors["android"] = str(exc.detail)

    try:
        devices.extend(_list_ios_simulators())
    except HTTPException as exc:
        errors["ios"] = str(exc.detail)

    return {"success": True, "devices": devices, "errors": errors}


@router.post("/local/install")
async def install_local_app(
    file: UploadFile = File(...),
    platform: str = "android",
    device_id: Optional[str] = None,
) -> dict:
    """Install an uploaded app on a locally connected Android device/emulator or iOS simulator."""
    normalized_platform = platform.lower().strip()
    extension = Path(file.filename or "").suffix.lower()

    if normalized_platform == "android" and extension != ".apk":
        raise HTTPException(status_code=400, detail="Android install requires an .apk file")
    if normalized_platform == "ios" and extension not in {".zip", ".app"}:
        raise HTTPException(status_code=400, detail="iOS simulator install requires a zipped .app bundle")
    if normalized_platform not in {"android", "ios"}:
        raise HTTPException(status_code=400, detail="Unsupported platform")

    content = await file.read()
    if len(content) > settings.MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=400, detail=f"File too large. Max {settings.MAX_UPLOAD_SIZE/(1024*1024):.1f} MB")

    upload_dir = Path(settings.UPLOAD_DIR) / "app-builds" / "local"
    upload_dir.mkdir(parents=True, exist_ok=True)
    build_id = str(uuid.uuid4())
    build_path = upload_dir / f"{build_id}{extension}"
    build_path.write_bytes(content)

    app_id = ""
    cleanup_dir: Optional[Path] = None
    install_path = build_path

    try:
        if normalized_platform == "android":
            app_id = _infer_android_package_name(build_path)
            result = _run_command([*_adb_base(device_id), "install", "-r", str(build_path)], timeout=180)
        else:
            if extension == ".zip":
                cleanup_dir = Path(tempfile.mkdtemp(prefix="pixel-perfect-ios-app-"))
                with zipfile.ZipFile(build_path) as archive:
                    archive.extractall(cleanup_dir)
                app_bundle = _find_app_bundle(cleanup_dir)
                if not app_bundle:
                    raise HTTPException(status_code=400, detail="No .app bundle found inside zip")
                install_path = app_bundle

            app_id = _infer_ios_bundle_id(install_path)
            result = _run_command(["xcrun", "simctl", "install", device_id or "booted", str(install_path)], timeout=180)
    finally:
        if cleanup_dir:
            shutil.rmtree(cleanup_dir, ignore_errors=True)

    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=(result.stderr or result.stdout or "Failed to install app").strip())

    if app_id:
        _local_last_installed_by_device[f"{normalized_platform}:{device_id or 'default'}"] = app_id

    return {
        "success": True,
        "message": "App installed",
        "app_id": app_id,
        "package_name": app_id if normalized_platform == "android" else "",
        "bundle_id": app_id if normalized_platform == "ios" else "",
        "build_path": str(build_path),
    }


@router.post("/local/launch")
async def launch_local_app(payload: LocalLaunchRequest) -> dict:
    """Launch an app on a locally connected Android device/emulator or iOS simulator."""
    platform = payload.platform.lower().strip()
    app_id = (
        payload.app_id
        or payload.package_name
        or payload.bundle_id
        or _local_last_installed_by_device.get(f"{platform}:{payload.device_id or 'default'}", "")
        or ""
    ).strip()

    if not app_id:
        raise HTTPException(status_code=400, detail="App identifier could not be inferred. Enter package name or bundle id and try again.")

    if platform == "android":
        result = _run_command([*_adb_base(payload.device_id), "shell", "monkey", "-p", app_id, "1"], timeout=30)
    else:
        result = _run_command(["xcrun", "simctl", "launch", payload.device_id or "booted", app_id], timeout=30)

    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=(result.stderr or result.stdout or "Failed to launch app").strip())
    return {"success": True, "message": "App launched", "app_id": app_id}


@router.post("/local/capture")
async def capture_local_screenshot(payload: LocalCaptureRequest) -> dict:
    """Capture a local Android/iOS screenshot and save it as an uploaded image."""
    output_dir = Path(settings.UPLOAD_DIR) / "images"
    output_dir.mkdir(parents=True, exist_ok=True)
    image_id = str(uuid.uuid4())
    target_path = output_dir / f"{image_id}.png"

    if payload.platform == "android":
        result = _run_binary_command([*_adb_base(payload.device_id), "exec-out", "screencap", "-p"], timeout=30)
        if result.returncode != 0 or not result.stdout:
            detail = result.stderr.decode("utf-8", errors="ignore") if result.stderr else "Failed to capture screenshot"
            raise HTTPException(status_code=500, detail=detail.strip())
        target_path.write_bytes(result.stdout)
    else:
        result = _run_command(["xcrun", "simctl", "io", payload.device_id or "booted", "screenshot", str(target_path)], timeout=30)
        if result.returncode != 0 or not target_path.exists():
            raise HTTPException(status_code=500, detail=(result.stderr or result.stdout or "Failed to capture screenshot").strip())

    return {
        "success": True,
        "file_id": image_id,
        "filename": f"{payload.platform}-app-screenshot.png",
        "file_type": "image/png",
        "file_size": target_path.stat().st_size,
        "upload_path": str(target_path),
        "relative_path": f"uploads/images/{image_id}.png",
        "message": "Screenshot captured",
    }


@router.post("/local/crop-system-bars")
async def crop_local_android_system_bars(payload: AutoSystemBarsCropRequest) -> dict:
    """Create a separate upload with selected detected Android system bars removed."""
    if payload.status_bar_height is None and payload.bottom_bar_height is None:
        raise HTTPException(status_code=400, detail="Select at least one detected system bar to crop")

    images_dir = (Path(settings.UPLOAD_DIR) / "images").resolve()
    source_path = Path(payload.relative_path)
    if not source_path.is_absolute():
        source_path = Path.cwd() / source_path
    source_path = source_path.resolve()

    try:
        source_path.relative_to(images_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Screenshot path must belong to the image upload directory") from exc
    if not source_path.is_file():
        raise HTTPException(status_code=404, detail="Captured screenshot was not found")

    image_id = str(uuid.uuid4())
    target_path = images_dir / f"{image_id}.png"
    try:
        with Image.open(source_path) as source_image:
            status_crop = min(payload.status_bar_height or 0, max(0, source_image.height - 1))
            if payload.status_bar_height is not None and status_crop <= 0:
                raise HTTPException(status_code=400, detail="Screenshot is too short to crop")

            cropped_image = source_image.crop((0, status_crop, source_image.width, source_image.height))
            bottom_crop = min(payload.bottom_bar_height or 0, max(0, cropped_image.height - 1))
            if payload.bottom_bar_height is not None and bottom_crop <= 0:
                raise HTTPException(status_code=400, detail="Screenshot is too short to crop")
            if bottom_crop > 0:
                cropped_image = cropped_image.crop((0, 0, cropped_image.width, cropped_image.height - bottom_crop))
            cropped_image.save(target_path, "PNG")
    except HTTPException:
        raise
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Captured screenshot is not a valid image") from exc

    return {
        "success": True,
        "file_id": image_id,
        "filename": "android-app-screenshot-system-bars-cropped.png",
        "file_type": "image/png",
        "file_size": target_path.stat().st_size,
        "upload_path": str(target_path),
        "relative_path": f"uploads/images/{image_id}.png",
        "status_bar_height": status_crop,
        "bottom_bar_height": bottom_crop,
        "message": "Selected system bars cropped",
    }


@router.get("/system/devices")
async def list_system_android_devices() -> dict:
    """List built-in Android device presets and System Android daemon status."""
    daemon_available = False
    daemon_error = None
    presets = SYSTEM_ANDROID_DEVICE_PRESETS
    try:
        response = await _request_system_android_daemon("GET", "/presets", timeout=10)
        data = response.json()
        daemon_available = True
        presets = data.get("presets") or presets
    except HTTPException as exc:
        daemon_error = exc.detail

    return {
        "success": True,
        "presets": presets,
        "devices": [],
        "installed_apps": list(_system_installed_apps.values()),
        "daemon_available": daemon_available,
        "daemon_error": daemon_error,
    }


@router.get("/system/images")
async def list_system_android_images() -> dict:
    """List System Android device image installation statuses."""
    response = await _request_system_android_daemon("GET", "/images", timeout=30)
    return response.json()


@router.post("/system/images/install")
async def install_system_android_image(payload: SystemImageInstallRequest) -> dict:
    """Install a System Android device image through the daemon."""
    response = await _request_system_android_daemon(
        "POST",
        "/images/install",
        json_body={"preset_id": payload.preset_id},
        timeout=30,
    )
    return response.json()


@router.post("/system/session/start")
async def start_system_android_session(payload: SystemSessionStartRequest) -> dict:
    """Start a Docker-owned Android emulator session through the System Android daemon."""
    preset = _preset_by_id(payload.preset_id)
    width = payload.width or int(preset["width"])
    height = payload.height or int(preset["height"])
    response = await _request_system_android_daemon(
        "POST",
        "/sessions/start",
        json_body={"preset_id": payload.preset_id, "width": width, "height": height},
        timeout=240,
    )
    session = response.json().get("session") or {}
    session["platform"] = "android"
    if not session.get("id"):
        raise HTTPException(status_code=502, detail="System Android daemon did not return a session id")
    _system_sessions[session["id"]] = session
    return {"success": True, "session": session}


@router.get("/system/session/{session_id}")
async def get_system_android_session(session_id: str) -> dict:
    """Return backend-controlled Android emulator session status."""
    response = await _request_system_android_daemon("GET", f"/sessions/{session_id}", timeout=30)
    session = response.json().get("session") or {}
    session["platform"] = "android"
    _system_sessions[session_id] = session
    return {"success": True, "session": session}


@router.post("/system/session/install")
async def install_system_android_session_app(
    session_id: str,
    file: UploadFile = File(...),
    package_name: Optional[str] = None,
) -> dict:
    """Install an APK on a Docker-owned Android emulator session."""
    session_response = await _request_system_android_daemon("GET", f"/sessions/{session_id}", timeout=30)
    session = session_response.json().get("session") or {}
    extension = Path(file.filename or "").suffix.lower()
    if extension != ".apk":
        raise HTTPException(status_code=400, detail="System daemon supports Android .apk files only")

    content = await file.read()
    if len(content) > settings.MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=400, detail=f"File too large. Max {settings.MAX_UPLOAD_SIZE/(1024*1024):.1f} MB")

    response = await _request_system_android_daemon(
        "POST",
        f"/sessions/{session_id}/install",
        content=content,
        params={"package_name": (package_name or "").strip()},
        timeout=180,
    )
    result = response.json()
    updated_session = result.get("session") or session
    updated_session["platform"] = "android"
    _system_sessions[session_id] = updated_session
    return result


@router.post("/system/session/launch")
async def launch_system_android_session_app(payload: SystemSessionActionRequest) -> dict:
    """Launch an app on a Docker-owned Android emulator session."""
    session_response = await _request_system_android_daemon("GET", f"/sessions/{payload.session_id}", timeout=30)
    session = session_response.json().get("session") or {}
    package_name = (payload.package_name or session.get("package_name") or "").strip()
    response = await _request_system_android_daemon(
        "POST",
        f"/sessions/{payload.session_id}/launch",
        json_body={"package_name": package_name},
        timeout=30,
    )
    result = response.json()
    updated_session = result.get("session") or session
    updated_session["platform"] = "android"
    _system_sessions[payload.session_id] = updated_session
    return result


@router.post("/system/session/capture")
async def capture_system_android_session_screenshot(payload: SystemSessionActionRequest) -> dict:
    """Capture a screenshot from a Docker-owned Android emulator session."""
    session_response = await _request_system_android_daemon("GET", f"/sessions/{payload.session_id}", timeout=30)
    session = session_response.json().get("session") or {}
    response = await _request_system_android_daemon(
        "POST",
        f"/sessions/{payload.session_id}/capture",
        json_body={},
        timeout=60,
    )
    output_dir = Path(settings.UPLOAD_DIR) / "images"
    output_dir.mkdir(parents=True, exist_ok=True)
    image_id = str(uuid.uuid4())
    target_path = output_dir / f"{image_id}.png"
    target_path.write_bytes(response.content)
    return {
        "success": True,
        "file_id": image_id,
        "filename": "system-android-screenshot.png",
        "file_type": "image/png",
        "file_size": target_path.stat().st_size,
        "upload_path": str(target_path),
        "relative_path": f"uploads/images/{image_id}.png",
        "message": "Screenshot captured",
        "session": session,
    }


@router.post("/system/session/stop")
async def stop_system_android_session(payload: SystemSessionActionRequest) -> dict:
    """Stop and remove a Docker-owned Android emulator session."""
    response = await _request_system_android_daemon("POST", f"/sessions/{payload.session_id}/stop", json_body={}, timeout=30)
    _system_sessions.pop(payload.session_id, None)
    return response.json()


@router.post("/system/install")
async def install_system_android_app(
    file: UploadFile = File(...),
    package_name: Optional[str] = None,
    device_id: Optional[str] = None,
) -> dict:
    """Install an uploaded APK on the backend-controlled Android device."""
    extension = Path(file.filename or "").suffix.lower()
    if extension != ".apk":
        raise HTTPException(status_code=400, detail="System daemon supports Android .apk files only")

    content = await file.read()
    if len(content) > settings.MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=400, detail=f"File too large. Max {settings.MAX_UPLOAD_SIZE/(1024*1024):.1f} MB")

    upload_dir = Path(settings.UPLOAD_DIR) / "app-builds" / "system"
    upload_dir.mkdir(parents=True, exist_ok=True)
    build_id = str(uuid.uuid4())
    apk_path = upload_dir / f"{build_id}.apk"
    apk_path.write_bytes(content)

    inferred_package = (package_name or "").strip() or _infer_android_package_name(apk_path)
    command = [*_adb_base(device_id), "install", "-r", str(apk_path)]
    result = _run_command(command, timeout=180)
    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=(result.stderr or result.stdout or "Failed to install APK").strip())

    app_record = {
        "id": build_id,
        "platform": "android",
        "filename": file.filename,
        "package_name": inferred_package,
        "build_path": str(apk_path),
    }
    _system_installed_apps[build_id] = app_record
    if inferred_package:
        _system_last_installed_by_device[device_id or "default"] = inferred_package
    return {
        "success": True,
        "app": app_record,
        "app_id": inferred_package,
        "package_name": inferred_package,
        "message": "APK installed on system Android device",
    }


@router.post("/system/launch")
async def launch_system_android_app(payload: LaunchRequest) -> dict:
    """Launch an installed app on the backend-controlled Android device."""
    package_name = (payload.package_name or "").strip() or _system_last_installed_by_device.get(payload.device_id or "default", "")
    if not package_name:
        raise HTTPException(status_code=400, detail="Package name could not be inferred. Enter the Android package name and try again.")
    command = [*_adb_base(payload.device_id), "shell", "monkey", "-p", package_name, "1"]
    result = _run_command(command, timeout=30)
    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=(result.stderr or result.stdout or "Failed to launch app").strip())
    return {"success": True, "message": "App launched", "package_name": package_name}


@router.post("/system/capture")
async def capture_system_android_screenshot(payload: CaptureRequest) -> dict:
    """Capture a screenshot from the backend-controlled Android device and store it as an upload."""
    output_dir = Path(settings.UPLOAD_DIR) / "images"
    output_dir.mkdir(parents=True, exist_ok=True)
    image_id = str(uuid.uuid4())
    target_path = output_dir / f"{image_id}.png"

    command = [*_adb_base(payload.device_id), "exec-out", "screencap", "-p"]
    try:
        result = _run_binary_command(command, timeout=30)
    except HTTPException:
        raise

    if result.returncode != 0 or not result.stdout:
        detail = result.stderr.decode("utf-8", errors="ignore") if result.stderr else "Failed to capture screenshot"
        raise HTTPException(status_code=500, detail=detail.strip())

    target_path.write_bytes(result.stdout)
    return {
        "success": True,
        "file_id": image_id,
        "filename": "system-android-screenshot.png",
        "file_type": "image/png",
        "file_size": target_path.stat().st_size,
        "upload_path": str(target_path),
        "relative_path": f"uploads/images/{image_id}.png",
        "message": "Screenshot captured",
    }
