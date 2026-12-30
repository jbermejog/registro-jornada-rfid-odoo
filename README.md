# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo

> **Trabajo Fin de Estudios del Grado en Ingeniería Informática de la Universidad Internacional de La Rioja (UNIR).**
> Autor: José Javier Bermejo González. Director: David Cuesta Gómez.
> Este proyecto se ha desarrollado como Trabajo Fin de Grado y su autor es su único responsable.

## Qué es

Sistema de registro de jornada para sectores sin centro de trabajo fijo (construcción, limpieza de instalaciones, mantenimiento). Un dispositivo portátil de empresa registra los fichajes sin conexión y los entrega más tarde a Odoo con integridad verificable.

- **Dispositivo.** ESP32-S3 con lector NFC y reloj de tiempo real. Lee tarjetas MIFARE DESFire EV3 con autenticación criptográfica (NTAG 424 DNA queda como contingencia) y guarda cada fichaje con la hora del reloj interno, un número de secuencia y un hash que lo encadena con el anterior. La memoria se cifra (RNF-05) con el cifrado de flash del ESP32-S3, que ya está implementado y probado en el emulador y se activa en la placa en la fase 3.
- **Sincronización diferida.** Cuando el dispositivo vuelve a las instalaciones y detecta la red de la empresa, envía el lote firmado con ECDSA P-256 sobre TLS 1.3. Solo borra los fichajes tras un acuse firmado por el servidor.
- **Módulo de Odoo.** Funciona sobre Odoo Community 20. Verifica la firma, la secuencia y el encadenado, descarta los duplicados y crea las asistencias en `hr_attendance`. Los lotes que no enlazan quedan en cuarentena.

El diseño prescinde de la biometría y no requiere ningún dispositivo propiedad de la persona trabajadora.

## Estado

En desarrollo. Un fichaje real recorre ya el sistema completo, desde la tarjeta hasta la asistencia en Odoo. Se comprobó el 27 y el 28 de diciembre de 2026 con el prototipo y el commit `af6bb19`: 18 registros recibidos, sin huecos ni repeticiones. Lo que falta por probar en la placa está en el [README del firmware](firmware/README.md).

La integración continua ejecuta en cada cambio las pruebas del modelo, del verificador, del módulo y del firmware en el emulador. También publica la cobertura del módulo de Odoo, que es del 97,3 % (734 de 754 sentencias, commit `c4d4775`), y falla si baja del 80 %. Las pruebas del simulador se ejecutan aparte.

El calendario sigue las tres entregas del TFG:

| Fase | Contenido | Estado |
|---|---|---|
| 1 | Requisitos, matriz de trazabilidad y diseño de la arquitectura | Completada |
| 2 | Protocolo, modelo de amenazas, evaluación de impacto, flujo mínimo de firmware y módulo de Odoo, y primeras medidas en la placa | En curso. Construida, con medidas pendientes |
| 3 | Arranque seguro, cifrado de flash, actualización firmada, clave por tarjeta, firma poscuántica, rotación de las credenciales de red, exportación para la Inspección de Trabajo, lista de materiales de software, carcasa, banco de pruebas, prueba de usabilidad y publicación de la versión evaluada | Pendiente |

## Estructura del repositorio

| Carpeta | Contenido |
|---|---|
| `firmware/` | Firmware del dispositivo, en C sobre ESP-IDF |
| `odoo/` | Módulo de Odoo en Python y su despliegue con Docker Compose |
| `banco-pruebas/` | Modelo del protocolo, simulador del dispositivo, verificador independiente de los registros, ensayo de deriva del reloj y banco de pruebas de fiabilidad e integridad |
| `docs/` | [Protocolo](docs/protocolo.md), [modelo de amenazas](docs/modelo-amenazas.md), [evaluación de impacto](docs/eipd.md) y cabeceras de los ficheros fuente |

## Aviso

Hasta completar la fase 3, el cifrado de la memoria no está activado en la placa, porque exige grabar eFuses de forma irreversible. Usa solo claves, tarjetas y datos de ensayo.

## Desarrollo seguro

El desarrollo sigue las prácticas del Secure Software Development Framework (SSDF) del NIST (SP 800-218, versión 1.1). Para comunicar una vulnerabilidad, consulta [SECURITY.md](SECURITY.md).

## Licencia

El código se distribuye bajo la **GNU Lesser General Public License, versión 3** (LGPL-3.0-or-later), la licencia habitual en el ecosistema Odoo. El texto está en [LICENSE](LICENSE), y la GNU General Public License v3, a la que la LGPL remite, en [COPYING](COPYING).

Cualquier componente de terceros que se incorpore se indicará en este fichero con su origen y su licencia.

## Componentes de terceros

Ninguno se incluye en el repositorio. Se descargan al compilar, al desplegar o al ejecutar las pruebas.

| Componente | Uso | Licencia |
|---|---|---|
| [cryptography](https://github.com/pyca/cryptography) | Firmas y claves en el modelo, el simulador, el verificador y las pruebas. El módulo usa la que trae la imagen de Odoo | Apache-2.0 o BSD-3-Clause |
| [pyserial](https://github.com/pyserial/pyserial) | Consola serie en el ensayo de deriva | BSD-3-Clause |
| [coverage](https://github.com/coveragepy/coveragepy) 7.18.1 | Cobertura de las pruebas del módulo | Apache-2.0 |
| [ESP-IDF](https://github.com/espressif/esp-idf) 6.1.1 | Sistema base del firmware, con FreeRTOS, lwIP y Mbed TLS | Apache-2.0 y las de cada componente |
| [jef-sure/pn532](https://components.espressif.com/components/jef-sure/pn532) 0.8.2 | Controlador del lector PN532 | MIT |
| [Odoo Community](https://github.com/odoo/odoo) 20, imagen `20.0-20261215` | Servidor en el que se instala el módulo | LGPL-3.0 |
| [PostgreSQL](https://www.postgresql.org/) 16.16 | Base de datos | PostgreSQL License |
| [nginx](https://nginx.org/) 1.31.11 | Entrada HTTPS y límite de peticiones | BSD-2-Clause |


