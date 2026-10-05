# Panel de pruebas

Página local para probar la cola a mano: ver el estado de las colas, publicar eventos, ver mensajes
y ver los logs de los módulos. Solo usa Python 3 (ya instalado), sin dependencias.

## Uso

1. Levantar el broker:
   ```bash
   cd cola-msj/broker-dev && docker compose up -d
   ```
2. (Opcional) Levantar los módulos para ver el consumo en vivo (cada uno con su `.env` real):
   ```bash
   cd cola-msj/Modulo-notificaciones
   docker build -t notificaciones . && docker run -d --name notificaciones --env-file .env --network host notificaciones

   cd ../Modulo-eventos
   docker build -t mtn-eventos . && docker run -d --name eventos --env-file .env --network host mtn-eventos
   ```
3. Abrir el panel:
   ```bash
   cd cola-msj/panel-pruebas
   python3 server.py
   ```
   y entrar a http://localhost:8080

## Qué probar

| Acción | Qué deberías ver |
|---|---|
| Publicar `streak_broken` con módulo de notificaciones corriendo | «Listos» sube y baja a 0; en los logs `FCM ... result=SKIPPED_NO_TOKEN` (usuario sin token) |
| Publicar con el módulo apagado | «Listos» se acumula, «Consumidores» = 0; al encenderlo se vacía solo |
| «Cargar JSON inválido» y publicar | El consumidor loguea `payload malformed` y el mensaje se descarta |
| «Ver» mensajes con el módulo apagado | Muestra el JSON que quedó esperando |

El nombre del contenedor lo elegís en el desplegable de logs (se listan los que corren con Docker).

## Variables opcionales

`RABBITMQ_API` (por defecto `http://localhost:15672`), `RABBITMQ_USER`, `RABBITMQ_PASS` (por defecto `guest`),
`PANEL_PORT` (por defecto `8080`).

El servidor escucha solo en `127.0.0.1`.
