"""Rate limits for a shelf served over HTTP.

A reachable shelf is a public HTTP server run by a volunteer, often
on a home connection. Before this module, anyone could ask for the
whole catalog (serialized fresh on every request) or for chunks as
fast as the machine could answer, forever: the volunteer's bandwidth
and CPU were the only limit, and each request spawned a thread.

Two token buckets guard each request, and both must allow it:

* a *per-client* bucket (keyed by source IP), so one abusive peer
  cannot crowd out everyone else, and
* a *global* bucket, so rotating source addresses cannot multiply
  the load past what the volunteer agreed to serve.

Catalog-shaped requests (``/catalog``, ``/peers``, ``/info``, and
anything unknown) get a much smaller budget than chunk requests:
one sync needs one catalog, but may need hundreds of chunks, and
the catalog is the expensive answer to produce. Chunk budgets are
generous for the same reason; a peer that does hit the limit gets
``429`` with ``Retry-After``, and this library's own sync client
waits and retries a bounded number of times — and because fetching
is resumable, even a peer that gives up loses nothing but time.

Loopback clients are exempt by default: the operator's own machine
syncing or testing should not throttle itself. The honest cost of
that choice: if the shelf sits behind a reverse proxy on the same
machine, every remote client looks like loopback and the limits do
not apply — pass ``exempt_loopback=False`` (CLI:
``serve --rate-limit-loopback``) in that setup.

Honest limits: this bounds request *rate*, not total transfer over
a day; a patient abuser under the limit still costs the sustained
rate. Per-client state is capped and evicts least-recently-seen
clients, so address rotation can reset a per-client bucket — the
global bucket is what still holds then, at the price of letting a
flood starve honest peers until it stops.
"""

from __future__ import annotations

import ipaddress
import threading
import time
from collections import OrderedDict
from typing import Callable

# Request kinds. "catalog" covers /catalog, /peers, /info and
# unknown paths; "chunk" covers /chunk/<id>.
CATALOG = "catalog"
CHUNK = "chunk"
_KINDS = (CATALOG, CHUNK)

# Defaults, per client: a sync asks for one catalog and then chunks
# sequentially, so 20 catalogs in a burst refilling at one per two
# seconds is far above honest use, while 300 chunks bursting and
# 30/second sustained (~7.5 MiB/s of 256 KiB chunks) lets a large
# work sync quickly without handing one peer the whole uplink.
DEFAULT_CATALOG_BURST = 20
DEFAULT_CATALOG_PER_SECOND = 0.5
DEFAULT_CHUNK_BURST = 300
DEFAULT_CHUNK_PER_SECOND = 30.0
# Global defaults: roughly five busy peers' worth of chunks, and a
# catalog rate a home machine can serialize without melting.
DEFAULT_GLOBAL_CATALOG_BURST = 100
DEFAULT_GLOBAL_CATALOG_PER_SECOND = 5.0
DEFAULT_GLOBAL_CHUNK_BURST = 1_500
DEFAULT_GLOBAL_CHUNK_PER_SECOND = 150.0
DEFAULT_MAX_CLIENTS = 4_096


class _Bucket:
    """One token bucket. ``retry_after`` peeks without consuming."""

    __slots__ = ("capacity", "per_second", "tokens", "updated")

    def __init__(self, capacity: float, per_second: float, now: float):
        self.capacity = capacity
        self.per_second = per_second
        self.tokens = capacity
        self.updated = now

    def _refill(self, now: float) -> None:
        if now > self.updated:
            self.tokens = min(
                self.capacity,
                self.tokens + (now - self.updated) * self.per_second,
            )
            self.updated = now

    def retry_after(self, now: float) -> float | None:
        """Seconds until one token is available, or None if one is."""
        self._refill(now)
        if self.tokens >= 1.0:
            return None
        return (1.0 - self.tokens) / self.per_second

    def consume(self) -> None:
        self.tokens -= 1.0


class RateLimiter:
    """Per-client + global token buckets for the HTTP shelf.

    ``check(client_ip, kind)`` returns ``None`` when the request may
    proceed (consuming one token from each bucket), or the seconds
    to wait before retrying when it may not (consuming nothing, so
    a denied catalog request does not also burn chunk budget).
    """

    def __init__(
        self,
        *,
        catalog_burst: float = DEFAULT_CATALOG_BURST,
        catalog_per_second: float = DEFAULT_CATALOG_PER_SECOND,
        chunk_burst: float = DEFAULT_CHUNK_BURST,
        chunk_per_second: float = DEFAULT_CHUNK_PER_SECOND,
        global_catalog_burst: float = DEFAULT_GLOBAL_CATALOG_BURST,
        global_catalog_per_second: float = DEFAULT_GLOBAL_CATALOG_PER_SECOND,
        global_chunk_burst: float = DEFAULT_GLOBAL_CHUNK_BURST,
        global_chunk_per_second: float = DEFAULT_GLOBAL_CHUNK_PER_SECOND,
        max_clients: int = DEFAULT_MAX_CLIENTS,
        exempt_loopback: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ):
        budgets = {
            CATALOG: (catalog_burst, catalog_per_second),
            CHUNK: (chunk_burst, chunk_per_second),
        }
        global_budgets = {
            CATALOG: (global_catalog_burst, global_catalog_per_second),
            CHUNK: (global_chunk_burst, global_chunk_per_second),
        }
        for name, table in (("per-client", budgets), ("global", global_budgets)):
            for kind, (burst, per_second) in table.items():
                if burst < 1 or per_second <= 0:
                    raise ValueError(
                        f"{name} {kind} budget needs burst >= 1 and "
                        f"per_second > 0, got burst={burst} "
                        f"per_second={per_second}"
                    )
        if max_clients < 1:
            raise ValueError("max_clients must be at least 1")
        self._budgets = budgets
        self._global_budgets = global_budgets
        self._max_clients = max_clients
        self.exempt_loopback = exempt_loopback
        self._clock = clock
        self._lock = threading.Lock()
        self._clients: OrderedDict[str, dict[str, _Bucket]] = OrderedDict()
        now = clock()
        self._global = {
            kind: _Bucket(burst, per_second, now)
            for kind, (burst, per_second) in global_budgets.items()
        }

    def _is_exempt(self, client_ip: str) -> bool:
        if not self.exempt_loopback:
            return False
        try:
            return ipaddress.ip_address(client_ip).is_loopback
        except ValueError:
            return False

    def check(self, client_ip: str, kind: str) -> float | None:
        if kind not in _KINDS:
            raise ValueError(f"unknown request kind: {kind!r}")
        if self._is_exempt(client_ip):
            return None
        now = self._clock()
        with self._lock:
            buckets = self._clients.get(client_ip)
            if buckets is None:
                buckets = {
                    k: _Bucket(burst, per_second, now)
                    for k, (burst, per_second) in self._budgets.items()
                }
                self._clients[client_ip] = buckets
                while len(self._clients) > self._max_clients:
                    self._clients.popitem(last=False)
            else:
                self._clients.move_to_end(client_ip)
            waits = [
                wait
                for wait in (
                    buckets[kind].retry_after(now),
                    self._global[kind].retry_after(now),
                )
                if wait is not None
            ]
            if waits:
                return max(waits)
            buckets[kind].consume()
            self._global[kind].consume()
            return None

    def tracked_clients(self) -> int:
        with self._lock:
            return len(self._clients)
