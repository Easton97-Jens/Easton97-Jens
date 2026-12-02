#!/usr/bin/env python3
"""Loopback-only TCP test of NGINX's outgoing native PROXY protocol v2.

Use --self-test for parser regressions without an installed NGINX binary.
The runtime test retains its private configuration, logs and JSON evidence in
CI_DIR (default: WORKDIR/ci), and stops only the process it starts itself.
"""

import argparse
import json
import os
from pathlib import Path
import queue
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time


SIGNATURE = b"\r\n\r\n\x00\r\nQUIT\n"
PAYLOAD = b"native-nginx-proxy-v2\x00\r\n" + bytes(range(256)) * 4
RESPONSE = b"backend-response\x00" + PAYLOAD[::-1]


class ProtocolError(ValueError):
    pass


def parse_proxy_v2(header):
    """Parse one complete IPv4/TCP PROXY-command header, including TLVs."""
    if len(header) < 16 or header[:12] != SIGNATURE:
        raise ProtocolError("Missing or truncated PROXY v2 signature")
    if header[12] != 0x21:
        raise ProtocolError("Expected version 2 and PROXY command (0x21)")
    if header[13] != 0x11:
        raise ProtocolError("Expected IPv4 and TCP/STREAM (0x11)")
    length = struct.unpack("!H", header[14:16])[0]
    if length < 12 or len(header) != 16 + length:
        raise ProtocolError("Invalid PROXY v2 IPv4 address-block length")
    source_port, destination_port = struct.unpack("!HH", header[24:28])
    tlvs = []
    cursor = 28
    while cursor < len(header):
        if len(header) - cursor < 3:
            raise ProtocolError("Truncated PROXY v2 TLV header")
        kind, size = struct.unpack("!BH", header[cursor:cursor + 3])
        cursor += 3
        if cursor + size > len(header):
            raise ProtocolError("Truncated PROXY v2 TLV value")
        tlvs.append({"type": kind, "length": size})
        cursor += size
    return {
        "version": 2,
        "command": "PROXY",
        "family": "IPv4",
        "transport": "TCP",
        "source": [socket.inet_ntop(socket.AF_INET, header[16:20]), source_port],
        "destination": [socket.inet_ntop(socket.AF_INET, header[20:24]), destination_port],
        "header_bytes": len(header),
        "tlvs": tlvs,
    }


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("Loopback PROXY v2 test deadline expired")
    return seconds


def recv_exact(connection, size, deadline, stop=None):
    received = bytearray()
    while len(received) < size:
        if stop is not None and stop.is_set():
            raise InterruptedError("Backend stopped")
        connection.settimeout(min(0.25, remaining(deadline)))
        try:
            block = connection.recv(size - len(received))
        except socket.timeout:
            continue
        if not block:
            raise ProtocolError(f"Unexpected EOF after {len(received)} of {size} bytes")
        received.extend(block)
    return bytes(received)


def backend_worker(listener, results, stop, deadline):
    try:
        while not stop.is_set():
            listener.settimeout(min(0.25, remaining(deadline)))
            try:
                connection, _ = listener.accept()
                break
            except socket.timeout:
                continue
        else:
            raise InterruptedError("Backend stopped before connection")
        with connection:
            fixed = recv_exact(connection, 16, deadline, stop)
            if fixed[:12] != SIGNATURE:
                raise ProtocolError("Backend did not receive PROXY v2 magic")
            size = struct.unpack("!H", fixed[14:16])[0]
            header = fixed + recv_exact(connection, size, deadline, stop)
            parsed = parse_proxy_v2(header)
            payload = recv_exact(connection, len(PAYLOAD), deadline, stop)
            if payload != PAYLOAD:
                raise ProtocolError("Client payload changed between frontend and backend")
            connection.settimeout(remaining(deadline))
            connection.sendall(RESPONSE)
        results.put((True, {**parsed, "header_hex": header.hex(),
                           "payload_bytes": len(payload), "response_bytes": len(RESPONSE)}))
    except Exception as error:
        results.put((False, f"{type(error).__name__}: {error}"))


