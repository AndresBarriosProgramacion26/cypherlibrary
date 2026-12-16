"""Bounded HTTP serving shared by the shelf, reader, and relay.

All three servers are ``ThreadingHTTPServer`` subclasses in spirit,
and the stock class has two holes a reachable shelf cannot afford:

* **The thread cap was checked too late.**  Each handler acquired
  its concurrency slot inside ``do_GET``/``do_POST`` — after the
  request line and headers were parsed.  A client that connects and
  sends a partial request (slow-loris) therefore held a thread
  *outside* the cap, and with no socket timeout it held it forever:
  forty half-open requests against a cap of four meant forty pinned
  threads, unbounded as the attacker cares to open sockets.  The
  shelf and reader handlers also had no timeout at all, so a client
  that stopped reading a large catalog pinned its slot the same way.
* **The TLS handshake ran in the accept loop.**  Wrapping the
  listening socket the obvious way makes ``accept()`` perform each
  handshake before returning, so one raw connection that never
  speaks TLS blocks every later peer — a single idle socket took an
  HTTPS shelf (or relay) completely offline.

:class:`BoundedThreadingHTTPServer` closes both: a connection slot
is taken in ``process_request``, before any thread exists, excess
connections are refused immediately (a plain-HTTP ``503`` with
``Retry-After``; an HTTPS connection is simply closed, because
answering it would mean handshaking with a stranger in the accept
loop), the handshake is deferred to the handler thread under the
same inactivity timeout as the request itself, and connection
errors (broken pipes, resets, failed handshakes, timeouts) end the
handler quietly instead of printing a traceback per hostile socket.

Honest limits: the cap bounds threads, not bandwidth — a flood can
still fill every slot for one timeout window and honest peers get
``503``/closed connections until it passes; the listen backlog is
finite, so a SYN flood is the operating system's problem, as with
any server.  The timeout is inactivity, not a total deadline: a
client trickling one byte just inside each window can hold a slot
for a long time, bounded by the header/body caps the handlers
already enforce.
"""

from __future__ import annotations

import json
import socket
import ssl
import threading
from http.server import ThreadingHTTPServer

# Socket inactivity bound per handler: a client that stops sending
# mid-headers or mid-body, or stops reading mid-response, loses its
# thread instead of holding it forever.  Long-polls and peer waits
# are not socket operations, so this does not cut them short.
HANDLER_TIMEOUT_SECONDS = 60

# How long refusing an excess plain-HTTP connection may take.  The
# refusal is one small send in the accept loop; a client that will
# not read it must not stall accepting for everyone else.
_REFUSAL_TIMEOUT_SECONDS = 2


def display_url(host: str, port: int, scheme: str = "http") -> str:
    """The address to show a person for a server bound to ``host``.

    A wildcard bind (``0.0.0.0``/``::``/empty) is reached locally
    through loopback, so that is what the shown address says; an
    IPv6 literal needs brackets in a URL.  Every startup line and
    port-in-use hint goes through here so the address a person is
    told to open is always one that works from this machine.
    """
    shown = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    if ":" in shown and not shown.startswith("["):
        shown = f"[{shown}]"
    return f"{scheme}://{shown}:{port}"


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """Threading HTTP server with a real connection cap.

    ``max_connections`` bounds simultaneous handler threads *and*
    the connections feeding them — partial requests and TLS
    handshakes included.  ``tls_context`` wraps the listening
    socket with the handshake deferred to each handler thread.
    ``busy_error`` is the ``error`` string in the plain-HTTP 503 an
    excess connection receives.
    """

    daemon_threads = True
    # Stock backlog is 5, small enough that an honest burst (a sync
    # opening its next chunk while peers arrive) drops SYNs.  The
    # connection cap, not the backlog, is the resource bound.
    request_queue_size = 128

    def __init__(self, server_address, handler_class,
                 max_connections: int = 32,
                 tls_context: ssl.SSLContext | None = None,
                 busy_error: str = "busy"):
        if isinstance(max_connections, bool) \
                or not isinstance(max_connections, int) \
                or max_connections < 1:
            raise ValueError("max_connections must be at least 1")
        self._slots = threading.BoundedSemaphore(max_connections)
        self._busy_error = busy_error
        super().__init__(server_address, handler_class)
        if tls_context is not None:
            # do_handshake_on_connect=False is the point: accept()
            # must return immediately and let the handler thread
            # handshake under a timeout (see finish_request).
            self.socket = tls_context.wrap_socket(
                self.socket, server_side=True,
                do_handshake_on_connect=False)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self._refuse(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def finish_request(self, request, client_address):
        if isinstance(request, ssl.SSLSocket):
            request.settimeout(HANDLER_TIMEOUT_SECONDS)
            request.do_handshake()
        super().finish_request(request, client_address)

    def _refuse(self, request):
        try:
            if not isinstance(request, ssl.SSLSocket):
                body = json.dumps({
                    "error": self._busy_error,
                    "retry_after_seconds": 1,
                }).encode("utf-8")
                request.settimeout(_REFUSAL_TIMEOUT_SECONDS)
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\n"
                    b"Content-Type: application/json\r\n"
                    b"Retry-After: 1\r\n"
                    b"Connection: close\r\n"
                    b"Content-Length: " + str(len(body)).encode()
                    + b"\r\n\r\n" + body)
        except OSError:
            pass
        finally:
            self.shutdown_request(request)

    def handle_error(self, request, client_address):
        # A client vanishing mid-request, mid-response, or
        # mid-handshake is routine hostile weather, not a bug:
        # end quietly instead of a traceback per socket.  Real
        # handler bugs still surface through the default handler.
        import sys
        error = sys.exc_info()[1]
        if isinstance(error, (OSError, ssl.SSLError)):
            return
        super().handle_error(request, client_address)
