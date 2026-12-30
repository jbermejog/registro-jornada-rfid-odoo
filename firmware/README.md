# Firmware del dispositivo

Firmware en C sobre ESP-IDF 6.1.1 para ESP32-S3-WROOM-1 N16R8: autenticación de la tarjeta MIFARE DESFire EV3, registro encadenado en flash, firma ECDSA P-256 del lote y sincronización sobre TLS 1.3. Los formatos y las reglas están en [docs/protocolo.md](../docs/protocolo.md).

**Estado.** Compila y pasa sus pruebas en QEMU. En la placa se han comprobado, entre el 27 y el 30 de diciembre de 2026 con el commit `af6bb19`, el alta, el fichaje con una DESFire EV3, la sincronización automática por WiFi, también con mala cobertura (-79 dBm), el contraste de la hora con `ntp.roa.es`, los desfases de 90 y 130 s, la recuperación tras cortar la alimentación con el fichaje ya confirmado y el rechazo de una MIFARE Classic y de una DESFire sin preparar. Un Flipper Zero no pudo leer la tarjeta preparada para clonarla, y la placa rechazó una copia de su UID. Con una versión de ensayo se forzaron además los cortes de los puntos 1, 2, 8 y 10 del protocolo, sin perder ni duplicar fichajes confirmados. Faltan la pantalla de 128 x 64, el aviso en pantalla con un desfase de 130 s, el consumo y las series con cortes aleatorios.

**Aún no protege los secretos guardados.** El arranque seguro, el cifrado de flash y la actualización firmada llegan en la tercera fase, porque grabar los eFuses es irreversible. Hasta entonces, solo claves y tarjetas de ensayo. Las claves de arranque seguro y de cifrado de flash **no se guardan en este repositorio**.

## Componentes

| Componente | Función |
|---|---|
| `registro` | Bytes del registro, el cierre y el acuse, y cadena de hash |
| `cripto` | Claves no exportables en PSA Crypto, firma, verificación y seudónimo |
| `almacen` | Registros y último acuse en flash, con recuperación tras un corte |
| `reloj` | DS3231, incidencias de reloj y límite de ajuste |
| `lector` | PN532 por SPI, preparación de tarjetas, autenticación AES y lectura del UID real |
| `interfaz` | Pantalla y botón |
| `red`, `sincroniza` | WiFi solo mientras hay algo que enviar, entrega del lote y contraste de la hora con NTP |
| `alimentacion` | Detección opcional de los 5 V del cargador |
| `alta`, `configuracion` | Consola del puerto serie y datos del alta |

## Conexiones

Son una propuesta. Se cambian con `idf.py menuconfig`, sin tocar el código.

| Módulo | Señal | GPIO |
|---|---|---|
| PN532 (SPI) | SCK, MISO, MOSI, SS, RST | 12, 13, 11, 10, 14 |
| DS3231 y pantalla SSD1306 (I2C) | SDA, SCL | 8, 9 |
| Botón, a masa | | 4 |
| 5 V del cargador, opcional | Divisor de 100 kΩ a los 5 V y 150 kΩ a masa | 5, sin activar |

RST va al pin RSTPDN del PN532, no a RSTO, que es una salida.

El divisor avisa de que se ha enchufado el cargador, para buscar la red sin esperar. Se activa poniendo 5 en `ALIMENTACION_GPIO` en `idf.py menuconfig`, «Alimentación externa». Toma la tensión en la **entrada** del cargador, no en la salida de un elevador, que siempre tiene 5 V. Con esos valores el pin recibe 3,0 V a 5,0 V y 3,3 V a 5,5 V. **Nunca conectes los 5 V directamente al pin.**

La pantalla es de 128 x 64 puntos. Para una de 128 x 32 se activa `INTERFAZ_PANTALLA_BAJA` en `idf.py menuconfig`.

La PSRAM ocupa los GPIO 35 a 37. Se evitan también los de arranque (0, 3, 45 y 46), USB (19 y 20) y el puerto serie (43 y 44).

## Compilar y grabar

Con el entorno de ESP-IDF activado:

```bash
idf.py build
idf.py -p PUERTO flash monitor
```

La flash tiene dos espacios de 3 MB para el programa, `ota_0` y `ota_1`, y arranca el primero. La descarga de actualizaciones llega en la tercera fase. Si la placa se grabó con la tabla de particiones anterior, ejecuta `idf.py erase-flash` y repite el alta, porque los fichajes cambian de sitio.

## Alta

En la consola del puerto UART, en este orden. Los valores binarios van en hexadecimal y minúsculas.

```text
alta
carga servidor CLAVE_PUBLICA_04XY
carga seudonimo CLAVE_DE_32_BYTES
carga tarjeta CLAVE_DE_16_BYTES
carga aplicacion AID_DE_3_BYTES
carga ca CERTIFICADO_DER
carga url https://192.168.1.50
carga red NOMBRE
carga clave_red CLAVE
hora SEGUNDOS_UTC
```

