"""Port mapping via UPnP IGD, NAT-PMP, or PCP: ask the router to forward a port.

Diagnosis (``reachability.py``) can tell a volunteer their shelf is
pull-only behind a home router; it cannot fix that. The first
traversal slice is the mechanism home routers actually offer:
UPnP Internet Gateway Device port mapping. ``map_port`` discovers
the gateway by SSDP, reads its device description, and asks it —
over SOAP — to forward one external TCP port to this machine for a
bounded lease, then reports the external address to announce.
``unmap_port`` removes the mapping again.

Posture, because opening a port is a real exposure:

- **Explicit operator action only.** Nothing here runs on ``serve``,
  ``announce``, or sync. A mapping publishes the shelf's HTTP port
  to the internet for the lease's lifetime; only the operator asks
  for that.
- **Bounded lease, never permanent.** Leases are 1 minute to 24
  hours; a lease of 0 (UPnP's "forever") is refused. Re-running
  ``map-port`` renews; ``unmap-port`` removes it now.
- **Unprivileged ports only** (1024–65535), so this cannot be used
  to squat a well-known service port.
- **A conflict is reported, never forced.** If the external port is
  already mapped (UPnP error 718), the existing mapping — possibly
  another program's or person's — is left untouched.
- **Gateway answers are hostile input.** SSDP is unauthenticated
  UDP on the LAN, so a response is only believed when its LOCATION
  is an http URL on a literal private/loopback/link-local address
  *and* that address is the one that answered; the device
  description and SOAP replies are size-capped, redirects are
  refused, DTDs are refused (no entity expansion), and the SOAP
  control URL must stay on the same host. A hostile LAN device can
  still race the real gateway and answer first — that is inherent
  to UPnP, which has no authentication at all: any device on the
  LAN can ask the router to open ports, with or without this code.
  Operators who do not want that should disable UPnP on the router
  and forward the port by hand instead.

Honest limits: this traverses exactly one NAT — the home router.
Behind carrier-grade NAT or a second router (double NAT), the
"external" address the gateway reports is itself private/shared
space and the mapping does not make the shelf reachable from the
internet; the result says so instead of claiming success. There is
no hole punching and no relay (NAT-PMP, the simpler predecessor
some routers offer instead of UPnP, is supported as
``map-port --protocol nat-pmp``, and its successor PCP as
``--protocol pcp``; see the sections below), and some
routers silently overwrite an existing mapping instead of
reporting a conflict — the lease and the description
("CypherLibrary shelf") are how the operator recognises theirs in
the router's own list.
"""

from __future__ import annotations

import ipaddress
import json
import os
import random
import secrets
import socket
import struct
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlparse
from xml.sax.saxutils import escape as xml_escape

from .reachability import assess_address
from .statefile import loads_bounded_json

SSDP_TARGET = ("239.255.255.250", 1900)
SSDP_SEARCH_TARGETS = (
    "urn:schemas-upnp-org:device:InternetGatewayDevice:2",
    "urn:schemas-upnp-org:device:InternetGatewayDevice:1",
)
# A device description is a few KiB of XML; a SOAP reply smaller.
MAX_DESCRIPTION_BYTES = 256 * 1024
MAX_SOAP_BYTES = 64 * 1024
MAX_SSDP_BYTES = 8 * 1024
MAX_SSDP_RESPONSES = 16

MIN_PORT = 1024
MAX_PORT = 65535
MIN_LEASE_SECONDS = 60
MAX_LEASE_SECONDS = 24 * 60 * 60
DEFAULT_LEASE_SECONDS = 60 * 60
MAPPING_DESCRIPTION = "CypherLibrary shelf"

_WAN_SERVICES = (
    "urn:schemas-upnp-org:service:WANIPConnection:2",
    "urn:schemas-upnp-org:service:WANIPConnection:1",
    "urn:schemas-upnp-org:service:WANPPPConnection:1",
)

# Address space a home gateway can legitimately answer from.
_GATEWAY_NETS = tuple(ipaddress.ip_network(net) for net in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
    "127.0.0.0/8", "169.254.0.0/16"))


class PortMapError(Exception):
    """Mapping was refused or the gateway could not be used."""


@dataclass(frozen=True)
class Gateway:
    """A discovered UPnP gateway and where to ask it for mappings."""

    description_url: str
    control_url: str
    service_type: str
    host: str  # literal LAN address of the gateway


@dataclass(frozen=True)
class PortMapping:
    """A mapping the gateway accepted, and what to announce."""

    gateway_host: str
    external_ip: str
    external_port: int
    internal_host: str
    internal_port: int
    lease_seconds: int
    # Non-empty when the external address is itself not internet-
    # reachable (carrier-grade NAT / double NAT): the mapping
    # exists, but announcing it will not make peers reach the shelf.
    warnings: tuple[str, ...] = field(default_factory=tuple)
    # How the mapping was asked for: "upnp", "nat-pmp", or "pcp".
    protocol: str = "upnp"
    # PCP only: the mapping nonce (hex) that identifies the
    # mapping to the gateway, and the gateway epoch time from the
    # response (seconds since the gateway last rebooted or its
    # mappings were cleared). Empty/None for UPnP and NAT-PMP.
    mapping_nonce: str = ""
    epoch_seconds: int | None = None
    # Facts the operator should know that do not make the address
    # unreachable (e.g. the gateway granted a different external
    # port or a shorter lease than requested).
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def announce_address(self) -> str:
        host = (f"[{self.external_ip}]" if ":" in self.external_ip
                else self.external_ip)
        return f"http://{host}:{self.external_port}"


def _validate_port(port: int, label: str) -> int:
    if not isinstance(port, int) or isinstance(port, bool) \
            or not MIN_PORT <= port <= MAX_PORT:
        raise PortMapError(
            f"{label} port must be between {MIN_PORT} and {MAX_PORT} "
            f"(got {port!r}); privileged ports are refused so a "
            "mapping cannot squat a well-known service")
    return port


def _validate_lease(lease_seconds: int) -> int:
    if not isinstance(lease_seconds, int) \
            or isinstance(lease_seconds, bool) \
            or not MIN_LEASE_SECONDS <= lease_seconds <= MAX_LEASE_SECONDS:
        raise PortMapError(
            f"lease must be between {MIN_LEASE_SECONDS} and "
            f"{MAX_LEASE_SECONDS} seconds (got {lease_seconds!r}); "
            "a permanent mapping is refused — renew instead")
    return lease_seconds


