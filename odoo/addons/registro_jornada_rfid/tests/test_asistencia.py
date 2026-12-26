# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from datetime import timedelta

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .. import protocolo
from ..campos import a_fecha
from .comun import CLAVE_SEUDONIMO, Caso

OTRO_UID = bytes.fromhex('04112233445566')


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

    def dias(self, *fichajes):
        """Ficha los pares de horas transcurridas y tipo, y sincroniza."""
        for horas, tipo in fichajes:
            self.simulado.ficha(self.ahora - round(horas * 3600), tipo=tipo)
        self.assertEqual(self.envia()[0], 200)

    def duraciones(self):
        """Devuelve las horas de cada asistencia, o None si sigue abierta."""
        return [a.check_out and (a.check_out - a.check_in).total_seconds() / 3600 or None
                for a in self.asistencias()]

    def test_rf05_salida_olvidada(self):
        self.dias((57, 1), (33, 1), (32.98, 1), (24, 2))
        self.assertEqual(self.duraciones(), [None, 9])
        self.assertEqual(self.motivos(), ['asistencia', 'asistencia'])
        self.dias((9, 1), (1, 2), (0.98, 2))
        self.assertEqual(self.duraciones(), [None, 9, 8])
        self.assertEqual(self.motivos(), ['asistencia'] * 3)

    def test_rf05_salida_olvidada_y_corregida(self):
        self.dias((57, 1), (33, 1))
        self.asistencias().check_out = self.asistencias().check_in.replace(minute=59, second=59)
        self.dias((24, 2))
        self.assertEqual(self.duraciones()[1], 9)

    def test_rf05_entrada_corregida_no_se_duplica(self):
        self.dias((9, 1))
        asistencia = self.asistencias()
        asistencia.check_in = asistencia.check_in.fromtimestamp(self.ahora - 10 * 3600)
        self.dias((1, 2))
        self.assertEqual(self.duraciones(), [9])
        self.assertFalse(self.motivos())

    def test_rf05_entrada_pulsada_al_salir(self):
        self.dias((9, 1), (1.05, 1), (1.02, 1), (1, 2), (0.99, 2))
        self.assertEqual(self.duraciones(), [8])
        self.assertEqual(self.motivos(), ['asistencia'] * 2)

    def test_rf05_entrada_corregida_no_cierra_otro_dia(self):
        self.dias((25, 1), (1.02, 1), (1, 2))
        self.assertIsNone(self.duraciones()[0])
        self.assertEqual(self.motivos(), ['asistencia'])

    def test_rf05_salida_y_entrada_olvidadas(self):
        self.dias((57, 1), (25, 2))
        self.assertEqual(self.duraciones(), [None])
        self.assertEqual(self.motivos(), ['asistencia'])
        self.dias((9, 1), (1, 2))
        self.assertEqual(self.duraciones(), [None, 8])

    def test_rf05_entrada_rechazada_de_otro_dia(self):
        self.dias((57, 1), (33, 1), (9, 2))
        self.assertEqual(self.duraciones(), [None])
        self.assertEqual(self.motivos(), ['asistencia'] * 2)

    def test_rf05_jornada_larga(self):
        self.dias((17, 1), (1.02, 1), (1, 2))
        self.assertEqual(self.duraciones(), [16])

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

    def ficha_sin_asignar(self, *fichajes):
        """Ficha con una tarjeta que nadie tiene asignada y sincroniza."""
        for horas, tipo in fichajes:
            self.simulado.ficha(
                self.ahora - round(horas * 3600), tipo=tipo,
                tarjeta=protocolo.seudonimo(CLAVE_SEUDONIMO, OTRO_UID))
        self.assertEqual(self.envia()[0], 200)

    def asigna(self, horas, empleado=None, **vals):
        """Asigna esa tarjeta desde hace unas horas."""
        tarjeta = self.env['registro.jornada.tarjeta'].create({
            'uid': OTRO_UID.hex(), 'employee_id': (empleado or self.empleado).id,
            'inicio': a_fecha(self.ahora - round(horas * 3600)), **vals})
        self.env.flush_all()
        return tarjeta

    def anula(self, tarjeta):
        """Cierra la vigencia en el momento en que empezó."""
        tarjeta.fin = tarjeta.inicio
        self.env.flush_all()

    def abiertas(self):
        """Devuelve los motivos de las incidencias sin resolver del dispositivo."""
        return self.Incidencia.search([
            ('dispositivo_id', '=', self.dispositivo.id), ('estado', '=', 'abierta')]).mapped('motivo')

    def test_rf12_asignada_tarde(self):
        self.ficha_sin_asignar((9, 1), (1, 2))
        self.assertEqual(self.abiertas(), ['tarjeta'] * 2)
        self.asigna(10)
        self.assertEqual(self.duraciones(), [8])
        self.assertFalse(self.abiertas())
        incidencias = self.Incidencia.search([('dispositivo_id', '=', self.dispositivo.id)])
        self.assertEqual(len(incidencias), 2)
        self.assertEqual(set(incidencias.mapped('resolucion')), {'Tarjeta asignada a Persona de ensayo'})

    def test_rf12_asignada_despues_de_los_fichajes(self):
        self.ficha_sin_asignar((9, 1), (1, 2))
        self.asigna(0.5)
        self.assertFalse(self.asistencias())
        self.assertEqual(self.abiertas(), ['tarjeta'] * 2)

    def test_rf12_asignada_a_media_jornada(self):
        self.ficha_sin_asignar((9, 1))
        tarjeta = self.asigna(7)
        self.ficha_sin_asignar((1, 2))
        self.assertFalse(self.asistencias())
        self.assertEqual(sorted(self.abiertas()), ['asistencia', 'tarjeta'])
        self.anula(tarjeta)
        self.asigna(10)
        self.assertEqual(self.duraciones(), [8])
        self.assertFalse(self.abiertas())

    def test_rf12_reasignar_no_duplica(self):
        self.ficha_sin_asignar((9, 1), (1, 2))
        for _ in range(3):
            tarjeta = self.asigna(10)
            self.assertEqual(self.duraciones(), [8])
            self.assertFalse(self.abiertas())
            self.anula(tarjeta)

    def test_rf12_vigencia_solapada(self):
        otra = self.env['hr.employee'].create({'name': 'Otra persona'})

        def hace(horas):
            return a_fecha(self.ahora) - timedelta(hours=horas)

        self.asigna(100, fin=hace(50))
        for horas, vals in ((80, {}), (120, {}), (120, {'fin': hace(90)}), (80, {'fin': hace(60)})):
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self.asigna(horas, otra, **vals)
        self.asigna(120, otra, fin=hace(100))
        self.asigna(80, fin=hace(60))
        self.asigna(50, otra)

    def test_rf12_ampliar_la_vigencia_no_solapa(self):
        otra = self.env['hr.employee'].create({'name': 'Otra persona'})
        cerrada = self.asigna(100, fin=a_fecha(self.ahora - 80 * 3600))
        anulada = self.asigna(55)
        self.anula(anulada)
        self.asigna(60, otra, fin=a_fecha(self.ahora - 50 * 3600))
        for tarjeta, fin in (
                (cerrada, a_fecha(self.ahora - 59 * 3600)), (cerrada, False),
                (anulada, a_fecha(self.ahora - 40 * 3600))):
            with self.subTest(fin=fin), self.assertRaises(ValidationError), self.env.cr.savepoint():
                tarjeta.fin = fin
        cerrada.fin = a_fecha(self.ahora - 60 * 3600)
        self.assertEqual(cerrada.fin, a_fecha(self.ahora - 60 * 3600))

    def test_rf12_vigencia_anulada_no_solapa(self):
        otra = self.env['hr.employee'].create({'name': 'Otra persona'})
        self.ficha_sin_asignar((9, 1), (1, 2))
        self.anula(self.asigna(0.5, otra))
        self.asigna(10)
        self.assertEqual(self.duraciones(), [8])
