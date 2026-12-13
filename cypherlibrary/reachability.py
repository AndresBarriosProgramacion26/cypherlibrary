"""Reachability diagnosis: will anyone actually reach this shelf?

Discovery lets a shelf announce an address, but an announcement is
only a claim. The common failure is silent: a volunteer behind a home
router announces the address the shelf has on the local network (or a
public address whose port was never forwarded), peers learn it, try
it, fail, and nobody is told why. The honest first slice was
diagnosis, not magic (port mapping followed in ``portmap.py``):

- :func:`assess_address` classifies an address without dialing it:
  loopback, private LAN, carrier-grade NAT shared space, link-local,
  reserved/multicast, a local hostname, a public literal IP, or a DNS
  name (whose answer cannot be judged from here). Each kind carries
  the warning an operator needs *before* announcing it.
- :func:`probe_address` dials exactly the address the operator typed
  (the same explicit action as ``sync <url>``) and asks ``GET /info``
  whether a CypherLibrary shelf answers there. Redirects are refused,
  the response is size-capped, and anything that is not a shelf is
  reported as such, never as success. With ``proxy=`` the probe goes
  through that SOCKS5 proxy instead — the only way to check a
  ``.onion`` shelf, and a check of the path readers through that
  proxy network would actually take; a failing proxy fails closed
  and the address is never dialed directly as a fallback.

Honest limits, stated wherever the result is shown: probing from the
same machine or LAN cannot prove the address works from the internet
(a LAN route may answer where the internet cannot, and many routers
refuse to hairpin a public address back inside, so a local failure
does not prove the forwarding is broken either). The check that
counts is from another network. Diagnosis also does not traverse
anything by itself: a shelf that cannot be reached can still pull
from reachable peers, it just cannot be pulled from — asking the
router to forward the port is ``map-port`` (``portmap.py``).
"""

from __future__ import annotations

import ipaddress
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlparse

from .peers import (
    is_local_hostname,
    is_public_address,
    is_valid_peer_address,
    literal_ip_for_host,
)
from .socks import make_proxy_opener, parse_proxy
from .statefile import loads_bounded_json

# /info is a name, a protocol string, and small counters. Anything
# larger is not a shelf answering; do not read it whole.
MAX_INFO_BYTES = 64 * 1024
PROTOCOL_PREFIX = "cypherlibrary/"

# RFC 6598 shared address space: the address a carrier-grade NAT
# gives the home router. It looks public, is not, and no port
# forwarding on the home router can make it reachable.
_SHARED_SPACE = ipaddress.ip_network("100.64.0.0/10")
# RFC 1918 + unique-local: the addresses a home/office LAN hands out.
# Other non-global space (documentation ranges, benchmarking, ...)
# is "reserved" below, not a LAN anyone can announce from.
_PRIVATE_NETS = tuple(ipaddress.ip_network(net) for net in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))


@dataclass(frozen=True)
class AddressAssessment:
    """What an address is, judged without dialing it."""

    address: str
    kind: str  # invalid|loopback|private|shared|link_local|reserved|
    #            local_name|public_ip|dns_name|onion
    # True when sync-known would dial it by default (no --allow-private).
    dialed_by_default: bool
    warnings: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ProbeResult:
    """The outcome of asking an address whether a shelf answers."""

    assessment: AddressAssessment
    answered: bool  # something answered HTTP at all
    is_shelf: bool  # ...and it identified as a CypherLibrary shelf
    detail: str
    shelf_name: str = ""
    protocol: str = ""


