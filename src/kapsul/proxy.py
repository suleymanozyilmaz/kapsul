#!/usr/bin/env python3
"""Filtering CONNECT proxy: the agent's only route to the network.

The sandbox only lets the agent reach this proxy. The proxy opens CONNECT tunnels to the allowed host:port pairs
(the Evren gateway) and refuses everything else (403 for other targets, 405 for non-CONNECT requests). It resolves
names itself, so the sandbox needs no DNS. TLS stays end to end; the proxy never sees the content.

  python3 proxy.py [--listen HOST:PORT] [--no-parent-watch] ALLOWED_HOST:PORT [...]

It prints "PORT <n>" on its first line once it listens. Standard library only: the same file runs on the host
(macOS backend) and inside the proxy container (Docker/Podman backend).

Hardening:
  - at most MAX_CONNECTIONS concurrent clients; extra clients get 503 at once, open tunnels are unaffected;
  - a tunnel with no traffic in either direction for IDLE_TIMEOUT seconds is closed;
  - request headers must arrive within REQUEST_TIMEOUT seconds;
  - half-close is forwarded (write_eof), so the response direction is not cut short;
  - if KAPSUL_PROXY_DENY_LOG is set, the total number of refused connections and the refused host names (never
    request lines, headers or bodies) are written to that file, at most once per second and on exit.
"""
import argparse
import asyncio
import json
import os
import sys
import time

MAX_CONNECTIONS = 32
IDLE_TIMEOUT = 300.0
REQUEST_TIMEOUT = 10.0
CONNECT_TIMEOUT = 15.0
MAX_TARGETS = 100     # distinct host names kept in the deny log; the rest go to "(other)"
MAX_NAME = 253        # DNS name limit; names are agent-controlled
WRITE_INTERVAL = 1.0

ACTIVE = set()
DENIED = {"total": 0, "targets": {}}
LAST_WRITE = [0.0]


def parse_allowed(items):
    out = set()
    for item in items:
        host, _, port = item.rpartition(":")
        if not host or not port.isdigit():
            raise ValueError(f"expected host:port, got {item!r}")
        out.add((host.strip("[]").lower(), int(port)))
    return out


def _write_deny_log():
    path = os.environ.get("KAPSUL_PROXY_DENY_LOG")
    if not path:
        return
    try:   # the counter must never take the proxy down
        tmp = "%s.%d.tmp" % (path, os.getpid())
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(tmp, flags, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"denied": DENIED["total"], "targets": dict(DENIED["targets"])}, f, sort_keys=True)
        os.replace(tmp, path)
    except OSError:
        pass


def deny(host):
    host = (host or "-").lower()[:MAX_NAME]
    targets = DENIED["targets"]
    DENIED["total"] += 1
    if host in targets or len(targets) < MAX_TARGETS:
        targets[host] = targets.get(host, 0) + 1
    else:
        targets["(other)"] = targets.get("(other)", 0) + 1
    now = time.monotonic()
    if now - LAST_WRITE[0] >= WRITE_INTERVAL:
        LAST_WRITE[0] = now
        _write_deny_log()


def flush_deny_log():
    if DENIED["total"]:
        _write_deny_log()


async def respond(writer, status):
    writer.write(b"HTTP/1.1 " + status + b"\r\nContent-Length: 0\r\n\r\n")
    await writer.drain()


class Activity:
    __slots__ = ("last",)

    def __init__(self):
        self.last = time.monotonic()

    def touch(self):
        self.last = time.monotonic()

    def remaining(self):
        return IDLE_TIMEOUT - (time.monotonic() - self.last)


async def pipe(reader, writer, activity):
    """Copies one direction. True: source finished writing (FIN forwarded). False: error or idle timeout."""
    try:
        while True:
            try:
                data = await asyncio.wait_for(reader.read(65536), max(0.05, min(1.0, activity.remaining())))
            except asyncio.TimeoutError:
                if activity.remaining() <= 0:
                    return False
                continue
            if not data:
                break
            activity.touch()
            writer.write(data)
            await asyncio.wait_for(writer.drain(), max(0.05, activity.remaining()))
    except (asyncio.TimeoutError, ConnectionError, OSError):
        return False
    try:
        if writer.can_write_eof():
            writer.write_eof()
    except (OSError, RuntimeError):
        pass
    return True


async def tunnel(reader, writer, up_r, up_w):
    activity = Activity()
    tasks = [asyncio.ensure_future(pipe(reader, up_w, activity)),
             asyncio.ensure_future(pipe(up_r, writer, activity))]
    try:
        pending = set(tasks)
        while pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            failed = False
            for t in done:
                try:
                    failed = failed or t.result() is False
                except BaseException:
                    failed = True
            if failed:
                break
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        try:
            up_w.close()
        except OSError:
            pass


def make_handler(allowed):
    async def handle(reader, writer):
        if len(ACTIVE) >= MAX_CONNECTIONS:
            deny(None)
            try:
                await respond(writer, b"503 Service Unavailable")
            except (ConnectionError, OSError):
                pass
            writer.close()
            return
        ACTIVE.add(writer)
        decided = False
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), REQUEST_TIMEOUT)
            decided = True
            parts = head.split(b"\r\n", 1)[0].decode("latin-1").split()
            if len(parts) < 2 or parts[0].upper() != "CONNECT":
                deny(None)
                await respond(writer, b"405 Method Not Allowed")
                return
            host, _, port = parts[1].rpartition(":")
            name = host.strip("[]").lower()
            if not port.isdigit() or (name, int(port)) not in allowed:
                deny(name)
                await respond(writer, b"403 Forbidden")
                return
            try:
                up_r, up_w = await asyncio.wait_for(asyncio.open_connection(name, int(port)), CONNECT_TIMEOUT)
            except (OSError, asyncio.TimeoutError):
                await respond(writer, b"502 Bad Gateway")
                return
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await writer.drain()
            await tunnel(reader, writer, up_r, up_w)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
            if not decided:
                deny(None)
        except (ConnectionError, OSError):
            pass
        finally:
            ACTIVE.discard(writer)
            try:
                writer.close()
            except OSError:
                pass

    return handle


async def start(allowed, host="127.0.0.1", port=0):
    return await asyncio.start_server(make_handler(allowed), host, port)


async def _watch_parent(ppid):
    while os.getppid() == ppid:
        await asyncio.sleep(1)
    flush_deny_log()
    os._exit(0)


async def _main(args):
    host, _, port = args.listen.rpartition(":")
    server = await start(parse_allowed(args.allowed), host or "127.0.0.1", int(port or 0))
    print("PORT %d" % server.sockets[0].getsockname()[1], flush=True)
    if args.parent_watch and sys.platform != "win32":
        asyncio.ensure_future(_watch_parent(os.getppid()))
    try:
        async with server:
            await server.serve_forever()
    finally:
        flush_deny_log()


def main(argv=None):
    ap = argparse.ArgumentParser(description="kapsul filtering CONNECT proxy")
    ap.add_argument("--listen", default="127.0.0.1:0", help="address to listen on (default 127.0.0.1:0)")
    ap.add_argument("--no-parent-watch", dest="parent_watch", action="store_false",
                    help="do not exit when the parent process dies (inside a container)")
    ap.add_argument("allowed", nargs="+", help="allowed host:port")
    args = ap.parse_args(argv)
    try:
        asyncio.run(_main(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
