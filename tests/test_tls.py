"""runway/tls.py: every outbound request is to a web address, and checks certificates the same way, with one shared
context; one given a deadline is over by then."""
import contextlib
import io
import os
import socket
import socketserver
import ssl
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from runway.providers import carta, finnhub, prices, simplefin
from runway.domain import merchants
from runway import oidc, tls
from tests.fakes import certs
from tests.shared import scratch_dir


class TlsTests(unittest.TestCase):
    def test_one_context_that_checks_certificates(self):
        ctx = tls.ssl_context()
        self.assertIs(tls.ssl_context(), ctx)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    def test_only_web_addresses_are_opened_before_anything_is_sent(self):
        opened = mock.Mock(side_effect=AssertionError("nothing may be opened"))
        refused = ["file:///etc/passwd", "ftp://example.com/x", "data:text/plain,hi", "http://example.com/", "gopher://x/",
                   "/etc/passwd"]
        with mock.patch.object(urllib.request.OpenerDirector, "open", opened), \
                mock.patch("socket.create_connection", opened), mock.patch("socket.getaddrinfo", opened):
            for url in refused:
                for req in (url, urllib.request.Request(url) if ":" in url else url):
                    with self.subTest(url=url), self.assertRaises(urllib.error.URLError):
                        tls.urlopen(req, timeout=1)
            for url in ("file:///etc/passwd", "ftp://example.com/x", "data:text/plain,hi"):
                with self.subTest(url=url, allow_http=True), self.assertRaises(urllib.error.URLError):
                    tls.urlopen(url, timeout=1, allow_http=True)
        opened.assert_not_called()

    def test_its_opener_has_no_handler_for_other_schemes(self):
        for allow_http in (False, True):
            o = tls.opener(allow_http=allow_http)
            kinds = {type(h) for h in o.handlers}
            for absent in (urllib.request.FileHandler, urllib.request.FTPHandler, urllib.request.DataHandler):
                self.assertNotIn(absent, kinds)
            self.assertEqual(urllib.request.HTTPHandler in kinds, allow_http)
            https = next(h for h in o.handlers if isinstance(h, urllib.request.HTTPSHandler))
            self.assertIs(https._context, tls.ssl_context())
            with self.assertRaises(urllib.error.URLError):
                next(h for h in o.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)).redirect_request(
                    urllib.request.Request("https://example.com/"), None, 302, "Found", {}, "ftp://example.com/x")
        o = tls.opener(merchants._NoRedirects())
        self.assertEqual([type(h) for h in o.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)], [merchants._NoRedirects])
        with self.assertRaises(urllib.error.URLError):
            o.open("file:///etc/passwd", timeout=1)

    def test_https_is_opened_with_the_shared_context(self):
        seen = []

        def open_(self, req, timeout=None):
            seen.append((req.full_url if isinstance(req, urllib.request.Request) else req,
                         next(h for h in self.handlers if isinstance(h, urllib.request.HTTPSHandler))._context))
            return io.BytesIO(b"{}")
        with mock.patch.object(urllib.request.OpenerDirector, "open", open_):
            carta._post_form("https://carta.invalid/token", {}, "id", "secret", "connect again from Settings")
            oidc._get_json("https://idp.invalid/.well-known/openid-configuration")
            oidc._get_json("http://idp.lan/.well-known/openid-configuration")
            tls.urlopen("https://example.com/", timeout=1)
        self.assertEqual([u for u, _ in seen], ["https://carta.invalid/token", "https://idp.invalid/.well-known/openid-configuration",
                                                "http://idp.lan/.well-known/openid-configuration", "https://example.com/"])
        self.assertTrue(all(ctx is tls.ssl_context() for _, ctx in seen))

    def test_every_request_says_it_is_runway(self):
        """Some services refuse urllib's own name: Carta's sign-in answers Python-urllib with a 403 (Cloudflare's error
        1010). The Carta requests set no User-Agent, so they get Runway's; one a request sets itself stays."""
        got = []

        class Service(BaseHTTPRequestHandler):
            def do_POST(self):
                got.append(self.headers.get("User-Agent"))
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"access_token": "made-up"}')

            def log_message(self, *args):
                pass
        server = HTTPServer(("127.0.0.1", 0), Service)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/token"
        carta._post_form(url, {"code": "made-up"}, "id", "secret", "connect again from Settings",
                         opener=lambda req: tls.urlopen(req, timeout=5, allow_http=True))
        tls.urlopen(urllib.request.Request(url, data=b"", headers={"User-Agent": "Mine/1"}), timeout=5, allow_http=True).close()
        self.assertEqual(got, [tls.USER_AGENT, "Mine/1"])
        self.assertTrue(tls.USER_AGENT.startswith("Runway/"))

    def test_http_only_where_you_set_the_address(self):
        """Prices (like Plaid and Realie) take http only from their RUNWAY_*_URL override, a server standing in for the
        service; their own addresses are https."""
        got = []
        reply = lambda: io.BytesIO(b'{"chart": {"result": null}}')
        with mock.patch.object(tls, "urlopen", lambda req, timeout, allow_http=False: got.append(allow_http) or reply()):
            with mock.patch.dict("os.environ", {"RUNWAY_PRICES_URL": "http://127.0.0.1:1/chart"}):
                prices._quote("TLSA")
            with mock.patch.dict("os.environ"):
                os.environ.pop("RUNWAY_PRICES_URL", None)
                prices._quote("TLSB")
        self.assertEqual(got, [True, False])

    def test_simplefin_refuses_other_schemes_before_connecting(self):
        for url in ("file:///etc/passwd", "ftp://example.com/x"):
            with self.subTest(url=url), self.assertRaises(urllib.error.URLError):
                simplefin._open(urllib.request.Request(url), timeout=1)
        with self.assertRaises(simplefin.SimpleFinError):
            simplefin._open(urllib.request.Request("http://example.com/"), timeout=1)

    def test_finnhubs_stream_uses_it(self):
        ws = mock.Mock()
        with mock.patch.dict(sys.modules, {"websocket": ws}):
            finnhub._connect("k")
        self.assertIs(ws.create_connection.call_args.kwargs["sslopt"]["context"], tls.ssl_context())


