# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .. import claves, protocolo


class Tarjeta(models.Model):
    """Asociación entre el seudónimo de una tarjeta y una persona empleada."""

    _name = 'registro.jornada.tarjeta'
    _description = 'Tarjeta de fichaje'
    _rec_name = 'employee_id'
    _order = 'inicio desc, id desc'

    uid = fields.Char('UID', store=False, help='7 bytes en hexadecimal. No se guarda')
    seudonimo = fields.Char('Seudónimo', required=True, readonly=True)
    employee_id = fields.Many2one('hr.employee', 'Empleado', required=True, ondelete='restrict')
    inicio = fields.Datetime('Vigente desde', required=True, default=fields.Datetime.now)
    fin = fields.Datetime('Vigente hasta')

    _seudonimo_vigente = models.UniqueIndex(
        '(seudonimo) WHERE fin IS NULL', 'Esa tarjeta ya está asignada.')
    _vigencia = models.Constraint(
        'CHECK (fin IS NULL OR fin >= inicio)', 'La vigencia termina antes de empezar.')

    @api.model_create_multi
    def create(self, vals_list):
        """Sustituye el UID por su seudónimo."""
        for vals in vals_list:
            try:
                uid = bytes.fromhex(vals.pop('uid', None) or '')
                vals['seudonimo'] = protocolo.seudonimo(claves.clave_seudonimizacion(), uid).hex()
            except ValueError as error:
                raise ValidationError(self.env._('UID no válido: %s', error)) from error
        return super().create(vals_list)

    def write(self, vals):
        """Solo permite cerrar la vigencia, para no reescribir fichajes pasados."""
        if vals.keys() - {'fin'}:
            raise UserError(self.env._('De una tarjeta solo se cambia el fin de su vigencia.'))
        return super().write(vals)

    def _empleado(self, seudonimo, fecha):
        """Devuelve la persona que tenía la tarjeta en esa fecha."""
        return self.search([
            ('seudonimo', '=', seudonimo), ('inicio', '<=', fecha),
            '|', ('fin', '=', False), ('fin', '>', fecha),
        ], limit=1).employee_id
