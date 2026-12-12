"""UPnP port mapping: explicit, leased, hostile-gateway-aware."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from cypherlibrary.cli import main
from cypherlibrary.portmap import (
    PortMapError,
    discover_gateway,
    gateway_from_description,
    map_port,
    unmap_port,
)

DESCRIPTION = """<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0">
  <device>
    <deviceType>urn:schemas-upnp-org:device:InternetGatewayDevice:1</deviceType>
    <friendlyName>Test Router</friendlyName>
    <serviceList>
      <service>
        <serviceType>urn:schemas-upnp-org:service:Layer3Forwarding:1</serviceType>
        <controlURL>/l3f</controlURL>
      </service>
    </serviceList>
    <deviceList><device>
      <deviceType>urn:schemas-upnp-org:device:WANDevice:1</deviceType>
      <deviceList><device>
        <deviceType>urn:schemas-upnp-org:device:WANConnectionDevice:1</deviceType>
        <serviceList>
          <service>
            <serviceType>urn:schemas-upnp-org:service:WANIPConnection:1</serviceType>
            <controlURL>/ctl/IPConn</controlURL>
          </service>
        </serviceList>
      </device></deviceList>
    </device></deviceList>
  </device>
</root>
"""


def soap_reply(action: str, inner: str = "") -> bytes:
    return (
        '<?xml version="1.0"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
        f'<s:Body><u:{action}Response '
        'xmlns:u="urn:schemas-upnp-org:service:WANIPConnection:1">'
        f"{inner}</u:{action}Response></s:Body></s:Envelope>"
    ).encode()


def soap_fault(code: int, description: str) -> bytes:
    return (
        '<?xml version="1.0"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
        "<s:Body><s:Fault><faultcode>s:Client</faultcode>"
        "<faultstring>UPnPError</faultstring><detail>"
        '<UPnPError xmlns="urn:schemas-upnp-org:control-1-0">'
        f"<errorCode>{code}</errorCode>"
        f"<errorDescription>{description}</errorDescription>"
        "</UPnPError></detail></s:Fault></s:Body></s:Envelope>"
    ).encode()


class FakeGateway:
    """A router on loopback: device description + SOAP control."""

    def __init__(self, description=DESCRIPTION, external_ip="203.0.113.7",
                 faults=None):
        self.description = description
        self.external_ip = external_ip
        self.faults = faults or {}
        self.soap_calls = []  # (action, body text)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                body = outer.description.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/xml")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                text = self.rfile.read(length).decode()
                action = self.headers.get("SOAPAction", "").strip('"') \
                    .rsplit("#", 1)[-1]
                outer.soap_calls.append((action, text))
                if action in outer.faults:
                    code, description = outer.faults[action]
                    body = soap_fault(code, description)
                    status = 500
                elif action == "GetExternalIPAddress":
                    body = soap_reply(
                        action,
                        "<NewExternalIPAddress>"
                        f"{outer.external_ip}</NewExternalIPAddress>")
                    status = 200
                else:
                    body = soap_reply(action)
                    status = 200
                self.send_response(status)
                self.send_header("Content-Type", "text/xml")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def description_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/rootDesc.xml"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def gateway():
    fake = FakeGateway()
    yield fake
    fake.close()


def test_map_and_unmap_happy_path(gateway):
    gw = gateway_from_description(gateway.description_url)
    assert gw.service_type.endswith("WANIPConnection:1")
    assert gw.control_url == f"http://127.0.0.1:{gateway.port}/ctl/IPConn"

    mapping = map_port(internal_port=8788, external_port=18788,
                       lease_seconds=3600, gateway=gw,
                       internal_host="192.168.1.50")
    assert mapping.announce_address == "http://203.0.113.7:18788"
    # 203.0.113.0/24 is documentation space: assessed, warned about.
    assert mapping.warnings
    actions = [action for action, _ in gateway.soap_calls]
    assert actions == ["AddPortMapping", "GetExternalIPAddress"]
    body = gateway.soap_calls[0][1]
    assert "<NewExternalPort>18788</NewExternalPort>" in body
    assert "<NewInternalPort>8788</NewInternalPort>" in body
    assert "<NewInternalClient>192.168.1.50</NewInternalClient>" in body
    assert "<NewLeaseDuration>3600</NewLeaseDuration>" in body
    assert "CypherLibrary shelf" in body

    unmap_port(18788, gateway=gw)
    assert gateway.soap_calls[-1][0] == "DeletePortMapping"
    assert "<NewExternalPort>18788</NewExternalPort>" in \
        gateway.soap_calls[-1][1]


def test_public_external_ip_has_no_warning():
    fake = FakeGateway(external_ip="8.8.8.8")
    try:
        gw = gateway_from_description(fake.description_url)
        mapping = map_port(gateway=gw, internal_host="192.168.1.50")
        assert mapping.warnings == ()
        assert mapping.external_port == 8788  # defaults to internal
    finally:
        fake.close()


def test_carrier_grade_nat_external_ip_warns():
    fake = FakeGateway(external_ip="100.64.3.4")
    try:
        gw = gateway_from_description(fake.description_url)
        mapping = map_port(gateway=gw, internal_host="192.168.1.50")
        assert any("carrier-grade NAT" in warning
                   for warning in mapping.warnings)
    finally:
        fake.close()


def test_conflict_is_reported_and_nothing_is_forced():
    fake = FakeGateway(faults={
        "AddPortMapping": (718, "ConflictInMappingEntry")})
    try:
        gw = gateway_from_description(fake.description_url)
        with pytest.raises(PortMapError, match="already mapped"):
            map_port(gateway=gw, internal_host="192.168.1.50")
        # No DeletePortMapping to steal the port, no retry.
        assert [a for a, _ in fake.soap_calls] == ["AddPortMapping"]
    finally:
        fake.close()


def test_unmap_missing_mapping_is_reported():
    fake = FakeGateway(faults={
        "DeletePortMapping": (714, "NoSuchEntryInArray")})
    try:
        gw = gateway_from_description(fake.description_url)
        with pytest.raises(PortMapError, match="no TCP mapping"):
            unmap_port(8788, gateway=gw)
    finally:
        fake.close()


def test_validation_refuses_privileged_ports_and_permanent_lease(gateway):
    gw = gateway_from_description(gateway.description_url)
    for kwargs in ({"internal_port": 80}, {"external_port": 443},
                   {"internal_port": 70000}, {"lease_seconds": 0},
                   {"lease_seconds": 30}, {"lease_seconds": 10 ** 9},
                   {"internal_host": "8.8.8.8"},
                   {"internal_host": "router.local"}):
        with pytest.raises(PortMapError):
            map_port(gateway=gw, **kwargs)
    assert gateway.soap_calls == []  # refused before asking


def test_description_url_must_be_literal_lan_http():
    for url in ("http://router.local/rootDesc.xml",
                "http://8.8.8.8/rootDesc.xml",
                "https://192.168.1.1/rootDesc.xml",
                "http://user:pass@192.168.1.1/rootDesc.xml",
                "http://192.168.1.1/rootDesc.xml#frag",
                "not a url"):
        with pytest.raises(PortMapError):
            gateway_from_description(url, timeout=0.1)


def test_description_with_dtd_is_refused():
    hostile = ('<?xml version="1.0"?>'
               '<!DOCTYPE root [<!ENTITY x "y">]>' + DESCRIPTION)
    fake = FakeGateway(description=hostile)
    try:
        with pytest.raises(PortMapError, match="DTD"):
            gateway_from_description(fake.description_url)
    finally:
        fake.close()


def test_control_url_escaping_to_another_host_is_refused():
    hostile = DESCRIPTION.replace(
        "/ctl/IPConn", "http://192.168.1.99/ctl/IPConn")
    fake = FakeGateway(description=hostile)
    try:
        with pytest.raises(PortMapError, match="control URL"):
            gateway_from_description(fake.description_url)
    finally:
        fake.close()


def test_device_without_wan_service_is_refused():
    fake = FakeGateway(description=DESCRIPTION.replace(
        "WANIPConnection:1", "WANCommonInterfaceConfig:1"))
    try:
        with pytest.raises(PortMapError, match="no WANIPConnection"):
            gateway_from_description(fake.description_url)
    finally:
        fake.close()


class FakeSSDPSocket:
    """A UDP socket stand-in: queues canned replies. Some
    sandboxes forbid real UDP, and the belief logic — not the
    kernel — is what these tests exercise."""

    def __init__(self, replies):
        self.replies = list(replies)  # (bytes, source_ip)
        self.sent = []

    def settimeout(self, timeout):
        pass

    def sendto(self, data, target):
        self.sent.append((data, target))
        return len(data)

    def recvfrom(self, bufsize):
        if not self.replies:
            raise TimeoutError("no more replies")
        data, source_ip = self.replies.pop(0)
        return data, (source_ip, 1900)

    def close(self):
        pass


def _ssdp_reply(location: str) -> bytes:
    return (
        "HTTP/1.1 200 OK\r\n"
        "ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n"
        f"LOCATION: {location}\r\n"
        "\r\n"
    ).encode()


def test_ssdp_discovery_finds_the_gateway(gateway):
    fake = FakeSSDPSocket([(_ssdp_reply(gateway.description_url),
                            "127.0.0.1")])
    gw = discover_gateway(timeout=2.0, sock_factory=lambda: fake)
    assert gw.host == "127.0.0.1"
    assert gw.control_url.endswith("/ctl/IPConn")
    # Both IGD versions were searched for, at the multicast target.
    assert len(fake.sent) == 2
    assert all(target == ("239.255.255.250", 1900)
               for _data, target in fake.sent)
    assert b"M-SEARCH" in fake.sent[0][0]


def test_ssdp_location_pointing_elsewhere_is_not_believed(gateway):
    # The responder is 127.0.0.1 but LOCATION claims another host:
    # a spoofed response must not send us to dial it.
    fake = FakeSSDPSocket([(
        _ssdp_reply(f"http://192.168.1.99:{gateway.port}/rootDesc.xml"),
        "127.0.0.1")])
    with pytest.raises(PortMapError, match="no UPnP gateway"):
        discover_gateway(timeout=0.6, sock_factory=lambda: fake)


def test_ssdp_garbage_and_silence_are_not_believed():
    fake = FakeSSDPSocket([(b"not http at all", "192.168.1.1"),
                           (_ssdp_reply("http://8.8.8.8/desc.xml"),
                            "8.8.8.8")])
    with pytest.raises(PortMapError, match="no UPnP gateway"):
        discover_gateway(timeout=0.6, sock_factory=lambda: fake)


def test_cli_map_and_unmap_via_description_url(gateway, tmp_path, capsys):
    data = str(tmp_path / "shelf")
    assert main(["--data", data, "map-port",
                 "--description-url", gateway.description_url,
                 "--lease-minutes", "30"]) == 0
    out = capsys.readouterr().out
    assert "Mapped http://203.0.113.7:8788" in out
    assert "announce http://203.0.113.7:8788" in out
    add_body = gateway.soap_calls[0][1]
    assert "<NewLeaseDuration>1800</NewLeaseDuration>" in add_body
    # Internal client is this machine's loopback route to the fake.
    assert "<NewInternalClient>127.0.0.1</NewInternalClient>" in add_body

    assert main(["--data", data, "unmap-port",
                 "--description-url", gateway.description_url]) == 0
    assert "Removed the TCP mapping" in capsys.readouterr().out


def test_cli_map_port_refusal_is_an_error(tmp_path, capsys):
    assert main(["--data", str(tmp_path / "shelf"), "map-port",
                 "--port", "80"]) == 1
    assert "refused" in capsys.readouterr().err
