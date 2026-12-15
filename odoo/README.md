# Módulo de Odoo

Módulo `registro_jornada_rfid` para Odoo Community 20, en Python, que registra los dispositivos y sus claves, recibe los lotes por un canal autenticado sobre TLS, verifica la firma, la secuencia y el hash encadenado, descarta los duplicados y crea las asistencias en `hr_attendance`. Los registros recibidos se guardan aparte y no se modifican. Se despliega con Docker Compose.

Se desarrolla en la segunda fase del trabajo (objetivo OE4). El manifiesto del módulo declarará `'license': 'LGPL-3'`.

## Puesta en marcha

Desde la carpeta `odoo/`, con Docker en marcha:

```bash
bash preparar.sh 192.168.1.50      # IP de este equipo en la red local
cp .env.example .env
docker compose run --rm odoo odoo --database=registro_jornada -i hr_attendance --stop-after-init
docker compose run --rm -T odoo odoo shell -d registro_jornada --no-http <<'EOF'
env.ref('hr_work_entry.hr_time_rule_employee_schedule').active = False
env.cr.commit()
EOF
docker compose up -d --wait
```

La segunda orden de Odoo desactiva la regla de tiempo que parte las jornadas de más de ocho horas. Hay que repetirla en cada base de datos nueva.

Abre `https://localhost:8443`. El usuario inicial es `admin` con contraseña `admin`. **Cámbiala antes de poner otra IP en `ESCUCHA_IP`.** El navegador avisa del certificado porque lo firma una autoridad de ensayo propia, `secretos/ca.crt`, que es la que se fija en el dispositivo.

Las órdenes de Odoo se lanzan con `docker compose run --rm odoo`, no con `exec`, porque `exec` no pasa por el script que carga la conexión con PostgreSQL.

Para borrar la base de datos y empezar de cero: `docker compose down -v`.

## Ficheros

| Fichero | Contenido |
|---|---|
| `docker-compose.yml` | PostgreSQL, Odoo y nginx. Solo nginx publica un puerto |
| `preparar.sh` | Genera los secretos y los certificados de ensayo |
| `postgres/10-usuario-odoo.sh` | Crea el usuario de Odoo, sin privilegios, y su base de datos |
| `config/odoo.conf`, `nginx/odoo.conf` | Configuración de Odoo y del proxy TLS 1.3 |
| `addons/` | Carpeta del módulo `registro_jornada_rfid` |

