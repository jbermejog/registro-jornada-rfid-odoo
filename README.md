# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo

> **Trabajo Fin de Estudios del Grado en Ingeniería Informática de la Universidad Internacional de La Rioja (UNIR).**
> Autor: José Javier Bermejo González. Director: David Cuesta Gómez.
> Este proyecto se ha desarrollado como Trabajo Fin de Grado y su autor es su único responsable.

## Qué es

Sistema de registro de jornada para sectores sin centro de trabajo fijo (construcción, limpieza de instalaciones, mantenimiento). Un dispositivo portátil de empresa registra los fichajes sin conexión y los entrega más tarde a Odoo con integridad verificable.

- **Dispositivo.** ESP32-S3 con lector NFC y reloj de tiempo real. Lee tarjetas con autenticación criptográfica (MIFARE DESFire EV3 o NTAG 424 DNA) y guarda cada fichaje cifrado, con la hora del reloj interno, un número de secuencia y un hash que lo encadena con el anterior.
- **Sincronización diferida.** Cuando el dispositivo vuelve a las instalaciones y detecta la red de la empresa, envía el lote por un canal autenticado sobre TLS.
- **Módulo de Odoo.** Verifica la secuencia y el encadenado, descarta los duplicados y crea las asistencias en `hr_attendance`.

El diseño prescinde de la biometría y no requiere ningún dispositivo propiedad de la persona trabajadora.

## Estado

En desarrollo. El calendario sigue las tres entregas del TFG:

| Fase | Contenido | Estado |
|---|---|---|
| 1 | Requisitos, matriz de trazabilidad y diseño de la arquitectura | En curso |
| 2 | Protocolo, modelo de amenazas, firmware y módulo de Odoo | Pendiente |
| 3 | Banco de pruebas, prueba de usabilidad y publicación de la versión evaluada | Pendiente |

## Estructura del repositorio

| Carpeta | Contenido |
|---|---|
| `firmware/` | Firmware del dispositivo, en C sobre ESP-IDF |
| `odoo/` | Módulo de Odoo en Python |
| `banco-pruebas/` | Banco de pruebas de fiabilidad e integridad (cortes de red y de alimentación) |
| `docs/` | Documento del protocolo, modelo de amenazas y cabeceras de los ficheros fuente |

## Desarrollo seguro

El desarrollo sigue las prácticas del Secure Software Development Framework (SSDF) del NIST (SP 800-218, versión 1.1). Para comunicar una vulnerabilidad, consulta [SECURITY.md](SECURITY.md).

## Licencia

El código se distribuye bajo la **GNU Lesser General Public License, versión 3** (LGPL-3.0-or-later), la licencia habitual en el ecosistema Odoo. El texto está en [LICENSE](LICENSE), y la GNU General Public License v3, a la que la LGPL remite, en [COPYING](COPYING).

Cualquier componente de terceros que se incorpore se indicará en este fichero con su origen y su licencia.

## Componentes de terceros

Ninguno por ahora.