Registra el dispositivo en Odoo después de `alta` y antes de `carga red`. Si busca la red sin estar registrado, el servidor lo rechaza y la sincronización se detiene.

`alta` genera la clave con la fuente de entropía interna del chip encendida, porque la radio está apagada y [ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32s3/api-reference/system/random.html) solo garantiza números aleatorios con una de las dos. Muestra el identificador, la clave pública y la huella que se registran en Odoo. El AID va en el orden en que viaja a la tarjeta, con el byte menos significativo primero. `estado`, que separa los registros pendientes de los fichajes, `sincroniza` y `exporta` sirven para el mantenimiento, y `baja` borra la identidad si no queda nada pendiente.

Hasta el primer acuse verificado se puede corregir cualquier dato. Después, `carga` solo admite `red` y `clave_red`, y lo demás responde `ESP_ERR_NOT_ALLOWED`. Para cambiar las claves, la aplicación, la CA o la URL hay que sincronizar lo pendiente, ejecutar `baja` y repetir el alta.

## Tarjetas

Una DESFire de fábrica no sirve hasta prepararla. Con el alta hecha, escribe la orden y acerca la tarjeta antes de 10 s:

```text
prepara CLAVE_DE_16_BYTES
```

La clave es la misma que se dio en `carga tarjeta`. Hay que repetirla porque el dispositivo no puede leer la que guarda, y si no coincide no toca la tarjeta. La orden crea la aplicación, cambia la clave de fábrica, comprueba el resultado y muestra el UID, que Odoo pide para asignar la tarjeta. Se puede repetir sobre una tarjeta ya preparada o tras un corte.

La clave maestra de la tarjeta sigue siendo la de fábrica: quien la tenga en la mano puede borrarla, pero no clonarla.

## Uso

El botón abre el fichaje y alterna entre entrada y salida. La pantalla muestra también los fichajes pendientes de enviar, `PEND 12`, o `ERROR SINC` si falló la sincronización. Para consultarlos basta con pulsar y esperar 10 s sin acercar la tarjeta. En la pantalla de 128 x 32 solo aparecen después de fichar. Después se acerca la tarjeta. «CORRECTO» solo aparece cuando el registro está escrito y releído.

El dispositivo busca la red cada 5 min mientras hay registros pendientes. El intervalo, de 1 a 60 min, se cambia en `idf.py menuconfig`, «Sincronización». Si la red aparece y la entrega falla, la repite una vez a los 30 s. Al enchufar el cargador, si está montado el divisor, busca en el momento.

Envía lotes de hasta 250 registros, `SINCRONIZA_LOTE_MAXIMO` en el mismo menú, y como mucho cuatro por sesión. El resto sale en el ciclo siguiente.

La búsqueda es pasiva, para no difundir la MAC ni el nombre de la red fuera de la empresa. **La red no puede tener el nombre oculto.** Después de entregar el lote, contrasta la hora con `ntp.roa.es`, que necesita DNS y salida por UDP 123.

La sincronización se detiene, hasta la orden `sincroniza`, un reinicio o el aviso del cargador, si el servidor lo rechaza o si el lote no coincide tres veces.

## Consumo

Entre fichajes, el ESP32-S3 pasa a reposo ligero, del que sale con el botón o para sincronizar, y el PN532 queda en bajo consumo. La consola solo atiende durante los 5 minutos siguientes al arranque o a la última orden. Después hay que reiniciar el dispositivo para usarla.

QEMU no emula el reposo, así que el consumo está pendiente de medir en la placa (RNF-04).

## Pruebas

```bash
pruebas/ejecuta.sh
```

Comprueba en QEMU los vectores del protocolo, los cortes de escritura, el reloj y la autenticación y la preparación de la tarjeta. Las dos últimas usan una [traza pública](https://stackoverflow.com/questions/38283998). La lectura del UID se comprueba con una respuesta calculada aparte, porque no se ha encontrado una traza publicada.

El firmware completo se prueba contra un Odoo desechable, con Docker y `odoo/secretos/` creado para una IP de red local:

```bash
pruebas/compila_qemu.sh
cd pruebas
uv run --no-project --with cryptography python3 -m unittest -v prueba_sincroniza
```

La prueba incluye un servidor NTP de ensayo en la IP 192.168.1.42, que está fijada en `sdkconfig.qemu`. Si `odoo/secretos/` se creó para otra IP, cámbiala también ahí.

## Cifrado de la flash

`sdkconfig.cifrado` activa el cifrado de la flash y de NVS. **No lo uses en una placa hasta la tercera fase: en el primer arranque quema eFuses y no tiene vuelta atrás.** En QEMU los eFuses son un fichero:

```bash
pruebas/compila_qemu.sh cifrado
cd pruebas
uv run --no-project --with cryptography python3 -m unittest -v prueba_cifrado
```

La prueba vuelca la flash y comprueba que no se leen los registros, las claves, la red ni el programa, y que los datos siguen ahí tras reiniciar.
