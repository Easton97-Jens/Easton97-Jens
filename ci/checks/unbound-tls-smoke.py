#!/usr/bin/env python3
"""Verify an installed Unbound answers a local DNS query over authenticated TLS."""

import argparse
from pathlib import Path
import socket
import ssl
import stat
import struct
import subprocess
import sys
import tempfile
import time


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def provider_binaries(provider):
    if provider == "openssl":
        bindir = REPOSITORY_ROOT / ".work/custom-unbound/openssl/install/unbound/sbin"
    elif provider == "aws-lc":
        bindir = REPOSITORY_ROOT / ".work/custom-unbound/aws-lc/install/unbound/sbin"
    elif provider == "boringssl":
        bindir = REPOSITORY_ROOT / ".work/custom-unbound/boringssl/install/unbound/sbin"
    else:
        raise ValueError("unsupported TLS provider")
    binaries = (bindir / "unbound", bindir / "unbound-checkconf")
    for binary in binaries:
        current = REPOSITORY_ROOT
        for component in binary.relative_to(REPOSITORY_ROOT).parts:
            current = current / component
            if current.is_symlink():
                raise ValueError("TLS test executable paths must not contain symbolic links")
        resolved = binary.resolve(strict=True)
        if not resolved.is_relative_to(REPOSITORY_ROOT) or not stat.S_ISREG(binary.lstat().st_mode):
            raise ValueError("TLS test executables must be regular files inside the repository")
    return binaries


def receive(stream, size):
    data = bytearray()
    while len(data) < size:
        part = stream.recv(size - len(data))
        if not part:
            raise RuntimeError("DNS-over-TLS connection closed before the response completed")
        data.extend(part)
    return bytes(data)


def skip_name(packet, offset):
    while offset < len(packet):
        length = packet[offset]
        offset += 1
        if length == 0:
            return offset
        if length & 0xC0 == 0xC0 and offset < len(packet):
            return offset + 1
        if length > 63 or offset + length >= len(packet):
            break
        offset += length
    raise RuntimeError("Malformed DNS response name")


def check_answer(packet):
    ident, flags, questions, answers, _, _ = struct.unpack_from("!6H", packet)
    if ident != 0x5453 or flags & 0x800F != 0x8000 or flags & 0x0200 or questions != 1:
        raise RuntimeError("Unexpected DNS response header")
    offset = skip_name(packet, 12) + 4
    for _ in range(answers):
        offset = skip_name(packet, offset)
        kind, cls, _, size = struct.unpack_from("!HHIH", packet, offset)
        offset += 10
        if offset + size > len(packet):
            raise RuntimeError("Truncated DNS response record")
        if kind == 1 and cls == 1 and packet[offset:offset + size] == b"\xc0\x00\x02\x7b":
            return
        offset += size
    raise RuntimeError("DNS response did not contain the expected address 192.0.2.123")


def run(binary, checkconf):
    with tempfile.TemporaryDirectory(prefix="unbound-tls-smoke-") as directory:
        work = Path(directory)
        cert, key, conf = (work / name for name in ("server.pem", "server.key", "unbound.conf"))
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-sha256", "-days", "1", "-subj", "/CN=localhost", "-addext",
                        "subjectAltName=DNS:localhost", "-keyout", str(key), "-out", str(cert)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30)
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        conf.write_text(f'''server:
    interface: 127.0.0.1@{port}
    tls-port: {port}
    tls-service-key: "{key.as_posix()}"
    tls-service-pem: "{cert.as_posix()}"
    chroot: ""
    username: ""
    directory: "{work.as_posix()}"
    pidfile: ""
    use-syslog: no
    do-daemonize: no
    do-ip6: no
    do-udp: no
    do-tcp: yes
    module-config: "iterator"
    access-control: 127.0.0.0/8 allow
    local-zone: "." static
    local-data: "tls-smoke.invalid. 60 IN A 192.0.2.123"
''', encoding="utf-8")
        subprocess.run([str(checkconf), str(conf)], check=True, timeout=15,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        context = ssl.create_default_context(cafile=str(cert))
        query = struct.pack("!6H", 0x5453, 0x0100, 1, 0, 0, 0)
        query += b"\x09tls-smoke\x07invalid\x00" + struct.pack("!HH", 1, 1)
        with tempfile.TemporaryFile() as log:
            process = subprocess.Popen([str(binary), "-d", "-c", str(conf)],
                                       stdout=log, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 30
                while True:
                    if process.poll() is not None:
                        raise RuntimeError(f"Unbound exited early with status {process.returncode}")
                    try:
                        connection = socket.create_connection(("127.0.0.1", port), timeout=3)
                        break
                    except (ConnectionRefusedError, TimeoutError):
                        if time.monotonic() >= deadline:
                            raise RuntimeError("Unbound did not accept TLS connections within 30 seconds")
                        time.sleep(0.1)
                with connection, context.wrap_socket(connection, server_hostname="localhost") as stream:
                    stream.sendall(struct.pack("!H", len(query)) + query)
                    size = struct.unpack("!H", receive(stream, 2))[0]
                    check_answer(receive(stream, size))
                print(f"TLS smoke passed: {binary.name}, verified localhost, DNS A 192.0.2.123")
            except Exception:
                log.seek(max(0, log.tell() - 4096))
                print(log.read().decode("utf-8", errors="replace"), file=sys.stderr)
                raise
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True, choices=("openssl", "aws-lc", "boringssl"))
    args = parser.parse_args()
    try:
        binary, checkconf = provider_binaries(args.provider)
        run(binary, checkconf)
    except (OSError, RuntimeError, ValueError, struct.error, subprocess.SubprocessError) as exc:
        print(f"TLS smoke failed: {exc}", file=sys.stderr)
        if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
            print(exc.stderr.decode("utf-8", errors="replace")[-4096:], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
