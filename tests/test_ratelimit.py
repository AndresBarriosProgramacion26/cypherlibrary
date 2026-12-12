"""Rate limits on the served shelf: a reachable volunteer node must
not let anyone spend its bandwidth/CPU at full speed, and an honest
sync that outruns the budget must still complete."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from cypherlibrary import Identity, Node, RateLimiter, serve_in_thread
from cypherlibrary.ratelimit import CATALOG, CHUNK

DATA = b"A document worth keeping, copied many times over. " * 30


def seeded_node(name="origin", chunk_size=128):
    node = Node(name)
    record = node.add_work(
        DATA, Identity.generate(), title="Worth Keeping",
        author="A. Writer", format="txt", chunk_size=chunk_size,
    )
    return node, record


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.status, json.loads(response.read()), response.headers
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read()), error.headers


def tight_limiter(**overrides):
    settings = dict(
        catalog_burst=2, catalog_per_second=0.5,
        chunk_burst=2, chunk_per_second=50.0,
        global_catalog_burst=100, global_catalog_per_second=100.0,
        global_chunk_burst=100, global_chunk_per_second=100.0,
        exempt_loopback=False,
    )
    settings.update(overrides)
    return RateLimiter(**settings)


def test_bucket_burst_then_refill_with_fake_clock():
    now = [1_000.0]
    limiter = RateLimiter(
        catalog_burst=2, catalog_per_second=0.5,
        exempt_loopback=False, clock=lambda: now[0],
    )
    assert limiter.check("203.0.113.7", CATALOG) is None
    assert limiter.check("203.0.113.7", CATALOG) is None
    wait = limiter.check("203.0.113.7", CATALOG)
    assert wait == pytest.approx(2.0)  # one token per two seconds
    now[0] += 1.0
    assert limiter.check("203.0.113.7", CATALOG) == pytest.approx(1.0)
    now[0] += 1.0
    assert limiter.check("203.0.113.7", CATALOG) is None
    # A different client has its own bucket.
    assert limiter.check("203.0.113.8", CATALOG) is None


def test_catalog_and_chunk_budgets_are_separate():
    limiter = tight_limiter()
    assert limiter.check("203.0.113.7", CATALOG) is None
    assert limiter.check("203.0.113.7", CATALOG) is None
    assert limiter.check("203.0.113.7", CATALOG) is not None
    # Exhausting the catalog budget does not burn chunk budget.
    assert limiter.check("203.0.113.7", CHUNK) is None
    assert limiter.check("203.0.113.7", CHUNK) is None
    assert limiter.check("203.0.113.7", CHUNK) is not None


def test_global_bucket_bounds_address_rotation():
    limiter = tight_limiter(
        catalog_burst=100, global_catalog_burst=3,
        global_catalog_per_second=0.1,
    )
    for i in range(3):
        assert limiter.check(f"203.0.113.{i}", CATALOG) is None
    # A fresh address still hits the global ceiling.
    assert limiter.check("198.51.100.9", CATALOG) is not None


def test_denied_request_consumes_nothing():
    now = [0.0]
    limiter = RateLimiter(
        chunk_burst=1, chunk_per_second=1.0,
        global_chunk_burst=1, global_chunk_per_second=0.01,
        exempt_loopback=False, clock=lambda: now[0],
    )
    assert limiter.check("203.0.113.7", CHUNK) is None
    # Denied by both buckets; the denial must not push either
    # bucket negative, so after the global refill one request fits.
    assert limiter.check("203.0.113.7", CHUNK) is not None
    now[0] += 100.0
    assert limiter.check("203.0.113.7", CHUNK) is None
    assert limiter.check("203.0.113.7", CHUNK) is not None


def test_loopback_exempt_by_default_and_client_table_bounded():
    limiter = RateLimiter(max_clients=3)
    for _ in range(50):
        assert limiter.check("127.0.0.1", CATALOG) is None
    assert limiter.tracked_clients() == 0  # exempt clients untracked
    strict = RateLimiter(max_clients=3, exempt_loopback=False)
    for i in range(10):
        strict.check(f"203.0.113.{i}", CATALOG)
    assert strict.tracked_clients() == 3


def test_invalid_budgets_refused():
    with pytest.raises(ValueError):
        RateLimiter(catalog_burst=0)
    with pytest.raises(ValueError):
        RateLimiter(chunk_per_second=0)
    with pytest.raises(ValueError):
        RateLimiter(max_clients=0)
    with pytest.raises(ValueError):
        RateLimiter().check("203.0.113.7", "everything")


def test_served_shelf_answers_429_with_retry_after():
    node, _ = seeded_node()
    server, url = serve_in_thread(node, rate_limiter=tight_limiter())
    try:
        assert get(url + "/catalog")[0] == 200
        assert get(url + "/catalog")[0] == 200
        status, payload, headers = get(url + "/catalog")
        assert status == 429
        assert payload["error"] == "rate limited"
        assert 0 < payload["retry_after_seconds"] <= 2.0
        assert int(headers["Retry-After"]) >= 1
        # Unknown paths draw on the catalog budget, not a free pass.
        assert get(url + "/nope")[0] == 429
    finally:
        server.shutdown()


def test_loopback_sync_unaffected_by_default_limits():
    origin, record = seeded_node()
    server, url = serve_in_thread(origin)  # default limiter
    try:
        reader = Node("reader")
        report = reader.sync_from_url(url)
        assert report["works"] == 1
        assert reader.get_work(record.work_id) == DATA
    finally:
        server.shutdown()


def test_sync_waits_out_chunk_rate_limit_and_completes():
    # Many small chunks, tiny chunk burst: the sync client must
    # honor 429 pacing instead of leaving the work pending.
    origin, record = seeded_node(chunk_size=64)
    assert len(origin.chunks) > 10
    limiter = tight_limiter(
        catalog_burst=10, chunk_burst=2, chunk_per_second=100.0,
    )
    server, url = serve_in_thread(origin, rate_limiter=limiter)
    try:
        reader = Node("reader")
        report = reader.sync_from_url(url)
        assert report["works"] == 1
        assert reader.get_work(record.work_id) == DATA
    finally:
        server.shutdown()


def test_concurrency_cap_answers_503_instead_of_new_threads():
    node, _ = seeded_node()
    entered = threading.Event()
    release = threading.Event()
    real_stats = node.stats

    def blocking_stats():
        entered.set()
        release.wait(timeout=5)
        return real_stats()

    node.stats = blocking_stats
    server, url = serve_in_thread(
        node, rate_limiter=False, max_concurrent_requests=1)
    first = threading.Thread(target=lambda: get(url + "/info"), daemon=True)
    try:
        first.start()
        assert entered.wait(timeout=5)
        status, payload, _ = get(url + "/info")
        assert status == 503
        assert payload["error"] == "shelf busy"
    finally:
        release.set()
        first.join(timeout=5)
        server.shutdown()


def test_rate_limiter_can_be_disabled_explicitly():
    node, _ = seeded_node()
    server, url = serve_in_thread(node, rate_limiter=False)
    try:
        for _ in range(30):
            assert get(url + "/catalog")[0] == 200
    finally:
        server.shutdown()
