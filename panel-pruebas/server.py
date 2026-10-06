#!/usr/bin/env python3
"""Panel de demostración de la cola de mensajes (solo librería estándar + openssl).

- Sirve index.html.
- Puente hacia la API de administración de RabbitMQ (estado y publicación manual).
- Lee y resume los logs de los contenedores `eventos` y `notificaciones`.
- Ejecuta la demo guiada: escribe documentos de demo en Firestore (solo rutas fijas
  con prefijo demo-) usando la service account.
- Apaga / enciende el contenedor del consumidor para la prueba de resiliencia.

Escucha únicamente en 127.0.0.1.
"""
import base64
import glob
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RABBIT_API = os.environ.get("RABBITMQ_API", "http://localhost:15672").rstrip("/")
RABBIT_USER = os.environ.get("RABBITMQ_USER", "guest")
RABBIT_PASS = os.environ.get("RABBITMQ_PASS", "guest")
PORT = int(os.environ.get("PANEL_PORT", "8080"))
EVENTOS_CONTAINER = os.environ.get("EVENTOS_CONTAINER", "eventos")
NOTIF_CONTAINER = os.environ.get("NOTIF_CONTAINER", "notificaciones")
QUEUES = ["ranking_changed", "challenge_ended", "streak_broken",
          "challenge_started", "member_joined", "streak_milestone", "streak_at_risk"]
HERE = os.path.dirname(os.path.abspath(__file__))


# ── RabbitMQ ────────────────────────────────────────────────────────────────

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


def publish(queue, payload):
    res = rabbit("POST", "/api/exchanges/%2F/amq.default/publish", {
        "properties": {"content_type": "application/json", "delivery_mode": 2},
        "routing_key": queue,
        "payload": payload,
        "payload_encoding": "string",
    })
    return res.get("routed", False)


# ── Docker ──────────────────────────────────────────────────────────────────

def docker(*args, timeout=30):
    out = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    return out.returncode, (out.stdout + out.stderr)


def container_running(name):
    code, out = docker("inspect", "-f", "{{.State.Running}}", name)
    return code == 0 and out.strip() == "true"


# ── Firestore (REST + JWT firmado con openssl) ──────────────────────────────

def find_credentials():
    explicit = os.environ.get("FIREBASE_CREDENTIALS")
    if explicit:
        return explicit if os.path.isfile(explicit) else None
    for folder in (HERE, os.path.dirname(HERE)):
        for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
            try:
                with open(path) as f:
                    if json.load(f).get("type") == "service_account":
                        return path
            except (OSError, ValueError):
                continue
    return None


