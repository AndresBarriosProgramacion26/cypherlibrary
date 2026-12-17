"""Automatic network connection: opt-in, gossip mesh, on-demand fetch.

The reader's network is off until switched on; on, shelves serve,
announce, discover, and sync the catalog periodically from several
peers, and the catalog propagates transitively (A -> B -> C) with
no central node. Heavy content downloads on demand, verified.
"""

import http.client
import json
import re
import socket
import time
import urllib.parse
import urllib.request

import pytest

from cypherlibrary import Identity, Node, serve_reader_in_thread
from cypherlibrary.display import DisplaySettings
from cypherlibrary.network import (
    NETWORK_INFO_HASH,
    DhtClient,
    DhtResponder,
    NetworkError,
    NetworkService,
    NetworkSettings,
    bdecode,
    bencode,
    load_settings,
    save_settings,
)
from cypherlibrary.peers import announce
from cypherlibrary.reader import Reader

TEXT = ("A biblioteca que ninguém pode queimar guarda cópias "
        "em muitas prateleiras. " * 40).encode("utf-8")


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return max(port, 1024)


def make_service(node, port=None, **overrides):
    settings = NetworkSettings(
        serve_port=port or free_port(),
        entry_points=[],
        try_port_mapping=False,
        sync_interval_seconds=3600,
        **overrides)
    return NetworkService(
        node, settings=settings, allow_port_mapping=False)


def shelf(tmp_path, name):
    return Node(name, path=tmp_path / name)


def add_work(node, title="Obra da Rede", curator=None, text=None):
    return node.add_work(
        text if text is not None else TEXT,
        curator or Identity.generate(), title=title,
        author="Autora", language="pt", format="txt",
        license="Public domain")


# -- opt-in ------------------------------------------------------------

def test_network_is_off_by_default_and_corrupt_settings_stay_off(tmp_path):
    assert NetworkSettings().enabled is False
    assert load_settings(tmp_path).enabled is False
    (tmp_path / "network.json").write_text("{not json")
    assert load_settings(tmp_path).enabled is False
    # Only the exact boolean true enables; a planted truthy value
    # in a copied folder must not switch the network on.
    (tmp_path / "network.json").write_text(
        json.dumps({"enabled": "yes"}))
    assert load_settings(tmp_path).enabled is False
    (tmp_path / "network.json").write_text(
        json.dumps({"enabled": True, "serve_port": 9999}))
    settings = load_settings(tmp_path)
    assert settings.enabled is True and settings.serve_port == 9999


def test_off_means_zero_network(tmp_path):
    node = shelf(tmp_path, "a")
    add_work(node)
    port = free_port()
    service = make_service(node, port=port)
    service.add_manual_peer("http://127.0.0.1:9")
    assert service.start_if_enabled() is False
    assert service.running is False
    # Nothing is listening on the shelf port.
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1)
    # No node key was minted while off.
    assert not (tmp_path / "a" / "node.key").exists()
    with pytest.raises(NetworkError):
        service.sync_now()


def test_choice_persists_between_opens(tmp_path):
    node = shelf(tmp_path, "a")
    service = make_service(node)
    service.set_enabled(True)
    assert service.running
    service.shutdown()  # reader closes; choice kept
    assert load_settings(tmp_path / "a").enabled is True
    reopened = NetworkService(Node("a", path=tmp_path / "a"))
    # The persisted serve port may collide with the first service's
    # settings only; it starts on its own port choice.
    reopened.settings.entry_points = []
    reopened.settings.try_port_mapping = False
    assert reopened.start_if_enabled() is True
    assert reopened.running
    reopened.set_enabled(False)
    assert load_settings(tmp_path / "a").enabled is False
    assert reopened.running is False


# -- the transitive mesh -------------------------------------------------

def test_catalog_propagates_a_to_b_to_c_and_downloads_from_b(tmp_path):
    a, b, c = (shelf(tmp_path, name) for name in "abc")
    record = add_work(a)
    sa, sb, sc = make_service(a), make_service(b), make_service(c)
    try:
        for service in (sa, sb, sc):
            service.set_enabled(True)
        # B learns A's catalog; heavy content does not flood in.
        sb.add_manual_peer(f"http://127.0.0.1:{sa.actual_port}")
        report = sb.sync_now()
        assert report["new_works"] == 1
        assert [r.title for r in b.records.values()] == ["Obra da Rede"]
        assert not b.has_work(record.work_id)
        # C syncs only with B and still learns A's work: the
        # third-party catalog record propagates transitively.
        sc.add_manual_peer(f"http://127.0.0.1:{sb.actual_port}")
        report = sc.sync_now()
        assert report["new_works"] == 1
        assert c.records_for(record.work_id)
        assert not c.has_work(record.work_id)
        # B downloads (pins) the blocks, then A goes offline.
        sb.fetch_work(record.work_id)
        assert b.get_work(record.work_id) == TEXT
        sa.set_enabled(False)
        # C downloads verified bytes from B alone.
        sc.fetch_work(record.work_id)
        assert c.get_work(record.work_id) == TEXT
    finally:
        for service in (sa, sb, sc):
            service.set_enabled(False)


