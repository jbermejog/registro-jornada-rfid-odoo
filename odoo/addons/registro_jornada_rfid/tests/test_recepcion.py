# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from odoo.tests import tagged

from .. import protocolo
from .comun import Caso, altera


@tagged('post_install', '-at_install')
class TestRecepcion(Caso):
    """Reglas del servidor, en el orden del protocolo."""

    def test_rf03_lote_correcto(self):
        self.simulado.ficha(self.ahora - 60)
        self.simulado.ficha(self.ahora - 50, tipo=3, clase=2)
        codigo, cuerpo = self.envia()
        self.assertEqual((codigo, len(cuerpo), self.estado(cuerpo)), (200, 200, protocolo.ACEPTADO))
        self.assertEqual(self.Registro.search_count([('dispositivo_id', '=', self.dispositivo.id)]), 2)
        self.assertEqual(self.dispositivo.secuencia_aceptada, 2)
        self.assertEqual(self.dispositivo.hash_aceptado, self.simulado.hash.hex())
        self.assertEqual(self.dispositivo.hash_custodiado, self.simulado.hash.hex())
        self.simulado.ficha(self.ahora - 40, tipo=2)
        self.assertEqual(self.estado(self.envia()[1]), protocolo.ACEPTADO)
        self.assertFalse(self.motivos())

    def test_rf03_un_byte_alterado(self):
        for _ in range(4):
            self.simulado.ficha(self.ahora - 60)
        inicio = 190 + protocolo.MAX_FIRMAS
        for posicion, esperado in ((60, 403), (190 + 20, 403), (inicio + 30, 422), (inicio + 5, 422)):
            with self.subTest(posicion=posicion):
                cuerpo = altera(self.simulado.lote(self.reto(), self.ahora), posicion)
                self.assertEqual(self.Lote._recibe(cuerpo, self.ahora), (esperado, b''))
        self.assertFalse(self.Registro.search([('dispositivo_id', '=', self.dispositivo.id)]))
        self.assertEqual(self.motivos(), ['firma', 'cadena', 'secuencia'])
        self.assertEqual(self.envia()[0], 200)

    def test_rf03_senala_la_posicion(self):
        for _ in range(5):
            self.simulado.ficha(self.ahora - 60)
        elementos = self.simulado.encadena()
        for byte in (30, 40, 66, 70):
            with self.subTest(byte=byte):
                alterados = [*elementos[:3], altera(elementos[3], byte), elementos[4]]
                self.assertEqual(self.envia(registros=alterados), (422, b''))
                incidencia = self.Incidencia.search([('dispositivo_id', '=', self.dispositivo.id)], limit=1)
                self.assertEqual((incidencia.motivo, incidencia.secuencia), ('cadena', 4))
        self.assertEqual(self.envia()[0], 200)

    def test_rf03_registro_y_hash_alterados(self):
        """Con el hash recalculado, el último registro solo lo delata el hash final firmado."""
        for _ in range(5):
            self.simulado.ficha(self.ahora - 60)
        elementos = self.simulado.encadena()
        for indice, secuencia in ((2, 4), (4, 0)):
            with self.subTest(indice=indice):
                datos = altera(elementos[indice][:protocolo.REGISTRO.size], 30)
                previo = elementos[indice - 1][protocolo.REGISTRO.size:]
                alterado = datos + protocolo.sha256(b'REG1', previo, datos)
                registros = [*elementos[:indice], alterado, *elementos[indice + 1:]]
                self.assertEqual(self.envia(registros=registros), (422, b''))
                incidencia = self.Incidencia.search([('dispositivo_id', '=', self.dispositivo.id)], limit=1)
                self.assertEqual((incidencia.motivo, incidencia.secuencia), ('cadena', secuencia))
        self.assertFalse(self.Registro.search([('dispositivo_id', '=', self.dispositivo.id)]))
        self.assertEqual(self.envia()[0], 200)

    def test_rf04_registros_quitados(self):
        for _ in range(8):
            self.simulado.ficha(self.ahora - 60)
        registros = self.simulado.encadena()
        self.assertEqual(self.envia(registros=registros[:-3]), (422, b''))
        self.assertEqual(self.envia(registros=registros[:2] + registros[3:]), (422, b''))
        self.assertEqual(self.envia(registros=[registros[1], registros[0], *registros[2:]]), (422, b''))
        self.assertEqual(self.envia(registros=[*registros, registros[-1]]), (422, b''))
        self.assertEqual(self.motivos(), ['incompleta', 'secuencia', 'secuencia', 'secuencia'])
        incidencias = self.Incidencia.search([('dispositivo_id', '=', self.dispositivo.id)], order='id')
        self.assertEqual(incidencias.mapped('secuencia'), [6, 3, 1, 9])
        lotes = self.Lote.search([('dispositivo_id', '=', self.dispositivo.id)])
        self.assertEqual(set(lotes.mapped('resultado')), {'rechazado'})
        self.assertFalse(any(lote.acuse for lote in lotes))
        self.assertEqual(self.envia()[0], 200)

    def test_rf05_lote_repetido(self):
        self.simulado.ficha(self.ahora - 60)
        respuestas = [self.envia(guarda=False) for _ in range(3)]
        self.assertEqual(respuestas[0][0], 200)
        self.assertEqual(respuestas, [respuestas[0]] * 3)
        self.assertEqual(self.Registro.search_count([('dispositivo_id', '=', self.dispositivo.id)]), 1)
        self.assertEqual(len(self.asistencias()), 1)

    def test_rf05_solape(self):
        self.simulado.ficha(self.ahora - 60)
        self.envia(guarda=False)
        self.simulado.ficha(self.ahora - 30, tipo=2)
        self.assertEqual(self.estado(self.envia()[1]), protocolo.ACEPTADO)
        self.assertEqual(self.Registro.search_count([('dispositivo_id', '=', self.dispositivo.id)]), 2)
        self.assertEqual(len(self.asistencias()), 1)

    def test_rf05_lote_atrasado(self):
        self.simulado.ficha(self.ahora - 3600)
        atrasado = self.simulado.lote(self.reto(), self.ahora)
        self.simulado.ficha(self.ahora - 60, tipo=2)
        self.envia()
        codigo, cuerpo = self.Lote._recibe(atrasado, self.ahora)
        self.assertEqual((codigo, self.estado(cuerpo)), (200, protocolo.ACEPTADO))
        self.assertEqual(self.dispositivo.secuencia_custodiada, 2)
        self.simulado.ficha(self.ahora)
        self.assertEqual(self.estado(self.envia()[1]), protocolo.ACEPTADO)
        self.assertEqual(self.dispositivo.secuencia_aceptada, 3)
        self.assertFalse(self.motivos())

    def test_rf05_lote_atrasado_en_cuarentena(self):
        self.dispositivo.secuencia_custodiada = -1
        self.simulado.ficha(self.ahora - 3600)
        atrasado = self.simulado.lote(self.reto(), self.ahora)
        self.simulado.ficha(self.ahora - 60, tipo=2)
        self.envia()
        self.assertEqual(self.estado(self.Lote._recibe(atrasado, self.ahora)[1]), protocolo.CUARENTENA)
        self.assertEqual(self.dispositivo.secuencia_custodiada, 2)
        self.assertFalse(self.dispositivo.bifurcado)

    def test_rf05_hueco(self):
        for _ in range(3):
            self.simulado.ficha(self.ahora - 60)
        ultimo = self.simulado.pendientes[-1]
        previo = b'\x07' * 32
        final = protocolo.sha256(b'REG1', previo, ultimo)
        codigo, cuerpo = self.envia(
            registros=[ultimo + final], primera=3, numero=1, hash_previo=previo, hash_final=final)
        self.assertEqual((codigo, self.estado(cuerpo)), (200, protocolo.CUARENTENA))
        self.assertEqual(self.motivos(), ['hueco'])
        self.assertFalse(self.asistencias())

    def test_rf05_secuencia_de_64_bits(self):
        self.simulado.secuencia = 2**40
        ultimo = self.simulado.ficha(self.ahora - 60)
        previo = protocolo.hash_inicial(self.simulado.identificador, self.simulado.publica)
        self.assertEqual(self.estado(self.envia(primera=2**40 + 1, numero=1, hash_previo=previo)[1]),
                         protocolo.CUARENTENA)
        self.assertEqual(self.dispositivo.secuencia_custodiada, 2**40 + 1)
        self.assertEqual(len(ultimo), 67)

    def test_rf08_cadena_distinta(self):
        original = self.simulado.ficha(self.ahora - 900)
        self.envia(guarda=False)
        self.simulado.secuencia, self.simulado.pendientes = 0, []
        self.simulado.hash = self.simulado.anterior
        self.simulado.ficha(self.ahora - 800, tipo=2)
        self.simulado.ficha(self.ahora - 60, tipo=2)
        self.assertEqual(self.estado(self.envia()[1]), protocolo.CUARENTENA)
        self.assertTrue(self.dispositivo.bifurcado)
        self.assertEqual(self.dispositivo.secuencia_aceptada, 1)
        lote = self.Lote.search([('dispositivo_id', '=', self.dispositivo.id), ('pendiente', '=', True)])
        self.env.user.group_ids += self.env.ref('registro_jornada_rfid.grupo_cuarentena')
        lote._resuelve('Revisado')
        registros = self.Registro.search([('dispositivo_id', '=', self.dispositivo.id)])
        self.assertEqual(registros.mapped('secuencia'), [1, 2])
        self.assertEqual(registros[0].datos.content, original)
        self.assertEqual(self.motivos(), ['bifurcacion', 'conflicto'])
        self.simulado.ficha(self.ahora - 10)
        self.assertEqual(self.estado(self.envia()[1]), protocolo.CUARENTENA)

    def test_rf08_copia_antigua(self):
        self.simulado.ficha(self.ahora - 900)
        self.envia()
        antigua = {campo: self.dispositivo[campo] for campo in (
            'secuencia_aceptada', 'hash_aceptado', 'secuencia_custodiada', 'hash_custodiado')}
        self.simulado.ficha(self.ahora - 800, tipo=2)
        self.envia()
        self.dispositivo.write(antigua)
        for hora in (700, 600):
            self.simulado.ficha(self.ahora - hora, tipo=1 if hora == 700 else 2)
            self.assertEqual(self.estado(self.envia()[1]), protocolo.CUARENTENA)
        self.assertEqual(self.motivos(), ['copia_antigua'])
        self.assertEqual(len(self.asistencias()), 1)

    def test_rf01_campo_no_valido(self):
        for campos in (
                {'tipo': 0}, {'tipo': 99}, {'clase': 99}, {'version': 2}, {'tarjeta': protocolo.CEROS},
                {'clase': 2, 'tipo': 4}, {'clase': 2, 'tarjeta': b'\x01' * 32},
                {'hora': -2**63}, {'hora': 2**63 - 1}, {'hora': protocolo.HORA_MINIMA - 1},
                {'hora': self.ahora + 121}):
            with self.subTest(campos=campos):
                self.simulado, self.dispositivo = self.alta()
                self.simulado.ficha(**{'hora': self.ahora, **campos})
                self.assertEqual(self.estado(self.envia()[1]), protocolo.CUARENTENA)
                self.assertEqual(self.motivos(), ['campo'])
        self.assertFalse(self.asistencias())

    def test_rf09_desfase(self):
        self.simulado.ficha(self.ahora - 60)
        self.envia(hora=self.ahora - 45)
        lote = self.Lote.search([('dispositivo_id', '=', self.dispositivo.id)])
        self.assertEqual(lote.desfase, 45)
        self.simulado.ficha(self.ahora - 50, tipo=2)
        self.assertEqual(self.estado(self.envia(hora=-2**63)[1]), protocolo.CUARENTENA)
        self.assertEqual(self.Lote.search([('pendiente', '=', True)], limit=1).desfase, 0)

    def test_rf09_la_demora_no_cuenta(self):
        self.simulado.ficha(self.ahora - 60)
        self.envia(hora=self.ahora - 90, demora=40)
        self.assertEqual(self.Lote.search([('dispositivo_id', '=', self.dispositivo.id)]).desfase, 90)

    def test_rf09_reloj_adelantado(self):
        for adelanto in (130, 3600):
            self.simulado, self.dispositivo = self.alta()
            self.simulado.ficha(self.ahora - 60)
            self.assertEqual(self.estado(self.envia(hora=self.ahora + adelanto)[1]), protocolo.CUARENTENA)
            lote = self.Lote.search([('dispositivo_id', '=', self.dispositivo.id)])
            self.assertEqual((lote.desfase, self.motivos()), (-adelanto, ['campo']))

    def test_rf09_cambios_de_hora(self):
        self.simulado.ficha(self.ahora - 600)
        self.envia(hora=self.ahora - 45)
        self.simulado.ficha(self.ahora - 500, tipo=1, clase=2)
        self.simulado.ficha(self.ahora - 550, tipo=2, clase=2)
        self.simulado.ficha(self.ahora - 540, tipo=3, clase=2)
        self.simulado.ficha(self.ahora - 545, tipo=2)
        self.assertEqual(self.estado(self.envia()[1]), protocolo.ACEPTADO)
        self.assertEqual(self.motivos(), ['reloj_parado', 'reloj_ajustado', 'reloj_retrocede'])
        incidencias = self.Incidencia.search([('dispositivo_id', '=', self.dispositivo.id)], order='id')
        self.assertEqual(incidencias.mapped('secuencia'), [2, 3, 5])
        self.assertIn('45', incidencias[1].detalle)
        self.simulado.ficha(self.ahora - 700)
        self.envia()
        self.assertEqual(self.motivos()[3], 'reloj_retrocede')

    def test_rf07_acuse_previo(self):
        self.simulado.ficha(self.ahora - 60)
        self.envia()
        bueno = self.simulado.acuse
        self.simulado.ficha(self.ahora - 30, tipo=2)
        cuerpo = self.simulado.lote(self.reto(), self.ahora)
        self.assertEqual(self.Lote._recibe(altera(cuerpo, len(cuerpo) - 5), self.ahora), (422, b''))
        sin_acuse = self.simulado.lote(self.reto(), self.ahora)[:-len(bueno)] + b'\x00'
        self.assertEqual(self.Lote._recibe(sin_acuse, self.ahora), (422, b''))
        self.assertEqual(self.motivos(), ['acuse_previo'] * 2)
        self.assertEqual(self.envia()[0], 200)

    def test_rnf06_reto(self):
        self.simulado.ficha(self.ahora - 60)
        reto = self.reto()
        cuerpo = self.simulado.lote(reto, self.ahora)
        falso = altera(cuerpo, 210)
        self.assertEqual(self.Lote._recibe(falso, self.ahora)[0], 403)
        self.assertEqual(self.Lote._recibe(cuerpo, self.ahora + 301)[0], 409)
        self.assertEqual(self.Lote._recibe(cuerpo, self.ahora)[0], 200)
        self.assertEqual(self.Lote._recibe(cuerpo, self.ahora)[0], 409)
        _otro, ajeno = self.alta()
        cuerpo = self.simulado.lote(self.reto(ajeno), self.ahora)
        self.assertEqual(self.Lote._recibe(cuerpo, self.ahora)[0], 409)

    def test_rnf06_maximo_de_retos(self):
        primero = self.reto()
        for _ in range(100):
            ultimo = self.reto()
        retos = self.env['registro.jornada.reto'].search([('dispositivo_id', '=', self.dispositivo.id)])
        self.assertEqual(len(retos), 100)
        self.assertNotIn(primero.hex(), retos.mapped('valor'))
        self.assertIn(ultimo.hex(), retos.mapped('valor'))

    def test_rnf02_sin_alta_y_revocado(self):
        registrado, self.simulado = self.simulado, type(self.simulado)()
        self.simulado.ficha(self.ahora)
        for _ in range(3):
            self.assertEqual(self.envia(), (403, b''))
        incidencia = self.Incidencia.search([('motivo', '=', 'firma'), ('dispositivo_id', '=', False)], limit=1)
        self.assertEqual(incidencia.contador, 3)
        self.assertFalse(incidencia.lote_id)
        self.simulado = registrado
        self.simulado.ficha(self.ahora)
        self.dispositivo.estado = 'revocado'
        self.assertEqual(self.envia(), (403, b''))
        self.assertEqual(self.motivos(), ['revocado'])
        self.assertTrue(self.Lote.search([('dispositivo_id', '=', self.dispositivo.id)]).mensaje)

    def test_rf03_mensaje_mal_formado(self):
        self.simulado.ficha(self.ahora)
        cuerpo = self.simulado.lote(self.reto(), self.ahora)
        for malo in (b'', cuerpo[:100], b'OTRO' + cuerpo[4:], cuerpo[:200]):
            self.assertEqual(self.Lote._recibe(malo, self.ahora), (400, b''))

    def test_rf03_lote_firmado_incompleto(self):
        self.simulado.ficha(self.ahora - 60)
        cuerpo = self.simulado.lote(self.reto(), self.ahora)[:-1]
        self.assertEqual(self.Lote._recibe(cuerpo, self.ahora), (422, b''))
        self.assertEqual(self.motivos(), ['mensaje'])
        lote = self.Lote.search([('dispositivo_id', '=', self.dispositivo.id)])
        self.assertEqual((lote.resultado, lote.mensaje.content), ('rechazado', cuerpo))
        self.assertFalse(lote.acuse)
