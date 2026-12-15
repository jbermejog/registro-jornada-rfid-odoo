# Firmware del dispositivo

Firmware en C sobre ESP-IDF para ESP32-S3: lectura de tarjetas con autenticación (MIFARE DESFire EV3, con NTAG 424 DNA como contingencia), hash encadenado, firma ECDSA P-256 del lote, detección de la red de la empresa y sincronización sobre TLS 1.3.

El flujo mínimo se desarrolla en la segunda fase (objetivo OE3). El arranque seguro, el cifrado de flash y la actualización firmada se activan en la tercera, porque la grabación de los eFuses es irreversible. Los formatos y las reglas están en [docs/protocolo.md](../docs/protocolo.md).

Las claves de arranque seguro y de cifrado de flash **no se guardan en este repositorio**.
