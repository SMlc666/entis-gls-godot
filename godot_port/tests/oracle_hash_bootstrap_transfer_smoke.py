#!/usr/bin/env python3
"""Exercise the hash-only workflow's transfer loop against loopback fixtures only.

This test extracts the reviewed inline workflow script, substitutes a synthetic
HTTP origin and small limits in-memory, and never downloads the official archive,
uses external network endpoints, launches a runtime, or accesses game assets.
"""
from __future__ import annotations

from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from typing import Any

from oracle_hash_bootstrap_guard_smoke import HELPER

SOURCE_URL = "https://www.entis.jp/gls/bin/EntisGLS4.07.03.zip"
MAX_BYTES = 2 * 1024 * 1024
CUT = 400_000
PAYLOAD = bytes(range(256)) * 4096


def build_server(mode: str, payload: bytes = PAYLOAD) -> tuple[ThreadingHTTPServer, list[dict[str, Any]]]:
    requests: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args: object) -> None:
            pass

        def send_partial_then_close(self, body: bytes, etag: str | None, status: int = 200, last_modified: str | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            if etag is not None:
                self.send_header("ETag", etag)
            if last_modified is not None:
                self.send_header("Last-Modified", last_modified)
            self.end_headers()
            try:
                self.wfile.write(body[:CUT])
                self.wfile.flush()
            except OSError:
                return
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.close_connection = True

        def send_full(self, body: bytes, etag: str | None) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            if etag is not None:
                self.send_header("ETag", etag)
            self.end_headers()
            try:
                self.wfile.write(body)
                self.wfile.flush()
            except OSError:
                pass

        def do_GET(self) -> None:
            request = {
                "range": self.headers.get("Range"),
                "if_range": self.headers.get("If-Range"),
                "accept_encoding": self.headers.get("Accept-Encoding"),
            }
            requests.append(request)
            number = len(requests)

            if mode == "unexpected-initial-status":
                self.send_response(201)
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("ETag", '"fixture-v1"')
                self.end_headers()
                self.wfile.write(payload)
                self.wfile.flush()
                return

            if mode == "known-oversize":
                self.send_full(payload, '"fixture-v1"')
                return

            if mode == "unknown-oversize":
                self.send_response(200)
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("ETag", '"fixture-v1"')
                self.end_headers()
                try:
                    for start in range(0, len(payload), 64 * 1024):
                        chunk = payload[start : start + 64 * 1024]
                        self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii"))
                        self.wfile.write(chunk)
                        self.wfile.write(b"\r\n")
                        self.wfile.flush()
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
                except OSError:
                    pass
                return

            if mode == "truncated-non200-initial" and number == 1:
                self.send_partial_then_close(payload, '"fixture-v1"', status=201)
                return

            if number == 1:
                etag = None if mode in ("no-validator", "last-modified", "changed-last-modified", "invalid-last-modified") else '"fixture-v1"'
                modified = "Wed, 21 Oct 2015 07:28:00 GMT" if mode in ("last-modified", "changed-last-modified", "strong-etag-precedence") else None
                if mode == "invalid-last-modified":
                    modified = "Wed, 21 Oct 2015 07:28:00 UTC"
                self.send_partial_then_close(payload, etag, last_modified=modified)
                return

            if mode == "no-response-resumed" and number == 2:
                # Close the resumed connection before sending any HTTP response.
                self.connection.shutdown(socket.SHUT_RDWR)
                self.close_connection = True
                return

            if mode in ("no-validator", "invalid-last-modified"):
                self.send_full(payload, None)
                return

            if mode == "changed-etag":
                self.send_full(payload, '"fixture-v2"')
                return

            if mode == "changed-last-modified":
                self.send_response(206)
                self.send_header("Content-Length", str(len(payload) - CUT))
                self.send_header("Content-Range", f"bytes {CUT}-{len(payload) - 1}/{len(payload)}")
                self.send_header("Last-Modified", "Thu, 22 Oct 2015 07:28:00 GMT")
                self.end_headers()
                self.wfile.write(payload[CUT:])
                return

            if mode == "ignore-range":
                self.send_full(payload, '"fixture-v1"')
                return

            start = int((request["range"] or "bytes=0-").split("=")[1].split("-")[0])
            content_start = start + 1 if mode == "bad-content-range" else start
            content_end = len(payload) - 1
            if mode == "truncated-success-range":
                content_end = min(start + 999, len(payload) - 1)
            expected_validator = "Wed, 21 Oct 2015 07:28:00 GMT" if mode == "last-modified" else '"fixture-v1"'
            if request["if_range"] != expected_validator:
                self.send_full(payload, '"fixture-v2"')
                return
            self.send_response(206)
            body = payload[start : content_end + 1]
            self.send_header("Content-Length", str(len(body)))
            self.send_header(
                "Content-Range",
                f"bytes {content_start}-{content_end}/{len(payload)}",
            )
            if mode == "last-modified":
                self.send_header("Last-Modified", expected_validator)
            else:
                self.send_header("ETag", '"fixture-v1"')
            self.end_headers()
            try:
                self.wfile.write(body)
                self.wfile.flush()
            except OSError:
                pass

    class QuietThreadingHTTPServer(ThreadingHTTPServer):
        def handle_error(self, _request: object, _client_address: object) -> None:
            pass

    server = QuietThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    return server, requests


def render_download_script(url: str) -> str:
    script = HELPER.read_text(encoding="utf-8")
    replacements = {
        f"readonly source_url='{SOURCE_URL}'": f"readonly source_url='{url}'",
        "--proto '=https' --proto-redir '=https'": "--proto '=http' --proto-redir '=http'",
        "readonly max_bytes=4000000000": f"readonly max_bytes={MAX_BYTES}",
        "readonly total_timeout_seconds=14400": "readonly total_timeout_seconds=30",
        "readonly attempt_timeout_seconds=1200": "readonly attempt_timeout_seconds=5",
        "readonly max_attempts=12": "readonly max_attempts=3",
        "readonly retry_delay_seconds=10": "readonly retry_delay_seconds=0",
    }
    for old, new in replacements.items():
        if old not in script:
            raise RuntimeError(f"transfer test substitution did not match: {old}")
        script = script.replace(old, new, 1)
    if SOURCE_URL in script or "https://www.entis.jp" in script:
        raise RuntimeError("synthetic transfer script still contains the official source URL")
    return script


def run_case(mode: str, success: bool, payload: bytes = PAYLOAD, expected_attempts: int = 2) -> tuple[subprocess.CompletedProcess[str], str, list[dict[str, Any]]]:
    server, requests = build_server(mode, payload)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        scratch_parent = Path(os.environ.get("RUNNER_TEMP") or "/home").resolve(strict=True)
        with TemporaryDirectory(prefix="yzk-hash-transfer-", dir=str(scratch_parent)) as temp_root:
            root = Path(temp_root)
            runner_temp = root / "runner-temp"
            runner_temp.mkdir()
            archive = runner_temp / "synthetic.zip"
            url = f"http://127.0.0.1:{server.server_port}/synthetic.zip"
            script = render_download_script(url)
            env = os.environ.copy()
            env.update(
                {
                    "RUNNER_TEMP": str(runner_temp),
                    "COMMIT_SHA": "synthetic-commit",
                    "RUN_ID": "synthetic-run",
                    "RUN_ATTEMPT": "1",
                    "REF_NAME": "refs/heads/synthetic",
                }
            )
            result = subprocess.run(
                ["bash", "--noprofile", "--norc", "-e", "-u", "-o", "pipefail", "-c", script, "transfer-smoke", str(archive)],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=45,
                check=False,
            )
            metadata = result.stdout.strip()
            if success:
                if result.returncode != 0:
                    raise AssertionError(
                        f"{mode}: expected successful transfer, exit={result.returncode}; "
                        f"stdout={result.stdout!r}, stderr={result.stderr!r}"
                    )
                fields = metadata.split("\t")
                if len(fields) != 7:
                    raise AssertionError(f"{mode}: expected seven metadata fields, got {metadata!r}")
                _source_url, _effective_url, digest, byte_count, attempts, _status, _elapsed = fields
                if digest != sha256(payload).hexdigest():
                    raise AssertionError(f"{mode}: digest did not match the synthetic payload")
                if int(byte_count) != len(payload):
                    raise AssertionError(f"{mode}: size did not match the synthetic payload")
                if attempts != str(expected_attempts):
                    raise AssertionError(f"{mode}: expected {expected_attempts} transfer attempts, got {attempts}")
                if not archive.is_file() or archive.read_bytes() != payload:
                    raise AssertionError(f"{mode}: successful transfer did not preserve exact payload bytes")
                archive.unlink()
            else:
                if result.returncode == 0:
                    raise AssertionError(f"{mode}: unsafe/mismatched response was accepted")
                if metadata:
                    raise AssertionError(f"{mode}: failed transfer unexpectedly emitted metadata")
                if archive.exists():
                    raise AssertionError(f"{mode}: failed transfer left a partial archive")
            leftovers = list(runner_temp.iterdir())
            if leftovers:
                raise AssertionError(f"transfer helper left temporary files: {leftovers}")
            return result, metadata, requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def main() -> None:
    runner_temp = os.environ.get("RUNNER_TEMP")
    scratch_parent = Path(runner_temp) if runner_temp else Path("/home")
    scratch_parent = scratch_parent.resolve(strict=True)
    if not str(scratch_parent).startswith("/home/") and scratch_parent != Path("/home"):
        raise SystemExit(f"FAIL transfer smoke scratch path must be under /home: {scratch_parent}")
    if subprocess.run(["curl", "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode != 0:
        raise SystemExit("FAIL curl is required for the local transfer smoke")

    result, _summary, requests = run_case("resume", success=True)
    if len(requests) != 2 or requests[1]["range"] != f"bytes={CUT}-" \
            or requests[1]["if_range"] != '"fixture-v1"' \
            or requests[0]["accept_encoding"] != "identity":
        raise AssertionError(f"resume did not use a validated byte range: {requests}")
    print("PASS loopback retry resumes at the exact offset with matching strong ETag")

    _result, _summary, requests = run_case("no-response-resumed", success=True, expected_attempts=3)
    expected_resume = {"range": f"bytes={CUT}-", "if_range": '"fixture-v1"'}
    if len(requests) != 3 or any(
        request["range"] != expected_resume["range"] or request["if_range"] != expected_resume["if_range"]
        for request in requests[1:]
    ):
        raise AssertionError(f"no-response retry did not retain the exact validated resume request: {requests}")
    print("PASS loopback no-response resumed failure retries at the unchanged offset and verifies exact payload/digest")

    result, _summary, requests = run_case("last-modified", success=True)
    if len(requests) != 2 or requests[1]["range"] != f"bytes={CUT}-" \
            or requests[1]["if_range"] != "Wed, 21 Oct 2015 07:28:00 GMT":
        raise AssertionError(f"Last-Modified resume did not use validated If-Range: {requests}")
    print("PASS loopback retry resumes with strictly validated Last-Modified")

    _result, _summary, requests = run_case("strong-etag-precedence", success=True)
    if len(requests) != 2 or requests[1]["range"] != f"bytes={CUT}-" \
            or requests[1]["if_range"] != '"fixture-v1"':
        raise AssertionError(f"strong ETag did not take precedence over Last-Modified: {requests}")
    print("PASS loopback strong ETag takes precedence over simultaneously present Last-Modified")

    _result, _summary, requests = run_case("invalid-last-modified", success=True)
    if len(requests) != 2 or requests[1]["range"] is not None or requests[1]["if_range"] is not None:
        raise AssertionError(f"invalid Last-Modified incorrectly authorized resume: {requests}")
    print("PASS loopback noncanonical Last-Modified restarts from byte zero")

    result, _summary, requests = run_case("no-validator", success=True)
    if len(requests) != 2 or requests[1]["range"] is not None or requests[1]["if_range"] is not None:
        raise AssertionError(f"missing validator did not restart from byte zero: {requests}")
    print("PASS loopback retry restarts safely when no strong ETag is available")

    for mode in ("changed-etag", "changed-last-modified", "ignore-range", "bad-content-range"):
        _result, _summary, requests = run_case(mode, success=False)
        if len(requests) != 2 or requests[1]["range"] != f"bytes={CUT}-":
            raise AssertionError(f"{mode}: expected exactly one validated resume attempt: {requests}")
        print(f"PASS loopback {mode} response fails closed without producing a hash")

    for mode in ("unexpected-initial-status", "truncated-success-range", "truncated-non200-initial"):
        _result, _summary, requests = run_case(mode, success=False)
        if mode == "truncated-non200-initial" and len(requests) != 1:
            raise AssertionError(f"invalid fresh status was resumed instead of rejected: {requests}")
        print(f"PASS loopback {mode} response fails closed without producing a hash")

    oversized = b"x" * (MAX_BYTES + 1)
    for mode in ("known-oversize", "unknown-oversize"):
        run_case(mode, payload=oversized, success=False)
        print(f"PASS loopback {mode} response is rejected by transfer-size safeguards")

    print("PASS hash-bootstrap transfer smoke (loopback synthetic fixtures only)")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        print(f"FAIL hash-bootstrap transfer smoke: {error}", file=sys.stderr)
        raise SystemExit(1) from error
