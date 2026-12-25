# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..campos import EnteroLargo, a_fecha
from .borrado import APROBADO

MOTIVOS = [
    ('firma', 'Firma no válida o dispositivo no registrado'),
    ('revocado', 'Dispositivo revocado'),
    ('mensaje', 'Mensaje firmado mal formado'),
    ('acuse_previo', 'Último acuse no válido'),
    ('secuencia', 'Secuencia o dispositivo no coinciden con el cierre'),
    ('incompleta', 'Secuencia incompleta o con registros de más'),
    ('cadena', 'Los registros no coinciden con el cierre'),
    ('campo', 'Campo no válido'),
    ('copia_antigua', 'Posible copia antigua de Odoo'),
    ('hueco', 'Hueco de secuencia'),
    ('bifurcacion', 'Cadena distinta de la almacenada'),
    ('conflicto', 'Registro distinto del original'),
    ('tarjeta', 'Tarjeta sin asignar'),
    ('asistencia', 'Asistencia no creada'),
    ('reloj_parado', 'El reloj se paró'),
    ('reloj_ajustado', 'Se cambió la hora del reloj'),
    ('reloj_retrocede', 'Hora anterior a la del registro previo'),
]
RESOLUCION = {'estado', 'resolucion', 'responsable_id', 'fecha_resolucion'}


class Incidencia(models.Model):
    """Hecho que requiere la revisión de un responsable."""

    _name = 'registro.jornada.incidencia'
    _description = 'Incidencia de fichaje'
    _rec_name = 'motivo'
    _order = 'id desc'

    dispositivo_id = fields.Many2one(
        'registro.jornada.dispositivo', 'Dispositivo', readonly=True, index=True, ondelete='restrict')
    lote_id = fields.Many2one(
        'registro.jornada.lote', 'Lote', readonly=True, index=True, ondelete='restrict')
    motivo = fields.Selection(MOTIVOS, required=True, readonly=True)
    secuencia = EnteroLargo('Secuencia afectada', readonly=True)
    detalle = fields.Char(readonly=True)
    contador = fields.Integer('Veces', default=1, readonly=True)
    hora = fields.Datetime('Hora agrupada', readonly=True)
    estado = fields.Selection(
        [('abierta', 'Abierta'), ('resuelta', 'Resuelta')], default='abierta', required=True, readonly=True)
    resolucion = fields.Text('Motivo de la resolución', readonly=True)
    responsable_id = fields.Many2one('res.users', 'Responsable', readonly=True)
    fecha_resolucion = fields.Datetime('Fecha de resolución', readonly=True)

    def write(self, vals):
        """Solo admite el recuento de firmas y una única resolución."""
        if vals.keys() - RESOLUCION - {'contador'} or 'resuelta' in self.mapped('estado'):
            raise UserError(self.env._('Una incidencia no se modifica, solo se resuelve una vez.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _impide_borrado(self):
        if self.env.context.get('borrado') is not APROBADO:
            raise UserError(self.env._('Las incidencias no se borran.'))

    def _cuenta_firma(self, dispositivo, ahora):
        """Agrupa por dispositivo y hora los mensajes sin firma válida."""
        hora = a_fecha(ahora - ahora % 3600)
        incidencia = self.search([
            ('motivo', '=', 'firma'), ('dispositivo_id', '=', dispositivo.id),
            ('hora', '=', hora), ('estado', '=', 'abierta'),
        ], limit=1)
        if incidencia:
            incidencia.contador += 1
        else:
            self.create({'motivo': 'firma', 'dispositivo_id': dispositivo.id, 'hora': hora})

    def _resuelve(self, motivo):
        """Cierra las incidencias abiertas con el motivo escrito."""
        self.filtered(lambda incidencia: incidencia.estado == 'abierta').sudo().write({
            'estado': 'resuelta',
            'resolucion': motivo,
            'responsable_id': self.env.uid,
            'fecha_resolucion': fields.Datetime.now(),
        })