def connect_frontend(address, process, deadline):
    # The successful connection is the test itself. No readiness probe consumes
    # the backend's single expected connection or sends a misleading header.
    while True:
        if process.poll() is not None:
            raise RuntimeError(f"NGINX exited before accepting a connection: {process.returncode}")
        connection = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        connection.settimeout(min(0.25, remaining(deadline)))
        try:
            connection.connect(address)
            return connection
        except ConnectionRefusedError:
            connection.close()
            time.sleep(min(0.05, remaining(deadline)))
        except Exception:
            connection.close()
            raise


def stop_owned_process(process):
    if process is None or process.poll() is not None:
        return
    # Popen tracks this exact child; never use nginx -s, a PID file, or pkill.
    for sig, timeout in ((signal.SIGQUIT, 3), (signal.SIGTERM, 2), (signal.SIGKILL, 2)):
        if process.poll() is not None:
            return
        process.send_signal(sig)
        try:
            process.wait(timeout=timeout)
            return
        except subprocess.TimeoutExpired:
            continue
    raise RuntimeError("Owned NGINX process did not exit after SIGKILL")


def verified_backend_result(results, deadline, original_client, original_destination, frontend):
    success, result = results.get(timeout=min(1, remaining(deadline)))
    if not success:
        raise ProtocolError(result)
    if result["source"] != original_client:
        raise ProtocolError(f"Wrong original-client tuple: {result['source']} != {original_client}")
    if result["destination"] != original_destination or original_destination != list(frontend):
        raise ProtocolError("PROXY v2 destination is not the NGINX frontend address and port")
    return result


def run_test(binary, runtime):
    process = None
    worker = None
    stop = threading.Event()
    results = queue.Queue()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener, \
            socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        reservation.bind(("127.0.0.1", 0))
        backend = listener.getsockname()
        frontend = reservation.getsockname()
        config = runtime / "nginx.conf"
        config.write_text(f"""daemon off;
master_process off;
pid nginx.pid;
error_log error.log notice;
events {{ worker_connections 32; }}
stream {{
    server {{
        listen {frontend[0]}:{frontend[1]};
        proxy_pass {backend[0]}:{backend[1]};
        proxy_protocol v2;
        proxy_connect_timeout 3s;
        proxy_timeout 10s;
    }}
}}
""")
        # Bootstrap logging precedes error_log in the temporary configuration.
        args = [str(binary), "-e", "stderr", "-p", str(runtime) + "/", "-c", str(config)]
        with (runtime / "config-test.log").open("w") as output:
            check = subprocess.run([*args, "-t"], stdout=output,
                                   stderr=subprocess.STDOUT, timeout=10)
        if check.returncode:
            raise RuntimeError(f"NGINX configuration test failed: exit {check.returncode}")
        try:
            deadline = time.monotonic() + 20
            worker = threading.Thread(target=backend_worker,
                                      args=(listener, results, stop, deadline), daemon=True)
            worker.start()
            # Retain the chosen port until immediately before NGINX binds it.
            reservation.close()
            with (runtime / "process.log").open("w") as output:
                process = subprocess.Popen(args, stdout=output, stderr=subprocess.STDOUT,
                                           start_new_session=True)
            with connect_frontend(frontend, process, time.monotonic() + 10) as client:
                original_client = list(client.getsockname())
                original_destination = list(client.getpeername())
                client.settimeout(remaining(deadline))
                client.sendall(PAYLOAD)
                response = recv_exact(client, len(RESPONSE), deadline)
                if response != RESPONSE:
                    raise ProtocolError("Backend response changed on its return path")
                client.settimeout(remaining(deadline))
                if client.recv(1):
                    raise ProtocolError("Unexpected bytes after backend response")
            result = verified_backend_result(
                results, deadline, original_client, original_destination, frontend,
            )
            return {"status": "passed", "backend": list(backend), **result}
        except Exception as error:
            if not results.empty():
                success, detail = results.get_nowait()
                if not success:
                    raise RuntimeError(f"{error}; backend: {detail}") from error
            raise
        finally:
            stop.set()
            try:
                stop_owned_process(process)
            finally:
                if worker is not None:
                    worker.join(timeout=1)
                    if worker.is_alive():
                        raise RuntimeError("Backend test thread did not stop within its deadline")