class Firestore:
    def __init__(self, path):
        with open(path) as f:
            self.sa = json.load(f)
        self.project = self.sa["project_id"]
        self.base = f"projects/{self.project}/databases/(default)/documents"
        self._token, self._exp = None, 0
        self._lock = threading.Lock()

    def token(self):
        with self._lock:
            if self._token and time.time() < self._exp - 120:
                return self._token
            now = int(time.time())
            b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
            header = b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
            claims = b64(json.dumps({
                "iss": self.sa["client_email"],
                "scope": "https://www.googleapis.com/auth/datastore",
                "aud": self.sa["token_uri"], "iat": now, "exp": now + 3600,
            }).encode())
            signing = f"{header}.{claims}".encode()
            fd, keypath = tempfile.mkstemp()  # 0600
            try:
                os.write(fd, self.sa["private_key"].encode())
                os.close(fd)
                sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", keypath],
                                     input=signing, capture_output=True, check=True).stdout
            finally:
                os.remove(keypath)
            data = urllib.parse.urlencode({
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": signing.decode() + "." + b64(sig),
            }).encode()
            with urllib.request.urlopen(self.sa["token_uri"], data=data, timeout=10) as resp:
                tok = json.loads(resp.read())
            self._token, self._exp = tok["access_token"], now + tok.get("expires_in", 3600)
            return self._token

    @staticmethod
    def _value(v):
        if isinstance(v, bool):
            return {"booleanValue": v}
        if isinstance(v, int):
            return {"integerValue": str(v)}
        if isinstance(v, list):
            return {"arrayValue": {"values": [Firestore._value(x) for x in v]}}
        return {"stringValue": str(v)}

    def set(self, path, fields, only=None):
        """Escribe el documento. Con `only`, actualiza solo esos campos."""
        write = {"update": {"name": f"{self.base}/{path}",
                            "fields": {k: self._value(v) for k, v in fields.items() if v is not None}}}
        if only:
            write["updateMask"] = {"fieldPaths": only}
        return write

    def delete(self, path):
        return {"delete": f"{self.base}/{path}"}

    def commit(self, writes):
        """Aplica varias escrituras de forma atómica (un solo snapshot para los listeners)."""
        req = urllib.request.Request(
            f"https://firestore.googleapis.com/v1/{self.base}:commit",
            method="POST",
            data=json.dumps({"writes": writes}).encode(),
            headers={"Authorization": "Bearer " + self.token(), "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())


CRED_PATH = find_credentials()
FIRESTORE = Firestore(CRED_PATH) if CRED_PATH else None

# ── Demo guiada: solo toca estas rutas ──────────────────────────────────────

GROUP = "groups/demo-grupo"
ANA, BETO = "users/demo-ana", "users/demo-beto"
M_ANA, M_BETO = GROUP + "/members/demo-ana", GROUP + "/members/demo-beto"
CHALLENGE = GROUP + "/challenges/demo-desafio"
DEMO_DOCS = [CHALLENGE, M_BETO, M_ANA, GROUP, ANA, BETO]


def demo_step(step, token):
    fs = FIRESTORE
    token = token.strip() or None
    if step == "preparar":
        fs.commit([fs.delete(p) for p in DEMO_DOCS])
        time.sleep(1.5)
        return fs.commit([
            fs.set(ANA, {"displayName": "Ana (demo)", "streakDays": 6,
                         "groupIds": ["demo-grupo"], "fcmToken": token}),
            fs.set(BETO, {"displayName": "Beto (demo)", "streakDays": 3,
                          "groupIds": ["demo-grupo"], "fcmToken": token}),
            fs.set(GROUP, {"name": "Grupo demo", "createdBy": "demo-ana"}),
            fs.set(M_ANA, {"displayName": "Ana (demo)", "rank": 1}),
        ])
    if step == "unirse":
        return fs.commit([fs.set(M_BETO, {"displayName": "Beto (demo)", "rank": 2})])
    if step == "desafio":
        return fs.commit([fs.set(CHALLENGE, {"status": "active", "strictMode": False, "dailyLimitMin": 60})])
    if step == "hito":
        return fs.commit([fs.set(ANA, {"streakDays": 7}, only=["streakDays"])])
    if step == "ranking":
        return fs.commit([fs.set(M_BETO, {"rank": 1}, only=["rank"]),
                          fs.set(M_ANA, {"rank": 2}, only=["rank"])])
    if step == "racha_rota":
        return fs.commit([fs.set(ANA, {"streakDays": 2}, only=["streakDays"])])
    if step == "fin_desafio":
        return fs.commit([fs.set(CHALLENGE, {"status": "closed", "winner": "demo-beto"},
                                 only=["status", "winner"])])
    if step == "riesgo":
        # streak_at_risk lo publica un chequeo programado (20 h). Para la demo se publica directo.
        return {"routed": publish("streak_at_risk", json.dumps({
            "eventType": "streak_at_risk", "userId": "demo-ana", "streakDays": 2,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}))}
    if step == "limpiar":
        return fs.commit([fs.delete(p) for p in DEMO_DOCS])
    raise ValueError("paso desconocido")


# ── Lectura de logs → actividad legible ─────────────────────────────────────

DETECTIONS = {
    "Racha rota detectada": "streak_broken",
    "Hito de racha detectado": "streak_milestone",
    "Alta de miembro detectada": "member_joined",
    "Inicio de desafio detectado": "challenge_started",
    "Cierre de desafio detectado": "challenge_ended",
    "Cambio de ranking detectado": "ranking_changed",
    "Racha en riesgo detectada": "streak_at_risk",
}
FCM_RE = re.compile(r"FCM userId=(\S+) groupId=(\S+) event=(\S+) result=(\S+)")
REJECT_RE = re.compile(r"^(\w+) .*(payload malformed|missing required field|Firestore failed)")
KV_RE = re.compile(r"(\w+)=([^,\s]+)")


def parse_line(source, line):
    ts, _, rest = line.partition(" ")
    msg = rest.split(" : ", 1)[1].strip() if " : " in rest else ""
    if not msg:
        return None
    fields = dict(KV_RE.findall(msg))
    if source == "eventos":
        if msg.startswith("Evento publicado en RabbitMQ"):
            return {"ts": ts, "source": source, "kind": "publicado", "event": fields.get("queue"), "fields": fields}
        if msg.startswith("Fallo al publicar"):
            return {"ts": ts, "source": source, "kind": "error", "event": fields.get("queue"),
                    "fields": fields, "text": "No se pudo publicar en RabbitMQ"}
        for prefix, event in DETECTIONS.items():
            if msg.startswith(prefix):
                return {"ts": ts, "source": source, "kind": "detectado", "event": event, "fields": fields}
        return None
    m = FCM_RE.search(msg)
    if m:
        return {"ts": ts, "source": source, "kind": "procesado", "event": m.group(3),
                "result": m.group(4), "fields": {"userId": m.group(1), "groupId": m.group(2)}}
    m = REJECT_RE.search(msg)
    if m:
        reason = {"payload malformed": "JSON inválido", "missing required field": "faltan campos obligatorios",
                  "Firestore failed": "no se pudo leer Firestore"}[m.group(2)]
        return {"ts": ts, "source": source, "kind": "rechazado", "event": m.group(1), "text": reason, "fields": fields}
    if "winner not found" in msg or "no recipients" in msg:
        return {"ts": ts, "source": source, "kind": "procesado", "event": msg.split(" ")[0],
                "result": "NO_RECIPIENTS", "fields": fields}
    return None


def activity(since):
    items = []
    for source, name in (("eventos", EVENTOS_CONTAINER), ("notificaciones", NOTIF_CONTAINER)):
        code, out = docker("logs", "--timestamps", "--since", since, name)
        if code != 0:
            continue
        for line in out.splitlines():
            item = parse_line(source, line)
            if item:
                items.append(item)
    items.sort(key=lambda i: i["ts"])
    return items[-400:]


# ── HTTP ────────────────────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send(self, code, data, ctype="application/json"):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def run(self, fn):
        try:
            self.send(200, fn())
        except urllib.error.HTTPError as e:
            self.send(502, {"error": f"El servicio respondió {e.code}: {e.read().decode()[:300]}"})
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            self.send(502, {"error": f"No se pudo conectar: {e}"})
        except FileNotFoundError:
            self.send(500, {"error": "No se encontró docker u openssl."})
        except Exception as e:  # noqa: BLE001
            self.send(500, {"error": str(e)})

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        arg = lambda k, d="": q.get(k, [d])[0]
        if url.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html")
        routes = {
            "/api/status": self.status,
            "/api/queues": self.queues,
            "/api/activity": lambda: activity(arg("since", "10m")),
            "/api/peek": lambda: self.peek(arg("queue")),
            "/api/logs": lambda: self.logs(arg("name")),
        }
        if url.path in routes:
            return self.run(routes[url.path])
        self.send(404, {"error": "no encontrado"})

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        routes = {
            "/api/publish": self.publish,
            "/api/purge": self.purge,
            "/api/demo": self.demo,
            "/api/consumer": self.consumer,
        }
        if url.path in routes:
            b = self.body()
            return self.run(lambda: routes[url.path](b))
        self.send(404, {"error": "no encontrado"})

    # ── acciones ────────────────────────────────────────────────────────────
    def status(self):
        try:
            rabbit("GET", "/api/overview")
            broker = True
        except Exception:  # noqa: BLE001
            broker = False
        return {
            "broker": broker,
            "eventos": container_running(EVENTOS_CONTAINER),
            "notificaciones": container_running(NOTIF_CONTAINER),
            "firestore": FIRESTORE is not None,
            "project": FIRESTORE.project if FIRESTORE else None,
            "now": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }

    def queues(self):
        found = {x["name"]: x for x in rabbit("GET", "/api/queues/%2F")}
        out = []
        for n in QUEUES:
            q = found.get(n, {})
            st = q.get("message_stats", {})
            out.append({
                "name": n, "exists": n in found,
                "ready": q.get("messages_ready", 0), "unacked": q.get("messages_unacknowledged", 0),
                "consumers": q.get("consumers", 0),
                "published": st.get("publish", 0), "acked": st.get("ack", 0),
            })
        return out

    def publish(self, b):
        if b.get("queue") not in QUEUES:
            raise ValueError("cola no permitida")
        return {"routed": publish(b["queue"], b.get("payload", ""))}

    def purge(self, b):
        if b.get("queue") not in QUEUES:
            raise ValueError("cola no permitida")
        rabbit("DELETE", f"/api/queues/%2F/{b['queue']}/contents")
        return {"ok": True}

    def peek(self, queue):
        if queue not in QUEUES:
            raise ValueError("cola no permitida")
        msgs = rabbit("POST", f"/api/queues/%2F/{queue}/get",
                      {"count": 10, "ackmode": "ack_requeue_true", "encoding": "auto", "truncate": 5000})
        return [m.get("payload", "") for m in msgs]

    def logs(self, name):
        if name not in (EVENTOS_CONTAINER, NOTIF_CONTAINER):
            raise ValueError("contenedor no permitido")
        _, out = docker("logs", "--tail", "150", name)
        return {"logs": out}

    def demo(self, b):
        if FIRESTORE is None:
            raise ValueError("No encontré el JSON de la service account de Firebase. "
                             "Ponelo en esta carpeta o en broker-dev/, o definí FIREBASE_CREDENTIALS.")
        demo_step(b.get("step", ""), b.get("token", ""))
        return {"ok": True}

    def consumer(self, b):
        action = b.get("action")
        if action not in ("start", "stop"):
            raise ValueError("acción no permitida")
        code, out = docker(action, NOTIF_CONTAINER, timeout=60)
        if code != 0:
            raise RuntimeError(out.strip() or f"docker {action} falló")
        return {"running": container_running(NOTIF_CONTAINER)}


if __name__ == "__main__":
    print(f"Panel de demostración en http://localhost:{PORT}")
    print(f"  RabbitMQ: {RABBIT_API}")
    print(f"  Contenedores: {EVENTOS_CONTAINER}, {NOTIF_CONTAINER}")
    print(f"  Firestore: {'proyecto ' + FIRESTORE.project if FIRESTORE else 'sin credenciales (demo guiada desactivada)'}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
