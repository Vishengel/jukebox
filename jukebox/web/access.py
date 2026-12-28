import secrets
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network

from fastapi import Request

GUEST_KEY_HEADER: str = "X-Guest-Key"
PARTY_API_PREFIX: str = "/api/party/"
HEALTH_PATH: str = "/health"  # Open to all, for the monitor
# The addresses Tailscale gives the host's own devices
TAILSCALE_NETWORKS: tuple[IPv4Network | IPv6Network, ...] = (
    ip_network("100.64.0.0/10"),
    ip_network("fd7a:115c:a1e0::/48"),
)


def is_from_this_machine(request: Request) -> bool:
    # With this header it came through a proxy on the machine, such as Tailscale Funnel, from anywhere
    is_proxied = "x-forwarded-for" in request.headers
    return request.client is not None and ip_address(request.client.host).is_loopback and not is_proxied


def is_allowed(request: Request, guest_key: str) -> bool:
    """Let the host's own devices do everything, and the guest container only what guests do."""
    if request.url.path == HEALTH_PATH:
        return True
    if request.client is None:
        return False
    address = ip_address(request.client.host)
    if is_from_this_machine(request) or any(address in network for network in TAILSCALE_NETWORKS):
        return True
    given_key = request.headers.get(GUEST_KEY_HEADER, "")
    return request.url.path.startswith(PARTY_API_PREFIX) and secrets.compare_digest(
        given_key.encode(), guest_key.encode()
    )