def self_test_backend_results(parsed):
    source = ["127.0.0.1", 45678]
    destination = ["127.0.0.1", 18443]
    frontend = tuple(destination)
    results = queue.Queue()
    results.put((True, parsed))
    if verified_backend_result(results, time.monotonic() + 10, source, destination, frontend) != parsed:
        raise AssertionError("Valid backend report was changed")
    invalid = [
        (False, "Backend failed", frontend),
        (True, {**parsed, "source": ["127.0.0.1", 1]}, frontend),
        (True, {**parsed, "destination": ["127.0.0.1", 1]}, frontend),
        (True, parsed, ("127.0.0.1", 1)),
    ]
    for success, report, listener in invalid:
        results.put((success, report))
        try:
            verified_backend_result(results, time.monotonic() + 10, source, destination, listener)
        except ProtocolError:
            continue
        raise AssertionError("Failed backend or incorrect original address tuple was accepted")


def self_test():
    address = socket.inet_pton(socket.AF_INET, "127.0.0.1") * 2 + struct.pack("!HH", 45678, 18443)
    header = SIGNATURE + b"\x21\x11" + struct.pack("!H", len(address)) + address
    parsed = parse_proxy_v2(header)
    if parsed["source"] != ["127.0.0.1", 45678] or parsed["destination"] != ["127.0.0.1", 18443]:
        raise AssertionError("IPv4 addresses or network-order ports parsed incorrectly")
    if parsed["header_bytes"] != 28:
        raise AssertionError("IPv4/TCP PROXY v2 header must have a 28-byte minimum")
    tlv = b"\xee\x00\x04test"
    extended = header[:14] + struct.pack("!H", len(address) + len(tlv)) + address + tlv
    if parse_proxy_v2(extended)["tlvs"] != [{"type": 238, "length": 4}]:
        raise AssertionError("Optional TLV not parsed correctly")
    invalid = [header[:15], b"X" + header[1:], header[:12] + b"\x20" + header[13:],
               header[:13] + b"\x21" + header[14:], header[:-1], header + b"X",
               header[:14] + b"\x00\x0b" + address[:11],
               header[:14] + b"\x00\x0d" + address + b"\xee",
               header[:14] + b"\x00\x0f" + address + b"\xee\x00\x04"]
    for item in invalid:
        try:
            parse_proxy_v2(item)
        except ProtocolError:
            continue
        raise AssertionError("Malformed PROXY v2 header was accepted")
    self_test_backend_results(parsed)
    print("PASS: PROXY v2 parser, IPv4/network-order ports, optional TLVs, nine malformed headers "
          "and backend/original-address checks")


def interrupted(signum, _frame):
    raise InterruptedError(f"Test interrupted by signal {signum}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    prefix = Path(os.environ.get("PREFIX", "/opt/nginx"))
    binary = Path(os.environ.get("NGINX_BIN", str(prefix / "sbin/nginx"))).resolve()
    workdir = Path(os.environ.get("WORKDIR", str(Path.cwd() / ".build/nginx")))
    ci = Path(os.environ.get("CI_DIR", str(workdir / "ci"))).resolve()
    ci.mkdir(parents=True, exist_ok=True)
    runtime = Path(tempfile.mkdtemp(prefix="proxy-protocol.", dir=ci))
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        report = run_test(binary, runtime)
        summary = "PASS: native PROXY v2, original IPv4/TCP address/port tuples, payload and backend response"
        result = 0
    except Exception as error:
        report = {"status": "failed", "error": f"{type(error).__name__}: {error}"}
        summary = f"FAIL: PROXY v2 runtime test: {error}"
        result = 1
        for name in ("config-test.log", "process.log", "error.log"):
            log = runtime / name
            if log.exists():
                print(f"--- {log} ---", file=sys.stderr)
                print("\n".join(log.read_text(errors="replace").splitlines()[-30:]), file=sys.stderr)
    report.update({"nginx_binary": str(binary), "runtime_directory": str(runtime)})
    (ci / "proxy-protocol.json").write_text(json.dumps(report, indent=2) + "\n")
    (ci / "proxy-protocol-summary.txt").write_text(summary + "\n")
    print(summary)
    print(f"Evidence: {runtime}")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
