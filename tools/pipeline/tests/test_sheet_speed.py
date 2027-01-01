"""What makes the Sheet fast: packed answers, and lists that read only their own tabs. Local servers only."""
import gzip
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from fakesheet import SCRIPTS, FakeSheet

sys.path.insert(0, str(SCRIPTS))
import google_auth  # noqa: E402
import sheets_api as S  # noqa: E402


class Packed(unittest.TestCase):
    def setUp(self):
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                packed = "gzip" in self.headers.get("Accept-Encoding", "") and "plain" not in self.path
                body = json.dumps({"名": "值"}).encode() if "bad" not in self.path else b"no such tab"
                self.send_response(400 if "bad" in self.path else 200)
                if packed:
                    body = gzip.compress(body)
                    self.send_header("Content-Encoding", "gzip")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        self.server = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def test_packed_and_plain_answers(self):
        http = google_auth.Http(token="t")
        for path in ("/packed", "/plain"):
            self.assertEqual(http.request("GET", self.base + path), {"名": "值"})
        self.assertEqual(json.loads(http.request("GET", self.base + "/packed", raw=True)), {"名": "值"})
        with self.assertRaisesRegex(RuntimeError, "no such tab"):
            http.request("GET", self.base + "/bad")


class OwnTabs(unittest.TestCase):
    def test_a_list_reads_the_same_rows_from_fewer_tabs(self):
        sheet = FakeSheet()
        self.addCleanup(sheet.close)
        run = lambda action, **b: S.Backend.from_config(sheet.config).call(action, b)
        run("submissions_append", rows=[{"url": "https://a.example/1", "company": "Acme", "title": "AI Engineer", "status": "準備中"}])
        run("interest_append", rows=[{"url": "https://a.example/2"}])
        light = {a: run(a, all=True) for a in S.READ_TABS}
        self.assertEqual(len(light["submissions_list"]["rows"]), 1)
        self.assertEqual(len(light["interest_list"]["rows"]), 1)
        kept, S.READ_TABS = S.READ_TABS, {}
        self.addCleanup(setattr, S, "READ_TABS", kept)
        for a in kept:
            self.assertEqual(run(a, all=True), light[a], a)


if __name__ == "__main__":
    unittest.main()
