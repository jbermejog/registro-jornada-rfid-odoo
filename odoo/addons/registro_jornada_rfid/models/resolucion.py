# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from odoo import fields, models
from odoo.exceptions import AccessError, UserError

from .lote import GRUPO_RESOLUCION


class Resolucion(models.TransientModel):
    """Asistente que pide el motivo escrito de una resolución o de un borrado."""

    _name = 'registro.jornada.resolucion'
    _description = 'Resolver con motivo'

    lote_id = fields.Many2one('registro.jornada.lote', readonly=True)
    incidencia_id = fields.Many2one('registro.jornada.incidencia', readonly=True)
    borrado_id = fields.Many2one('registro.jornada.borrado', readonly=True)
    motivo = fields.Text(required=True)

    def action_resuelve(self):
        """Resuelve el lote en cuarentena o la incidencia suelta, o aprueba el borrado."""
        self.ensure_one()
        if self.borrado_id:
            self.borrado_id._aprueba(self.motivo)
            return
        lote = self.lote_id or self.incidencia_id.lote_id
        if lote.pendiente:
            lote._resuelve(self.motivo)
            return
        if not self.env.user.has_group(GRUPO_RESOLUCION):
            raise AccessError(self.env._('No tienes permiso para resolver incidencias.'))
        if not self.motivo.strip():
            raise UserError(self.env._('Escribe el motivo de la resolución.'))
        self.incidencia_id._resuelve(self.motivo)
