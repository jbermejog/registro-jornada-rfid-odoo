# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from odoo.tests import tagged

from .comun import Caso


@tagged('post_install', '-at_install')
class TestAsistencia(Caso):
    """Creación de asistencias en hr_attendance."""

    def test_rf05_jornada_de_mas_de_ocho_horas(self):
        self.simulado.ficha(self.ahora - 10 * 3600)
        self.simulado.ficha(self.ahora - 60, tipo=2)
        self.envia()
        asistencia = self.asistencias()
        self.assertEqual(len(asistencia), 1)
        self.assertEqual(asistencia.in_mode, 'dispositivo')
        self.assertEqual(asistencia.out_mode, 'dispositivo')
        self.assertEqual((asistencia.check_out - asistencia.check_in).total_seconds(), 10 * 3600 - 60)
        self.assertEqual(asistencia.registro_entrada_id.secuencia, 1)
        self.assertEqual(asistencia.registro_salida_id.secuencia, 2)

    def test_rf05_gesto_repetido(self):
        for antes, tipo in ((3600, 1), (3590, 1), (60, 2), (50, 2)):
            self.simulado.ficha(self.ahora - antes, tipo=tipo)
        self.envia()
        self.assertEqual(len(self.asistencias()), 1)
        self.assertFalse(self.motivos())
        self.assertEqual(self.Registro.search_count([('dispositivo_id', '=', self.dispositivo.id)]), 4)

    def test_rf08_entrada_con_otra_abierta(self):
        self.simulado.ficha(self.ahora - 7200)
        self.simulado.ficha(self.ahora - 60)
        self.assertEqual(self.envia()[0], 200)
        self.assertEqual(len(self.asistencias()), 1)
        self.assertEqual(self.motivos(), ['asistencia'])
        self.assertEqual(self.Registro.search_count([('dispositivo_id', '=', self.dispositivo.id)]), 2)

    def test_rf08_solo_salida(self):
        self.simulado.ficha(self.ahora - 60, tipo=2)
        self.assertEqual(self.envia()[0], 200)
        self.assertFalse(self.asistencias())
        self.assertEqual(self.motivos(), ['asistencia'])

    def test_rf08_solape_con_asistencia_manual(self):
        self.simulado.ficha(self.ahora - 3600)
        self.env['hr.attendance'].create({
            'employee_id': self.empleado.id,
            'check_in': self.tarjeta.create_date.fromtimestamp(self.ahora - 7200),
            'check_out': self.tarjeta.create_date.fromtimestamp(self.ahora - 1800)})
        self.assertEqual(self.envia()[0], 200)
        self.assertEqual(len(self.asistencias()), 1)
        self.assertEqual(self.motivos(), ['asistencia'])

    def test_rf12_tarjeta_sin_asignar(self):
        self.simulado.ficha(self.ahora - 60, tarjeta=b'\x09' * 32)
        self.assertEqual(self.envia()[0], 200)
        self.assertFalse(self.asistencias())
        self.assertEqual(self.motivos(), ['tarjeta'])
