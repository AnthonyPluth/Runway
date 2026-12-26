"""Every request Runway makes to another service over the web (Plaid, SimpleFIN, prices, Finnhub, Logo.dev, Carta, Realie,
Gmail, the AI provider, sign-in, the Infisical with_secrets.py asks): one place, so none of them checks certificates
differently from the others, and none can be pointed at anything but a web address.

urllib on its own also opens file:, ftp: and data: addresses, and follows a redirect to ftp:. urlopen() here opens https
only (http too where a caller allows it, for an address you set yourself: a sign-in provider or an Infisical on your
network, or a test server standing in for a service), checked before anything is sent, and its opener has no handler for
any other scheme, so a redirect can't reach one either.
"""
from __future__ import annotations

import concurrent.futures
import functools
import http.client
import io
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# What a request that got no usable answer can raise: the connection's own errors, an answer that isn't HTTP, or an address
# that can't be put in a request.
NETWORK_ERRORS = (OSError, ValueError, http.client.HTTPException)

# What a request is sent as when it doesn’t set its own User-Agent. urllib’s own ("Python-urllib/3.x") is refused by some
# services, Carta’s sign-in among them.
USER_AGENT = "Runway/0.1"


@functools.cache
def ssl_context() -> ssl.SSLContext:
    """Certificates checked against the system's, plus certifi's when it's installed. Made once: loading the
    certificates takes a while, and a context can be shared by many connections at once."""
    ctx = ssl.create_default_context()
    try:  # python.org builds on macOS ship without system certs; use certifi when present
        import certifi

        ctx.load_verify_locations(certifi.where())
    except (ImportError, OSError):   # certifi is optional; without it (or its bundle) the system certs still apply
        pass
    return ctx


