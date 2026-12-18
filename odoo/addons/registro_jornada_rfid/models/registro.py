# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import BinaryBytes

from .. import protocolo
from ..campos import EnteroLargo, a_fecha


class Registro(models.Model):
    """Registro original aceptado. Solo admite inserciones."""

    _name = 'registro.jornada.registro'
    _description = 'Registro original'
    _order = 'dispositivo_id, secuencia'
    _rec_name = 'secuencia'

    dispositivo_id = fields.Many2one(
        'registro.jornada.dispositivo', 'Dispositivo', required=True, ondelete='restrict')
    secuencia = EnteroLargo(required=True)
    datos = fields.Binary(required=True, attachment=False)
    hash = fields.Char(required=True)
    clase = fields.Integer(required=True)
    tipo = fields.Integer(required=True)
    hora = fields.Datetime(help='Vacía si la hora del registro no es válida')
    tarjeta = fields.Char('Seudónimo de la tarjeta', index=True)
    lote_id = fields.Many2one(
        'registro.jornada.lote', 'Lote', required=True, index=True, ondelete='restrict')

    _secuencia_unica = models.Constraint(
        'UNIQUE (dispositivo_id, secuencia)', 'Esa secuencia ya está registrada.')

    def write(self, vals):
        """Los registros originales no se modifican."""
        raise UserError(self.env._('Los registros originales no se modifican.'))

    @api.ondelete(at_uninstall=False)
    def _impide_borrado(self):
        raise UserError(self.env._('Los registros originales no se borran.'))

    def _inserta(self, lote, registros, cadena, hora_servidor):
        """Inserta las secuencias nuevas y devuelve las que contradicen el original."""
        originales = {
            registro.secuencia: registro.datos.content
            for registro in self.search([
                ('dispositivo_id', '=', lote.dispositivo_id.id),
                ('secuencia', '>=', lote.primera), ('secuencia', '<=', lote.ultima),
            ])}
        conflictos, nuevos = [], []
        for datos, valor in zip(registros, cadena, strict=True):
            campos = protocolo.Registro(*protocolo.REGISTRO.unpack(datos))
            if campos.secuencia in originales:
                if originales[campos.secuencia] != datos:
                    conflictos.append(campos.secuencia)
                continue
            valida = protocolo.hora_valida(campos.hora, hora_servidor)
            nuevos.append({
                'dispositivo_id': lote.dispositivo_id.id,
                'secuencia': campos.secuencia,
                'datos': BinaryBytes(datos),
                'hash': valor.hex(),
                'clase': campos.clase,
                'tipo': campos.tipo,
                'hora': valida and a_fecha(campos.hora),
                'tarjeta': campos.tarjeta != protocolo.CEROS and campos.tarjeta.hex(),
                'lote_id': lote.id,
            })
            if protocolo.campos_validos(campos, hora_servidor) and campos.clase == protocolo.FICHAJE:
                nuevos[-1]['_ficha'] = True
        fichajes = [vals.pop('_ficha', False) for vals in nuevos]
        creados = self.create(nuevos)
        for registro, ficha in zip(creados, fichajes, strict=True):
            if ficha:
                self.env['hr.attendance']._registra(registro)
        return conflictos
