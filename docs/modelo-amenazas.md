# Modelo de amenazas STRIDE, versión 1

> Documento de diseño del Trabajo Fin de Estudios. Los identificadores RF y RNF corresponden a los requisitos del anexo A de la memoria, y las fases, a las tres entregas del TFG.

Analiza el diseño de [protocolo.md](protocolo.md).

## 1. Atacantes considerados

| Id | Atacante | Qué puede hacer |
|---|---|---|
| E | Externo en la red WiFi | Escuchar, suplantar el punto de acceso, enviar tráfico |
| L | Ladrón del dispositivo | Acceso físico sin límite de tiempo |
| T | Persona trabajadora | Usar el dispositivo y las tarjetas |
| A | Empresa, como administradora de Odoo | Control del servidor, de la base de datos y de sus copias |

La empresa se trata como atacante porque tiene interés directo en el contenido del registro y administra el servidor que lo guarda.

## 2. Flujo de datos y límites de confianza

```mermaid
flowchart LR
    T[Tarjeta] -->|NFC| D
    subgraph LD[Límite del dispositivo]
        D[Firmware] --> F[(Flash)]
        R[RTC] --> D
    end
    D -->|TLS 1.3| N
    subgraph LS[Límite del servidor, bajo control de la empresa]
        N[nginx] --> O[Módulo de Odoo]
        O --> P[(PostgreSQL)]
    end
    O --> I[Inspección de Trabajo]
```

## 3. Amenazas

Estados: **M2** se mitiga en la fase 2, **M3** se mitiga en la fase 3, **R** riesgo residual aceptado con justificación.

### Suplantación

| Id | Amenaza | Atacante | Tratamiento | Requisito | Estado |
|---|---|---|---|---|---|
| AM-01 | Un equipo falso envía lotes | E | Firma del dispositivo y alta previa | RF-03, RNF-02, RNF-10 | M2 |
| AM-02 | Un servidor falso recoge los fichajes y provoca su borrado | E | CA fijada en el dispositivo y acuse firmado | RNF-06, RF-07 | M2 |
| AM-03 | Se ficha con una tarjeta clonada | T | Autenticación criptográfica de la tarjeta | RF-12 | M2 |
| AM-04 | Una persona ficha con la tarjeta de otra | T | Sin control técnico. La biometría lo evitaría, pero se descarta por protección de datos. Queda el control del encargado | RNF-17 | R |
| AM-05 | La empresa da de alta una clave pública que no es la del dispositivo | A | Huella visible en la consola serie y acta de alta firmada con la representación de los trabajadores | RF-11 | R |

### Manipulación

| Id | Amenaza | Atacante | Tratamiento | Requisito | Estado |
|---|---|---|---|---|---|
| AM-06 | Se altera el lote en tránsito | E | Firma del cierre y cadena. No se acusa lo que no coincide | RF-03, RF-07 | M2 |
| AM-07 | Se reescribe la cadena en la flash antes de firmar | L, A | Cifrado de flash y arranque seguro | RNF-05, RNF-09 | M3 |
| AM-08 | Se modifican registros en PostgreSQL | A | La firma guardada permite comprobarlos con la clave pública del acta de alta y un [verificador](../banco-pruebas/verificador/README.md) que no depende de Odoo | RF-03, RF-08 | M2 |
| AM-09 | Se restaura una copia antigua de Odoo | A | El lote incluye el último acuse del servidor | RF-04, RF-08 | M2 |
| AM-10 | El servidor desplaza el reloj en pasos pequeños y repetidos | A | Límite de 120 s por ajuste y de 120 s acumulados en 30 días (apartado 4), y contraste con NTP cuando hay salida a Internet | RF-09 | M2 |
| AM-11 | Se manipula el RTC o su pila | L, T | Incidencia en Odoo si el reloj se para, se cambia o retrocede, contador de arranques y desfase medido. No se impide, se detecta | RF-09 | R |
| AM-12 | Se carga un firmware modificado | L, A | Arranque seguro y actualización firmada | RNF-09 | M3 |

### Repudio

| Id | Amenaza | Atacante | Tratamiento | Requisito | Estado |
|---|---|---|---|---|---|
| AM-13 | Una persona niega haber fichado | T | Tarjeta autenticada y registro firmado. No prueba quién llevaba la tarjeta | RF-03, RF-12 | R |
| AM-14 | La empresa niega haber recibido un lote o lo borra | A | El dispositivo conserva el último acuse firmado, que cubre toda la cadena anterior. Se pierde la prueba si la empresa destruye el dispositivo | RF-07, RF-08 | R |
| AM-15 | Se resuelve una cuarentena sin dejar rastro | A | Permiso propio, motivo obligatorio y auditoría | RF-08 | M2 |

### Revelación de información

| Id | Amenaza | Atacante | Tratamiento | Requisito | Estado |
|---|---|---|---|---|---|
| AM-16 | Se captura el tráfico | E | TLS 1.3 | RNF-06 | M2 |
| AM-17 | Se vuelca la flash y se leen los fichajes o la clave de firma | L | Cifrado de flash, del almacén de claves (NVS) y seudónimos. Implementado y probado en QEMU, sin grabar en la placa | RNF-05, RNF-07 | M3 |
| AM-18 | Se extraen las credenciales WiFi | L | NVS cifrado (implementado y probado en QEMU, sin grabar en la placa), rotación y baja del dispositivo | RNF-05, RF-13 | M3 |
| AM-19 | Se extrae la clave de las tarjetas de un dispositivo robado | L | Clave distinta por tarjeta, derivada de un secreto en eFuse que el software no puede leer (apartado 5) | RF-12 | M3 |
| AM-20 | Un usuario de Odoo consulta fichajes sin necesitarlo | A | Grupos de permisos y borrado a los cuatro años con aprobación | RNF-07, RNF-14 | M2 |
| AM-29 | Se sigue al dispositivo por sus sondeos WiFi, o se identifica por ellos a la empresa | E | Búsqueda pasiva, que no emite nada hasta oír la red de la empresa, y nombre de red neutro (protocolo, apartado 7) | RNF-11 | M2 |