def _gateway_host(url: str) -> str | None:
    """The literal LAN host of a gateway URL, or None if the URL is
    not one a home gateway could legitimately be reached at: http
    only, no credentials/fragment, literal private/loopback/
    link-local IPv4 host (a DNS name could resolve anywhere, and a
    public address is not the router in the hall)."""
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme != "http" or parsed.username or parsed.password \
            or parsed.fragment or not parsed.hostname:
        return None
    if port is not None and not 1 <= port <= MAX_PORT:
        return None
    try:
        ip = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        return None
    if ip.version != 4 or not any(ip in net for net in _GATEWAY_NETS):
        return None
    return str(ip)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The gateway answers itself. A redirect would let a hostile
    description bounce requests somewhere the operator did not
    name, possibly inside their own network."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http(opener, request, timeout: float, cap: int, what: str) -> bytes:
    open_url = opener or urllib.request.build_opener(_NoRedirect()).open
    try:
        with open_url(request, timeout=timeout) as response:
            body = response.read(cap + 1)
    except urllib.error.HTTPError as error:
        # SOAP faults arrive as HTTP 500 with the fault in the body;
        # hand the body back so the caller can read the UPnP error.
        body = error.read(cap + 1)
        if len(body) > cap:
            raise PortMapError(f"{what} answered with an oversized "
                               "error; not treated as a gateway") from error
        return body
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        reason = getattr(error, "reason", error)
        raise PortMapError(f"could not reach the gateway for {what}: "
                           f"{reason}") from error
    if len(body) > cap:
        raise PortMapError(f"{what} answered with more than {cap} "
                           "bytes; not treated as a gateway")
    return body


def _parse_xml(body: bytes, what: str) -> ET.Element:
    if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
        raise PortMapError(f"{what} carries a DTD; refused "
                           "(entity expansion is not parsed)")
    try:
        return ET.fromstring(body)
    except ET.ParseError as error:
        raise PortMapError(f"{what} is not well-formed XML: {error}") \
            from error


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find_text(root: ET.Element, name: str) -> str:
    for element in root.iter():
        if _local_name(element.tag) == name and element.text:
            return element.text.strip()
    return ""


def gateway_from_description(description_url: str, timeout: float = 5.0,
                             opener=None) -> Gateway:
    """Fetch and parse a gateway device description (the URL SSDP
    gave, or one the operator typed when SSDP is blocked)."""
    host = _gateway_host(description_url)
    if host is None:
        raise PortMapError(
            f"not a gateway description URL: {description_url!r} "
            "(must be http on a literal private/loopback/link-local "
            "address, no credentials or fragment)")
    request = urllib.request.Request(
        description_url,
        headers={"User-Agent": "cypherlibrary-portmap"})
    body = _http(opener, request, timeout, MAX_DESCRIPTION_BYTES,
                 "the device description")
    root = _parse_xml(body, "the device description")
    # URLBase, when present, is the base control URLs resolve
    # against; it gets the same same-host check as the result.
    base = _find_text(root, "URLBase") or description_url
    found: dict[str, str] = {}
    for service in root.iter():
        if _local_name(service.tag) != "service":
            continue
        service_type = _find_text(service, "serviceType")
        control = _find_text(service, "controlURL")
        if service_type in _WAN_SERVICES and control \
                and service_type not in found:
            found[service_type] = control
    for service_type in _WAN_SERVICES:
        if service_type not in found:
            continue
        control_url = urljoin(base, found[service_type])
        if _gateway_host(control_url) != host:
            raise PortMapError(
                "the device description points its control URL at "
                f"{control_url!r}, not at the gateway that answered; "
                "refused")
        return Gateway(description_url, control_url, service_type, host)
    raise PortMapError(
        "the device at that address offers no WANIPConnection / "
        "WANPPPConnection service, so it cannot map ports "
        "(UPnP may be disabled on the router)")


def discover_gateway(timeout: float = 3.0, target=SSDP_TARGET,
                     opener=None, sock_factory=None) -> Gateway:
    """SSDP-search the LAN for an Internet gateway device.

    Only a response whose LOCATION host is the address that
    answered, on literal LAN space, is believed (see the module
    docstring); anything else is ignored, and if nothing believable
    answers the operator is told so rather than handed a guess.
    ``sock_factory`` exists for tests (some sandboxes forbid UDP);
    production uses a real UDP socket.
    """
    if timeout <= 0:
        raise PortMapError("discovery timeout must be positive")
    sock = sock_factory() if sock_factory is not None else socket.socket(
        socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.settimeout(timeout)
        for search_target in SSDP_SEARCH_TARGETS:
            message = (
                "M-SEARCH * HTTP/1.1\r\n"
                f"HOST: {target[0]}:{target[1]}\r\n"
                'MAN: "ssdp:discover"\r\n'
                "MX: 2\r\n"
                f"ST: {search_target}\r\n"
                "\r\n"
            ).encode("ascii")
            try:
                sock.sendto(message, target)
            except OSError as error:
                raise PortMapError(
                    f"could not send the SSDP search: {error}") from error
        deadline = time.monotonic() + timeout
        seen = 0
        while seen < MAX_SSDP_RESPONSES:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            sock.settimeout(remaining)
            try:
                data, (source_ip, _source_port) = sock.recvfrom(
                    MAX_SSDP_BYTES)
            except (TimeoutError, OSError):
                break
            seen += 1
            location = _ssdp_location(data)
            if not location or _gateway_host(location) != source_ip:
                continue  # not believable; keep listening
            try:
                return gateway_from_description(
                    location, timeout=timeout, opener=opener)
            except PortMapError:
                continue  # answered SSDP but cannot map; keep looking
    finally:
        sock.close()
    raise PortMapError(
        "no UPnP gateway answered on this network (UPnP may be "
        "disabled on the router, or this machine is not on the "
        "router's LAN). Forward the port by hand in the router's "
        "settings instead, or pass --description-url if you know it.")


def _ssdp_location(data: bytes) -> str:
    try:
        text = data.decode("ascii", errors="strict")
    except UnicodeDecodeError:
        return ""
    lines = text.split("\r\n")
    if not lines or " 200 " not in lines[0]:
        return ""
    for line in lines[1:]:
        name, separator, value = line.partition(":")
        if separator and name.strip().lower() == "location":
            return value.strip()
    return ""


def _soap(gateway: Gateway, action: str, arguments: dict[str, object],
          timeout: float, opener) -> ET.Element:
    fields = "".join(
        f"<{name}>{xml_escape(str(value))}</{name}>"
        for name, value in arguments.items())
    body = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        f'<s:Body><u:{action} xmlns:u="{gateway.service_type}">'
        f"{fields}</u:{action}></s:Body></s:Envelope>"
    ).encode("utf-8")
    request = urllib.request.Request(
        gateway.control_url, data=body, method="POST",
        headers={
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPAction": f'"{gateway.service_type}#{action}"',
            "User-Agent": "cypherlibrary-portmap",
        })
    reply = _http(opener, request, timeout, MAX_SOAP_BYTES,
                  f"the gateway's {action}")
    root = _parse_xml(reply, f"the gateway's {action} reply")
    fault_code = _find_text(root, "errorCode")
    if fault_code or _find_text(root, "faultstring"):
        description = _find_text(root, "errorDescription") \
            or _find_text(root, "faultstring")
        # Gateway-supplied text reaches the terminal: bound it and
        # strip control characters.
        description = "".join(
            char if char.isprintable() else "?"
            for char in description)[:200]
        if fault_code == "718":
            raise PortMapError(
                "the external port is already mapped to something "
                "(UPnP error 718, ConflictInMappingEntry); the "
                "existing mapping was left untouched — pick another "
                "--external-port or remove the old mapping in the "
                "router's settings")
        raise PortMapError(
            f"the gateway refused {action} "
            f"(UPnP error {fault_code or '?'}: {description})")
    return root