class Scripted(socketserver.ThreadingTCPServer):
    """A server that reads a request's headers (unless `reads` is False) and then sends `parts`: (bytes, seconds between
    each of them, or 0 for all at once), or (b"", seconds) for a pause."""
    daemon_threads = True

    def __init__(self, case, parts, reads=True):
        super().__init__(("127.0.0.1", 0), self.answer)
        self.parts, self.reads = parts, reads
        self.seen = []
        self.over = threading.Event()   # so that no handler outlives its test
        self.port = self.server_address[1]
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        for undo in (self.server_close, self.shutdown, self.over.set):
            case.addCleanup(undo)

    def answer(self, connection, _address, _server):
        self.seen.append(b"")
        with contextlib.suppress(OSError):   # the client hung up, as it should
            while self.reads and b"\r\n\r\n" not in self.seen[-1]:
                got = connection.recv(4096)
                if not got:
                    return
                self.seen[-1] += got
            for data, pause in self.parts:
                for piece in [data[i:i + 1] for i in range(len(data))] if data and pause else [data]:
                    connection.sendall(piece)
                    if self.over.wait(pause):
                        return


class Tunnel(socketserver.ThreadingTCPServer):
    """A proxy that opens the tunnel a CONNECT asks for, after `delay` seconds, and passes on the bytes both ways."""
    daemon_threads = True

    def __init__(self, case, delay=0.0):
        super().__init__(("127.0.0.1", 0), self.relay)
        self.delay = delay
        self.asked = []
        self.passed_on = b""
        self.address = f"http://127.0.0.1:{self.server_address[1]}"
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        case.addCleanup(self.server_close)
        case.addCleanup(self.shutdown)

    def relay(self, client, _address, _server):
        asked = b""
        while b"\r\n\r\n" not in asked:
            asked += client.recv(4096)
        self.asked.append(asked.split(b"\r\n")[0].decode())
        time.sleep(self.delay)
        client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", int(asked.split()[1].rpartition(b":")[2]))) as server:
            def back():
                with contextlib.suppress(OSError):
                    while got := server.recv(4096):
                        client.sendall(got)
            threading.Thread(target=back, daemon=True).start()
            while got := client.recv(4096):
                self.passed_on += got
                server.sendall(got)


ANSWER = b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello"
CHUNKED = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
NO_PROXY = urllib.request.ProxyHandler({})