def assess_address(address: str) -> AddressAssessment:
    """Classify ``address`` and warn about the ways it can be useless
    to announce. Pure: resolves nothing, dials nothing."""
    if not is_valid_peer_address(address):
        return AddressAssessment(
            address, "invalid", False,
            ("not a valid peer address (http/https URL with a host, "
             "no embedded credentials or fragment)",),
        )
    hostname = (urlparse(address).hostname or "").lower()
    dialed = is_public_address(address)
    if is_local_hostname(hostname):
        return AddressAssessment(
            address, "local_name", False,
            ("a local hostname: it means this machine or this LAN only, "
             "so peers elsewhere cannot use it and sync-known skips it "
             "by default",),
        )
    if hostname.endswith(".onion"):
        return AddressAssessment(
            address, "onion", dialed,
            ("an anonymity-network (.onion) address: only reachable "
             "through a SOCKS5 proxy into that network (sync and "
             "check-address --proxy), never by direct dialing or "
             "local DNS; no port forwarding is involved",),
        )
    # Every spelling the resolver accepts (127.1, 2130706433,
    # 0x7f000001, octal) is judged by the address it names.
    ip = literal_ip_for_host(hostname)
    if ip is None:
        if not dialed:
            return AddressAssessment(
                address, "reserved", False,
                ("a numeric-looking host that names no valid address: "
                 "no shelf can be reached there, and sync-known "
                 "refuses to dial it",),
            )
        return AddressAssessment(
            address, "dns_name", dialed,
            ("a DNS name: whether it reaches this shelf depends on "
             "where it resolves and on port forwarding, which cannot "
             "be judged from here — probe it from another network",),
        )
    if ip.is_loopback:
        kind, warning = "loopback", (
            "a loopback address: only this machine can reach it, so "
            "announcing it tells peers nothing they can use")
    elif ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        kind, warning = "reserved", (
            "a reserved/multicast address: no shelf can be reached "
            "there, and sync-known refuses to dial it")
    elif ip.is_link_local:
        kind, warning = "link_local", (
            "a link-local address: reachable, at best, from the same "
            "network segment, never from the internet")
    elif ip.version == 4 and ip in _SHARED_SPACE:
        kind, warning = "shared", (
            "carrier-grade NAT shared space (100.64.0.0/10): your "
            "provider's NAT sits in front of your router, so port "
            "forwarding at home cannot make this address reachable; "
            "this shelf can pull from peers but cannot be pulled from "
            "until traversal or a relay exists")
    elif any(ip.version == net.version and ip in net
             for net in _PRIVATE_NETS):
        kind, warning = "private", (
            "a private LAN address: peers on your network can reach "
            "it (with sync-known --allow-private), peers on the "
            "internet cannot; announce a public address with the "
            "port forwarded, or accept a pull-only shelf")
    elif not ip.is_global:
        kind, warning = "reserved", (
            "a non-global address (documentation, benchmarking, or "
            "other reserved space): no shelf can be reached there "
            "from the internet")
    else:
        return AddressAssessment(address, "public_ip", dialed, ())
    return AddressAssessment(address, kind, False, (warning,))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A shelf answers /info itself. Following a redirect would let
    the typed address bounce the probe somewhere the operator did
    not name, possibly inside their own network."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe_address(
    address: str, timeout: float = 5.0, opener=None, proxy=None
) -> ProbeResult:
    """Ask ``GET <address>/info`` whether a shelf answers there.

    Dials only the address given — an explicit operator action, like
    ``sync <url>``; never call this on learned announcements. The
    result says what answered, not what the internet would see: see
    the module docstring for the hairpin/LAN limits. With ``proxy``
    the one connection goes through that SOCKS5 proxy (name resolved
    there, so ``.onion`` works) or not at all; a malformed proxy
    raises ValueError before anything dials. ``opener`` is a test
    seam and cannot be combined with ``proxy``.
    """
    if opener is not None and proxy is not None:
        raise ValueError("pass either opener or proxy, not both")
    proxy_config = parse_proxy(proxy) if proxy is not None else None
    assessment = assess_address(address)
    if assessment.kind == "invalid":
        return ProbeResult(assessment, False, False,
                           "not probed: " + assessment.warnings[0])
    url = address.rstrip("/") + "/info"
    request = urllib.request.Request(
        url, headers={"User-Agent": "cypherlibrary-check-address"})
    if opener is not None:
        open_url = opener
    elif proxy_config is not None:
        open_url = make_proxy_opener(
            proxy_config, extra_handlers=[_NoRedirect()]).open
    else:
        # ProxyHandler({}): an environment proxy variable must not
        # bounce a probe that promises to dial only the typed address.
        open_url = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect()).open
    try:
        with open_url(request, timeout=timeout) as response:
            body = response.read(MAX_INFO_BYTES + 1)
    except urllib.error.HTTPError as error:
        return ProbeResult(
            assessment, True, False,
            f"something answered HTTP {error.code} at /info, but that "
            "is not a shelf answering (wrong service, wrong port, or "
            "a redirect, which is not followed)")
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        reason = getattr(error, "reason", error)
        if proxy_config is not None:
            return ProbeResult(
                assessment, False, False,
                f"nothing answered at {address} through proxy "
                f"{proxy_config} ({reason}); the proxy may be down or "
                "refusing, or the shelf is not serving there — the "
                "address was not dialed directly as a fallback")
        return ProbeResult(
            assessment, False, False,
            f"nothing answered at {address} ({reason}); the shelf is "
            "not serving there, the port is not forwarded, or a NAT/"
            "firewall in between drops it")
    if len(body) > MAX_INFO_BYTES:
        return ProbeResult(
            assessment, True, False,
            "something answered with an oversized /info; not treated "
            "as a shelf")
    try:
        payload = loads_bounded_json(body)
    except ValueError:
        payload = None
    if not isinstance(payload, dict) or not str(
        payload.get("protocol", "")
    ).startswith(PROTOCOL_PREFIX):
        return ProbeResult(
            assessment, True, False,
            "something answered at /info, but it does not identify as "
            "a CypherLibrary shelf")
    name = payload.get("name")
    return ProbeResult(
        assessment, True, True,
        "a CypherLibrary shelf answers there",
        shelf_name=name if isinstance(name, str) else "",
        protocol=str(payload["protocol"]),
    )