def _local_address_for(gateway_host: str) -> str:
    """This machine's address on the gateway's network, so the
    mapping points at the interface the router can reach. A UDP
    ``connect`` sends nothing; it only asks the OS for the route."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((gateway_host, 1900))
        return sock.getsockname()[0]
    except OSError as error:
        raise PortMapError(
            f"cannot work out this machine's address toward the "
            f"gateway {gateway_host}: {error}") from error
    finally:
        sock.close()


def _validate_internal_host(internal_host: str, nets=_GATEWAY_NETS) -> str:
    try:
        ip = ipaddress.ip_address(internal_host)
    except ValueError:
        ip = None
    if ip is None or ip.version != 4 \
            or not any(ip in net for net in nets):
        raise PortMapError(
            f"internal host must be a literal private/loopback/"
            f"link-local IPv4 address (got {internal_host!r}); a "
            "mapping must point at this LAN, never at a public "
            "address")
    return str(ip)


def map_port(internal_port: int = 8788, external_port: int | None = None,
             lease_seconds: int = DEFAULT_LEASE_SECONDS,
             gateway: Gateway | None = None,
             internal_host: str | None = None,
             timeout: float = 5.0, opener=None,
             ssdp_target=SSDP_TARGET) -> PortMapping:
    """Ask the gateway to forward ``external_port`` (default: the
    internal port) to this machine for ``lease_seconds``.

    Explicit operator action only — see the module docstring. The
    returned mapping's warnings say when the gateway's external
    address is itself behind another NAT, so a mapping that cannot
    make the shelf reachable is never reported as success.
    """
    internal_port = _validate_port(internal_port, "internal")
    external_port = _validate_port(
        internal_port if external_port is None else external_port,
        "external")
    lease_seconds = _validate_lease(lease_seconds)
    if gateway is None:
        gateway = discover_gateway(timeout=max(timeout, 1.0),
                                   target=ssdp_target, opener=opener)
    internal_host = _validate_internal_host(
        internal_host or _local_address_for(gateway.host))
    _soap(gateway, "AddPortMapping", {
        "NewRemoteHost": "",
        "NewExternalPort": external_port,
        "NewProtocol": "TCP",
        "NewInternalPort": internal_port,
        "NewInternalClient": internal_host,
        "NewEnabled": 1,
        "NewPortMappingDescription": MAPPING_DESCRIPTION,
        "NewLeaseDuration": lease_seconds,
    }, timeout, opener)
    reply = _soap(gateway, "GetExternalIPAddress", {}, timeout, opener)
    external_ip = _find_text(reply, "NewExternalIPAddress")
    try:
        ipaddress.ip_address(external_ip)
    except ValueError:
        raise PortMapError(
            "the gateway accepted the mapping but reported no valid "
            f"external address (got {external_ip!r}); check the "
            "router's mapping list") from None
    assessment = assess_address(f"http://{external_ip}:{external_port}")
    warnings = tuple(
        f"the gateway's external address is {warning}"
        for warning in assessment.warnings)
    return PortMapping(
        gateway_host=gateway.host, external_ip=external_ip,
        external_port=external_port, internal_host=internal_host,
        internal_port=internal_port, lease_seconds=lease_seconds,
        warnings=warnings)


def unmap_port(external_port: int = 8788,
               gateway: Gateway | None = None,
               timeout: float = 5.0, opener=None,
               ssdp_target=SSDP_TARGET) -> Gateway:
    """Remove the TCP mapping for ``external_port``. Only the
    mapping for that port is touched; a gateway that has no such
    mapping says so (UPnP error 714) and that is reported, not
    hidden."""
    external_port = _validate_port(external_port, "external")
    if gateway is None:
        gateway = discover_gateway(timeout=max(timeout, 1.0),
                                   target=ssdp_target, opener=opener)
    try:
        _soap(gateway, "DeletePortMapping", {
            "NewRemoteHost": "",
            "NewExternalPort": external_port,
            "NewProtocol": "TCP",
        }, timeout, opener)
    except PortMapError as error:
        if "714" in str(error):
            raise PortMapError(
                f"the gateway has no TCP mapping for external port "
                f"{external_port} to remove (UPnP error 714)") from error
        raise
    return gateway


# ------------------------------------------------------------------
# NAT-PMP (RFC 6886): the other protocol home routers offer.
#
# Some routers speak NAT-PMP instead of (or as well as) UPnP IGD.
# The posture is the same as UPnP above — explicit operator action,
# bounded lease, unprivileged ports, gateway answers treated as
# hostile — adapted to a binary UDP protocol:
#
# - The gateway is the machine's default gateway (read from
#   /proc/net/route on Linux) or one the operator names with
#   --gateway. It must be a literal private/loopback/link-local or
#   carrier-grade-NAT shared-space address: this code must not be
#   usable to poke UDP packets at an arbitrary public host.
# - A reply is believed only from the gateway's own address, from
#   UDP port 5351, with the exact length, version and opcode the
#   request calls for, and (for mappings) echoing the internal
#   port asked about. Anything else is ignored and the request is
#   retransmitted on the RFC's doubling schedule, bounded by the
#   caller's timeout — a hostile LAN device racing the gateway
#   with junk cannot make the operator believe a mapping exists.
#   (It can still ask the gateway for its own mappings: NAT-PMP,
#   like UPnP, has no authentication. Disable it on the router if
#   that is not acceptable, and forward by hand.)
# - The gateway may grant a different external port or a shorter
#   lease than requested; the result reports what was actually
#   granted, never what was asked for. A granted lease longer than
#   requested, or a privileged external port, breaks the bounded
#   promise this command makes, so the mapping is deleted again
#   and the refusal reported.
#
# Honest limits: still exactly one NAT. Behind carrier-grade NAT
# the external address is shared space and the result warns, as
# with UPnP. PCP (the successor protocol) is supported
# separately below; no hole punching, no relay.
# Default-gateway discovery is Linux
# /proc only; elsewhere pass --gateway.

NATPMP_PORT = 5351
_NATPMP_OP_EXTERNAL = 0
_NATPMP_OP_MAP_TCP = 2
_NATPMP_MAX_SENDS = 9
_NATPMP_RESULT_TEXT = {
    1: "unsupported version",
    2: "not authorized / refused by the gateway",
    3: "network failure at the gateway",
    4: "gateway out of resources",
    5: "unsupported opcode",
}
# NAT-PMP gateways can also sit in carrier-grade NAT shared space
# (the ISP's gateway is then the default route); UPnP gateways are
# on the LAN, so they keep the narrower set above.
_NATPMP_GATEWAY_NETS = _GATEWAY_NETS + (
    ipaddress.ip_network("100.64.0.0/10"),)


def _validate_udp_gateway(gateway: str, protocol: str) -> str:
    """The gateway rules NAT-PMP and PCP share: a literal local
    address only, so neither command can poke UDP at an arbitrary
    public host."""
    try:
        ip = ipaddress.ip_address(gateway)
    except ValueError:
        ip = None
    if ip is None or ip.version != 4 \
            or not any(ip in net for net in _NATPMP_GATEWAY_NETS):
        raise PortMapError(
            f"{protocol} gateway must be a literal private/loopback/"
            f"link-local or carrier-grade-NAT IPv4 address (got "
            f"{gateway!r}); a DNS name or public address is refused "
            "so this cannot poke UDP at an arbitrary host")
    return str(ip)


def _validate_natpmp_gateway(gateway: str) -> str:
    return _validate_udp_gateway(gateway, "NAT-PMP")


def default_gateway(route_text: str | None = None,
                    route_path: str = "/proc/net/route",
                    protocol: str = "NAT-PMP") -> str:
    """The machine's IPv4 default gateway, from /proc/net/route.

    ``route_text`` exists for tests. Raises PortMapError when no
    default route can be read (non-Linux, no default route): the
    operator then names the gateway with --gateway instead of the
    code guessing one.
    """
    if route_text is None:
        try:
            with open(route_path, encoding="ascii") as handle:
                route_text = handle.read()
        except OSError as error:
            raise PortMapError(
                f"cannot read the default gateway from {route_path} "
                f"({error}); pass --gateway with your router's "
                "address instead") from error
    best: tuple[int, str] | None = None
    for line in route_text.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 8 or fields[1] != "00000000" \
                or fields[2] == "00000000":
            continue
        try:
            flags = int(fields[3], 16)
            metric = int(fields[6])
            gateway = str(ipaddress.IPv4Address(
                bytes.fromhex(fields[2])[::-1]))
        except ValueError:
            continue
        if not flags & 0x2:  # RTF_GATEWAY: route goes via a gateway
            continue
        if best is None or metric < best[0]:
            best = (metric, gateway)
    if best is None:
        raise PortMapError(
            "no IPv4 default gateway found in the routing table; "
            "pass --gateway with your router's address instead")
    return _validate_udp_gateway(best[1], protocol)


def _natpmp_exchange(gateway: str, request: bytes, expected_opcode: int,
                     expected_length: int, timeout: float,
                     sock_factory=None, accept=None) -> bytes:
    """Send one NAT-PMP request, retransmitting per RFC 6886, and
    return the one believable reply (see the section comment).

    ``accept`` may veto a structurally valid reply (e.g. a mapping
    reply echoing a different internal port); vetoed replies are
    ignored like junk. A nonzero result code from the gateway is
    a definitive refusal and raises at once.
    """
    if timeout <= 0:
        raise PortMapError("NAT-PMP timeout must be positive")
    sock = sock_factory() if sock_factory is not None else socket.socket(
        socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        deadline = time.monotonic() + timeout
        wait = 0.25
        for _send in range(_NATPMP_MAX_SENDS):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                sock.sendto(request, (gateway, NATPMP_PORT))
            except OSError as error:
                raise PortMapError(
                    f"could not send the NAT-PMP request to "
                    f"{gateway}: {error}") from error
            attempt_deadline = min(deadline, time.monotonic() + wait)
            while True:
                remaining = attempt_deadline - time.monotonic()
                if remaining <= 0:
                    break
                sock.settimeout(remaining)
                try:
                    data, (source_ip, source_port) = sock.recvfrom(64)
                except (TimeoutError, OSError):
                    break
                if source_ip != gateway or source_port != NATPMP_PORT \
                        or len(data) != expected_length \
                        or data[0] != 0 or data[1] != expected_opcode:
                    continue  # not believable; keep listening
                result = struct.unpack_from(">H", data, 2)[0]
                if result != 0:
                    raise PortMapError(
                        "the gateway refused the NAT-PMP request "
                        f"(result {result}: "
                        f"{_NATPMP_RESULT_TEXT.get(result, 'unknown')})")
                if accept is not None and not accept(data):
                    continue
                return data
            wait *= 2
    finally:
        sock.close()
    raise PortMapError(
        f"no NAT-PMP answer from gateway {gateway} (NAT-PMP may be "
        "disabled on the router, or that is not the gateway). "
        "Forward the port by hand in the router's settings, or try "
        "--protocol upnp.")


def _natpmp_mapping_request(internal_port: int, external_port: int,
                            lease_seconds: int) -> bytes:
    return struct.pack(">BBHHHI", 0, _NATPMP_OP_MAP_TCP, 0,
                       internal_port, external_port, lease_seconds)


def _natpmp_delete(gateway: str, internal_port: int, timeout: float,
                   sock_factory=None) -> int:
    """Delete the TCP mapping for ``internal_port``; returns the
    external port the gateway says it removed (0 if none)."""
    reply = _natpmp_exchange(
        gateway, _natpmp_mapping_request(internal_port, 0, 0),
        expected_opcode=128 + _NATPMP_OP_MAP_TCP, expected_length=16,
        timeout=timeout, sock_factory=sock_factory,
        accept=lambda data: struct.unpack_from(">H", data, 8)[0]
        == internal_port)
    _version, _opcode, _result, _epoch, _internal, mapped, lifetime = \
        struct.unpack(">BBHIHHI", reply)
    if lifetime != 0:
        raise PortMapError(
            "the gateway did not confirm deleting the NAT-PMP "
            f"mapping for internal port {internal_port} (it still "
            f"reports a {lifetime}-second lease); check the "
            "router's mapping list")
    return mapped


def map_port_natpmp(internal_port: int = 8788,
                    external_port: int | None = None,
                    lease_seconds: int = DEFAULT_LEASE_SECONDS,
                    gateway: str | None = None,
                    internal_host: str | None = None,
                    timeout: float = 5.0,
                    sock_factory=None) -> PortMapping:
    """Ask the gateway, via NAT-PMP, to forward a TCP port here.

    Same contract as ``map_port`` (UPnP): explicit operator action
    only, bounded lease, unprivileged ports, and the returned
    mapping reports the external port and lease actually granted.
    The external address is asked for first, so a gateway that
    cannot answer opens nothing.
    """
    internal_port = _validate_port(internal_port, "internal")
    external_port = _validate_port(
        internal_port if external_port is None else external_port,
        "external")
    lease_seconds = _validate_lease(lease_seconds)
    gateway = _validate_natpmp_gateway(
        gateway if gateway is not None else default_gateway())
    internal_host = _validate_internal_host(
        internal_host or _local_address_for(gateway),
        nets=_NATPMP_GATEWAY_NETS)
    reply = _natpmp_exchange(
        gateway, struct.pack(">BB", 0, _NATPMP_OP_EXTERNAL),
        expected_opcode=128 + _NATPMP_OP_EXTERNAL, expected_length=12,
        timeout=timeout, sock_factory=sock_factory)
    external_ip = str(ipaddress.IPv4Address(reply[8:12]))
    if external_ip == "0.0.0.0":
        raise PortMapError(
            "the gateway reports no external address (0.0.0.0); "
            "its internet side may be down, so no mapping was "
            "requested")
    reply = _natpmp_exchange(
        gateway,
        _natpmp_mapping_request(internal_port, external_port,
                                lease_seconds),
        expected_opcode=128 + _NATPMP_OP_MAP_TCP, expected_length=16,
        timeout=timeout, sock_factory=sock_factory,
        accept=lambda data: struct.unpack_from(">H", data, 8)[0]
        == internal_port)
    _version, _opcode, _result, _epoch, _internal, mapped, granted = \
        struct.unpack(">BBHIHHI", reply)
    if granted == 0 or mapped == 0:
        raise PortMapError(
            "the gateway granted no NAT-PMP mapping (it answered "
            "with a zero lease/port); nothing is forwarded")
    if mapped < MIN_PORT or granted > lease_seconds:
        # The gateway opened more than this command promises:
        # undo it rather than report a success the operator did
        # not ask for.
        problem = (f"a privileged external port ({mapped})"
                   if mapped < MIN_PORT else
                   f"a {granted}-second lease, longer than the "
                   f"{lease_seconds} seconds requested")
        try:
            _natpmp_delete(gateway, internal_port, timeout,
                           sock_factory=sock_factory)
            undone = "the mapping was deleted again"
        except PortMapError:
            undone = ("deleting it again was not confirmed — check "
                      "the router's mapping list")
        raise PortMapError(
            f"the gateway granted {problem}; {undone}")
    notes = []
    if mapped != external_port:
        notes.append(
            f"the gateway granted external port {mapped} instead "
            f"of the requested {external_port}; announce the "
            "granted one")
    if granted != lease_seconds:
        notes.append(
            f"the gateway granted a {granted}-second lease "
            f"instead of the {lease_seconds} seconds requested")
    assessment = assess_address(f"http://{external_ip}:{mapped}")
    warnings = tuple(
        f"the gateway's external address is {warning}"
        for warning in assessment.warnings)
    return PortMapping(
        gateway_host=gateway, external_ip=external_ip,
        external_port=mapped, internal_host=internal_host,
        internal_port=internal_port, lease_seconds=granted,
        warnings=warnings, protocol="nat-pmp", notes=tuple(notes))


def unmap_port_natpmp(internal_port: int = 8788,
                      gateway: str | None = None,
                      timeout: float = 5.0,
                      sock_factory=None) -> tuple[str, int]:
    """Remove the NAT-PMP TCP mapping for ``internal_port`` (NAT-PMP
    identifies a mapping by its internal port). Returns the
    gateway and the external port it says it removed."""
    internal_port = _validate_port(internal_port, "internal")
    gateway = _validate_natpmp_gateway(
        gateway if gateway is not None else default_gateway())
    mapped = _natpmp_delete(gateway, internal_port, timeout,
                            sock_factory=sock_factory)
    return gateway, mapped


# ------------------------------------------------------------------
# PCP (RFC 6887): NAT-PMP's successor.
#
# Some gateways — notably carrier-grade NAT gateways, and newer
# home routers — speak PCP instead of NAT-PMP or UPnP. The posture
# is identical: explicit operator action, bounded lease,
# unprivileged ports, gateway answers treated as hostile, same
# gateway-address rules and default-gateway discovery as NAT-PMP
# above. Differences that matter:
#
# - A MAP response itself carries the assigned external address
#   and port, so there is no separate external-address request.
# - A mapping is identified by a 12-byte random nonce (plus the
#   client address, protocol, and internal port), not by the
#   internal port alone. Renewing or deleting must present the
#   same nonce, and unmap is a separate invocation, so the nonce
#   is persisted beside the node's other state
#   (``pcp-mapping.json``, owner-only, write-then-replace, like
#   the key files) and re-running ``map-port`` renews the same
#   mapping instead of asking for a second one. The CLI also
#   prints the nonce and accepts ``--nonce``, so a lost state
#   file does not strand a mapping until its lease expires. A
#   corrupt state file fails closed — refusing before anything
#   is sent — rather than being overwritten and losing the only
#   record of a live mapping's nonce.
# - Replies are believed only from the gateway's address and UDP
#   port 5351, version 2, response bit set, MAP opcode, echoing
#   the nonce, protocol, and internal port sent; options, when
#   present, must parse within bounds (unknown options are
#   skipped, never interpreted). A nonzero result code is a
#   definitive refusal, reported with its RFC name. Requests
#   retransmit on the RFC 6887 schedule (initial timeout,
#   doubling with +/-10% randomization, capped), bounded by the
#   caller's timeout.
# - The response epoch time (seconds since the gateway rebooted
#   or cleared its mappings) is recorded with the mapping; if a
#   later response's epoch goes backwards, the gateway evidently
#   rebooted and any earlier mapping is gone, and the result
#   says so. That is the whole of the reboot detection: nothing
#   polls the gateway between operator actions.
#
# Honest limits: still exactly one NAT — PCP can ask a
# carrier-grade NAT gateway for a mapping when the provider
# offers one, but a gateway that grants an address in shared or
# private space has not made the shelf reachable, and the result
# warns as with UPnP/NAT-PMP. No hole punching, no relay, no PCP
# authentication option, no PEER opcode. PCP, like UPnP and
# NAT-PMP, is unauthenticated on the LAN: the nonce stops one
# client deleting another's mapping by accident or guesswork, it
# does not stop a LAN device asking for its own mappings.

PCP_PORT = 5351
_PCP_VERSION = 2
_PCP_OP_MAP = 1
_PCP_PROTOCOL_TCP = 6
_PCP_NONCE_BYTES = 12
_PCP_MAP_BYTES = 60  # common header (24) + MAP fields (36)
_PCP_MAX_BYTES = 1100  # RFC 6887 maximum PCP message size
_PCP_MAX_SENDS = 16
_PCP_INITIAL_TIMEOUT = 3.0  # RFC 6887 IRT
_PCP_MAX_TIMEOUT = 1024.0  # RFC 6887 MRT
PCP_STATE_FORMAT = "cypherlibrary-pcp-mapping/1"
_PCP_STATE_MAX_BYTES = 64 * 1024
_PCP_STATE_MAX_ENTRIES = 64
_PCP_RESULT_TEXT = {
    1: "UNSUPP_VERSION (the gateway does not speak PCP version 2)",
    2: "NOT_AUTHORIZED (the gateway refuses this mapping)",
    3: "MALFORMED_REQUEST",
    4: "UNSUPP_OPCODE",
    5: "UNSUPP_OPTION",
    6: "MALFORMED_OPTION",
    7: "NETWORK_FAILURE at the gateway",
    8: "NO_RESOURCES at the gateway",
    9: "UNSUPP_PROTOCOL",
    10: "USER_EX_QUOTA (too many mappings for this client)",
    11: "CANNOT_PROVIDE_EXTERNAL (the suggested external port/"
        "address cannot be provided)",
    12: "ADDRESS_MISMATCH (the client address in the request "
        "does not match where it came from)",
    13: "EXCESSIVE_REMOTE_PEERS",
}


def _validate_pcp_gateway(gateway: str) -> str:
    return _validate_udp_gateway(gateway, "PCP")


def _parse_pcp_nonce(nonce) -> bytes:
    """A nonce as 12 bytes, or its 24-character hex form."""
    if isinstance(nonce, (bytes, bytearray)) \
            and len(nonce) == _PCP_NONCE_BYTES:
        return bytes(nonce)
    if isinstance(nonce, str) and len(nonce) == 2 * _PCP_NONCE_BYTES:
        try:
            return bytes.fromhex(nonce)
        except ValueError:
            pass
    raise PortMapError(
        f"PCP mapping nonce must be {_PCP_NONCE_BYTES} bytes "
        f"({2 * _PCP_NONCE_BYTES} hex characters), got {nonce!r}")


def _load_pcp_state(state_path) -> list[dict]:
    """Persisted PCP mappings, or [] when no file exists yet.

    Fail closed on a corrupt file, like the policy/trust files:
    overwriting it would lose the nonce of a mapping that may
    still be live, and with it the ability to delete that mapping
    before its lease expires.
    """
    if state_path is None:
        return []
    path = Path(state_path)
    try:
        with path.open("rb") as handle:
            raw = handle.read(_PCP_STATE_MAX_BYTES + 1)
    except FileNotFoundError:
        return []
    except OSError as error:
        raise PortMapError(
            f"cannot read the PCP mapping state {path}: {error}; "
            "nothing was sent to the gateway") from error
    if len(raw) > _PCP_STATE_MAX_BYTES:
        raise PortMapError(
            f"the PCP mapping state {path} is oversized; refusing "
            "to overwrite it — inspect or remove it by hand (a "
            "mapping it recorded then runs to its lease expiry, "
            "or delete it with --nonce)")
    try:
        data = loads_bounded_json(raw)
    except (UnicodeDecodeError, ValueError) as error:
        raise PortMapError(
            f"the PCP mapping state {path} is corrupt ({error}); "
            "refusing to overwrite it — inspect or remove it by "
            "hand (a mapping it recorded then runs to its lease "
            "expiry, or delete it with --nonce)") from error
    entries = data.get("mappings") if isinstance(data, dict) else None
    if not isinstance(data, dict) \
            or data.get("format") != PCP_STATE_FORMAT \
            or not isinstance(entries, list) \
            or len(entries) > _PCP_STATE_MAX_ENTRIES:
        raise PortMapError(
            f"the PCP mapping state {path} is not a "
            f"{PCP_STATE_FORMAT} file; refusing to overwrite it")
    for entry in entries:
        if not isinstance(entry, dict) \
                or not isinstance(entry.get("gateway"), str) \
                or not isinstance(entry.get("internal_host"), str) \
                or not isinstance(entry.get("internal_port"), int) \
                or isinstance(entry.get("internal_port"), bool) \
                or not isinstance(entry.get("external_port"), int) \
                or isinstance(entry.get("external_port"), bool) \
                or not isinstance(entry.get("lease_seconds"), int) \
                or isinstance(entry.get("lease_seconds"), bool) \
                or not isinstance(entry.get("epoch_seconds"), int) \
                or isinstance(entry.get("epoch_seconds"), bool) \
                or entry["epoch_seconds"] < 0:
            raise PortMapError(
                f"the PCP mapping state {path} holds a malformed "
                "entry; refusing to overwrite it")
        # Raises PortMapError on a bad nonce; gateway/host are
        # re-validated before anything is sent to them.
        _parse_pcp_nonce(entry.get("nonce"))
        _validate_pcp_gateway(entry["gateway"])
        _validate_internal_host(entry["internal_host"],
                                nets=_NATPMP_GATEWAY_NETS)
        _validate_port(entry["internal_port"], "internal")
    return entries


def _save_pcp_state(state_path, entries: list[dict]) -> None:
    """Write-then-replace, owner-only: the nonce is what lets its
    holder delete the mapping, so it is kept like a key file."""
    path = Path(state_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {"format": PCP_STATE_FORMAT, "mappings": entries},
        indent=1).encode("utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    try:
        path.chmod(0o600)
    except OSError:
        pass


def _pcp_state_entry(entries: list[dict], gateway: str,
                     internal_port: int,
                     internal_host: str | None = None) -> dict | None:
    """The stored mapping for this gateway/internal port,
    preferring one recorded from this machine's current address."""
    matches = [entry for entry in entries
                if entry["gateway"] == gateway
                and entry["internal_port"] == internal_port]
    for entry in matches:
        if internal_host is not None \
                and entry["internal_host"] == internal_host:
            return entry
    return matches[0] if matches else None


