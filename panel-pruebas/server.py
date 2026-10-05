#!/usr/bin/env python3
"""Panel de pruebas local para la cola de mensajes (solo librería estándar).

Sirve index.html y hace de puente hacia la API de administración de RabbitMQ
y hacia `docker logs`. Escucha únicamente en 127.0.0.1.
"""
import base64
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RABBIT_API = os.environ.get("RABBITMQ_API", "http://localhost:15672").rstrip("/")
RABBIT_USER = os.environ.get("RABBITMQ_USER", "guest")
RABBIT_PASS = os.environ.get("RABBITMQ_PASS", "guest")
PORT = int(os.environ.get("PANEL_PORT", "8080"))
QUEUES = ["ranking_changed", "challenge_ended", "streak_broken"]
HERE = os.path.dirname(os.path.abspath(__file__))


def rabbit(method, path, body=None):
    req = urllib.request.Request(
        RABBIT_API + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Basic " + base64.b64encode(f"{RABBIT_USER}:{RABBIT_PASS}".encode()).decode(),
        },
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        raw = resp.read()
        return json.loads(raw) if raw else {}


def docker(*args):
    out = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=15)
    return out.returncode, (out.stdout + out.stderr)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send(self, code, data, ctype="application/json"):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def handle_errors(self, fn):
        try:
            fn()
        except urllib.error.HTTPError as e:
            self.send(502, {"error": f"RabbitMQ respondió {e.code}: {e.read().decode()[:200]}"})
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            self.send(502, {"error": f"No se pudo conectar a RabbitMQ en {RABBIT_API}. ¿Está levantado el broker?"})
        except FileNotFoundError:
            self.send(500, {"error": "No se encontró el comando docker."})
        except Exception as e:  # noqa: BLE001
            self.send(500, {"error": str(e)})

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        if url.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html")
        if url.path == "/api/queues":
            return self.handle_errors(lambda: self.send(200, self.queues()))
        if url.path == "/api/peek":
            return self.handle_errors(lambda: self.send(200, self.peek(q.get("queue", [""])[0])))
        if url.path == "/api/containers":
            return self.handle_errors(lambda: self.send(200, self.containers()))
        if url.path == "/api/logs":
            return self.handle_errors(lambda: self.send(200, self.logs(q.get("name", [""])[0])))
        self.send(404, {"error": "no encontrado"})

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        if url.path == "/api/publish":
            return self.handle_errors(lambda: self.send(200, self.publish(self.body())))
        if url.path == "/api/purge":
            return self.handle_errors(lambda: self.send(200, self.purge(self.body())))
        self.send(404, {"error": "no encontrado"})

    # ── acciones ────────────────────────────────────────────────────────────
    def queues(self):
        found = {x["name"]: x for x in rabbit("GET", "/api/queues/%2F")}
        return [
            {
                "name": n,
                "ready": found.get(n, {}).get("messages_ready", 0),
                "unacked": found.get(n, {}).get("messages_unacknowledged", 0),
                "consumers": found.get(n, {}).get("consumers", 0),
                "exists": n in found,
            }
            for n in QUEUES
        ]

    def publish(self, b):
        queue, payload = b.get("queue"), b.get("payload", "")
        if queue not in QUEUES:
            return {"error": "cola no permitida"}
        res = rabbit("POST", "/api/exchanges/%2F/amq.default/publish", {
            "properties": {"content_type": "application/json", "delivery_mode": 2},
            "routing_key": queue,
            "payload": payload,
            "payload_encoding": "string",
        })
        return {"routed": res.get("routed", False)}

    def purge(self, b):
        queue = b.get("queue")
        if queue not in QUEUES:
            return {"error": "cola no permitida"}
        rabbit("DELETE", f"/api/queues/%2F/{queue}/contents")
        return {"ok": True}

    def peek(self, queue):
        if queue not in QUEUES:
            return {"error": "cola no permitida"}
        msgs = rabbit("POST", f"/api/queues/%2F/{queue}/get",
                      {"count": 10, "ackmode": "ack_requeue_true", "encoding": "auto", "truncate": 5000})
        return [m.get("payload", "") for m in msgs]

    def containers(self):
        code, out = docker("ps", "--format", "{{.Names}}")
        return [n for n in out.splitlines() if n.strip()] if code == 0 else []

    def logs(self, name):
        if name not in self.containers():
            return {"error": "contenedor no encontrado"}
        _, out = docker("logs", "--tail", "150", name)
        return {"logs": out}


if __name__ == "__main__":
    print(f"Panel de pruebas en http://localhost:{PORT}  (RabbitMQ: {RABBIT_API})")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
