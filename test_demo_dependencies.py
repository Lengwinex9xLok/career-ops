import json
import socket
import subprocess
import sys
import sysconfig
import threading
import time
import unittest
from contextlib import contextmanager
from http.client import HTTPResponse
from http.server import ThreadingHTTPServer
from pathlib import Path
from queue import Queue
from unittest.mock import ANY, patch


@contextmanager
def observe_post_body_reads(handler):
    """Report the status and actual body read sizes when the handler starts its response."""
    observations = Queue()
    original_post = handler.do_POST

    def observed_post(instance):
        reads = []
        reader = instance.rfile
        send_response = instance.send_response

        def counted(read):
            def read_body(*args):
                chunk = read(*args)
                reads.append(len(chunk))
                return chunk
            return read_body

        def report(status, *args):
            observations.put((status, tuple(reads)))
            return send_response(status, *args)

        with patch.object(reader, "read", counted(reader.read)), \
             patch.object(reader, "read1", counted(reader.read1)), \
             patch.object(instance, "send_response", report):
            original_post(instance)

    with patch.object(handler, "do_POST", observed_post):
        yield observations


def exercise_requests(server):
    thread = threading.Thread(target=ThreadingHTTPServer.serve_forever, args=(server, 0.02))
    thread.start()
    port = server.server_port

    def request(method, path, body=None, headers=None, *, expected_status=200, split_body=False):
        payload = body.encode("utf-8") if body is not None else b""
        fields = {"Host": f"127.0.0.1:{port}", **(headers or {})}
        if body is not None:
            fields["Content-Length"] = str(len(payload))
        lines = [f"{method} {path} HTTP/1.1", *(f"{k}: {v}" for k, v in fields.items()), "", ""]
        with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
            head = "\r\n".join(lines).encode("ascii")
            if split_body:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                conn.sendall(head)
                time.sleep(0.001)
                conn.sendall(payload)
            else:
                conn.sendall(head + payload)
            with HTTPResponse(conn) as response:
                response.begin()
                if response.status != expected_status:
                    raise AssertionError(f"{method} {path} returned {response.status}, expected {expected_status}")
                return response.read()

    try:
        for path in ("/", "/app.js", "/style.css", "/api/evidence-demo"):
            request("GET", path)
        listing = json.loads(request("GET", "/api/jobs"))
        assert listing["evidenceDemo"] and listing["sample"] and listing["jobs"]
        headers = {"Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/json",
                   "X-Career-Token": listing["token"]}
        for job in listing["jobs"]:
            body = json.dumps({"sample": True, "id": job["id"], "company": job["company"]})
            result = json.loads(request("POST", "/api/job-evidence", body, headers))
            assert result["status"] == "ready" and result["items"], job["id"]

        # Replay the same successful request, varying only the token header.
        wrong_headers = headers | {"X-Career-Token": listing["token"] + "-invalid"}
        without_token = headers.copy()
        del without_token["X-Career-Token"]
        empty_token = headers | {"X-Career-Token": ""}
        for denied_headers, split_body in ((wrong_headers, True), (without_token, False), (empty_token, True)):
            denied = json.loads(request("POST", "/api/job-evidence", body, denied_headers,
                                        expected_status=403, split_body=split_body))
            assert isinstance(denied["error"], str) and denied["error"].strip(), denied

        # Change only Origin. An early 403 can reach the client or the socket can close first.
        wrong_origin = headers | {"Origin": f"http://127.0.0.2:{port}"}
        handler = server.RequestHandlerClass
        with patch.object(handler, "send_response", autospec=True, side_effect=handler.send_response) as status, \
             patch.object(handler, "discard_evidence_body", autospec=True, side_effect=handler.discard_evidence_body) as drain:
            try:
                raw = request("POST", "/api/job-evidence", body, wrong_origin, expected_status=403, split_body=True)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass
            else:
                error = json.loads(raw)["error"]
                assert isinstance(error, str) and error.strip(), raw
            status.assert_called_once_with(ANY, 403)
            drain.assert_not_called()

        sample = next(job for job in listing["jobs"] if job["id"] == "sample-ai")
        base = json.dumps({"sample": True, "id": sample["id"], "company": sample["company"]})
        with observe_post_body_reads(handler) as observations:
            for length in (8192, 8193):
                padded = base.ljust(length)  # ASCII JSON permits trailing spaces.
                try:
                    raw = request("POST", "/api/job-evidence", padded, wrong_headers,
                                  expected_status=403, split_body=True)
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                    if length == 8192:
                        raise
                else:
                    assert json.loads(raw) == {"error": "请从本地看板操作。"}
                code, reads = observations.get(timeout=5)
                assert code == 403, (length, code)
                if length == 8192:
                    assert sum(reads) == length, reads
                else:
                    assert not reads, reads

        missing_id = "fictional-nonexistent-job"
        assert all(job["id"] != missing_id for job in listing["jobs"])
        body = json.dumps({"sample": True, "id": missing_id, "company": listing["jobs"][0]["company"]})
        failure = json.loads(request("POST", "/api/job-evidence", body, headers, expected_status=400))
        assert isinstance(failure["error"], str) and failure["error"].strip(), failure
    finally:
        server.shutdown()
        thread.join()


def check_dependencies():
    root = Path(__file__).resolve().parent
    harness = Path(__file__).resolve()
    executed = set()

    def record(frame, event, arg):
        if event == "call":
            executed.add(frame.f_code.co_filename)

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    sys.setprofile(record)
    threading.setprofile(record)
    try:
        import demo

        with patch.object(sys, "argv", ["demo.py", "--evidence-demo", "--port", str(port)]), \
             patch.object(demo.EvidenceDemoServer, "serve_forever", autospec=True,
                          side_effect=exercise_requests) as served:
            demo.main()
            served.assert_called_once()
    finally:
        threading.setprofile(None)
        sys.setprofile(None)

    used = set()
    installed = {Path(sysconfig.get_path(key)).resolve() for key in ("purelib", "platlib")}
    for filename in executed:
        path = Path(filename)
        if (path.is_absolute() and path.is_relative_to(root) and path != harness
                and not any(path.is_relative_to(directory) for directory in installed)):
            used.add(path.relative_to(root).as_posix())
    missing = used.difference(demo.EVIDENCE_DEMO_FILES)
    if missing:
        raise AssertionError("Missing from evidence demo fingerprint: " + ", ".join(sorted(missing)))


class DemoDependencyTests(unittest.TestCase):
    def test_startup_and_evidence_modules_are_fingerprinted(self):
        # A fresh interpreter observes startup imports even after other tests have imported demo.
        result = subprocess.run([sys.executable, "-E", "-s", "-B", "-X", "utf8", str(Path(__file__).resolve())],
                                capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    check_dependencies()
