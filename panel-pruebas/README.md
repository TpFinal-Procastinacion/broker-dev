# Panel de demostración

Página local para ver y demostrar la cola de mensajes funcionando:

- **Diagrama del flujo** Firestore → Módulo de eventos → RabbitMQ → Módulo de notificaciones → celular,
  con contadores que se iluminan cuando pasa algo.
- **Actividad en vivo**, leída de los logs reales de los dos módulos.
- **Demo guiada**: botones que hacen cambios reales en Firestore (usuarios `demo-*`) y disparan los 7 eventos.
- **Prueba de resiliencia**: apagar y encender el consumidor para mostrar que los mensajes esperan en la cola.
- Publicación manual en cualquier cola, incluso con JSON inválido.

Para la presentación, seguí el guion en [DEMO.md](DEMO.md).

## Requisitos

- Python 3 y `openssl` (vienen instalados). Sin dependencias extra.
- Docker, con el broker y los dos módulos corriendo en contenedores llamados `eventos` y `notificaciones`.
- El JSON de la service account de Firebase en esta carpeta o en `broker-dev/`
  (o la ruta en `FIREBASE_CREDENTIALS`). Sin él, todo funciona menos la demo guiada.
  El `.gitignore` de `broker-dev` evita que se suba a git.

## Uso

```bash
python3 server.py
```

y abrir http://localhost:8080. Los comandos para levantar todo están en [DEMO.md](DEMO.md).

## Variables opcionales

| Variable | Por defecto |
|---|---|
| `PANEL_PORT` | `8080` |
| `RABBITMQ_API` | `http://localhost:15672` |
| `RABBITMQ_USER` / `RABBITMQ_PASS` | `guest` / `guest` |
| `EVENTOS_CONTAINER` / `NOTIF_CONTAINER` | `eventos` / `notificaciones` |
| `FIREBASE_CREDENTIALS` | se busca un JSON de service account en esta carpeta o en la anterior |

## Seguridad

- Escucha solo en `127.0.0.1`: nadie más en la red lo ve.
- La demo guiada solo escribe en rutas fijas `users/demo-ana`, `users/demo-beto` y `groups/demo-grupo/...`.
- Solo puede apagar o encender el contenedor del consumidor.