class DeadlineTests(unittest.TestCase):
    """urlopen(deadline=...): over by then wherever the other side is slow, though every single wait is short."""

    def setUp(self):
        kept = {name: value for name, value in os.environ.items() if name.lower() != "no_proxy"}   # it exempts localhost here
        env = mock.patch.dict(os.environ, kept, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def open(self, url, seconds, timeout=10, proxy=NO_PROXY):
        return tls.urlopen(url, timeout, allow_http=url.startswith("http://"), handlers=(proxy,), deadline=time.monotonic() + seconds)

    def cut_off(self, url, seconds=0.5, **options):
        began = time.monotonic()
        with self.assertRaises(OSError) as failed:   # TimeoutError and URLError are both
            with self.open(url, seconds, **options) as r:
                r.read()
        self.assertIsInstance(getattr(failed.exception, "reason", failed.exception), TimeoutError)
        self.assertLess(time.monotonic() - began, seconds + 1.5)

    def test_an_answer_that_is_too_slow_anywhere_is_cut_off(self):
        slow_headers = b"HTTP/1.1 200 OK\r\nX-Pad: " + b"y" * 150 + b"\r\nContent-Length: 0\r\n\r\n"
        for name, parts in (("nothing", [(b"", 5)]), ("headers trickle", [(slow_headers, 0.03)]),
                            ("headers stop", [(b"HTTP/1.1 200 OK\r\nX", 0), (b"", 5)]),
                            ("body trickles", [(b"HTTP/1.1 200 OK\r\nContent-Length: 200\r\n\r\n", 0), (b"z" * 200, 0.03)]),
                            ("body without a length trickles", [(b"HTTP/1.1 200 OK\r\n\r\n", 0), (b"z" * 200, 0.03)]),
                            ("chunk sizes trickle", [(CHUNKED, 0), (b"2;" + b"x" * 150 + b"\r\nok\r\n0\r\n\r\n", 0.03)])):
            with self.subTest(name):
                self.cut_off(f"http://127.0.0.1:{Scripted(self, parts).port}/")

    def test_an_answer_in_time_is_read_whole(self):
        for head, body in ((b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\n", b"hello"), (CHUNKED, b"5\r\nhello\r\n0\r\n\r\n")):
            server = Scripted(self, [(head, 0), (b"", 0.2), (body, 0)])
            with self.subTest(head=head), self.open(f"http://127.0.0.1:{server.port}/", 5) as r:
                self.assertEqual((r.status, r.read()), (200, b"hello"))

    def test_an_error_answers_body_is_held_to_it_too(self):
        server = Scripted(self, [(b"HTTP/1.1 500 Oh\r\nContent-Length: 200\r\n\r\n", 0), (b"z" * 200, 0.03)])
        began = time.monotonic()
        with self.assertRaises(urllib.error.HTTPError) as failed:
            self.open(f"http://127.0.0.1:{server.port}/", 0.5)
        with failed.exception as answer, self.assertRaises(TimeoutError):
            answer.read()
        self.assertLess(time.monotonic() - began, 2)

    def test_the_timeout_still_holds_for_each_wait(self):
        server = Scripted(self, [(b"HTTP/1.1 200 OK\r\n", 0), (b"", 5)])
        began = time.monotonic()
        with self.assertRaises(TimeoutError):
            self.open(f"http://127.0.0.1:{server.port}/", 60, timeout=0.3)
        self.assertLess(time.monotonic() - began, 2)

    def test_a_deadline_already_past_opens_nothing(self):
        server = Scripted(self, [(ANSWER, 0)])
        with mock.patch.object(socket, "getaddrinfo", side_effect=AssertionError("nothing may be looked up")):
            self.cut_off(f"http://127.0.0.1:{server.port}/", seconds=-1)
        self.assertEqual(server.seen, [])

    def test_a_handshake_that_never_ends_is_cut_off(self):
        for name, parts in (("silent", [(b"", 5)]), ("trickles", [(b"\x16\x03\x03\x40\x00" + b"\x02" * 300, 0.03)])):
            with self.subTest(name):
                self.cut_off(f"https://127.0.0.1:{Scripted(self, parts, reads=False).port}/")

    def test_a_name_that_never_resolves_is_given_up_on(self):
        release = threading.Event()
        self.addCleanup(release.set)
        with mock.patch.object(socket, "getaddrinfo", lambda *a, **k: release.wait(20)):
            self.cut_off("http://slow-resolver.invalid/")

    def test_a_name_that_is_not_there_says_so(self):
        gone = socket.gaierror(socket.EAI_NONAME, "no such host")
        for found, expected in (({"side_effect": gone}, socket.gaierror), ({"return_value": []}, OSError)):
            with mock.patch.object(socket, "getaddrinfo", **found), self.subTest(expected), self.assertRaises(urllib.error.URLError) as failed:
                self.open("http://gone.invalid/", 5)
            self.assertIsInstance(failed.exception.reason, expected)

    def resolving_to(self, *ports):
        return mock.patch.object(socket, "getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", p)) for p in ports])

    def test_addresses_that_never_answer_share_the_one_deadline(self):
        class Unanswered(socket.socket):
            def connect(self, _address):
                time.sleep(self.gettimeout())
                raise TimeoutError("timed out")
        with self.resolving_to(*range(1, 7)), mock.patch.object(socket, "socket", Unanswered):
            self.cut_off("http://many-addresses.invalid/")

    def test_an_address_that_refuses_is_followed_by_the_next(self):
        with socket.create_server(("127.0.0.1", 0)) as taken:
            closed = taken.getsockname()[1]
        with self.resolving_to(closed, Scripted(self, [(ANSWER, 0)]).port), self.open("http://two-addresses.invalid/", 5) as r:
            self.assertEqual(r.read(), b"hello")
        with self.resolving_to(closed), self.assertRaises(urllib.error.URLError) as failed:
            self.open("http://one-address.invalid/", 5)
        self.assertIsInstance(failed.exception.reason, ConnectionRefusedError)

    def test_a_request_without_one_goes_as_it_always_did(self):
        kinds = []

        def open_(self, req, timeout=None):
            kinds.append({type(h) for h in self.handlers if isinstance(h, (urllib.request.HTTPHandler, urllib.request.HTTPSHandler))})
        with mock.patch.object(urllib.request.OpenerDirector, "open", open_):
            tls.urlopen("https://example.com/", 1, allow_http=True)
            tls.urlopen("https://example.com/", 1, allow_http=True, deadline=time.monotonic() + 1)
            tls.urlopen("https://example.com/", 1, deadline=time.monotonic() + 1)
        self.assertEqual(kinds, [{urllib.request.HTTPHandler, urllib.request.HTTPSHandler}, {tls._DeadlineHTTPHandler, tls._DeadlineHTTPSHandler},
                                 {tls._DeadlineHTTPSHandler}])

    def secure(self):
        """An https server for `localhost`, and tls.py trusting its authority alone."""
        made = certs.make(scratch_dir(self), "localhost")
        server = Scripted(self, [(ANSWER, 0)])
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(made.cert, made.key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        return server, mock.patch.object(tls, "ssl_context", return_value=certs.trusting(made.ca))

    def test_https_is_checked_directly_and_through_a_proxy(self):
        server, trusted = self.secure()
        proxy = Tunnel(self)
        through = urllib.request.ProxyHandler({"https": proxy.address})
        url = f"https://localhost:{server.port}/canary-path"
        for handler in (NO_PROXY, through):
            with self.subTest(proxy=handler.proxies):
                with trusted, self.open(url, 5, proxy=handler) as r:
                    self.assertEqual(r.read(), b"hello")
                with self.assertRaises(urllib.error.URLError) as failed:   # an authority nobody trusts
                    self.open(url, 5, proxy=handler)
                self.assertIsInstance(failed.exception.reason, ssl.SSLCertVerificationError)
                with trusted, self.assertRaises(urllib.error.URLError) as failed:   # another name than the certificate's
                    self.open(url.replace("localhost", "127.0.0.1"), 5, proxy=handler)
                self.assertIsInstance(failed.exception.reason, ssl.SSLCertVerificationError)
        self.assertEqual([seen.split(b"\r\n")[0] for seen in server.seen], [b"GET /canary-path HTTP/1.1"] * 2)
        self.assertEqual(proxy.asked, [f"CONNECT localhost:{server.port} HTTP/1.1"] * 2 + [f"CONNECT 127.0.0.1:{server.port} HTTP/1.1"])
        self.assertNotIn(b"canary-path", proxy.passed_on)

    def test_a_proxys_tunnel_is_held_to_it_too(self):
        slow = Scripted(self, [(b"HTTP/1.1 200 Connection established\r\nX-Pad: " + b"y" * 150 + b"\r\n\r\n", 0.03)])
        self.cut_off("https://example.invalid/", proxy=urllib.request.ProxyHandler({"https": f"http://127.0.0.1:{slow.port}"}))
        silent, proxy = Scripted(self, [(b"", 5)], reads=False), Tunnel(self, delay=1.5)   # the handshake gets only what is left
        began = time.monotonic()
        with self.assertRaises(OSError):
            self.open(f"https://localhost:{silent.port}/", 2, proxy=urllib.request.ProxyHandler({"https": proxy.address}))
        self.assertLess(time.monotonic() - began, 3)
        self.assertEqual((len(proxy.asked), len(silent.seen)), (1, 1))
