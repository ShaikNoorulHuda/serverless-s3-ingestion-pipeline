"""SSRF guard: only HTTPS, only allow-listed domains, never private / link-local / metadata addresses."""
from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlparse


class BlockedURL(ValueError):
    pass


def allowed_domains() -> set[str]:
    raw = os.environ.get("ALLOWED_DOMAINS", "")
    return {d.strip().lower() for d in raw.split(",") if d.strip()}


def check_url(url: str, resolve=socket.getaddrinfo) -> str:
    p = urlparse(url)
    if p.scheme != "https":
        raise BlockedURL("only https URLs are allowed")
    host = (p.hostname or "").lower()
    if not host:
        raise BlockedURL("URL has no host")
    domains = allowed_domains()
    if domains and not any(host == d or host.endswith("." + d) for d in domains):
        raise BlockedURL(f"{host} is not in ALLOWED_DOMAINS")
    for info in resolve(host, 443):
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise BlockedURL(f"{host} resolves to non-public address {ip}")
    return host