def check_scheme(url: str, allow_http: bool = False) -> None:
    """Raises urllib.error.URLError (an OSError, as a connection that failed is) unless url is https (or http, when
    allowed)."""
    scheme = urllib.parse.urlsplit(url).scheme.lower()
    if scheme != "https" and not (allow_http and scheme == "http"):
        raise urllib.error.URLError(f"Runway only opens {'http(s)' if allow_http else 'https'} addresses, not {scheme or 'this'}:")


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Redirects followed only to the schemes the request itself was allowed."""
    def __init__(self, allow_http: bool):
        self.allow_http = allow_http

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_scheme(newurl, self.allow_http)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def opener(*handlers: urllib.request.BaseHandler, allow_http: bool = False) -> urllib.request.OpenerDirector:
    """build_opener() without file:, ftp: and data: (and without http: unless allowed): https with ssl_context(), the
    system's proxy settings, redirects to the allowed schemes only, and HTTP errors raised as HTTPError. A handler given
    replaces the default of its kind (a redirect handler of one's own, say), as with build_opener()."""
    defaults: list[urllib.request.BaseHandler] = [
        urllib.request.ProxyHandler(), urllib.request.UnknownHandler(), urllib.request.HTTPDefaultErrorHandler(),
        _Redirects(allow_http), urllib.request.HTTPErrorProcessor(), urllib.request.HTTPSHandler(context=ssl_context())]
    if allow_http:
        defaults.append(urllib.request.HTTPHandler())
    kinds = (urllib.request.ProxyHandler, urllib.request.UnknownHandler, urllib.request.HTTPDefaultErrorHandler,
             urllib.request.HTTPRedirectHandler, urllib.request.HTTPErrorProcessor, urllib.request.HTTPSHandler,
             urllib.request.HTTPHandler)
    director = urllib.request.OpenerDirector()
    director.addheaders = [("User-agent", USER_AGENT)]   # only for a request that has none
    for default in defaults:
        kind = next(k for k in kinds if isinstance(default, k))
        if not any(isinstance(h, kind) for h in handlers):
            director.add_handler(default)
    for h in handlers:
        director.add_handler(h)
    return director


def _look_up(host: str, port: int, seconds: float) -> list:
    """socket.getaddrinfo, given up on after `seconds`. Nothing can interrupt the system's own lookup, so it gets a thread,
    which is left to end by itself when it takes too long."""
    answer: concurrent.futures.Future = concurrent.futures.Future()

    def look_up() -> None:
        try:
            answer.set_result(socket.getaddrinfo(host, port, type=socket.SOCK_STREAM))
        except Exception as e:
            answer.set_exception(e)
    threading.Thread(target=look_up, name="dns-lookup", daemon=True).start()
    return answer.result(seconds)


class _DeadlineReader(io.RawIOBase):
    """A socket's incoming bytes, each wait for them cut to the time that is left."""
    def __init__(self, sock, raw, wait):
        super().__init__()
        self._sock, self._raw, self._wait = sock, raw, wait

    def readable(self) -> bool:
        return True

    def readinto(self, buffer):
        self._sock.settimeout(self._wait())
        return self._raw.readinto(buffer)

    def close(self) -> None:
        self._raw.close()
        super().close()


class _DeadlineHTTPConnection(http.client.HTTPConnection):
    """A connection whose whole request (looking the name up, connecting, a proxy's tunnel, the TLS handshake, sending it,
    the answer's headers and its body) ends at `deadline`, a time.monotonic(). A timeout alone starts again at every wait, so
    a server that sends a byte now and then could hold a request for hours."""
    def __init__(self, *args, deadline: float, **kwargs):
        super().__init__(*args, **kwargs)
        self._deadline = deadline
        self._create_connection = self._open_socket   # http.client's own place for another way to connect

    def _wait(self) -> float:
        left = self._deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("the time for this request ran out")
        return left if self.timeout is None else min(self.timeout, left)

    def _open_socket(self, address, *_) -> socket.socket:
        host, port = address
        failure = OSError("the name has no address")
        for family, kind, proto, _name, where in _look_up(host, port, self._wait()):
            sock = socket.socket(family, kind, proto)
            try:
                sock.settimeout(self._wait())
                sock.connect(where)
                sock.settimeout(self._wait())   # for the handshake, which counts it as a whole
                return sock
            except OSError as e:
                sock.close()
                failure = e
        raise failure

    def _tunnel(self) -> None:
        super()._tunnel()   # type: ignore[misc]  # http.client internal
        self.sock.settimeout(self._wait())   # for the handshake with the server behind the proxy

    def send(self, data) -> None:
        if self.sock is None:
            self.connect()
        self.sock.settimeout(self._wait())
        super().send(data)

    def response_class(self, sock, *args, **kwargs) -> http.client.HTTPResponse:   # type: ignore[override]
        response = http.client.HTTPResponse(sock, *args, **kwargs)
        response.fp = io.BufferedReader(_DeadlineReader(sock, response.fp.detach(), self._wait))
        return response


class _DeadlineHTTPSConnection(_DeadlineHTTPConnection, http.client.HTTPSConnection):
    """The same with TLS: http.client's own connect() makes the handshake."""


class _DeadlineHTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, deadline: float):
        super().__init__()
        self._connection = functools.partial(_DeadlineHTTPConnection, deadline=deadline)

    def http_open(self, req):
        return self.do_open(self._connection, req)


class _DeadlineHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, deadline: float):
        super().__init__(context=ssl_context())
        self._connection = functools.partial(_DeadlineHTTPSConnection, deadline=deadline)

    def https_open(self, req):
        return self.do_open(self._connection, req, context=self._context)   # type: ignore[attr-defined]  # urllib internal


def urlopen(req: urllib.request.Request | str, timeout: float, *, allow_http: bool = False,
            handlers: tuple[urllib.request.BaseHandler, ...] = (), deadline: float | None = None):
    """urllib.request.urlopen for every outbound request: the address is checked first (https, or http when
    allow_http), then opened with opener(*handlers). Raises urllib.error.URLError for any other scheme, before
    anything is sent. `timeout` is for each wait on the connection; with a `deadline` (a time.monotonic()) everything up to
    the last byte read from the answer has to be done by then, or it raises a TimeoutError (or a URLError holding one)."""
    check_scheme(req.full_url if isinstance(req, urllib.request.Request) else req, allow_http)
    if deadline is not None:
        handlers = (*handlers, _DeadlineHTTPSHandler(deadline), *((_DeadlineHTTPHandler(deadline),) if allow_http else ()))
    return opener(*handlers, allow_http=allow_http).open(req, timeout=timeout)
