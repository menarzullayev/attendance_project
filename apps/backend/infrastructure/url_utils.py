"""URL helpers — safe logging without leaking credentials."""

from __future__ import annotations

from urllib.parse import urlparse, urlunparse


def mask_rtsp_url(url: str) -> str:
    """Return RTSP URL with password redacted for logs and error messages."""
    parsed = urlparse(url)
    if not parsed.scheme:
        return url

    username = parsed.username
    password = parsed.password
    if not username and not password:
        return url

    host = parsed.hostname or ""
    if parsed.port is not None:
        host = f"{host}:{parsed.port}"

    if username:
        netloc = f"{username}:***@{host}"
    else:
        netloc = host

    return urlunparse(parsed._replace(netloc=netloc))