def test_disconnect_stops_serving_and_announcing(tmp_path):
    a = shelf(tmp_path, "a")
    add_work(a)
    service = make_service(a)
    service.set_enabled(True)
    port = service.actual_port
    body = urllib.request.urlopen(
        f"http://127.0.0.1:{port}/info", timeout=5).read()
    assert b"cypherlibrary" in body
    service.set_enabled(False)
    assert service.running is False
    with pytest.raises(OSError):
        urllib.request.urlopen(
            f"http://127.0.0.1:{port}/info", timeout=2)
    assert service.node.peers == {}
    with pytest.raises(NetworkError):
        service.sync_now()


def test_followed_curator_downloads_automatically_others_wait(tmp_path):
    a, b = shelf(tmp_path, "a"), shelf(tmp_path, "b")
    followed = Identity.generate()
    mine = add_work(a, "Do Curador Seguido", curator=followed)
    other = add_work(a, "De Outro Curador", text=TEXT + b" outra")
    b.follow_curator(followed.public_key_hex)
    sa, sb = make_service(a), make_service(b)
    try:
        sa.set_enabled(True)
        sb.set_enabled(True)
        sb.add_manual_peer(f"http://127.0.0.1:{sa.actual_port}")
        sb.sync_now()
        assert b.has_work(mine.work_id)
        assert b.records_for(other.work_id)
        assert not b.has_work(other.work_id)
    finally:
        sa.set_enabled(False)
        sb.set_enabled(False)


def test_pin_policy_is_respected_by_automatic_sync(tmp_path):
    from cypherlibrary import PinPolicy
    a = shelf(tmp_path, "a")
    pt = add_work(a, "Em Português")
    en = a.add_work(TEXT + b" english", Identity.generate(), title="In English",
                    language="en", format="txt")
    b = Node("b", path=tmp_path / "b",
             pin_policy=PinPolicy(languages={"pt"}))
    sa, sb = make_service(a), make_service(b)
    try:
        sa.set_enabled(True)
        sb.set_enabled(True)
        sb.add_manual_peer(f"http://127.0.0.1:{sa.actual_port}")
        sb.sync_now()
        assert b.has_work(pt.work_id)
        assert not b.has_work(en.work_id)
    finally:
        sa.set_enabled(False)
        sb.set_enabled(False)


# -- hostile peers and spam ----------------------------------------------

def test_spam_from_many_fresh_curators_is_deferred_not_flooded(tmp_path):
    a, b = shelf(tmp_path, "a"), shelf(tmp_path, "b")
    for index in range(90):
        a.add_work(f"spam {index}".encode(), Identity.generate(),
                   title=f"Spam {index}", format="txt")
    sa, sb = make_service(a), make_service(b)
    # One explicit round only: the periodic loop would legitimately
    # admit the next slice on its following round.
    sb._loop = lambda: None
    try:
        sa.set_enabled(True)
        sb.set_enabled(True)
        sb.add_manual_peer(f"http://127.0.0.1:{sa.actual_port}")
        report = sb.sync_now()
        # One round admits at most the fresh-curator budget; the
        # rest is deferred and counted, never silently stored.
        assert len(b.records) <= 64
        assert report["deferred_new_curator_items"] > 0
        assert report["fetched_bytes"] == 0
    finally:
        sa.set_enabled(False)
        sb.set_enabled(False)


def test_blocked_curator_does_not_propagate(tmp_path):
    a, b = shelf(tmp_path, "a"), shelf(tmp_path, "b")
    bad = Identity.generate()
    add_work(a, "Bloqueada", curator=bad)
    add_work(a, "Permitida")
    b.block_curator(bad.public_key_hex)
    sa, sb = make_service(a), make_service(b)
    try:
        sa.set_enabled(True)
        sb.set_enabled(True)
        sb.add_manual_peer(f"http://127.0.0.1:{sa.actual_port}")
        sb.sync_now()
        titles = [r.title for r in b.records.values()]
        assert titles == ["Permitida"]
    finally:
        sa.set_enabled(False)
        sb.set_enabled(False)


