"""Alternate address encodings must not bypass the private-address refusal.

Reproduced before the fix: ``is_public_address`` only recognised the
dotted-quad spelling of an IPv4 literal, so every other spelling the
system resolver accepts — ``127.1``, the single integer ``2130706433``,
hex ``0x7f000001``, octal ``0177.0.0.1`` / ``017700000001`` — was
classified as a public DNS name. A fetch list (or a hostile peer
announcement fed to ``sync-known``, or a redirect) naming
``http://2130706433:<port>/`` therefore downloaded from a loopback
server despite the documented refusal to probe the operator's LAN
without ``--allow-private``. Percent-encoded hostnames
(``%31%32%37.0.0.1``) reached loopback the same way, a trailing dot
hid ``localhost.`` / ``shelf.local.`` from the local-name check, and
fullwidth digits / ideographic dots IDNA-map onto ``127.0.0.1``.

The same hostile fetch list could also crash the CLI outright: a
``sha256`` field that was falsy but not a string (``[]``, ``0``,
``null``) skipped the type check and then crashed on ``.lower()``
instead of marking the entry skipped.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from cypherlibrary.fetchlist import (
    FetchEntry,
    FetchListError,
    download_work,
    parse_fetch_list,
    url_problem,
)
from cypherlibrary.identity import Identity
from cypherlibrary.node import Node
from cypherlibrary.peers import PeerAnnouncement, is_public_address, is_valid_peer_address
from cypherlibrary.reachability import assess_address

# Every spelling below names a loopback/private/link-local address.
NON_PUBLIC_HOSTS = [
    "127.1",                 # two-part inet_aton form
    "127.0.1",               # three-part form
    "2130706433",            # 127.0.0.1 as one decimal integer
    "0x7f000001",            # ... as hex
    "0x7f.1",                # hex first part, wide last part
    "0177.0.0.1",            # octal first part
    "0177.1",
    "017700000001",          # one octal integer
    "3232235521",            # 192.168.0.1 as one integer
    "0xa9fea9fe",            # 169.254.169.254 as hex
    "2852039166",            # 169.254.169.254 as decimal
    "127.0.0.1.",            # trailing dot
    "2130706433.",
    "localhost.",
    "foo.localhost.",
    "shelf.local.",
    "shelf.internal.",
    "%31%32%37.0.0.1",      # percent-encoded "127.0.0.1"
    "１２７.0.0.1",           # fullwidth digits IDNA-map to 127.0.0.1
    "127。0。0。1",           # ideographic full stops are label separators
    # Numeric-looking but out of range: no legitimate DNS name ends in
    # a numeric label, so these fail closed instead of being dialed.
    "999.1.1.1",
    "256.256.256.256",
    "4294967296",            # one past the largest IPv4 integer
    "0x100000000",
    "08.0.0.1",              # leading zero but not octal digits
]


@pytest.mark.parametrize("host", NON_PUBLIC_HOSTS)
def test_alternate_encodings_are_not_public(host):
    assert is_public_address(f"http://{host}:8788") is False
    assert url_problem(f"http://{host}/work.txt", allow_http=True)


def test_public_alternate_encodings_stay_public():
    # The check judges the address, not the spelling: a genuinely
    # public address in alternate form is still public.
    assert is_public_address("http://134744072:8788") is True   # 8.8.8.8
    assert is_public_address("http://0x08080808:8788") is True
    assert is_public_address("http://8.8.2056:8788") is True
    assert is_public_address("https://shelf.example.org:8788") is True
    assert is_public_address("https://shelf.example.org.:8788") is True


def test_reachability_names_the_real_kind():
    assert assess_address("http://2130706433:8788").kind == "loopback"
    assert assess_address("http://2130706433:8788").dialed_by_default is False
    assert assess_address("http://localhost.:8788").kind == "local_name"
    assert assess_address("http://134744072:8788").kind == "public_ip"


def test_sync_known_skips_alternate_loopback_announcement():
    node = Node("reader")
    announcement = PeerAnnouncement(
        name="lan-shelf", addresses=["http://2130706433:9"])
    announcement.sign_with(Identity.generate())
    assert node.add_peer_announcement(announcement)
    report = node.sync_from_known_peers()
    assert report["peers_skipped_private"] == 1
    assert report["peers_tried"] == 0


class _Server:
    def __init__(self, redirects=None):
        self.hits = []
        self.redirects = redirects or {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.hits.append(self.path)
                if self.path in outer.redirects:
                    self.send_response(302)
                    self.send_header("Location", outer.redirects[self.path])
                    self.end_headers()
                    return
                body = b"LAN only"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


def test_fetch_list_never_dials_alternate_loopback():
    server = _Server()
    try:
        entry = FetchEntry(
            url=f"http://127.1:{server.port}/work.txt",
            title="Work", format="txt")
        with pytest.raises(FetchListError):
            download_work(entry, allow_http=True, timeout=3)
        assert server.hits == []
    finally:
        server.close()


def test_redirect_to_alternate_loopback_is_refused():
    # The redirect handler re-checks every hop with the same address
    # judgement, so a public first hop cannot bounce the download
    # onto the LAN in an alternate spelling.
    import urllib.request

    from cypherlibrary.fetchlist import _CheckedRedirect

    handler = _CheckedRedirect(allow_http=True, allow_private=False)
    request = urllib.request.Request("http://example.org/start.txt")
    with pytest.raises(FetchListError):
        handler.redirect_request(
            request, None, 302, "Found", {},
            "http://2130706433:9/work.txt")


@pytest.mark.parametrize("bad", [[], {}, 0, False, None, 123, ["ab"]])
def test_non_string_sha256_skips_entry_instead_of_crashing(bad):
    document = {
        "format": "cypherlibrary-fetch-list/1",
        "works": [
            {"url": "https://example.org/a.txt", "title": "A",
             "format": "txt", "sha256": bad},
            {"url": "https://example.org/b.txt", "title": "B",
             "format": "txt"},
        ],
    }
    plan = parse_fetch_list(json.dumps(document).encode())
    assert "sha256" in plan.entries[0].problem
    assert plan.entries[1].ready


def test_unicode_hostname_is_refused_with_punycode_advice():
    # The HTTP stack cannot dial a raw Unicode hostname (it crashed
    # with UnicodeEncodeError); punycode is the spelling that works.
    problem = url_problem("https://１２７.0.0.1/work.txt")
    assert "punycode" in problem
    assert not is_valid_peer_address("http://bücher.example.org:8788")
    assert is_valid_peer_address("http://xn--bcher-kva.example.org:8788")
