# Broker (RabbitMQ)

Servicio independiente de mensajería. Los módulos **no** contienen la cola: se conectan a este broker por red.

```
Modulo-eventos (productor) ──► RabbitMQ ──► Modulo-notificaciones (consumidor)
   Firestore → EventPublisher      ranking_changed
                                   challenge_ended
                                   streak_broken
```

Requisito: Docker instalado y corriendo.

## 1. Levantar el broker

```bash
cd cola-msj/broker-dev
docker compose up -d
docker compose ps          # debe decir "healthy"
```

Panel web: http://localhost:15672 (usuario/clave de `.env`, por defecto `guest` / `guest`).

## 2. Variables de entorno de los módulos

Cada módulo necesita un `.env` con (los valores RABBITMQ_* deben coincidir con `broker-dev/.env`):

```
RABBITMQ_HOST=localhost
RABBITMQ_PORT=5672
RABBITMQ_USER=guest
RABBITMQ_PASS=guest
FIREBASE_PROJECT_ID=...
FIREBASE_SERVICE_ACCOUNT_JSON=...   # base64, una sola línea (base64 -w 0 service-account.json)
```

## 3. Correr el consumidor (Modulo-notificaciones)

```bash
cd cola-msj/Modulo-notificaciones
docker build -t notificaciones .
docker run --rm --env-file .env --network host notificaciones
```

Listo cuando aparece `Started NotificacionesApplication`.

## 4. Correr el productor (Modulo-eventos), en otra terminal

```bash
cd cola-msj/Modulo-eventos
docker build -t mtn-eventos .
docker run --rm --env-file .env --network host mtn-eventos
```

El productor publica cuando Firestore cambia (ranking de un grupo, desafío terminado, racha rota).

## 5. Probar sin esperar a Firestore

Publicar un mensaje a mano desde el panel web (Queues → `streak_broken` → Publish message):

```json
{"eventType":"streak_broken","userId":"user-1","groupId":"group-1","timestamp":"2026-10-05T12:00:00Z"}
```

Si el consumidor loguea el evento y la cola queda en 0 mensajes, el ACK funciona. (Con un `userId` sin token FCM verás `SKIPPED_NO_TOKEN`; es lo esperado.)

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
- **PRECONDITION_FAILED al declarar una cola**: ya existe con otros argumentos. Borrarla desde el panel o con `docker compose down -v`.