def test_private_gossip_addresses_are_not_dialed_by_default(tmp_path):
    b = shelf(tmp_path, "b")
    service = make_service(b)
    announcement = announce(
        Identity.generate(), "lan-shelf",
        ["http://192.168.0.50:8788"])
    assert b.add_peer_announcement(announcement)
    assert service._candidate_urls() == []
    service.settings.allow_lan = True
    assert service._candidate_urls() == ["http://192.168.0.50:8788"]


def test_tampered_chunk_is_refused_and_nothing_is_held(tmp_path):
    a, b = shelf(tmp_path, "a"), shelf(tmp_path, "b")
    record = add_work(a)
    # Corrupt the only chunk A serves.
    cid = next(iter(a.chunks))
    a.chunks[cid] = b"x" * len(a.chunks[cid])
    sa, sb = make_service(a), make_service(b)
    try:
        sa.set_enabled(True)
        sb.set_enabled(True)
        sb.add_manual_peer(f"http://127.0.0.1:{sa.actual_port}")
        sb.sync_now()
        with pytest.raises(NetworkError):
            sb.fetch_work(record.work_id)
        assert not b.has_work(record.work_id)
    finally:
        sa.set_enabled(False)
        sb.set_enabled(False)


def test_download_cap_refuses_with_a_plain_reason(tmp_path):
    a, b = shelf(tmp_path, "a"), shelf(tmp_path, "b")
    record = add_work(a)
    sa = make_service(a)
    sb = make_service(b, download_cap_bytes=10)
    try:
        sa.set_enabled(True)
        sb.set_enabled(True)
        sb.add_manual_peer(f"http://127.0.0.1:{sa.actual_port}")
        sb.sync_now()
        with pytest.raises(NetworkError, match="limit"):
            sb.fetch_work(record.work_id)
    finally:
        sa.set_enabled(False)
        sb.set_enabled(False)


def test_candidate_rotation_covers_many_peers_over_rounds(tmp_path):
    b = shelf(tmp_path, "b")
    service = make_service(b)
    service.settings.manual_peers = [
        f"http://203.0.113.{index}:8788" for index in range(1, 30)]
    first = service._candidate_urls()
    second = service._candidate_urls()
    assert len(first) == 12 and len(second) == 12
    assert first != second
    assert set(first) | set(second) != set(first)


# -- discovery table ------------------------------------------------------

def test_bencode_roundtrip_and_hostile_input():
    value = {b"a": [1, b"x", {b"b": -3}], b"t": b"aa"}
    assert bdecode(bencode(value)) == value
    for hostile in (b"i999999999999999999999999e", b"l" * 40,
                    b"5:abc", b"d3:fooe", b""):
        with pytest.raises(ValueError):
            bdecode(hostile)


def test_discovery_table_announce_and_lookup():
    # Injected transport: this VM forbids UDP sends outright, so
    # the KRPC exchange is driven straight into the responder.
    responder = DhtResponder(b"\x01" * 20, host="127.0.0.1", port=0)
    try:
        entry = [f"127.0.0.1:{responder.port}"]

        def transport(host, port, message, timeout):
            return responder.handle(message, ("127.0.0.1", 5000))

        announcer = DhtClient(b"\x02" * 20, entry,
                              transport=transport)
        assert announcer.lookup(announce_port=18788) == []
        announcer.close()
        looker = DhtClient(b"\x03" * 20, entry, transport=transport)
        peers = looker.lookup()
        looker.close()
        assert ("127.0.0.1", 18788) in peers
        # Announcing without a token learns nothing.
        forged = bencode({
            b"t": b"zz", b"y": b"q", b"q": b"announce_peer",
            b"a": {b"id": b"\x04" * 20,
                   b"info_hash": NETWORK_INFO_HASH,
                   b"port": 19999, b"implied_port": 0,
                   b"token": b"forged!!"}})
        assert responder.handle(forged, ("127.0.0.1", 5000)) is None
    finally:
        responder.stop()


# -- invite files ----------------------------------------------------------

