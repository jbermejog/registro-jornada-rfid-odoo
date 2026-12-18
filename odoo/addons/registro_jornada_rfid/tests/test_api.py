# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

import os

from odoo.tests import HttpCase, tagged

from .. import protocolo
from .comun import Caso


@tagged('post_install', '-at_install')
class TestApi(Caso, HttpCase):
    """Las dos rutas por HTTP."""

    def pide(self, ruta, cuerpo):
        """Envía un cuerpo binario."""
        return self.url_open(
            ruta, data=cuerpo, headers={'Content-Type': 'application/octet-stream'}, method='POST')

    def sesion(self, identificador):
        """Pide un reto."""
        return self.pide('/sesion', protocolo.SESION.pack(b'SESI', 1, identificador))

    def test_rf07_sincronizacion(self):
        self.simulado.ficha(self.ahora - 60)
        respuesta = self.sesion(self.simulado.identificador)
        self.assertEqual(respuesta.status_code, 200)
        marca, version, reto = protocolo.RETO.unpack(respuesta.content)
        self.assertEqual((marca, version), (b'RETO', 1))
        self.assertNotIn('Set-Cookie', respuesta.headers)
        cuerpo = self.simulado.lote(reto, self.ahora)
        respuesta = self.pide('/lote', cuerpo)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(self.estado(respuesta.content), protocolo.ACEPTADO)
        self.assertEqual(len(self.asistencias()), 1)
        self.assertEqual(self.pide('/lote', cuerpo).status_code, 409)

    def test_rnf10_sesion_rechazada(self):
        self.assertEqual(self.sesion(os.urandom(16)).status_code, 403)
        self.dispositivo.estado = 'revocado'
        self.assertEqual(self.sesion(self.simulado.identificador).status_code, 403)
        self.assertFalse(self.env['registro.jornada.reto'].search([]))

    def test_rnf11_mensajes_no_admitidos(self):
        self.assertEqual(self.pide('/sesion', b'corto').status_code, 400)
        self.assertEqual(self.pide('/sesion', b'x' * 22).status_code, 413)
        self.assertEqual(self.pide('/lote', b'x' * 300).status_code, 400)
        self.assertEqual(self.pide('/lote', b'x' * (protocolo.MAX_MENSAJE + 1)).status_code, 413)
        self.assertEqual(self.url_open('/sesion').status_code, 405)
