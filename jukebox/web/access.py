import secrets
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from urllib.parse import urlsplit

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


def is_from_other_site(request: Request) -> bool:
    # A browser names the site that a request comes from: another site may not press the buttons here
    origin = request.headers.get("origin")
    return origin is not None and urlsplit(origin).netloc != request.headers.get("host")


def is_from_home(request: Request, home_network: IPv4Network | None) -> bool:
    if home_network is None or request.client is None or "x-forwarded-for" in request.headers:
        return False
    # Another site can let its own name point to this machine, but not an address or a name without dots
    host_name = request.url.hostname or ""
    is_local_name = "." not in host_name or host_name.endswith(".local") or _is_ip_address(host_name)
    return is_local_name and ip_address(request.client.host) in home_network


def _is_ip_address(text: str) -> bool:
    try:
        ip_address(text)
    except ValueError:
        return False
    return True


def is_allowed(request: Request, guest_key: str, home_network: IPv4Network | None) -> bool:
    """Let the host's own devices do everything, and the guest container only what guests do."""
    if request.url.path == HEALTH_PATH:
        return True
    if request.client is None:
        return False
    address = ip_address(request.client.host)
    is_on_tailnet = any(address in network for network in TAILSCALE_NETWORKS)
    if is_from_this_machine(request) or is_on_tailnet or is_from_home(request, home_network):
        return not is_from_other_site(request)
    given_key = request.headers.get(GUEST_KEY_HEADER, "")
    return request.url.path.startswith(PARTY_API_PREFIX) and secrets.compare_digest(
        given_key.encode(), guest_key.encode()
    )
