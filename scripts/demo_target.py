import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class DemoTarget(BaseHTTPRequestHandler):
    def do_GET(self):
        status_by_path = {"/health": 200, "/unhealthy": 503, "/slow": 200}
        if self.path == "/slow":
            time.sleep(5)
        status = status_by_path.get(self.path, 404)
        body = json.dumps({
            "received_bearer_token": self.headers.get("Authorization", "").startswith("Bearer "),
        }).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 9001), DemoTarget) as server:
        print("Demo service listening on http://127.0.0.1:9001", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
