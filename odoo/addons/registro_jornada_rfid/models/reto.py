# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

import os

from odoo import fields, models

from ..campos import a_fecha, a_segundos

VALIDEZ = 300
MAX_VIVOS = 100


class Reto(models.Model):
    """Reto de un solo uso. Se borra al usarlo o al caducar."""

    _name = 'registro.jornada.reto'
    _description = 'Reto de sesión'
    _order = 'id'

    valor = fields.Char(required=True)
    dispositivo_id = fields.Many2one(
        'registro.jornada.dispositivo', required=True, index=True, ondelete='cascade')
    caducidad = fields.Datetime(required=True)

    _valor_unico = models.Constraint('UNIQUE (valor)', 'Reto repetido.')

    def _emite(self, dispositivo, ahora):
        """Crea un reto. Descarta los caducados y, si se llega al máximo, el más antiguo."""
        retos = self.search([('dispositivo_id', '=', dispositivo.id)])
        vivos = retos.filtered(lambda reto: reto.caducidad > a_fecha(ahora))
        (retos - vivos[-(MAX_VIVOS - 1):]).unlink()
        valor = os.urandom(32)
        self.create({
            'valor': valor.hex(),
            'dispositivo_id': dispositivo.id,
            'caducidad': a_fecha(ahora + VALIDEZ),
        })
        return valor

    def _consume(self, dispositivo, valor, ahora):
        """Gasta el reto y devuelve su hora de emisión, o None si no era del dispositivo o caducó."""
        reto = self.search([
            ('valor', '=', valor.hex()), ('dispositivo_id', '=', dispositivo.id),
            ('caducidad', '>', a_fecha(ahora)),
        ])
        emision = reto and a_segundos(reto.caducidad) - VALIDEZ
        reto.unlink()
        return emision or None
