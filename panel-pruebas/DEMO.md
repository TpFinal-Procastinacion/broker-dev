# Guia de la demostración



```bash
# 1. Broker
cd cola-msj/broker-dev && docker compose up -d

# 2. Los dos módulos (cada uno con su .env)
cd ../Modulo-notificaciones
docker build -t notificaciones . && docker run -d --name notificaciones --env-file .env --network host notificaciones
cd ../Modulo-eventos
docker build -t mtn-eventos . && docker run -d --name eventos --env-file .env --network host mtn-eventos

# 3. El panel
cd ../broker-dev/panel-pruebas && python3 server.py
```

Abrir http://localhost:8080 y comprobar:

- Los 4 primeros recuadros del diagrama tienen el punto **verde**.
- En «Colas en RabbitMQ», las 7 colas tienen **1 consumidor**.
- Si vas a mostrar notificaciones reales: pegá el `fcmToken` de tu celular en el campo de la demo
  guiada y dejá el celular a la vista (o proyectado).
- Apretá **«Poner contadores en cero»**.

## 1. La arquitectura (1 min)

Señalar el diagrama de arriba:

> «Firestore es la fuente de datos. El **módulo de eventos** detecta cambios y publica un mensaje
> JSON en **RabbitMQ**. El **módulo de notificaciones** consume ese mensaje, confirma que lo procesó
> (ACK) y envía una notificación push. Los dos módulos no se conocen: solo se comunican a través de
> la cola.»

## 2. El flujo completo, en vivo (4 min)

Ejecutar los pasos de la **demo guiada** en orden. En cada uno mostrar:

1. Los recuadros del diagrama se iluminan de izquierda a derecha.
2. En **Actividad en vivo** aparecen tres líneas: *Detectado* (Firestore) → *Publicado en cola*
   (productor) → *Procesado* (consumidor).
3. Si cargaste el token, llega la notificación al celular.

| Paso | Qué decir |
|---|---|
| 1 · Preparar | «Creo dos usuarios de prueba, Ana y Beto, y un grupo.» |
| 2 · Beto se une | «Al entrar Beto, el sistema le avisa a Ana, pero no a Beto.» |
| 3 · Empieza un desafío | «Un mismo evento genera una notificación para cada miembro.» |
| 4 · Hito de racha | «Ana llegó a 7 días: el evento lleva el dato en el JSON.» |
| 5 · Ranking | «Solo se avisa a quien bajó de posición.» |
| 6 · Racha rota | «Se detecta la *transición* (bajó la racha), no cualquier cambio.» |
| 7 · Fin del desafío | «Se felicita solo al ganador.» |
| 8 · Racha en riesgo | «Este evento no nace de un cambio sino de un horario; acá lo forzamos.» |

## 3. Los mensajes no se pierden (2 min)

En **Prueba de resiliencia**:

1. **Apagar consumidor**: el punto del módulo de notificaciones se pone en rojo y las colas quedan
   con 0 consumidores.
2. Ejecutar 2 o 3 pasos de la demo (o publicar a mano). Mostrar que el contador de **RabbitMQ
   «esperando en la cola»** sube y que los eventos se detectan y publican, pero no se procesan.
3. **Encender consumidor**: en unos segundos el contador vuelve a 0 y aparecen todos como
   *Procesado* en la actividad.

> «La cola desacopla los servicios: si el consumidor se cae, los mensajes esperan en RabbitMQ
> (colas durables, mensajes persistentes) y se procesan cuando vuelve.»

## 4. Manejo de errores (1 min)

En **Publicar un mensaje a mano**: «Cargar JSON inválido» → **Publicar**.

En la actividad aparece **Rechazado: JSON inválido**:

> «El consumidor no se rompe con un mensaje corrupto: lo rechaza (NACK sin reencolar) y sigue con
> los demás.»

## 5. Evidencia extra (opcional)

- **Panel oficial de RabbitMQ**: http://localhost:15672 (guest/guest), pestaña *Queues*. Muestra las
  mismas colas y los gráficos de mensajes por segundo; sirve como prueba independiente del panel.
- **Tests automáticos**: 118 en el módulo de eventos y 81 en el de notificaciones.
  ```bash
  cd Modulo-eventos && mvn test          # o con Docker si no hay Maven instalado
  cd Modulo-notificaciones && mvn test
  ```
- **Logs crudos**: al final del panel, «Logs crudos de los contenedores», para mostrar que la
  actividad sale de los logs reales.

## Al terminar

Ejecutar el paso **9 · Limpiar** (borra los datos de demo de Firestore) y:

```bash
docker rm -f notificaciones eventos
cd cola-msj/broker-dev && docker compose stop
```
