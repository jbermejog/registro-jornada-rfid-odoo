/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include <string.h>

#include "pruebas.h"
#include "registro.h"
#include "vectores.h"

static void test_rf03_registros_del_vector(void)
{
    registro_t registro = {.clase = CLASE_FICHAJE, .secuencia = 1, .hora = 0x6955B93C, .tipo = TIPO_ENTRADA};
    uint8_t formado[REGISTRO_BYTES];
    memcpy(registro.dispositivo, dispositivo_identificador, IDENTIFICADOR_BYTES);
    memcpy(registro.tarjeta, tarjeta_seudonimo, HASH_BYTES);
    registro_forma(&registro, formado);
    TEST_ASSERT_EQUAL_MEMORY(registros_0, formado, REGISTRO_BYTES);

    registro.secuencia = 3;
    registro.hora = 0x6955B9F0;
    registro.tipo = TIPO_SALIDA;
    registro_forma(&registro, formado);
    TEST_ASSERT_EQUAL_MEMORY(registros_2, formado, REGISTRO_BYTES);

    registro = (registro_t){
        .clase = CLASE_INCIDENCIA, .secuencia = 2, .hora = 0x6955B978, .tipo = INCIDENCIA_REINICIO};
    memcpy(registro.dispositivo, dispositivo_identificador, IDENTIFICADOR_BYTES);
    registro_forma(&registro, formado);
    TEST_ASSERT_EQUAL_MEMORY(registros_1, formado, REGISTRO_BYTES);
}

static void test_rf03_cadena_del_vector(void)
{
    const uint8_t *const registros[] = {registros_0, registros_1, registros_2};
    const uint8_t *const esperados[] = {cadena_1, cadena_2, cadena_3};
    uint8_t hash[HASH_BYTES];
    TEST_ASSERT_EQUAL(ESP_OK, registro_hash_inicial(dispositivo_identificador, dispositivo_clave_publica, hash));
    TEST_ASSERT_EQUAL_MEMORY(cadena_0, hash, HASH_BYTES);
    for (int i = 0; i < 3; i++) {
        TEST_ASSERT_EQUAL(ESP_OK, registro_encadena(hash, registros[i], hash));
        TEST_ASSERT_EQUAL_MEMORY(esperados[i], hash, HASH_BYTES);
    }
}

static void test_rf04_cierre_del_vector(void)
{
    uint8_t formado[CIERRE_BYTES], hash[HASH_BYTES];
    cierre_t cierre = {.primera = 3, .ultima = 3, .secuencia_acuse = 2};
    memcpy(cierre.dispositivo, dispositivo_identificador, IDENTIFICADOR_BYTES);
    memcpy(cierre.hash_previo, cadena_2, HASH_BYTES);
    memcpy(cierre.hash_final, cadena_3, HASH_BYTES);
    cierre.hora = registro_lee_entero(lotes_1_cierre + 106, 8);
    cierre.arranques = registro_lee_entero(lotes_1_cierre + 114, 4);
    TEST_ASSERT_EQUAL(ESP_OK, cripto_sha256(&(parte_t){lotes_0_acuse, ACUSE_BYTES}, 1, hash));
    memcpy(cierre.hash_acuse, hash, HASH_BYTES);
    memcpy(cierre.reto, lotes_1_cierre + CIERRE_BYTES - RETO_BYTES, RETO_BYTES);
    registro_forma_cierre(&cierre, formado);
    TEST_ASSERT_EQUAL_MEMORY(lotes_1_cierre, formado, CIERRE_BYTES);
}

static void test_rf05_acuse_del_vector(void)
{
    acuse_t acuse;
    uint8_t alterado[ACUSE_BYTES];
    TEST_ASSERT_EQUAL(ESP_OK, registro_lee_acuse(lotes_1_acuse, &acuse));
    TEST_ASSERT_EQUAL_MEMORY(dispositivo_identificador, acuse.dispositivo, IDENTIFICADOR_BYTES);
    TEST_ASSERT_EQUAL_UINT32(3, acuse.primera);
    TEST_ASSERT_EQUAL_UINT32(3, acuse.ultima);
    TEST_ASSERT_EQUAL_UINT32(1, acuse.numero);
    TEST_ASSERT_EQUAL_MEMORY(cadena_3, acuse.hash_final, HASH_BYTES);
    TEST_ASSERT_EQUAL(ACUSE_ACEPTADO, acuse.estado);
    TEST_ASSERT_EQUAL_MEMORY(lotes_1_cierre + CIERRE_BYTES - RETO_BYTES, acuse.reto, RETO_BYTES);
    memcpy(alterado, lotes_1_acuse, ACUSE_BYTES);
    alterado[4] = 2;
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_RESPONSE, registro_lee_acuse(alterado, &acuse));
}