def test_invite_file_teaches_a_shelf_where_to_find_another(tmp_path):
    a, b = shelf(tmp_path, "a"), shelf(tmp_path, "b")
    add_work(a)
    sa, sb = make_service(a), make_service(b)
    try:
        sa.set_enabled(True)
        sb.set_enabled(True)
        invite = sa.invite_bytes()
        report = sb.import_invite(invite)
        assert report["learned"] == 1
        # The invite names A's local address; B syncs from it only
        # after allowing local-network shelves.
        assert sb._candidate_urls() == []
        sb.settings.allow_lan = True
        assert sb._candidate_urls() == [
            f"http://127.0.0.1:{sa.actual_port}"]
        sb.sync_now()
        assert [r.title for r in b.records.values()] == ["Obra da Rede"]
        with pytest.raises(NetworkError):
            sb.import_invite(b"not an invite")
    finally:
        sa.set_enabled(False)
        sb.set_enabled(False)


# -- the reader interface, in Portuguese -----------------------------------

def _http(base, method, path, fields=None):
    conn = http.client.HTTPConnection(
        base.split("://", 1)[1], timeout=30)
    body = None
    headers = {}
    if fields is not None:
        body = urllib.parse.urlencode(fields)
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    conn.request(method, path, body=body, headers=headers)
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response.status, data.decode("utf-8", "replace")


def _token(page):
    match = re.search(r'name="token" value="([^"]+)"', page)
    assert match, "form token not found"
    return match.group(1)


def _portuguese_reader(tmp_path, name, serve_port):
    node = Node(name, path=tmp_path / name)
    display = DisplaySettings(tmp_path / name)
    display.set(display.text_size, display.typeface,
                display.line_spacing, display.theme, display.width,
                display.alignment, display.paragraph_spacing,
                language="pt-BR")
    settings = NetworkSettings(
        serve_port=serve_port, entry_points=[],
        try_port_mapping=False, sync_interval_seconds=3600)
    save_settings(tmp_path / name, settings)
    server, base = serve_reader_in_thread(
        node, data_dir=str(tmp_path / name))
    return node, server, base


def test_reader_network_flow_in_portuguese(tmp_path):
    a_port, b_port = free_port(), free_port()
    a, server_a, base_a = _portuguese_reader(tmp_path, "a", a_port)
    record = add_work(a)
    b, server_b, base_b = _portuguese_reader(tmp_path, "b", b_port)
    try:
        # A connects from its own network page.
        status, page = _http(base_a, "GET", "/network")
        assert status == 200
        assert "Conectar à rede" in page
        assert "endereço IP fica visível" in page
        assert "desligado até você ligar" in page
        status, page = _http(
            base_a, "POST", "/network/connect",
            {"token": _token(page)})
        assert "Conectado à rede" in page
        # B connects, adds A's address by hand, syncs now.
        status, page = _http(base_b, "GET", "/network")
        token = _token(page)
        status, page = _http(
            base_b, "POST", "/network/connect", {"token": token})
        assert "Conectado à rede" in page
        status, page = _http(
            base_b, "POST", "/network/add-peer",
            {"token": _token(page),
             "address": f"http://127.0.0.1:{a_port}"})
        assert "salvo" in page
        status, page = _http(
            base_b, "POST", "/network/sync",
            {"token": _token(page)})
        assert "Sincronização pronta" in page
        # The work appears in B's catalog, marked available.
        status, page = _http(base_b, "GET", "/")
        assert "Obra da Rede" in page
        assert "disponível na rede" in page
        assert "Conectado à rede" in page
        # B downloads it from the work page and reads it.
        status, page = _http(base_b, "GET", f"/work/{record.work_id}")
        assert "Baixar da rede e ler" in page
        status, page = _http(
            base_b, "POST", f"/network/fetch/{record.work_id}",
            {"token": _token(page)})
        assert status == 303
        status, page = _http(base_b, "GET", f"/read/{record.work_id}")
        assert "ninguém pode queimar" in page
        # Disconnecting stops it all and says so.
        status, page = _http(base_b, "GET", "/network")
        status, page = _http(
            base_b, "POST", "/network/disconnect",
            {"token": _token(page)})
        assert "Rede desligada" in page
        assert load_settings(tmp_path / "b").enabled is False
    finally:
        server_a.shutdown()
        server_a.server_close()
        server_b.shutdown()
        server_b.server_close()


def test_network_page_explains_before_the_switch():
    reader = Reader(Node("x"))
    page = reader.network_page().decode()
    # English source under the test language pin; the explanation
    # precedes the connect button.
    assert page.index("IP address is visible") < \
        page.index("Connect to the network")
    assert "off until you switch it on" in page
