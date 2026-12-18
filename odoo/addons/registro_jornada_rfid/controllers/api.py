# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

import time

from odoo import http
from odoo.http import request

from ..protocolo import MAX_MENSAJE, SESION, MensajeNoValido, crea_reto, lee_sesion


def ruta(camino, maximo):
    """Declara una ruta binaria sin sesión para los dispositivos."""
    return http.route(
        camino, type='http', auth='public', methods=['POST'], csrf=False,
        save_session=False, readonly=False, max_content_length=maximo)


def responde(codigo, cuerpo=b''):
    """Forma una respuesta binaria."""
    return request.make_response(
        cuerpo, headers=[('Content-Type', 'application/octet-stream')], status=codigo)


class Api(http.Controller):
    """Punto de recepción de los dispositivos."""

    @ruta('/sesion', SESION.size)
    def sesion(self, **_parametros):
        """Emite un reto para un dispositivo activo."""
        try:
            identificador = lee_sesion(request.httprequest.get_data())
        except MensajeNoValido:
            return responde(400)
        dispositivo = request.env['registro.jornada.dispositivo'].sudo().search(
            [('identificador', '=', identificador.hex()), ('estado', '=', 'activo')])
        if not dispositivo:
            return responde(403)
        reto = request.env['registro.jornada.reto'].sudo()._emite(dispositivo, int(time.time()))
        return responde(200, crea_reto(reto))

    @ruta('/lote', MAX_MENSAJE)
    def lote(self, **_parametros):
        """Recibe un lote y devuelve su acuse."""
        return responde(*request.env['registro.jornada.lote'].sudo()._recibe(
            request.httprequest.get_data(), int(time.time())))
