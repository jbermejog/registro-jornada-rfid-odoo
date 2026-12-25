# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

CONSERVACION = relativedelta(years=4)
GRUPO_BORRADO = 'registro_jornada_rfid.grupo_borrado'
# Se compara por identidad, así que nadie puede enviarlo en el contexto de una petición.
APROBADO = object()


class Borrado(models.Model):
    """Propuesta de borrado de los lotes que superan el plazo de conservación (RNF-14).

    Al aprobarla quedan la fecha, el responsable, el motivo y las cantidades, sin datos personales.
    """

    _name = 'registro.jornada.borrado'
    _description = 'Borrado por fin de conservación'
    _order = 'id desc'
    _rec_name = 'propuesto'

    propuesto = fields.Datetime(required=True, readonly=True)
    limite = fields.Datetime('Recibidos antes de', required=True, readonly=True)
    lote_ids = fields.Many2many('registro.jornada.lote', string='Lotes propuestos', readonly=True)
    estado = fields.Selection(
        [('propuesto', 'Propuesto'), ('aprobado', 'Aprobado')], default='propuesto',
        required=True, readonly=True)
    motivo = fields.Text(readonly=True)
    responsable_id = fields.Many2one('res.users', 'Responsable', readonly=True)
    aprobado = fields.Datetime('Fecha de aprobación', readonly=True)
    lotes = fields.Integer('Lotes borrados', readonly=True)
    registros = fields.Integer('Registros borrados', readonly=True)
    incidencias = fields.Integer('Incidencias borradas', readonly=True)
    asistencias = fields.Integer('Asistencias borradas', readonly=True)

    @api.model
    def _propone(self):
        """Reúne en una sola propuesta abierta los lotes que han cumplido el plazo."""
        ahora = fields.Datetime.now()
        limite = ahora - CONSERVACION
        lotes = self.env['registro.jornada.lote'].search(
            [('recibido', '<', limite), ('pendiente', '=', False)])
        abierta = self.search([('estado', '=', 'propuesto')], limit=1)
        valores = {'propuesto': ahora, 'limite': limite, 'lote_ids': [(6, 0, lotes.ids)]}
        if abierta:
            abierta.write(valores)
        elif lotes:
            self.create(valores)

    def _aprueba(self, motivo):
        """Borra lo propuesto y las asistencias que solo dependen de ello."""
        self.ensure_one()
        if not self.env.user.has_group(GRUPO_BORRADO):
            raise AccessError(self.env._('No tienes permiso para aprobar borrados.'))
        if not (motivo or '').strip():
            raise UserError(self.env._('Escribe el motivo del borrado.'))
        borrado = self.sudo().with_context(borrado=APROBADO)
        if borrado.estado != 'propuesto':
            raise UserError(self.env._('Este borrado ya se aprobó.'))
        lotes = borrado.lote_ids
        registros = lotes.registro_ids
        incidencias = lotes.incidencia_ids
        asistencias = self.env['hr.attendance'].sudo().search([
            '|', ('registro_entrada_id', 'in', registros.ids), ('registro_salida_id', 'in', registros.ids),
        ]).filtered(lambda a: a.registro_entrada_id | a.registro_salida_id <= registros)
        borrado.write({
            'estado': 'aprobado', 'motivo': motivo, 'responsable_id': self.env.uid,
            'aprobado': fields.Datetime.now(), 'lotes': len(lotes), 'registros': len(registros),
            'incidencias': len(incidencias), 'asistencias': len(asistencias),
        })
        asistencias.unlink()
        incidencias.unlink()
        registros.unlink()
        lotes.unlink()
