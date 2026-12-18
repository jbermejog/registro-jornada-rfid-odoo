# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .. import protocolo
from ..campos import EnteroLargo

EDITABLES = {'name', 'estado', 'conjunto_minimo'}
INMUTABLES = {'identificador', 'clave_publica'}


class Dispositivo(models.Model):
    """Dispositivo portátil dado de alta, con su clave y sus posiciones en la cadena."""

    _name = 'registro.jornada.dispositivo'
    _description = 'Dispositivo de fichaje'

    name = fields.Char('Nombre', required=True)
    identificador = fields.Char(required=True, help='16 bytes en hexadecimal')
    clave_publica = fields.Char('Clave pública', required=True, help='65 bytes en hexadecimal')
    huella = fields.Char(compute='_compute_huella', store=True)
    conjunto_minimo = fields.Integer('Conjunto de firmas mínimo', default=1, required=True)
    estado = fields.Selection(
        [('activo', 'Activo'), ('revocado', 'Revocado')], default='activo', required=True)
    secuencia_aceptada = EnteroLargo('Última secuencia aceptada', readonly=True)
    hash_aceptado = fields.Char('Último hash aceptado', readonly=True)
    secuencia_custodiada = EnteroLargo('Última secuencia custodiada', readonly=True)
    hash_custodiado = fields.Char('Último hash custodiado', readonly=True)
    bifurcado = fields.Boolean('Cadena distinta', readonly=True)
    lote_ids = fields.One2many('registro.jornada.lote', 'dispositivo_id', 'Lotes')
    en_cuarentena = fields.Boolean(compute='_compute_en_cuarentena')

    _identificador_unico = models.Constraint(
        'UNIQUE (identificador)', 'Ya existe un dispositivo con ese identificador.')

    @api.depends('clave_publica')
    def _compute_huella(self):
        for dispositivo in self:
            clave = dispositivo.clave_publica
            dispositivo.huella = clave and protocolo.sha256(bytes.fromhex(clave)).hex()

    @api.depends('bifurcado', 'lote_ids.pendiente')
    def _compute_en_cuarentena(self):
        for dispositivo in self:
            dispositivo.en_cuarentena = dispositivo.bifurcado or bool(
                self.env['registro.jornada.lote'].search_count(
                    [('dispositivo_id', '=', dispositivo.id), ('pendiente', '=', True)], limit=1))

    @api.model_create_multi
    def create(self, vals_list):
        """Valida la identidad y coloca las dos posiciones en h(0)."""
        for vals in vals_list:
            try:
                identificador = bytes.fromhex(vals['identificador'])
                clave = bytes.fromhex(vals['clave_publica'])
                protocolo.carga_clave_publica(clave)
            except ValueError as error:
                raise ValidationError(self.env._('Datos de alta no válidos: %s', error)) from error
            if len(identificador) != 16:
                raise ValidationError(self.env._('El identificador debe tener 16 bytes.'))
            inicial = protocolo.hash_inicial(identificador, clave).hex()
            vals.update(
                identificador=identificador.hex(), clave_publica=clave.hex(), bifurcado=False,
                secuencia_aceptada=0, hash_aceptado=inicial,
                secuencia_custodiada=0, hash_custodiado=inicial)
        return super().create(vals_list)

    def write(self, vals):
        """Impide cambiar la identidad y, desde la interfaz, las posiciones."""
        if INMUTABLES & vals.keys() or (not self.env.su and vals.keys() - EDITABLES):
            raise UserError(self.env._('La identidad y la cadena de un dispositivo no se modifican.'))
        return super().write(vals)

    def _bloquea(self):
        """Bloquea la fila para atender en orden los envíos simultáneos."""
        self.env.cr.execute(
            'SELECT id FROM registro_jornada_dispositivo WHERE id = %s FOR UPDATE', [self.id],
            log_exceptions=False)