def _pcp_map_request(lifetime: int, client_ip: str, nonce: bytes,
                     internal_port: int,
                     suggested_external_port: int) -> bytes:
    """One PCP MAP request (RFC 6887 section 11.1): version 2,
    request bit clear, MAP opcode, the client address as an
    IPv4-mapped IPv6 address, no suggested external address
    (all zeros = no preference), no options."""
    client = b"\x00" * 10 + b"\xff\xff" + socket.inet_aton(client_ip)
    return (
        struct.pack(">BBHI", _PCP_VERSION, _PCP_OP_MAP, 0, lifetime)
        + client
        + nonce
        + struct.pack(">B3xHH", _PCP_PROTOCOL_TCP, internal_port,
                      suggested_external_port)
        + b"\x00" * 16)


def _pcp_options_parse(data: bytes) -> bool:
    """True when everything after the MAP fields is well-formed
    PCP options within bounds. Unknown options are skipped,
    never interpreted; a malformed option makes the whole reply
    not believable."""
    offset = _PCP_MAP_BYTES
    while offset < len(data):
        if offset + 4 > len(data):
            return False
        length = struct.unpack_from(">H", data, offset + 2)[0]
        padded = (length + 3) // 4 * 4
        if offset + 4 + padded > len(data):
            return False
        offset += 4 + padded
    return offset == len(data)


