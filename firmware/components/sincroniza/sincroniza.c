/*
 * Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
 * Trabajo Fin de Estudios del Grado en Ingeniería Informática,
 * Universidad Internacional de La Rioja (UNIR).
 * Copyright (C) 2026 José Javier Bermejo González
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
#include "sincroniza.h"

#include <stdio.h>
#include <string.h>

#include "almacen.h"
#include "configuracion.h"
#include "esp_http_client.h"
#include "esp_timer.h"
#include "ntp.h"
#include "red.h"
#include "reloj.h"

#define ESPERA_MS 15000
#define ESPERA_RED_MS 15000
#define ESPERA_NTP_MS 3000
#define DISCREPANCIA_MAXIMA_MS 5000
/* Cada lote gasta dos peticiones, y nginx admite diez seguidas. */
#define LOTES_MAXIMO 4
#define SESION_BYTES 21
#define RETO_RESPUESTA_BYTES 37
#define RESPUESTA_BYTES (ACUSE_FIRMADO_BYTES + 1)

typedef struct {
    cierre_t cierre;
    acuse_t acuse;
    int64_t reto_us;
} entrega_t;

static sincronizacion_t ultimo = SINC_NADA;

static bool envia(esp_http_client_handle_t cliente, const void *datos, size_t longitud)
{
    return esp_http_client_write(cliente, datos, longitud) == (int)longitud;
}

static bool abre(esp_http_client_handle_t cliente, const char *ruta, size_t longitud)
{
    char url[TEXTO_MAXIMO + 8];
    snprintf(url, sizeof url, "%s%s", configuracion()->url, ruta);
    return esp_http_client_set_url(cliente, url) == ESP_OK
        && esp_http_client_open(cliente, longitud) == ESP_OK;
}

static int recibe(esp_http_client_handle_t cliente, uint8_t *respuesta, size_t esperados)
{
    uint8_t sobra;
    if (esp_http_client_fetch_headers(cliente) < 0) {
        return 0;
    }
    int codigo = esp_http_client_get_status_code(cliente);
    if (codigo == 200 && (esp_http_client_read_response(cliente, (char *)respuesta, esperados) != (int)esperados
                          || esp_http_client_read(cliente, (char *)&sobra, 1) != 0)) {
        codigo = 0;
    }
    if (codigo != 200) {
        esp_http_client_close(cliente);
    }
    return codigo;
}

static sincronizacion_t resultado_http(int codigo)
{
    switch (codigo) {
    case 403:
        return SINC_RECHAZADO;
    case 409:
        return SINC_RETO_CADUCADO;
    case 422:
        return SINC_NO_COINCIDE;
    default:
        return SINC_SIN_SERVIDOR;
    }
}

static sincronizacion_t pide_reto(esp_http_client_handle_t cliente, uint8_t reto[RETO_BYTES])
{
    uint8_t peticion[SESION_BYTES] = {'S', 'E', 'S', 'I', VERSION_PROTOCOLO};
    uint8_t respuesta[RETO_RESPUESTA_BYTES];
    const uint8_t cabecera[] = {'R', 'E', 'T', 'O', VERSION_PROTOCOLO};
    memcpy(peticion + 5, configuracion()->dispositivo, IDENTIFICADOR_BYTES);
    if (!abre(cliente, "/sesion", sizeof peticion) || !envia(cliente, peticion, sizeof peticion)) {
        return SINC_SIN_SERVIDOR;
    }
    int codigo = recibe(cliente, respuesta, sizeof respuesta);
    if (codigo != 200) {
        return resultado_http(codigo);
    }
    if (memcmp(respuesta, cabecera, sizeof cabecera) != 0) {
        return SINC_SIN_SERVIDOR;
    }
    memcpy(reto, respuesta + sizeof cabecera, RETO_BYTES);
    return SINC_ACEPTADO;
}

static esp_err_t prepara_cierre(cierre_t *cierre)
{
    uint8_t registro[REGISTRO_BYTES];
    const uint8_t *previo = almacen_ultimo_acuse();
    posicion_t base = almacen_base();
    size_t numero = almacen_pendientes();
    esp_err_t resultado = reloj_lee(&cierre->hora);
    if (resultado != ESP_OK) {
        return resultado;
    }
    memcpy(cierre->dispositivo, configuracion()->dispositivo, IDENTIFICADOR_BYTES);
    cierre->primera = base.secuencia + 1;
    cierre->ultima = base.secuencia + (numero < CONFIG_SINCRONIZA_LOTE_MAXIMO ? numero : CONFIG_SINCRONIZA_LOTE_MAXIMO);
    cierre->secuencia_acuse = base.secuencia;
    cierre->arranques = configuracion_arranques();
    memcpy(cierre->hash_previo, base.hash, HASH_BYTES);
    if (previo != NULL) {
        resultado = cripto_sha256(&(parte_t){previo, ACUSE_BYTES}, 1, cierre->hash_acuse);
    }
    return resultado == ESP_OK ? almacen_lee(cierre->ultima, registro, cierre->hash_final) : resultado;
}

