"""The filtering CONNECT proxy, end to end on loopback (no external network)."""
import asyncio
import json
import os
import tempfile
import unittest

from kapsul import proxy


async def echo_server():
    async def handle(r, w):
        while data := await r.read(1024):
            w.write(data.upper())
            await w.drain()
        w.close()
    return await asyncio.start_server(handle, "127.0.0.1", 0)


async def request(port, payload: bytes):
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(payload)
    await w.drain()
    head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 5)
    return r, w, head.split(b"\r\n", 1)[0].decode()


class ProxyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        proxy.ACTIVE.clear()
        proxy.DENIED.update({"total": 0, "targets": {}})
        self.echo = await echo_server()
        self.echo_port = self.echo.sockets[0].getsockname()[1]
        self.srv = await proxy.start(proxy.parse_allowed([f"127.0.0.1:{self.echo_port}"]))
        self.port = self.srv.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.srv.close()
        self.echo.close()

    async def test_allowed_target_is_tunnelled(self):
        r, w, status = await request(self.port, f"CONNECT 127.0.0.1:{self.echo_port} HTTP/1.1\r\n\r\n".encode())
        self.assertIn("200", status)
        w.write(b"ping")
        await w.drain()
        self.assertEqual(await asyncio.wait_for(r.read(4), 5), b"PING")
        w.close()

    async def test_other_target_forbidden(self):
        _, w, status = await request(self.port, b"CONNECT example.org:443 HTTP/1.1\r\n\r\n")
        self.assertIn("403", status)
        w.close()
        _, w, status = await request(self.port, f"CONNECT 127.0.0.1:{self.echo_port + 1} HTTP/1.1\r\n\r\n".encode())
        self.assertIn("403", status)
        w.close()
        self.assertEqual(proxy.DENIED["targets"].get("example.org"), 1)

    async def test_plain_http_refused(self):
        _, w, status = await request(self.port, b"GET http://example.org/ HTTP/1.1\r\nHost: example.org\r\n\r\n")
        self.assertIn("405", status)
        w.close()

    async def test_connection_limit(self):
        old = proxy.MAX_CONNECTIONS
        proxy.MAX_CONNECTIONS = 1
        try:
            r1, w1, _ = await request(self.port, f"CONNECT 127.0.0.1:{self.echo_port} HTTP/1.1\r\n\r\n".encode())
            _, w2, status = await request(self.port, b"CONNECT 127.0.0.1:1 HTTP/1.1\r\n\r\n")
            self.assertIn("503", status)
            w1.write(b"ok")   # the open tunnel keeps working
            await w1.drain()
            self.assertEqual(await asyncio.wait_for(r1.read(2), 5), b"OK")
            w1.close()
            w2.close()
        finally:
            proxy.MAX_CONNECTIONS = old

    async def test_deny_log_has_names_only(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "denied.json")
            os.environ["KAPSUL_PROXY_DENY_LOG"] = path
            try:
                _, w, _ = await request(self.port, b"CONNECT evil.example:443 HTTP/1.1\r\nX-Secret: s3cr3t\r\n\r\n")
                w.close()
                proxy.flush_deny_log()
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            finally:
                del os.environ["KAPSUL_PROXY_DENY_LOG"]
        self.assertEqual(json.loads(text)["targets"], {"evil.example": 1})
        self.assertNotIn("s3cr3t", text)

    def test_parse_allowed(self):
        self.assertEqual(proxy.parse_allowed(["GW.example.org:443", "[::1]:8443"]),
                         {("gw.example.org", 443), ("::1", 8443)})
        with self.assertRaises(ValueError):
            proxy.parse_allowed(["no-port"])


if __name__ == "__main__":
    unittest.main()
