"""Steps for reading again after a dropped connection (again.py), against a server on this machine."""

from __future__ import annotations

import hashlib
import http.server
import threading

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from pubrules import again, age, locking, nightly, tools

scenarios("again.feature")

READ_URL = nightly.read_url  # as it is before a fixture stands in for it


@pytest.fixture
def seen(monkeypatch):
    """The requests a server had, and the pauses between them."""
    found = {"requests": 0, "pauses": [], "address": ""}
    monkeypatch.setattr(again.time, "sleep", found["pauses"].append)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    return found


@pytest.fixture
def serve(seen):
    servers = []

    def start(count, how, body):
        class Answers(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen["requests"] += 1
                failing = seen["requests"] <= count
                if failing and how == "a dropped connection":
                    self.close_connection = True
                    return
                self.send_response(int(how) if failing and how.isdigit() else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[:len(body) // 2] if failing else body)
                self.close_connection = True

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answers)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        seen["address"] = f"http://127.0.0.1:{server.server_address[1]}/demo"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@given(parsers.parse('a server whose first {count:d} answers are {how}, then "{body}"'))
def a_server(serve, count, how, body):
    serve(count, how, body.encode())


def outcome(read):
    try:
        return {"has": read()}
    except OSError as e:
        return {"error": str(e)}


@when(parsers.re(r"pubrules reads (?P<what>a registry's page|a page for the nightly|a pinned binary|a file's sha256)"),
      target_fixture="got")
def reads(seen, tmp_path, what):
    def binary():
        tools.fetch(seen["address"], tmp_path / "demo")
        return (tmp_path / "demo").read_text()

    return outcome({"a registry's page": lambda: age.read(seen["address"]).decode(),
                    "a page for the nightly": lambda: READ_URL(seen["address"]),
                    "a pinned binary": binary,
                    "a file's sha256": lambda: locking.sha256_of(seen["address"])}[what])


@when("pubrules reads the page of a file that isn't there", target_fixture="got")
def reads_no_file(seen, tmp_path):
    return outcome(lambda: age.read((tmp_path / "none").as_uri()))


@then(parsers.parse('it has "{body}" after {count:d} requests and pauses of {first:d} and {second:d} seconds'))
def has_after_pauses(got, seen, body, count, first, second):
    assert got == {"has": body}
    assert (seen["requests"], seen["pauses"]) == (count, [first, second])


@then(parsers.re(r'it has "(?P<body>[^"]+)" after (?P<count>\d+) requests$'))
def has(got, seen, body, count):
    assert got == {"has": body}
    assert seen["requests"] == int(count)


@then(parsers.parse('it has the sha256 of "{body}" after {count:d} requests'))
def has_sha256(got, seen, body, count):
    assert got == {"has": hashlib.sha256(body.encode()).hexdigest()}
    assert seen["requests"] == count


@then(parsers.parse('it fails with "{words}" after {count:d} requests'))
def fails(got, seen, words, count):
    assert words in got.get("error", ""), got
    assert seen["requests"] == count