static bool envia_lote(esp_http_client_handle_t cliente, const cierre_t *cierre,
                       const uint8_t datos[CIERRE_BYTES], const uint8_t firmas[FIRMAS_BYTES])
{
    const uint8_t *previo = almacen_ultimo_acuse();
    const uint8_t hay_previo = previo != NULL;
    size_t longitud = CIERRE_BYTES + FIRMAS_BYTES + (cierre->ultima - cierre->primera + 1) * (REGISTRO_BYTES + HASH_BYTES)
        + 1 + (hay_previo ? ACUSE_FIRMADO_BYTES : 0);
    if (!abre(cliente, "/lote", longitud) || !envia(cliente, datos, CIERRE_BYTES)
        || !envia(cliente, firmas, FIRMAS_BYTES)) {
        return false;
    }
    for (uint64_t secuencia = cierre->primera; secuencia <= cierre->ultima; secuencia++) {
        uint8_t elemento[REGISTRO_BYTES + HASH_BYTES];
        if (almacen_lee(secuencia, elemento, elemento + REGISTRO_BYTES) != ESP_OK
            || !envia(cliente, elemento, sizeof elemento)) {
            return false;
        }
    }
    return envia(cliente, &hay_previo, 1) && (!hay_previo || envia(cliente, previo, ACUSE_FIRMADO_BYTES));
}

static bool acuse_valido(const cierre_t *cierre, const uint8_t respuesta[RESPUESTA_BYTES], acuse_t *acuse)
{
    return respuesta[RESPUESTA_BYTES - 1] == 0
        && cripto_verifica(CLAVE_SERVIDOR, respuesta, ACUSE_BYTES, respuesta + ACUSE_BYTES) == ESP_OK
        && registro_lee_acuse(respuesta, acuse) == ESP_OK
        && memcmp(acuse->dispositivo, cierre->dispositivo, IDENTIFICADOR_BYTES) == 0
        && acuse->ultima == cierre->ultima
        && memcmp(acuse->hash_final, cierre->hash_final, HASH_BYTES) == 0;
}

esp_err_t sincroniza_contrasta(int64_t ntp_ms, int64_t odoo_ms, int64_t reloj, int64_t *desfase)
{
    if (llabs(ntp_ms - odoo_ms) > DISCREPANCIA_MAXIMA_MS) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    *desfase = ntp_ms / 1000 - reloj;
    return ESP_OK;
}

/**
 * Corrige el reloj con NTP si coincide con Odoo, o con el acuse si NTP no responde.
 *
 * La hora de Odoo se cuenta desde que emitió el reto, que es la del cierre más el desfase. La del acuse
 * es anterior a procesar el lote, y esa demora parecería una diferencia con NTP.
 */
static esp_err_t corrige_reloj(const entrega_t *lote)
{
    int64_t ntp_ms, ahora, desfase = lote->acuse.desfase;
    if (CONFIG_SINCRONIZA_NTP_SERVIDOR[0] != '\0'
        && ntp_hora(CONFIG_SINCRONIZA_NTP_SERVIDOR, ESPERA_NTP_MS, &ntp_ms) == ESP_OK) {
        int64_t odoo_ms = (lote->cierre.hora + desfase) * 1000 + (esp_timer_get_time() - lote->reto_us) / 1000;
        esp_err_t resultado = reloj_lee(&ahora);
        if (resultado == ESP_OK) {
            resultado = sincroniza_contrasta(ntp_ms, odoo_ms, ahora, &desfase);
        }
        if (resultado != ESP_OK) {
            return resultado;
        }
    }
    return reloj_ajusta(desfase);
}

