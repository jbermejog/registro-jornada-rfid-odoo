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
    inicio = fields.Datetime(
        'Vigente desde', required=True, default=fields.Datetime.now,
        help='Con una fecha anterior se recuperan los fichajes hechos con la tarjeta desde entonces')
    fin = fields.Datetime('Vigente hasta')

    _seudonimo_vigente = models.UniqueIndex(
        '(seudonimo) WHERE fin IS NULL', 'Esa tarjeta ya está asignada.')
    _vigencia = models.Constraint(
        'CHECK (fin IS NULL OR fin >= inicio)', 'La vigencia termina antes de empezar.')

    @api.model_create_multi
    def create(self, vals_list):
        """Sustituye el UID por su seudónimo y recupera los fichajes anteriores a la asignación."""
        for vals in vals_list:
            try:
                uid = bytes.fromhex(vals.pop('uid', None) or '')
                vals['seudonimo'] = protocolo.seudonimo(claves.clave_seudonimizacion(), uid).hex()
            except ValueError as error:
                raise ValidationError(self.env._('UID no válido: %s', error)) from error
        tarjetas = super().create(vals_list)
        tarjetas._comprueba_solape()
        for tarjeta in tarjetas:
            tarjeta._recupera_fichajes()
        return tarjetas

    def _comprueba_solape(self):
        """Rechaza que dos personas tengan la misma tarjeta a la vez. Una vigencia anulada no cuenta."""
        for tarjeta in self.filtered(lambda t: t.fin != t.inicio):
            if self.search([
                    ('seudonimo', '=', tarjeta.seudonimo), ('employee_id', '!=', tarjeta.employee_id.id),
                    '|', ('fin', '=', False), ('fin', '>', tarjeta.inicio),
                    *([('inicio', '<', tarjeta.fin)] if tarjeta.fin else [])]).filtered(lambda t: t.fin != t.inicio):
                raise ValidationError(self.env._('Otra persona tenía esa tarjeta en esas fechas.'))

    def _recupera_fichajes(self):
        """Vuelve a registrar los fichajes de la vigencia que no llegaron a una asistencia.

        Incluye los rechazados por Odoo, porque a una salida pudo faltarle la entrada sin asignar.
        """
        self.ensure_one()
        asistencias = self.env['hr.attendance'].sudo()
        incidencias = self.env['registro.jornada.incidencia'].sudo().search([
            ('estado', '=', 'abierta'), ('motivo', 'in', ('tarjeta', 'asistencia'))])
        registros = self.env['registro.jornada.registro'].sudo().search([
            ('tarjeta', '=', self.seudonimo), ('hora', '>=', self.inicio),
            *([('hora', '<', self.fin)] if self.fin else []),
            ('lote_id', 'in', incidencias.lote_id.ids)], order='hora, id')
        for registro in registros:
            propias = incidencias.filtered(
                lambda i: i.dispositivo_id == registro.dispositivo_id and i.secuencia == registro.secuencia)
            if not propias or asistencias.search_count([
                    '|', ('registro_entrada_id', '=', registro.id),
                    ('registro_salida_id', '=', registro.id)], limit=1):
                continue
            propias._resuelve(self.env._('Tarjeta asignada a %s', self.sudo().employee_id.name))
            asistencias._registra(registro)

    def write(self, vals):
        """Solo permite cambiar el fin de la vigencia, sin solaparla con la de otra persona."""
        if vals.keys() - {'fin'}:
            raise UserError(self.env._('De una tarjeta solo se cambia el fin de su vigencia.'))
        resultado = super().write(vals)
        self._comprueba_solape()
        return resultado

    def _empleado(self, seudonimo, fecha):
        """Devuelve la persona que tenía la tarjeta en esa fecha."""
        return self.search([
            ('seudonimo', '=', seudonimo), ('inicio', '<=', fecha),
            '|', ('fin', '=', False), ('fin', '>', fecha),
        ], limit=1).employee_id
