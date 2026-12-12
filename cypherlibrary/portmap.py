"""Port mapping via UPnP IGD: ask the home router to forward a port.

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
no hole punching, no relay, and no NAT-PMP/PCP yet, and some
routers silently overwrite an existing mapping instead of
reporting a conflict — the lease and the description
("CypherLibrary shelf") are how the operator recognises theirs in
the router's own list.
"""

from __future__ import annotations

import ipaddress
import socket
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse
from xml.sax.saxutils import escape as xml_escape

from .reachability import assess_address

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

    @property
    def announce_address(self) -> str:
        return f"http://{self.external_ip}:{self.external_port}"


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


def _validate_internal_host(internal_host: str) -> str:
    try:
        ip = ipaddress.ip_address(internal_host)
    except ValueError:
        ip = None
    if ip is None or ip.version != 4 \
            or not any(ip in net for net in _GATEWAY_NETS):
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
