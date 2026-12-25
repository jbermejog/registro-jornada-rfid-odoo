/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include <string.h>

#include "ntp.h"
#include "pruebas.h"
#include "sincroniza.h"

#define DESDE_1900 2208988800ULL
#define BASE_S 1798221710LL

static const uint8_t origen[NTP_MARCA_BYTES] = {1, 2, 3, 4, 5, 6, 7, 8};

/** Escribe una marca de NTP a partir de los milisegundos UTC. */
static void pon_marca(uint8_t *salida, int64_t ms)
{
    registro_escribe_entero(salida, (uint32_t)(ms / 1000 + DESDE_1900), 4);
    registro_escribe_entero(salida + 4, ((uint64_t)(ms % 1000) << 32) / 1000, 4);
}

static void forma(uint8_t respuesta[NTP_BYTES], int64_t recepcion_ms, int64_t envio_ms)
{
    memset(respuesta, 0, NTP_BYTES);
    respuesta[0] = 0x24;
    respuesta[1] = 1;
    memcpy(respuesta + 24, origen, sizeof origen);
    pon_marca(respuesta + 32, recepcion_ms);
    pon_marca(respuesta + 40, envio_ms);
}

static void test_rf09_ntp_compensa_el_retardo(void)
{
    uint8_t respuesta[NTP_BYTES];
    int64_t hora;
    forma(respuesta, BASE_S * 1000 + 100, BASE_S * 1000 + 300);
    TEST_ASSERT_EQUAL(ESP_OK, ntp_interpreta(respuesta, origen, 1000000, &hora));
    TEST_ASSERT_INT_WITHIN(1, 700, hora - BASE_S * 1000);
    int64_t segunda_era = 2085978496LL + 86400;
    forma(respuesta, segunda_era * 1000, segunda_era * 1000);
    TEST_ASSERT_EQUAL(ESP_OK, ntp_interpreta(respuesta, origen, 0, &hora));
    TEST_ASSERT_TRUE(llabs(hora - segunda_era * 1000) <= 1);
}

static void test_rf09_ntp_rechaza_respuestas_ajenas(void)
{
    const struct {
        int posicion;
        uint8_t valor;
    } cambios[] = {{0, 0x23}, {0, 0xE4}, {1, 0}, {1, 16}, {24, 9}, {31, 9}};
    uint8_t respuesta[NTP_BYTES];
    int64_t hora;
    for (size_t i = 0; i < sizeof cambios / sizeof *cambios; i++) {
        forma(respuesta, BASE_S * 1000, BASE_S * 1000);
        respuesta[cambios[i].posicion] = cambios[i].valor;
        TEST_ASSERT_EQUAL(ESP_ERR_INVALID_RESPONSE, ntp_interpreta(respuesta, origen, 1000, &hora));
    }
    forma(respuesta, BASE_S * 1000, BASE_S * 1000 + 500);
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_RESPONSE, ntp_interpreta(respuesta, origen, 1000, &hora));
}

static void test_rf09_contraste_con_odoo(void)
{
    int64_t desfase = 77;
    TEST_ASSERT_EQUAL(ESP_OK, sincroniza_contrasta(BASE_S * 1000 + 5000, BASE_S * 1000, BASE_S - 40, &desfase));
    TEST_ASSERT_EQUAL(45, desfase);
    desfase = 77;
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_RESPONSE,
                      sincroniza_contrasta(BASE_S * 1000 - 5001, BASE_S * 1000, BASE_S, &desfase));
    TEST_ASSERT_EQUAL(77, desfase);
}

void pruebas_ntp(void)
{
    RUN_TEST(test_rf09_ntp_compensa_el_retardo);
    RUN_TEST(test_rf09_ntp_rechaza_respuestas_ajenas);
    RUN_TEST(test_rf09_contraste_con_odoo);
}
