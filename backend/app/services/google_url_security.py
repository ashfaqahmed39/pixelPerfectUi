"""SSRF protection for Google browser-profile target navigation."""

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit


class UnsafeGoogleTargetError(ValueError):
    pass


async def validate_public_target_url(value: str) -> str:
    """Require an HTTP(S) URL whose hostname resolves only to public addresses."""
    value = str(value)
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise UnsafeGoogleTargetError("A valid public HTTP(S) target URL is required") from exc

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme.lower() not in {"http", "https"} or not hostname:
        raise UnsafeGoogleTargetError("A valid public HTTP(S) target URL is required")
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise UnsafeGoogleTargetError("Localhost targets are not allowed for Google profiles")

    try:
        literal = ipaddress.ip_address(hostname)
        addresses = {literal}
    except ValueError:
        try:
            records = await asyncio.get_running_loop().run_in_executor(
                None,
                lambda: socket.getaddrinfo(
                    hostname,
                    port or (443 if parsed.scheme.lower() == "https" else 80),
                    type=socket.SOCK_STREAM,
                ),
            )
        except socket.gaierror as exc:
            raise UnsafeGoogleTargetError("The target hostname could not be resolved") from exc
        addresses = {ipaddress.ip_address(record[4][0].split("%")[0]) for record in records}

    if not addresses or any(
        not address.is_global
        or address.is_loopback
        or address.is_private
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        for address in addresses
    ):
        raise UnsafeGoogleTargetError(
            "Google profile targets must resolve only to public IP addresses"
        )
    return value
