# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from datetime import timedelta

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from ..models.borrado import CONSERVACION
from .comun import Caso


@tagged('post_install', '-at_install')
class TestBorrado(Caso):
    """Conservación de cuatro años y borrado con aprobación."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        prefijo = 'registro_jornada_rfid.grupo_'
        cls.aprobador = new_test_user(cls.env, 'aprobador', groups=prefijo + 'borrado')
        cls.responsable = new_test_user(cls.env, 'responsable_borrado', groups=prefijo + 'cuarentena')
        cls.Borrado = cls.env['registro.jornada.borrado']

    def envejece(self, lotes, dias=1):
        """Atrasa la recepción más allá del plazo, sin pasar por el modelo."""
        fecha = self.env.cr.now() - CONSERVACION - timedelta(days=dias)
        self.env.flush_all()
        self.env.cr.execute(
            'UPDATE registro_jornada_lote SET recibido = %s WHERE id IN %s', [fecha, tuple(lotes.ids)])
        self.env.invalidate_all()

    def jornada(self, horas):
        """Envía una entrada y una salida de una hora, y devuelve su lote."""
        self.simulado.ficha(self.ahora - horas * 3600)
        self.simulado.ficha(self.ahora - horas * 3600 + 3600, tipo=2)
        self.envia()
        return self.Lote.search([('dispositivo_id', '=', self.dispositivo.id)], limit=1)

    def aprueba(self, borrado, usuario, motivo='Fin del plazo legal'):
        """Usa el asistente como lo haría la interfaz."""
        self.env['registro.jornada.resolucion'].with_user(usuario).create(
            {'borrado_id': borrado.id, 'motivo': motivo}).action_resuelve()

    def test_rnf14_propone_y_borra(self):
        antiguo, reciente = self.jornada(9), self.jornada(5)
        self.Borrado._propone()
        self.assertFalse(self.Borrado.search([]))
        self.envejece(antiguo)
        self.Borrado._propone()
        self.Borrado._propone()
        borrado = self.Borrado.search([])
        self.assertEqual(borrado.lote_ids, antiguo)
        self.assertEqual(len(self.asistencias()), 2)
        with self.assertRaises(AccessError):
            self.aprueba(borrado, self.responsable)
        with self.assertRaises(UserError):
            self.aprueba(borrado, self.aprobador, '  ')
        self.aprueba(borrado, self.aprobador)
        self.assertFalse(antiguo.exists())
        self.assertEqual(self.Registro.search([('dispositivo_id', '=', self.dispositivo.id)]).lote_id, reciente)
        self.assertEqual(self.asistencias().registro_entrada_id.lote_id, reciente)
        self.assertEqual((borrado.lotes, borrado.registros, borrado.asistencias), (1, 2, 1))
        self.assertEqual((borrado.estado, borrado.responsable_id), ('aprobado', self.aprobador))
        with self.assertRaises(UserError):
            self.aprueba(borrado, self.aprobador)
        self.jornada(2)
        self.assertEqual(self.dispositivo.secuencia_aceptada, 6)

    def test_rnf14_conserva_cuarentena_y_asistencia_compartida(self):
        self.simulado.ficha(self.ahora - 7200)
        self.envia()
        entrada = self.Lote.search([('dispositivo_id', '=', self.dispositivo.id)])
        self.simulado.ficha(self.ahora - 3600, tipo=2)
        self.envia()
        self.dispositivo.bifurcado = True
        self.simulado.ficha(self.ahora - 60)
        self.envia()
        pendiente = self.Lote.search([('pendiente', '=', True), ('dispositivo_id', '=', self.dispositivo.id)])
        self.envejece(entrada | pendiente)
        self.Borrado._propone()
        borrado = self.Borrado.search([])
        self.assertEqual(borrado.lote_ids, entrada)
        self.aprueba(borrado, self.aprobador)
        self.assertEqual(len(self.asistencias()), 1)
        self.assertTrue(self.asistencias().registro_salida_id)

    def test_rnf14_nadie_borra_sin_aprobacion(self):
        lote = self.jornada(3)
        for registro in (lote, lote.registro_ids):
            with self.assertRaises(UserError):
                registro.with_context(borrado=True).unlink()
