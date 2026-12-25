/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "ntp.h"

#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#include "esp_random.h"
#include "esp_timer.h"
#include "netdb.h"

#define PUERTO "123"
#define PETICION_V4_CLIENTE 0x23
#define MODO_SERVIDOR 4
#define SIN_SINCRONIZAR 3
#define ESTRATO_MAXIMO 15
#define DESDE_1900 2208988800LL
#define ERA (1LL << 32)

/** Convierte una marca de 64 bits en microsegundos UTC. Desde 2036 empieza otra era. */
static int64_t lee_marca(const uint8_t *marca)
{
    uint32_t segundos = 0, fraccion = 0;
    for (int i = 0; i < 4; i++) {
        segundos = segundos << 8 | marca[i];
        fraccion = fraccion << 8 | marca[i + 4];
    }
    int64_t completos = segundos + (segundos & 0x80000000 ? 0 : ERA) - DESDE_1900;
    return completos * 1000000 + (int64_t)((uint64_t)fraccion * 1000000 >> 32);
}

esp_err_t ntp_interpreta(const uint8_t respuesta[NTP_BYTES], const uint8_t origen[NTP_MARCA_BYTES],
                         int64_t transcurrido_us, int64_t *hora_ms)
{
    uint8_t estrato = respuesta[1];
    if ((respuesta[0] & 7) != MODO_SERVIDOR || respuesta[0] >> 6 == SIN_SINCRONIZAR
        || estrato == 0 || estrato > ESTRATO_MAXIMO
        || memcmp(respuesta + 24, origen, NTP_MARCA_BYTES) != 0) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    int64_t envio = lee_marca(respuesta + 40);
    int64_t retardo = transcurrido_us - (envio - lee_marca(respuesta + 32));
    if (retardo < 0 || retardo > transcurrido_us) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    *hora_ms = (envio + retardo / 2) / 1000;
    return ESP_OK;
}

esp_err_t ntp_hora(const char *servidor, int espera_ms, int64_t *hora_ms)
{
    const struct addrinfo busca = {.ai_family = AF_INET, .ai_socktype = SOCK_DGRAM};
    const struct timeval espera = {.tv_sec = espera_ms / 1000, .tv_usec = espera_ms % 1000 * 1000};
    struct addrinfo *direccion;
    /* La hora de envío va vacía salvo una marca aleatoria, que un tercero sin acceso a la red no conoce. */
    uint8_t mensaje[NTP_BYTES] = {PETICION_V4_CLIENTE}, origen[NTP_MARCA_BYTES];
    if (getaddrinfo(servidor, PUERTO, &busca, &direccion) != 0) {
        return ESP_ERR_NOT_FOUND;
    }
    esp_err_t resultado = ESP_FAIL;
    int enchufe = socket(AF_INET, SOCK_DGRAM, 0);
    esp_fill_random(origen, sizeof origen);
    memcpy(mensaje + 40, origen, sizeof origen);
    if (enchufe >= 0 && setsockopt(enchufe, SOL_SOCKET, SO_RCVTIMEO, &espera, sizeof espera) == 0
        && connect(enchufe, direccion->ai_addr, direccion->ai_addrlen) == 0) {
        int64_t inicio = esp_timer_get_time();
        resultado = ESP_ERR_TIMEOUT;
        if (send(enchufe, mensaje, sizeof mensaje, 0) == sizeof mensaje
            && recv(enchufe, mensaje, sizeof mensaje, 0) == sizeof mensaje) {
            resultado = ntp_interpreta(mensaje, origen, esp_timer_get_time() - inicio, hora_ms);
        }
    }
    if (enchufe >= 0) {
        close(enchufe);
    }
    freeaddrinfo(direccion);
    return resultado;
}