@dataclass(frozen=True)
class _PcpReply:
    lifetime: int
    epoch_seconds: int
    assigned_port: int
    assigned_ip: str


def _pcp_assigned_ip(raw: bytes) -> str:
    ip = ipaddress.IPv6Address(raw)
    if ip.ipv4_mapped is not None:
        return str(ip.ipv4_mapped)
    return str(ip)


def _pcp_exchange(gateway: str, request: bytes, nonce: bytes,
                  internal_port: int, timeout: float,
                  sock_factory=None,
                  initial_timeout: float = _PCP_INITIAL_TIMEOUT,
                  rand=None) -> _PcpReply:
    """Send one PCP MAP request, retransmitting per RFC 6887
    section 8.1, and return the one believable reply.

    ``initial_timeout`` and ``rand`` (returning a value in
    [-1, 1]) exist so tests can shorten and pin the schedule.
    A nonzero result code from the gateway is a definitive
    refusal and raises at once; junk, replies from elsewhere,
    and replies echoing another mapping's nonce/port are ignored
    and the request is retransmitted.
    """
    if timeout <= 0:
        raise PortMapError("PCP timeout must be positive")
    if initial_timeout <= 0:
        raise PortMapError("PCP initial timeout must be positive")
    jitter = rand if rand is not None else (
        lambda: random.uniform(-1.0, 1.0))
    sock = sock_factory() if sock_factory is not None else socket.socket(
        socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        deadline = time.monotonic() + timeout
        wait = initial_timeout * (1 + jitter() * 0.1)
        for _send in range(_PCP_MAX_SENDS):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                sock.sendto(request, (gateway, PCP_PORT))
            except OSError as error:
                raise PortMapError(
                    f"could not send the PCP request to "
                    f"{gateway}: {error}") from error
            attempt_deadline = min(deadline, time.monotonic() + wait)
            while True:
                remaining = attempt_deadline - time.monotonic()
                if remaining <= 0:
                    break
                sock.settimeout(remaining)
                try:
                    data, (source_ip, source_port) = sock.recvfrom(2048)
                except (TimeoutError, OSError):
                    break
                if source_ip != gateway or source_port != PCP_PORT \
                        or not 24 <= len(data) <= _PCP_MAX_BYTES \
                        or data[0] != _PCP_VERSION \
                        or data[1] != 0x80 | _PCP_OP_MAP:
                    continue  # not believable; keep listening
                result = data[3]
                if len(data) >= _PCP_MAP_BYTES:
                    # A full MAP response must echo our mapping:
                    # nonce, protocol, and internal port.
                    if data[24:36] != nonce \
                            or data[36] != _PCP_PROTOCOL_TCP \
                            or struct.unpack_from(">H", data, 40)[0] \
                            != internal_port \
                            or not _pcp_options_parse(data):
                        continue
                elif result == 0:
                    continue  # success without MAP fields: not ours
                # A short error response (common header only) is
                # still a definitive refusal from the gateway.
                if result != 0:
                    raise PortMapError(
                        "the gateway refused the PCP request "
                        f"(result {result}: "
                        f"{_PCP_RESULT_TEXT.get(result, 'unknown')})")
                lifetime, epoch = struct.unpack_from(">II", data, 4)
                assigned = struct.unpack_from(">H", data, 42)[0]
                return _PcpReply(
                    lifetime=lifetime, epoch_seconds=epoch,
                    assigned_port=assigned,
                    assigned_ip=_pcp_assigned_ip(data[44:60]))
            wait = min(_PCP_MAX_TIMEOUT,
                       2 * wait * (1 + jitter() * 0.1))
    finally:
        sock.close()
    raise PortMapError(
        f"no PCP answer from gateway {gateway} (PCP may be "
        "disabled on the router, or that is not the gateway). "
        "The mapping is not confirmed; if the request did reach "
        "the gateway it expires with its lease. Forward the port "
        "by hand in the router's settings, or try --protocol "
        "nat-pmp or --protocol upnp.")


def _pcp_delete(gateway: str, internal_host: str, nonce: bytes,
                internal_port: int, timeout: float,
                sock_factory=None,
                initial_timeout: float = _PCP_INITIAL_TIMEOUT,
                rand=None) -> _PcpReply:
    """Delete the mapping the nonce names (lifetime 0, no
    suggested external port/address); the reply must confirm a
    zero lifetime."""
    reply = _pcp_exchange(
        gateway,
        _pcp_map_request(0, internal_host, nonce, internal_port, 0),
        nonce, internal_port, timeout, sock_factory=sock_factory,
        initial_timeout=initial_timeout, rand=rand)
    if reply.lifetime != 0:
        raise PortMapError(
            "the gateway did not confirm deleting the PCP mapping "
            f"for internal port {internal_port} (it still reports "
            f"a {reply.lifetime}-second lease); check the "
            "router's mapping list")
    return reply


def map_port_pcp(internal_port: int = 8788,
                 external_port: int | None = None,
                 lease_seconds: int = DEFAULT_LEASE_SECONDS,
                 gateway: str | None = None,
                 internal_host: str | None = None,
                 timeout: float = 5.0,
                 nonce=None, state_path=None,
                 sock_factory=None,
                 initial_timeout: float = _PCP_INITIAL_TIMEOUT,
                 rand=None) -> PortMapping:
    """Ask the gateway, via PCP, to forward a TCP port here.

    Same contract as ``map_port`` (UPnP) and ``map_port_natpmp``:
    explicit operator action only, bounded lease, unprivileged
    ports, and the returned mapping reports the external address,
    port, and lease actually granted. The mapping nonce is
    reused from ``state_path`` when a mapping for this gateway
    and internal port is recorded there (so re-running renews),
    taken from ``nonce`` when given, and otherwise generated
    fresh; after a successful map it is persisted to
    ``state_path`` when one is given, and always returned on the
    result so the caller can delete the mapping later.
    """
    internal_port = _validate_port(internal_port, "internal")
    external_port = _validate_port(
        internal_port if external_port is None else external_port,
        "external")
    lease_seconds = _validate_lease(lease_seconds)
    gateway = _validate_pcp_gateway(
        gateway if gateway is not None
        else default_gateway(protocol="PCP"))
    entries = _load_pcp_state(state_path)
    internal_host = _validate_internal_host(
        internal_host or _local_address_for(gateway),
        nets=_NATPMP_GATEWAY_NETS)
    stored = _pcp_state_entry(entries, gateway, internal_port,
                              internal_host)
    notes = []
    if nonce is not None:
        nonce_bytes = _parse_pcp_nonce(nonce)
        if stored is not None \
                and _parse_pcp_nonce(stored["nonce"]) != nonce_bytes:
            notes.append(
                "this nonce differs from the one recorded for this "
                "port, so this asks for a new mapping; the earlier "
                "one may remain until its lease expires")
    elif stored is not None:
        nonce_bytes = _parse_pcp_nonce(stored["nonce"])
    else:
        nonce_bytes = secrets.token_bytes(_PCP_NONCE_BYTES)
    stored_epochs = [entry["epoch_seconds"] for entry in entries
                     if entry["gateway"] == gateway]
    reply = _pcp_exchange(
        gateway,
        _pcp_map_request(lease_seconds, internal_host, nonce_bytes,
                         internal_port, external_port),
        nonce_bytes, internal_port, timeout,
        sock_factory=sock_factory, initial_timeout=initial_timeout,
        rand=rand)
    if reply.lifetime == 0 or reply.assigned_port == 0 \
            or reply.assigned_ip in ("0.0.0.0", "::"):
        raise PortMapError(
            "the gateway granted no PCP mapping (it answered with "
            "a zero lease, port, or external address); nothing "
            "is forwarded")
    if reply.assigned_port < MIN_PORT \
            or reply.lifetime > lease_seconds:
        # The gateway opened more than this command promises:
        # undo it rather than report a success the operator did
        # not ask for.
        problem = (f"a privileged external port "
                   f"({reply.assigned_port})"
                   if reply.assigned_port < MIN_PORT else
                   f"a {reply.lifetime}-second lease, longer than "
                   f"the {lease_seconds} seconds requested")
        try:
            _pcp_delete(gateway, internal_host, nonce_bytes,
                        internal_port, timeout,
                        sock_factory=sock_factory,
                        initial_timeout=initial_timeout, rand=rand)
            undone = "the mapping was deleted again"
        except PortMapError:
            undone = ("deleting it again was not confirmed — check "
                      "the router's mapping list")
        raise PortMapError(
            f"the gateway granted {problem}; {undone}")
    if reply.assigned_port != external_port:
        notes.append(
            f"the gateway granted external port "
            f"{reply.assigned_port} instead of the requested "
            f"{external_port}; announce the granted one")
    if reply.lifetime != lease_seconds:
        notes.append(
            f"the gateway granted a {reply.lifetime}-second lease "
            f"instead of the {lease_seconds} seconds requested")
    if stored_epochs and reply.epoch_seconds < max(stored_epochs):
        notes.append(
            "the gateway's epoch time went backwards since the "
            "last recorded mapping, so it rebooted or cleared "
            "its mappings in between; any earlier mapping was "
            "already gone, and this request created a fresh one")
    if state_path is not None:
        entry = {
            "gateway": gateway,
            "internal_host": internal_host,
            "internal_port": internal_port,
            "external_port": reply.assigned_port,
            "lease_seconds": reply.lifetime,
            "epoch_seconds": reply.epoch_seconds,
            "nonce": nonce_bytes.hex(),
        }
        kept = [old for old in entries if old is not stored]
        if len(kept) >= _PCP_STATE_MAX_ENTRIES:
            notes.append(
                "the PCP mapping state is full, so this mapping's "
                "nonce was not recorded; keep the printed nonce "
                "to delete it before its lease expires")
        else:
            try:
                _save_pcp_state(state_path, kept + [entry])
            except OSError as error:
                raise PortMapError(
                    "the gateway granted the PCP mapping "
                    f"({reply.assigned_ip}:{reply.assigned_port}) "
                    f"but recording its nonce in {state_path} "
                    f"failed ({error}); keep this nonce to delete "
                    f"it before its lease expires: "
                    f"{nonce_bytes.hex()}") from error
    host = (f"[{reply.assigned_ip}]" if ":" in reply.assigned_ip
            else reply.assigned_ip)
    assessment = assess_address(
        f"http://{host}:{reply.assigned_port}")
    warnings = tuple(
        f"the gateway's external address is {warning}"
        for warning in assessment.warnings)
    return PortMapping(
        gateway_host=gateway, external_ip=reply.assigned_ip,
        external_port=reply.assigned_port,
        internal_host=internal_host, internal_port=internal_port,
        lease_seconds=reply.lifetime, warnings=warnings,
        protocol="pcp", notes=tuple(notes),
        mapping_nonce=nonce_bytes.hex(),
        epoch_seconds=reply.epoch_seconds)


def unmap_port_pcp(internal_port: int = 8788,
                   gateway: str | None = None,
                   internal_host: str | None = None,
                   timeout: float = 5.0,
                   nonce=None, state_path=None,
                   sock_factory=None,
                   initial_timeout: float = _PCP_INITIAL_TIMEOUT,
                   rand=None) -> tuple[str, int]:
    """Remove the PCP TCP mapping for ``internal_port``.

    PCP identifies a mapping by its nonce, so one must come from
    ``nonce`` or from the mapping recorded in ``state_path``;
    with neither, nothing is sent and the operator is told why,
    rather than a delete being claimed that cannot name its
    mapping. A ``nonce`` that disagrees with the recorded one is
    refused locally, before sending. Success requires the
    gateway to confirm a zero lifetime for a mapping it names
    with an assigned external port; a refusal (for example
    NOT_AUTHORIZED) or a reply naming no mapping is reported,
    never dressed up as a removal. Returns the gateway and the
    external port it says it removed.
    """
    internal_port = _validate_port(internal_port, "internal")
    gateway = _validate_pcp_gateway(
        gateway if gateway is not None
        else default_gateway(protocol="PCP"))
    entries = _load_pcp_state(state_path)
    # Refuse before touching a socket when there is no nonce to
    # name a mapping with, or the given one disagrees with the
    # record; the address-dependent lookup below then picks the
    # entry recorded from this machine's current address.
    any_stored = _pcp_state_entry(entries, gateway, internal_port)
    if nonce is None and any_stored is None:
        raise PortMapError(
            f"no PCP mapping is recorded for internal port "
            f"{internal_port} on gateway {gateway}, and PCP "
            "deletes by mapping nonce, so there is nothing this "
            "command can name to delete; pass --nonce with the "
            "nonce printed by map-port, or let the mapping "
            "expire with its lease")
    if nonce is not None and any_stored is not None \
            and _parse_pcp_nonce(any_stored["nonce"]) \
            != _parse_pcp_nonce(nonce):
        raise PortMapError(
            "that nonce does not match the PCP mapping "
            f"recorded for internal port {internal_port} on "
            f"gateway {gateway}; nothing was sent — use the "
            "recorded nonce (omit --nonce) or check the "
            "nonce printed when the mapping was made")
    internal_host = _validate_internal_host(
        internal_host or _local_address_for(gateway),
        nets=_NATPMP_GATEWAY_NETS)
    stored = _pcp_state_entry(entries, gateway, internal_port,
                              internal_host)
    if nonce is not None:
        nonce_bytes = _parse_pcp_nonce(nonce)
        if stored is not None \
                and _parse_pcp_nonce(stored["nonce"]) != nonce_bytes:
            raise PortMapError(
                "that nonce does not match the PCP mapping "
                f"recorded for internal port {internal_port} on "
                f"gateway {gateway}; nothing was sent — use the "
                "recorded nonce (omit --nonce) or check the "
                "nonce printed when the mapping was made")
    elif stored is not None:
        nonce_bytes = _parse_pcp_nonce(stored["nonce"])
    else:
        raise PortMapError(
            f"no PCP mapping is recorded for internal port "
            f"{internal_port} on gateway {gateway}, and PCP "
            "deletes by mapping nonce, so there is nothing this "
            "command can name to delete; pass --nonce with the "
            "nonce printed by map-port, or let the mapping "
            "expire with its lease")
    reply = _pcp_delete(
        gateway, internal_host, nonce_bytes, internal_port,
        timeout, sock_factory=sock_factory,
        initial_timeout=initial_timeout, rand=rand)
    if reply.assigned_port == 0:
        raise PortMapError(
            "the gateway answered the PCP delete naming no "
            "mapping (assigned external port 0), so no removal "
            "is confirmed; the mapping may already be gone, or "
            "the nonce may not be the one it was made with")
    if state_path is not None and stored is not None:
        try:
            _save_pcp_state(
                state_path,
                [old for old in entries if old is not stored])
        except OSError as error:
            raise PortMapError(
                "the gateway confirmed deleting the PCP mapping, "
                f"but updating {state_path} failed ({error}); "
                "the recorded entry is stale — remove it by hand "
                "or let the next map-port overwrite it") from error
    return gateway, reply.assigned_port