static sincronizacion_t entrega(esp_http_client_handle_t cliente, entrega_t *lote)
{
    uint8_t datos[CIERRE_BYTES], firmas[FIRMAS_BYTES], respuesta[RESPUESTA_BYTES];
    *lote = (entrega_t){0};
    sincronizacion_t resultado = pide_reto(cliente, lote->cierre.reto);
    lote->reto_us = esp_timer_get_time();
    if (resultado != SINC_ACEPTADO) {
        return resultado;
    }
    if (prepara_cierre(&lote->cierre) != ESP_OK) {
        return SINC_FALLO;
    }
    registro_forma_cierre(&lote->cierre, datos);
    if (cripto_firma(datos, sizeof datos, firmas) != ESP_OK) {
        return SINC_FALLO;
    }
    if (!envia_lote(cliente, &lote->cierre, datos, firmas)) {
        return SINC_SIN_SERVIDOR;
    }
    int codigo = recibe(cliente, respuesta, sizeof respuesta);
    if (codigo != 200) {
        return resultado_http(codigo);
    }
    if (!acuse_valido(&lote->cierre, respuesta, &lote->acuse)) {
        return SINC_ACUSE_NO_VALIDO;
    }
    if (almacen_guarda_acuse(respuesta) != ESP_OK) {
        return SINC_FALLO;
    }
    return lote->acuse.estado == ACUSE_ACEPTADO ? SINC_ACEPTADO : SINC_CUARENTENA;
}

/**
 * Entrega lo que había pendiente al empezar y corrige el reloj después del último lote.
 *
 * El objetivo se fija al principio porque la corrección añade otro registro.
 */
static sincronizacion_t entrega_lotes(esp_http_client_handle_t cliente)
{
    uint64_t objetivo = almacen_base().secuencia + almacen_pendientes();
    bool cuarentena = false;
    entrega_t lote;
    for (int i = 0; i < LOTES_MAXIMO && almacen_base().secuencia < objetivo; i++) {
        sincronizacion_t resultado = entrega(cliente, &lote);
        if (resultado == SINC_RETO_CADUCADO) {
            resultado = entrega(cliente, &lote);
        }
        if (resultado != SINC_ACEPTADO && resultado != SINC_CUARENTENA) {
            return resultado;
        }
        cuarentena |= resultado == SINC_CUARENTENA;
    }
    if (memcmp(lote.acuse.reto, lote.cierre.reto, RETO_BYTES) == 0
        && corrige_reloj(&lote) != ESP_OK) {
        return SINC_RELOJ;
    }
    return cuarentena ? SINC_CUARENTENA : SINC_ACEPTADO;
}

static sincronizacion_t conecta_y_entrega(void)
{
    const esp_http_client_config_t opciones = {
        .url = configuracion()->url,
        .cert_der = (const char *)configuracion()->ca,
        .cert_len = configuracion()->ca_bytes,
        .tls_version = ESP_HTTP_CLIENT_TLS_VER_TLS_1_3,
        .method = HTTP_METHOD_POST,
        .timeout_ms = ESPERA_MS,
        .disable_auto_redirect = true,
    };
    if (strncmp(opciones.url, "https://", 8) != 0) {
        return SINC_FALLO;
    }
    esp_err_t red = red_conecta(configuracion()->red, configuracion()->clave_red, ESPERA_RED_MS);
    if (red != ESP_OK) {
        return red == ESP_ERR_NOT_FOUND ? SINC_SIN_RED : SINC_SIN_SERVIDOR;
    }
    esp_http_client_handle_t cliente = esp_http_client_init(&opciones);
    if (cliente == NULL) {
        return SINC_FALLO;
    }
    esp_http_client_set_header(cliente, "Content-Type", "application/octet-stream");
    sincronizacion_t resultado = entrega_lotes(cliente);
    esp_http_client_cleanup(cliente);
    return resultado;
}

sincronizacion_t sincroniza(void)
{
    if (almacen_pendientes() == 0) {
        return SINC_NADA;
    }
    ultimo = SINC_EN_CURSO;
    sincronizacion_t resultado = conecta_y_entrega();
    red_desconecta();
    ultimo = resultado;
    return resultado;
}

const char *sincroniza_ultimo(void)
{
    static const char *const nombres[] = {
        [SINC_NADA] = "NADA",
        [SINC_EN_CURSO] = "EN_CURSO",
        [SINC_ACEPTADO] = "ACEPTADO",
        [SINC_CUARENTENA] = "CUARENTENA",
        [SINC_RETO_CADUCADO] = "RETO_CADUCADO",
        [SINC_SIN_RED] = "SIN_RED",
        [SINC_SIN_SERVIDOR] = "SIN_SERVIDOR",
        [SINC_RECHAZADO] = "RECHAZADO",
        [SINC_NO_COINCIDE] = "NO_COINCIDE",
        [SINC_ACUSE_NO_VALIDO] = "ACUSE_NO_VALIDO",
        [SINC_RELOJ] = "RELOJ",
        [SINC_FALLO] = "FALLO",
    };
    return nombres[ultimo];
}
