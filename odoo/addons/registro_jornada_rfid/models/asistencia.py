# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from datetime import timedelta

from odoo import fields, models
from odoo.exceptions import UserError

from ..protocolo import ENTRADA, FICHAJE

REPETICION = timedelta(minutes=5)
JORNADA_MAXIMA = timedelta(hours=16)


class Asistencia(models.Model):
    """Asistencia generada a partir de los registros originales."""

    _inherit = 'hr.attendance'

    in_mode = fields.Selection(
        selection_add=[('dispositivo', 'Dispositivo RFID')], ondelete={'dispositivo': 'set default'})
    out_mode = fields.Selection(
        selection_add=[('dispositivo', 'Dispositivo RFID')], ondelete={'dispositivo': 'set default'})
    registro_entrada_id = fields.Many2one(
        'registro.jornada.registro', 'Registro de entrada', readonly=True, index=True, copy=False)
    registro_salida_id = fields.Many2one(
        'registro.jornada.registro', 'Registro de salida', readonly=True, index=True, copy=False)

    def _registra(self, registro):
        """Refleja un fichaje. Si no es posible, abre una incidencia y conserva el original."""
        empleado = self.env['registro.jornada.tarjeta']._empleado(registro.tarjeta, registro.hora)
        if not empleado:
            self._abre_incidencia(registro, 'tarjeta')
            return
        try:
            with self.env.cr.savepoint():
                self._aplica(registro, empleado)
        except UserError as error:
            self._abre_incidencia(registro, 'asistencia', str(error))

    def _aplica(self, registro, empleado):
        """Abre o cierra la asistencia. Agrupa el gesto repetido en menos de cinco minutos.

        Una salida no cierra una entrada de hace más de 16 horas, porque sería de otra jornada.
        """
        ultima = self.search(
            [('employee_id', '=', empleado.id), ('check_in', '<=', registro.hora)],
            order='check_in desc, id desc', limit=1)
        if registro.tipo == ENTRADA:
            if ultima and not ultima.check_out and registro.hora - ultima.check_in <= REPETICION:
                return
            self.create({
                'employee_id': empleado.id, 'check_in': registro.hora,
                'in_mode': 'dispositivo', 'registro_entrada_id': registro.id,
            })
            return
        entrada = self._entrada_rechazada(registro, empleado, ultima)
        inicio = entrada.hora or ultima.filtered(lambda a: not a.check_out).check_in
        if inicio and registro.hora - inicio > JORNADA_MAXIMA:
            raise UserError(self.env._('La entrada pendiente es de hace más de 16 horas.'))
        if entrada:
            self.create({
                'employee_id': empleado.id, 'check_in': entrada.hora, 'check_out': registro.hora,
                'in_mode': 'dispositivo', 'registro_entrada_id': entrada.id,
                'out_mode': 'dispositivo', 'registro_salida_id': registro.id,
            })
        elif ultima and not ultima.check_out:
            ultima.write({
                'check_out': registro.hora,
                'out_mode': 'dispositivo', 'registro_salida_id': registro.id,
            })
        elif not (ultima and timedelta(0) <= registro.hora - ultima.check_out <= REPETICION):
            raise UserError(self.env._('Salida sin una entrada abierta.'))

    def _entrada_rechazada(self, registro, empleado, ultima):
        """Busca la entrada posterior a la última asistencia que Odoo rechazó por otra abierta.

        Sin ella, una salida olvidada haría que la de otro día cerrase la jornada antigua.
        Si el gesto se repitió, devuelve el primero. Si la salida llega en menos de cinco minutos
        y la asistencia abierta es de la misma jornada, la entrada fue un error de botón y no se usa.
        """
        tarjetas = self.env['registro.jornada.tarjeta'].search([('employee_id', '=', empleado.id)])
        desde = max(ultima.check_in, ultima.check_out or ultima.check_in) if ultima else False
        entradas = self.env['registro.jornada.registro'].search([
            ('clase', '=', FICHAJE), ('tipo', '=', ENTRADA), ('tarjeta', 'in', tarjetas.mapped('seudonimo')),
            ('hora', '<=', registro.hora), *([('hora', '>', desde + REPETICION)] if desde else []),
        ], order='hora desc, id desc').filtered(
            lambda r: tarjetas._empleado(r.tarjeta, r.hora) == empleado
            and not self.search_count([('registro_entrada_id', '=', r.id)], limit=1))
        elegida = entradas[:1]
        if (elegida and ultima and not ultima.check_out and registro.hora - elegida.hora <= REPETICION
                and registro.hora - ultima.check_in <= JORNADA_MAXIMA):
            return entradas.browse()
        for entrada in entradas[1:]:
            if elegida.hora - entrada.hora > REPETICION:
                break
            elegida = entrada
        return elegida

    def _abre_incidencia(self, registro, motivo, detalle=False):
        self.env['registro.jornada.incidencia'].create({
            'dispositivo_id': registro.dispositivo_id.id, 'lote_id': registro.lote_id.id,
            'motivo': motivo, 'secuencia': registro.secuencia, 'detalle': detalle,
        })
