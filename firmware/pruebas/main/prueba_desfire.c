/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include <string.h>

#include "desfire.h"
#include "pruebas.h"
#include "vectores.h"

typedef struct {
    const uint8_t *esperada;
    size_t longitud;
    const uint8_t *respuesta;
    size_t recibidos;
} intercambio_t;

static const uint8_t aplicacion[] = {1, 2, 3};
static const uint8_t aleatorio[] = {
    0x73, 0xAE, 0x5D, 0x30, 0x17, 0x42, 0x21, 0x64, 0xFB, 0x16, 0x25, 0xD8, 0x1F, 0x2A, 0x69, 0x8C};
static const uint8_t sesion[] = {
    0x73, 0xAE, 0x5D, 0x30, 0x1F, 0x45, 0x19, 0x27, 0x1F, 0x2A, 0x69, 0x8C, 0xEF, 0x69, 0x76, 0x04};
static const uint8_t selecciona[] = {0x90, 0x5A, 0, 0, 3, 1, 2, 3, 0};
static const uint8_t correcto[] = {0x91, 0x00};
static const uint8_t autentica[] = {0x90, 0xAA, 0, 0, 1, 0, 0};
static const uint8_t primera[] = {
    0xFF, 0x0A, 0xFB, 0x10, 0xB4, 0x3F, 0x3B, 0x34, 0x23, 0x36, 0x57, 0x0F, 0x7A, 0x0E, 0x8B, 0x74, 0x91, 0xAF};
static const uint8_t continua[] = {
    0x90, 0xAF, 0,    0,    0x20, 0xB3, 0x11, 0x34, 0x03, 0xF5, 0x73, 0x95, 0x35, 0xCA, 0x1A, 0x5D, 0x4B, 0xD4, 0x38,
    0xBE, 0x03, 0x2B, 0x54, 0x28, 0x32, 0x3D, 0x0A, 0x83, 0x4D, 0x11, 0x8F, 0x35, 0x06, 0xC4, 0x2C, 0x5B, 0x01, 0};
static const uint8_t segunda[] = {
    0xE2, 0xAE, 0x7D, 0x31, 0x29, 0x48, 0x19, 0x69, 0xE9, 0xA0, 0xC7, 0xCC, 0x89, 0x1E, 0xDF, 0x58, 0x91, 0x00};
static const uint8_t pide_uid[] = {0x90, 0x51, 0, 0, 0};
static uint8_t con_uid[18];

static intercambio_t traza[4];
static int paso;

static esp_err_t envia(void *contexto, const uint8_t *apdu, size_t longitud, uint8_t *respuesta, size_t *recibidos)
{
    TEST_ASSERT_LESS_THAN(4, paso);
    const intercambio_t *actual = &traza[paso++];
    TEST_ASSERT_EQUAL(actual->longitud, longitud);
    TEST_ASSERT_EQUAL_MEMORY(actual->esperada, apdu, longitud);
    TEST_ASSERT_LESS_OR_EQUAL(*recibidos, actual->recibidos);
    memcpy(respuesta, actual->respuesta, actual->recibidos);
    *recibidos = actual->recibidos;
    return ESP_OK;
}

static desfire_t prepara(void)
{
    const uint8_t clave[16] = {0};
    TEST_ASSERT_EQUAL(ESP_OK, cripto_guarda_clave(CLAVE_TARJETA, clave, sizeof clave));
    memcpy(con_uid, respuesta_uid, sizeof respuesta_uid);
    memcpy(con_uid + sizeof respuesta_uid, correcto, sizeof correcto);
    traza[0] = (intercambio_t){selecciona, sizeof selecciona, correcto, sizeof correcto};
    traza[1] = (intercambio_t){autentica, sizeof autentica, primera, sizeof primera};
    traza[2] = (intercambio_t){continua, sizeof continua, segunda, sizeof segunda};
    traza[3] = (intercambio_t){pide_uid, sizeof pide_uid, con_uid, sizeof con_uid};
    paso = 0;
    return (desfire_t){.envia = envia};
}

static void test_rf01_autentica_y_lee_el_uid(void)
{
    uint8_t uid[UID_BYTES];
    desfire_t tarjeta = prepara();
    TEST_ASSERT_EQUAL(ESP_OK, desfire_selecciona(&tarjeta, aplicacion));
    TEST_ASSERT_EQUAL(ESP_OK, desfire_autentica(&tarjeta, CLAVE_TARJETA, aleatorio));
    TEST_ASSERT_EQUAL_MEMORY(sesion, tarjeta.sesion, sizeof sesion);
    TEST_ASSERT_EQUAL(ESP_OK, desfire_lee_uid(&tarjeta, uid));
    TEST_ASSERT_EQUAL_MEMORY(tarjeta_uid, uid, UID_BYTES);
}

static void test_rnf06_rechaza_un_clon(void)
{
    static const uint8_t rechazo[] = {0x91, 0xAE};
    uint8_t falsa[sizeof segunda];
    desfire_t tarjeta = prepara();
    traza[2].respuesta = rechazo;
    traza[2].recibidos = sizeof rechazo;
    paso = 1;
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_RESPONSE, desfire_autentica(&tarjeta, CLAVE_TARJETA, aleatorio));
    memcpy(falsa, segunda, sizeof segunda);
    falsa[0] ^= 1;
    traza[2].respuesta = falsa;
    traza[2].recibidos = sizeof falsa;
    paso = 1;
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_RESPONSE, desfire_autentica(&tarjeta, CLAVE_TARJETA, aleatorio));
}

static void test_rnf06_rechaza_un_uid_alterado(void)
{
    uint8_t uid[UID_BYTES];
    desfire_t tarjeta = prepara();
    memcpy(tarjeta.sesion, sesion, sizeof sesion);
    con_uid[3] ^= 1;
    paso = 3;
    TEST_ASSERT_EQUAL(ESP_ERR_INVALID_RESPONSE, desfire_lee_uid(&tarjeta, uid));
}

void pruebas_desfire(void)
{
    RUN_TEST(test_rf01_autentica_y_lee_el_uid);
    RUN_TEST(test_rnf06_rechaza_un_clon);
    RUN_TEST(test_rnf06_rechaza_un_uid_alterado);
}
