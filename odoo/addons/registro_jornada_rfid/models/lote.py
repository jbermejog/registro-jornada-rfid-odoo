# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import BinaryBytes

from .. import claves, protocolo
from ..campos import EnteroLargo, a_fecha
from .borrado import APROBADO

RESOLUCION = {'resolucion', 'responsable_id', 'fecha_resolucion'}
GRUPO_RESOLUCION = 'registro_jornada_rfid.grupo_cuarentena'


class Lote(models.Model):
    """Mensaje firmado por un dispositivo, tal como se recibió, y su acuse."""

    _name = 'registro.jornada.lote'
    _description = 'Lote recibido'
    _order = 'id desc'

    dispositivo_id = fields.Many2one(
        'registro.jornada.dispositivo', 'Dispositivo', required=True, readonly=True, ondelete='restrict')
    mensaje = fields.Binary('Mensaje recibido', required=True, readonly=True, attachment=False)
    primera = EnteroLargo('Primera secuencia', readonly=True)
    ultima = EnteroLargo('Última secuencia', readonly=True)
    numero = fields.Integer('Registros', readonly=True)
    hash_final = fields.Char(readonly=True)
    resultado = fields.Selection([
        ('aceptado', 'Aceptado'), ('cuarentena', 'Cuarentena'), ('rechazado', 'Rechazado, sin acuse'),
    ], required=True, readonly=True)
    recibido = fields.Datetime(required=True, readonly=True)
    desfase = EnteroLargo('Desfase (s)', readonly=True)
    acuse = fields.Binary(readonly=True, attachment=False)
    firmas_acuse = fields.Binary('Firmas del acuse', readonly=True, attachment=False)
    registro_ids = fields.One2many('registro.jornada.registro', 'lote_id', 'Registros aceptados')
    incidencia_ids = fields.One2many('registro.jornada.incidencia', 'lote_id', 'Incidencias')
    resolucion = fields.Text('Motivo de la resolución', readonly=True)
    responsable_id = fields.Many2one('res.users', 'Responsable', readonly=True)
    fecha_resolucion = fields.Datetime('Fecha de resolución', readonly=True)
    pendiente = fields.Boolean('Pendiente de resolver', compute='_compute_pendiente', store=True)

    _acusado_unico = models.UniqueIndex(
        "(dispositivo_id, ultima, hash_final) WHERE resultado != 'rechazado'", 'Lote ya acusado.')

    @api.depends('resultado', 'fecha_resolucion')
    def _compute_pendiente(self):
        for lote in self:
            lote.pendiente = lote.resultado == 'cuarentena' and not lote.fecha_resolucion

    @api.depends('dispositivo_id', 'primera', 'ultima')
    def _compute_display_name(self):
        for lote in self:
            lote.display_name = f'{lote.dispositivo_id.name} {lote.primera}-{lote.ultima}'

    def write(self, vals):
        """Lo recibido no se modifica. Solo se anota la resolución, una vez."""
        if vals.keys() - RESOLUCION - {'pendiente'} or any(lote.fecha_resolucion for lote in self):
            raise UserError(self.env._('Un lote recibido no se modifica.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _impide_borrado(self):
        if self.env.context.get('borrado') is not APROBADO:
            raise UserError(self.env._('Los lotes recibidos no se borran.'))

    def _recibe(self, cuerpo, ahora):
        """Aplica las reglas del servidor y devuelve el código HTTP y la respuesta."""
        lector = protocolo.Lector(cuerpo)
        try:
            datos, cierre, firmas = protocolo.lee_cierre(lector)
        except protocolo.MensajeNoValido:
            return 400, b''

        incidencias = self.env['registro.jornada.incidencia']
        dispositivo = self.env['registro.jornada.dispositivo'].search(
            [('identificador', '=', cierre.dispositivo.hex())])
        if (not dispositivo or cierre.conjunto < dispositivo.conjunto_minimo
                or not protocolo.verifica(bytes.fromhex(dispositivo.clave_publica), firmas, datos)):
            incidencias._cuenta_firma(dispositivo, ahora)
            return 403, b''

        dispositivo._bloquea()
        valores = {
            'dispositivo_id': dispositivo.id, 'mensaje': BinaryBytes(cuerpo), 'recibido': a_fecha(ahora),
            'primera': cierre.primera, 'ultima': cierre.ultima, 'numero': cierre.numero,
            'hash_final': cierre.hash_final.hex(),
        }
        if dispositivo.estado == 'revocado':
            self._rechaza(valores, 'revocado')
            return 403, b''
        emision = self.env['registro.jornada.reto']._consume(dispositivo, cierre.reto, ahora)
        if emision is None:
            return 409, b''

        repetido = self.search([
            ('dispositivo_id', '=', dispositivo.id), ('ultima', '=', cierre.ultima),
            ('hash_final', '=', cierre.hash_final.hex()), ('resultado', '!=', 'rechazado'),
        ])
        if repetido:
            return 200, repetido._respuesta()

        clave = claves.clave_firma()
        try:
            registros, previo = protocolo.lee_registros(lector)
            if not protocolo.acuse_previo_valido(
                    cierre, previo, protocolo.bytes_clave_publica(clave.public_key())):
                raise protocolo.RegistrosNoCoinciden('acuse_previo')
            cadena = protocolo.recorre_cadena(cierre, registros)
        except protocolo.MensajeNoValido as error:
            self._rechaza(valores, 'mensaje', detalle=str(error))
            return 422, b''
        except protocolo.RegistrosNoCoinciden as error:
            self._rechaza(valores, error.motivo, error.secuencia)
            return 422, b''

        registros = [datos for datos, _hash in registros]
        motivos = self._motivos_cuarentena(dispositivo, cierre, registros, cadena, ahora)
        cuarentena = bool(motivos) or dispositivo.en_cuarentena
        acuse = protocolo.crea_acuse(
            cierre, protocolo.CUARENTENA if cuarentena else protocolo.ACEPTADO, ahora, emision)
        lote = self.create({
            **valores,
            'resultado': 'cuarentena' if cuarentena else 'aceptado',
            'desfase': protocolo.Acuse(*protocolo.ACUSE.unpack(acuse)).desfase,
            'acuse': BinaryBytes(acuse),
            'firmas_acuse': BinaryBytes(protocolo.firma(clave, acuse)),
        })
        for motivo, secuencia in motivos:
            incidencias.create({
                'dispositivo_id': dispositivo.id, 'lote_id': lote.id,
                'motivo': motivo, 'secuencia': secuencia,
            })
        if not cuarentena:
            self.env['registro.jornada.registro']._inserta(lote, registros, cadena, ahora)
        bifurca = any(motivo == 'bifurcacion' for motivo, _ in motivos)
        if bifurca or cierre.ultima > dispositivo.secuencia_custodiada:
            posicion = {
                'secuencia_custodiada': cierre.ultima, 'hash_custodiado': cierre.hash_final.hex(),
                'bifurcado': bifurca or dispositivo.bifurcado}
            if not cuarentena:
                posicion |= {
                    'secuencia_aceptada': cierre.ultima, 'hash_aceptado': cierre.hash_final.hex()}
            dispositivo.write(posicion)
        return 200, lote._respuesta()

    def _motivos_cuarentena(self, dispositivo, cierre, registros, cadena, ahora):
        """Devuelve los motivos de cuarentena con la secuencia afectada."""
        motivos = []
        invalida = next((
            registro.secuencia
            for registro in (protocolo.Registro(*protocolo.REGISTRO.unpack(r)) for r in registros)
            if not protocolo.campos_validos(registro, ahora)), None)
        if invalida or not protocolo.hora_valida(cierre.hora, ahora):
            motivos.append(('campo', invalida or 0))
        custodiada = dispositivo.secuencia_custodiada
        if cierre.secuencia_acuse > custodiada:
            motivos.append(('copia_antigua', cierre.secuencia_acuse))
        elif cierre.primera > custodiada + 1:
            motivos.append(('hueco', custodiada + 1))
        elif cierre.ultima < custodiada:
            if self._hash_custodiado(dispositivo, cierre.ultima) != cierre.hash_final:
                motivos.append(('bifurcacion', cierre.primera))
        elif [cierre.hash_previo, *cadena][custodiada - cierre.primera + 1].hex() != dispositivo.hash_custodiado:
            motivos.append(('bifurcacion', cierre.primera))
        return motivos

    def _hash_custodiado(self, dispositivo, secuencia):
        """Recalcula el hash de una secuencia desde el último lote acusado que la contiene."""
        lote = self.search([
            ('dispositivo_id', '=', dispositivo.id), ('resultado', '!=', 'rechazado'),
            ('primera', '<=', secuencia), ('ultima', '>=', secuencia),
        ], limit=1)
        if not lote:
            return None
        cierre, _registros, cadena = lote._contenido()
        return cadena[secuencia - cierre.primera]

    def _desfase_anterior(self):
        """Describe el desfase del lote previo, que distingue un ajuste automático de uno manual."""
        previo = self.search([
            ('dispositivo_id', '=', self.dispositivo_id.id), ('id', '<', self.id),
            ('resultado', '!=', 'rechazado')], limit=1)
        return self.env._('Desfase del lote anterior: %s s', previo.desfase) if previo else False

    def _contenido(self):
        """Devuelve el cierre, los registros y la cadena del mensaje guardado."""
        lector = protocolo.Lector(self.mensaje.content)
        _datos, cierre, _firmas = protocolo.lee_cierre(lector)
        registros, _previo = protocolo.lee_registros(lector)
        cadena = protocolo.recorre_cadena(cierre, registros)
        return cierre, [datos for datos, _hash in registros], cadena

    def _rechaza(self, valores, motivo, secuencia=0, detalle=False):
        """Guarda la evidencia de un lote firmado que no se acusa."""
        lote = self.create({**valores, 'resultado': 'rechazado'})
        self.env['registro.jornada.incidencia'].create({
            'dispositivo_id': lote.dispositivo_id.id, 'lote_id': lote.id,
            'motivo': motivo, 'secuencia': secuencia, 'detalle': detalle,
        })

    def _respuesta(self):
        """Forma la respuesta de /lote, sin configuración."""
        return self.acuse.content + self.firmas_acuse.content + b'\x00'

    def _resuelve(self, motivo):
        """Resuelve el lote más antiguo en cuarentena de su dispositivo.

        Registra las secuencias nuevas. Las que contradicen el original se quedan
        en el lote y abren una incidencia.
        """
        self.ensure_one()
        if not self.env.user.has_group(GRUPO_RESOLUCION):
            raise AccessError(self.env._('No tienes permiso para resolver cuarentenas.'))
        if not (motivo or '').strip():
            raise UserError(self.env._('Escribe el motivo de la resolución.'))
        lote = self.sudo()
        dispositivo = lote.dispositivo_id
        dispositivo._bloquea()
        primero = lote.search(
            [('dispositivo_id', '=', dispositivo.id), ('pendiente', '=', True)], order='id', limit=1)
        if lote != primero:
            raise UserError(self.env._('Resuelve antes los lotes anteriores del dispositivo.'))

        cierre, registros, cadena = lote._contenido()
        hora = protocolo.Acuse(*protocolo.ACUSE.unpack(lote.acuse.content)).hora
        lote.incidencia_ids._resuelve(motivo)
        conflictos = self.env['registro.jornada.registro'].sudo()._inserta(lote, registros, cadena, hora)
        for secuencia in conflictos:
            self.env['registro.jornada.incidencia'].sudo().create({
                'dispositivo_id': dispositivo.id, 'lote_id': lote.id,
                'motivo': 'conflicto', 'secuencia': secuencia,
            })
        if not conflictos and cierre.ultima > dispositivo.secuencia_aceptada:
            dispositivo.write({
                'secuencia_aceptada': cierre.ultima, 'hash_aceptado': cierre.hash_final.hex()})
        lote.write({
            'resolucion': motivo, 'responsable_id': self.env.uid,
            'fecha_resolucion': fields.Datetime.now(),
        })