### Denegación de servicio

| Id | Amenaza | Atacante | Tratamiento | Requisito | Estado |
|---|---|---|---|---|---|
| AM-21 | Se llena la memoria por falta de sincronización | T | Un megabyte guarda unos 9.200 registros. Aviso en pantalla al 80 % | RF-02, RF-10 | M2 |
| AM-22 | Se envían lotes basura al servidor | E | Tamaño máximo, verificación de firma antes de guardar y límite de peticiones en nginx, también con barra final o prefijo de idioma | RNF-11 | M2 |
| AM-23 | Se bloquea la red WiFi | E | El dispositivo conserva los fichajes y reintenta | RF-02, RF-07 | M2 |
| AM-24 | Avería, pérdida o robo con fichajes sin sincronizar | L | Sincronización diaria, que limita la pérdida a una jornada | RF-06 | R |

### Elevación de privilegios

| Id | Amenaza | Atacante | Tratamiento | Requisito | Estado |
|---|---|---|---|---|---|
| AM-25 | Un usuario sin permiso resuelve cuarentenas o da de alta dispositivos | A | Grupos separados, comprobados en el servidor | RF-08, RF-11 | M2 |
| AM-26 | Se inyecta código por el punto de recepción | E | Formato binario de longitud fija, validación previa y acceso a datos mediante el ORM | RNF-13 | M2 |
| AM-27 | Se usa JTAG o el puerto serie para controlar el dispositivo | L | Claves, CA y URL bloqueadas en la consola tras el primer acuse (fase 2). Desactivación de la depuración al grabar los eFuses | RNF-09, RF-11 | M3 |

### Amenaza cuántica

| Id | Amenaza | Atacante | Tratamiento | Requisito | Estado |
|---|---|---|---|---|---|
| AM-28 | Un ordenador cuántico permite falsificar firmas ECDSA durante la conservación del registro | A | Firma híbrida con ML-DSA. El formato ya la admite | RF-03 | M3 |

## 4. Hallazgo sobre el ajuste del reloj (AM-10)

El límite de 120 s se aplica a cada sincronización. Con una sincronización diaria, un servidor manipulado podría mover el reloj **una hora en 30 días** sin superar nunca el límite. Los ajustes quedan anotados en la cadena y cada uno abre una incidencia en Odoo, pero la revisa la propia empresa.

Un DS3231 dentro de especificación, a ±3,5 ppm, se desvía unos 9 s en 30 días. Por eso existe un segundo límite, **120 s acumulados en 30 días**, que comprueba el propio dispositivo. Al superarlo no ajusta el reloj, muestra error y exige el puerto serie.

El contraste con NTP añade una referencia ajena a la empresa. Si la hora de Odoo se aparta más de 5 s de la del Real Instituto y Observatorio de la Armada, el dispositivo no corrige el reloj. Solo actúa cuando NTP responde, de modo que quien controle la red puede anularlo cortando esa respuesta, y entonces quedan los límites anteriores.

## 5. Clave de las tarjetas (AM-19)

Se implementa en la fase 3.

```
clave de tarjeta = primeros 16 bytes de HMAC-SHA-256(secreto en eFuse, "CARD1" || aplicación || número de clave || UID)
```

**Comprobación en el manual técnico del ESP32-S3 (v1.8).**

| Aspecto | Página | Contenido |
|---|---|---|
| El programa lee el resultado | 883 y 884 | En modo ascendente el usuario aporta el mensaje y lee el resultado del cálculo |
| Clave protegida | 883 y 885 | Clave de 256 bits en un bloque de eFuse, que se configura con protección de lectura |
| Propósito de la clave | 885, tabla 21.2-1 | `EFUSE_KEY_PURPOSE_HMAC_UP`, valor 8. Si no coincide, el módulo no calcula |
| Uso interno de claves protegidas | 417, apartado 5.3.1.2 | Un bloque protegido no puede leerse, pero el hardware criptográfico lo sigue usando si su propósito está bien asignado |

En ESP-IDF actual se usa con `psa_mac_compute()`, que exige pasar el mensaje completo en una sola llamada.

**Límites.**
- Todos los dispositivos que leen las mismas tarjetas comparten el secreto. Extraerlo de uno exige atacar físicamente el chip, pero comprometería todas las tarjetas.
- Un firmware modificado podría pedir al periférico la clave de cualquier tarjeta sin leer el secreto. Por eso esta medida depende del arranque seguro (AM-12).
- **Orden de grabación, irreversible.** Después de activar el arranque seguro ya no se pueden proteger claves contra lectura (guía de ESP-IDF, Secure Boot V2). El secreto de las tarjetas se graba y se protege **antes**. Al revés, quedaría legible para siempre.
- El chip tiene seis bloques de clave. El diseño necesita al menos tres: arranque seguro, cifrado de flash y este secreto. El último de ellos, KEY5, no sirve para el cifrado de flash por una errata.

## 6. Situación hasta la fase 3

Las amenazas M3 siguen abiertas en la fase 2, porque dependen de eFuses irreversibles o de trabajo planificado para después. Hasta entonces el sistema se usa solo con claves, tarjetas y datos de ensayo.