static void test_rf05_firma_del_servidor(void)
{
    uint8_t respuesta[ACUSE_FIRMADO_BYTES];
    memcpy(respuesta, lotes_0_respuesta, sizeof respuesta);
    TEST_ASSERT_EQUAL(ESP_OK, cripto_guarda_clave(CLAVE_SERVIDOR, servidor_clave_publica, CLAVE_PUBLICA_BYTES));
    TEST_ASSERT_EQUAL(ESP_OK, cripto_verifica(CLAVE_SERVIDOR, respuesta, ACUSE_BYTES, respuesta + ACUSE_BYTES));
    for (size_t i = 0; i < sizeof respuesta; i += 7) {
        respuesta[i] ^= 1;
        TEST_ASSERT_NOT_EQUAL(ESP_OK, cripto_verifica(CLAVE_SERVIDOR, respuesta, ACUSE_BYTES, respuesta + ACUSE_BYTES));
        respuesta[i] ^= 1;
    }
}

static void test_rf04_firma_propia(void)
{
    uint8_t publica[CLAVE_PUBLICA_BYTES], firmas[FIRMAS_BYTES];
    TEST_ASSERT_EQUAL(ESP_OK, cripto_genera_clave());
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_STATE, cripto_genera_clave());
    TEST_ASSERT_EQUAL(ESP_OK, cripto_clave_publica(CLAVE_DISPOSITIVO, publica));
    TEST_ASSERT_EQUAL(4, publica[0]);
    TEST_ASSERT_EQUAL(ESP_OK, cripto_firma(lotes_0_cierre, CIERRE_BYTES, firmas));
    TEST_ASSERT_EQUAL(ESP_OK, cripto_guarda_clave(CLAVE_SERVIDOR, publica, sizeof publica));
    TEST_ASSERT_EQUAL(ESP_OK, cripto_verifica(CLAVE_SERVIDOR, lotes_0_cierre, CIERRE_BYTES, firmas));
    TEST_ASSERT_NOT_EQUAL(ESP_OK, cripto_verifica(CLAVE_SERVIDOR, lotes_1_cierre, CIERRE_BYTES, firmas));
}

static void test_rf04_firma_determinista(void)
{
    uint8_t una[FIRMAS_BYTES], otra[FIRMAS_BYTES];
    TEST_ASSERT_EQUAL(ESP_OK, cripto_firma(lotes_0_cierre, CIERRE_BYTES, una));
    TEST_ASSERT_EQUAL(ESP_OK, cripto_firma(lotes_0_cierre, CIERRE_BYTES, otra));
    TEST_ASSERT_EQUAL_MEMORY(una, otra, FIRMAS_BYTES);
    TEST_ASSERT_EQUAL(ESP_OK, cripto_firma(lotes_1_cierre, CIERRE_BYTES, otra));
    TEST_ASSERT_NOT_EQUAL(0, memcmp(una, otra, FIRMAS_BYTES));
}

static void test_rnf05_clave_no_exportable(void)
{
    uint8_t privada[32];
    size_t escritos;
    TEST_ASSERT_EQUAL(PSA_ERROR_NOT_PERMITTED,
                      psa_export_key(CLAVE_DISPOSITIVO, privada, sizeof privada, &escritos));
}

static void test_rf01_seudonimo_del_vector(void)
{
    uint8_t seudonimo[HASH_BYTES];
    TEST_ASSERT_EQUAL(ESP_OK, cripto_guarda_clave(CLAVE_SEUDONIMO, tarjeta_clave, sizeof tarjeta_clave));
    TEST_ASSERT_EQUAL(ESP_OK, cripto_seudonimo(tarjeta_uid, seudonimo));
    TEST_ASSERT_EQUAL_MEMORY(tarjeta_seudonimo, seudonimo, HASH_BYTES);
}

void pruebas_protocolo(void)
{
    ESP_ERROR_CHECK(cripto_borra_claves());
    RUN_TEST(test_rf03_registros_del_vector);
    RUN_TEST(test_rf03_cadena_del_vector);
    RUN_TEST(test_rf04_cierre_del_vector);
    RUN_TEST(test_rf05_acuse_del_vector);
    RUN_TEST(test_rf05_firma_del_servidor);
    RUN_TEST(test_rf04_firma_propia);
    RUN_TEST(test_rf04_firma_determinista);
    RUN_TEST(test_rnf05_clave_no_exportable);
    RUN_TEST(test_rf01_seudonimo_del_vector);
}
