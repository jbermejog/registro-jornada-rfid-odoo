# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from .. import protocolo
from .comun import CLAVE_SEUDONIMO, UID, Caso


@tagged('post_install', '-at_install')
class TestPermisos(Caso):
    """Inmutabilidad, grupos y resolución de cuarentenas."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        prefijo = 'registro_jornada_rfid.grupo_'
        cls.gestor = new_test_user(cls.env, 'gestor', groups=prefijo + 'dispositivos')
        cls.responsable = new_test_user(cls.env, 'responsable', groups=prefijo + 'cuarentena')
        cls.aprobador = new_test_user(cls.env, 'aprobador', groups=prefijo + 'borrado')
        cls.administrador = new_test_user(cls.env, 'administrador', groups='base.group_system')

    def cuarentena(self):
        """Deja dos lotes en cuarentena, el primero con una entrada y el segundo con una salida."""
        self.dispositivo.secuencia_custodiada = -1
        for hora, tipo in ((3600, 1), (60, 2)):
            self.simulado.ficha(self.ahora - hora, tipo=tipo)
            self.assertEqual(self.estado(self.envia()[1]), protocolo.CUARENTENA)
        self.dispositivo.bifurcado = False
        return self.Lote.search([('dispositivo_id', '=', self.dispositivo.id)], order='id')

    def resuelve(self, lote, usuario, motivo='Revisado con la persona'):
        """Usa el asistente como lo haría la interfaz."""
        self.env['registro.jornada.resolucion'].with_user(usuario).create(
            {'lote_id': lote.id, 'motivo': motivo}).action_resuelve()

    def test_rf08_originales_inmutables(self):
        self.simulado.ficha(self.ahora - 60)
        self.envia()
        lote = self.Lote.search([('dispositivo_id', '=', self.dispositivo.id)])
        registro = lote.registro_ids
        for hecho in (
                lambda: registro.write({'tipo': 2}), registro.unlink,
                lambda: lote.write({'mensaje': b'otro'}), lote.unlink,
                lambda: self.dispositivo.write({'clave_publica': '00'})):
            with self.assertRaises(UserError):
                hecho()

    def test_rf08_correccion_conserva_el_original(self):
        original = self.simulado.ficha(self.ahora - 3600)
        self.envia()
        asistencia = self.asistencias()
        asistencia.check_in = asistencia.check_in.replace(second=0)
        self.assertEqual(asistencia.registro_entrada_id.datos.content, original)

    def test_rf08_resolver_exige_permiso_y_motivo(self):
        lote = self.cuarentena()[0]
        for usuario in (self.gestor, self.administrador):
            with self.assertRaises(AccessError):
                self.resuelve(lote, usuario)
            with self.assertRaises(AccessError):
                lote.with_user(usuario)._resuelve('Motivo')
        with self.assertRaises(UserError):
            self.resuelve(lote, self.responsable, '   ')
        self.assertTrue(lote.pendiente)

    def test_rf08_resolver_en_orden(self):
        primero, segundo = self.cuarentena()
        self.assertFalse(self.asistencias())
        with self.assertRaises(UserError):
            self.resuelve(segundo, self.responsable)
        self.resuelve(primero, self.responsable)
        self.assertEqual(len(self.asistencias()), 1)
        self.assertTrue(self.dispositivo.en_cuarentena)
        self.resuelve(segundo, self.responsable)
        self.assertTrue(self.asistencias().check_out)
        self.assertEqual(segundo.responsable_id, self.responsable)
        self.assertEqual(segundo.resolucion, 'Revisado con la persona')
        self.assertFalse(self.dispositivo.en_cuarentena)
        self.assertEqual(self.dispositivo.secuencia_aceptada, 2)
        self.assertEqual(set(primero.incidencia_ids.mapped('estado')), {'resuelta'})
        self.simulado.ficha(self.ahora)
        self.assertEqual(self.estado(self.envia()[1]), protocolo.ACEPTADO)

    def incidencia_suelta(self):
        """Deja abierta la incidencia de una salida sin entrada, en un lote aceptado."""
        self.simulado.ficha(self.ahora - 60, tipo=2)
        self.envia()
        return self.Incidencia.search([('dispositivo_id', '=', self.dispositivo.id)])

    def test_rf08_incidencia_suelta(self):
        incidencia = self.incidencia_suelta()
        asistente = self.env['registro.jornada.resolucion'].with_user(self.responsable).create(
            {'incidencia_id': incidencia.id, 'motivo': 'Olvidó la entrada'})
        asistente.action_resuelve()
        self.assertEqual((incidencia.estado, incidencia.responsable_id), ('resuelta', self.responsable))
        with self.assertRaises(UserError):
            incidencia.write({'resolucion': 'otra'})

    def test_rf08_incidencia_suelta_exige_permiso_y_motivo(self):
        incidencia = self.incidencia_suelta()
        for usuario, motivo, error in (
                (self.aprobador, 'Olvidó la entrada', AccessError), (self.responsable, '   ', UserError)):
            with self.subTest(usuario=usuario.login):
                asistente = self.env['registro.jornada.resolucion'].with_user(usuario).create(
                    {'incidencia_id': incidencia.id, 'motivo': motivo})
                with self.assertRaises(error):
                    asistente.action_resuelve()
                self.assertEqual(incidencia.estado, 'abierta')

    def test_rf08_incidencia_no_se_borra(self):
        incidencia = self.incidencia_suelta()
        with self.assertRaises(UserError):
            incidencia.unlink()
        self.assertTrue(incidencia.exists())

    def test_rf11_alta(self):
        nuevo = type(self.simulado)()
        vals = {'name': 'Nuevo', 'identificador': nuevo.identificador.hex(),
                'clave_publica': nuevo.publica.hex(), 'secuencia_aceptada': 50}
        Dispositivo = self.env['registro.jornada.dispositivo']
        with self.assertRaises(AccessError):
            Dispositivo.with_user(self.responsable).create(vals)
        alta = Dispositivo.with_user(self.gestor).create(dict(vals))
        self.assertEqual(alta.huella, protocolo.sha256(nuevo.publica).hex())
        self.assertEqual(alta.secuencia_aceptada, 0)
        with self.assertRaises(UserError):
            alta.write({'secuencia_custodiada': 9})
        alta.write({'estado': 'revocado'})
        for malo in ({'clave_publica': '04' + '11' * 64}, {'identificador': 'aa'}, {'identificador': 'zz'}):
            with self.assertRaises(ValidationError):
                Dispositivo.create({**vals, **malo})

    @mute_logger('odoo.sql_db')
    def test_rnf07_tarjeta(self):
        self.assertEqual(self.tarjeta.seudonimo, self.simulado.tarjeta.hex())
        Tarjeta = self.env['registro.jornada.tarjeta'].with_user(self.gestor)
        vals = {'uid': UID.hex(), 'employee_id': self.empleado.id}
        with self.assertRaises(IntegrityError), self.env.cr.savepoint():
            Tarjeta.create(dict(vals))
        with self.assertRaises(UserError):
            self.tarjeta.write({'inicio': '2026-02-01'})
        self.tarjeta.with_user(self.gestor).fin = '2026-03-01'
        self.env.flush_all()
        self.assertTrue(Tarjeta.create({**vals, 'inicio': '2026-03-01'}))

    def test_rf12_el_gestor_recupera_fichajes(self):
        uid = bytes.fromhex('04112233445566')
        self.simulado.ficha(self.ahora - 3600, tarjeta=protocolo.seudonimo(CLAVE_SEUDONIMO, uid))
        self.envia()
        incidencia = self.Incidencia.search([('dispositivo_id', '=', self.dispositivo.id)])
        self.env['registro.jornada.tarjeta'].with_user(self.gestor).create(
            {'uid': uid.hex(), 'employee_id': self.empleado.id, 'inicio': '2026-01-01'})
        self.assertEqual(len(self.asistencias()), 1)
        self.assertEqual((incidencia.estado, incidencia.responsable_id), ('resuelta', self.gestor))
