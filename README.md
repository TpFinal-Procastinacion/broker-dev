# Broker (RabbitMQ)

Servicio independiente de mensajería. Los módulos **no** contienen la cola: se conectan a este broker por red.

```
Firestore ──► Modulo-eventos ──► RabbitMQ ──► Modulo-notificaciones ──► FCM (celular)
              (productor)        7 colas       (consumidor)
```

| Cola | Se dispara cuando |
|---|---|
| `ranking_changed` | cambia el `rank` de un miembro |
| `challenge_ended` | un desafío pasa de `active` a `closed` |
| `streak_broken` | baja el `streakDays` de un usuario |
| `challenge_started` | un desafío pasa a `active` |
| `member_joined` | entra un miembro nuevo a un grupo |
| `streak_milestone` | `streakDays` llega a 7, 30, 100 o 365 |
| `streak_at_risk` | chequeo programado (desactivado por defecto) |

Requisito: Docker instalado y corriendo.

## 1. Levantar el broker

```bash
cd cola-msj/broker-dev
docker compose up -d
docker compose ps          # debe decir "healthy"
```

Panel oficial de RabbitMQ: http://localhost:15672 (usuario/clave de `.env`, por defecto `guest` / `guest`).

## 2. Variables de entorno de los módulos

Cada módulo necesita un `.env` en su carpeta (los valores RABBITMQ_* deben coincidir con `broker-dev/.env`).
Los `.gitignore` de los módulos ya lo excluyen de git.

```
RABBITMQ_HOST=localhost
RABBITMQ_PORT=5672
RABBITMQ_USER=guest
RABBITMQ_PASS=guest
FIREBASE_PROJECT_ID=...
FIREBASE_SERVICE_ACCOUNT_JSON=...   # base64, una sola línea (base64 -w 0 service-account.json)
```

## 3. Correr los dos módulos

Se corren en segundo plano y **con estos nombres**: el panel de demostración los busca como
`notificaciones` y `eventos`.

```bash
cd cola-msj/Modulo-notificaciones
docker build -t notificaciones .
docker run -d --name notificaciones --env-file .env --network host notificaciones

cd ../Modulo-eventos
docker build -t mtn-eventos .
docker run -d --name eventos --env-file .env --network host mtn-eventos
```

Para comprobar que arrancaron:

```bash
docker logs notificaciones | grep Started     # Started NotificacionesApplication
docker logs eventos | grep Listeners          # Listeners de Firestore registrados: count=6
```

Si ya existían de una corrida anterior, borrarlos antes con `docker rm -f notificaciones eventos`.
Después de cambiar código hay que volver a correr el `docker build`.

## 4. Abrir el panel de demostración

```bash
cd cola-msj/broker-dev/panel-pruebas
python3 server.py
```

Abrir http://localhost:8080. Muestra el flujo en vivo, la actividad de los módulos, la demo guiada
(cambios reales en Firestore con usuarios de demo) y la prueba de resiliencia.

- Necesita el JSON de la service account de Firebase en `broker-dev/` o en `panel-pruebas/`
  (está en `.gitignore`, no se sube). Sin él funciona todo menos la demo guiada.
- Guion para presentarlo: [panel-pruebas/DEMO.md](panel-pruebas/DEMO.md).
- Detalle del panel: [panel-pruebas/README.md](panel-pruebas/README.md).

## 5. Apagar todo

```bash
docker rm -f notificaciones eventos     # los dos módulos
# Ctrl+C en la terminal del panel
cd cola-msj/broker-dev && docker compose stop
```

## Comandos útiles

```bash
docker compose logs -f rabbitmq     # logs del broker
docker compose stop                 # detener (conserva los datos)
docker compose down                 # eliminar el contenedor (conserva el volumen)
docker compose down -v              # eliminar también las colas y mensajes
docker exec rabbitmq rabbitmqctl list_queues name messages consumers
```

## Problemas comunes

- **Connection refused**: el broker no está levantado o `RABBITMQ_HOST/PORT` no coinciden. Revisar `docker compose ps`.
- **ACCESS_REFUSED**: usuario/clave distintos a `broker-dev/.env`. Si los cambiás después de la primera vez: `docker compose down -v` y volver a levantar.
- **`Conflict. The container name ... is already in use`**: quedó un contenedor de antes. `docker rm -f notificaciones eventos` y volver a correrlos.
- **El panel muestra los módulos en rojo**: no están corriendo o tienen otro nombre. Revisar `docker ps`.
- **`Address already in use` al abrir el panel**: el panel ya está corriendo en otra terminal, o usá otro puerto con `PANEL_PORT=8081 python3 server.py`.
- **PRECONDITION_FAILED al declarar una cola**: ya existe con otros argumentos. Borrarla desde el panel o con `docker compose down -v`.
