# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

{
    'name': 'Registro de jornada RFID',
    'version': '20.0.1.1.0',
    'summary': 'Recibe fichajes firmados de dispositivos portátiles sin conexión',
    'description': "Trabajo Fin de Estudios del Grado en Ingeniería Informática de UNIR.",
    'author': 'José Javier Bermejo González',
    'category': 'Human Resources/Attendances',
    'license': 'LGPL-3',
    'depends': ['hr_attendance'],
    'data': [
        'security/grupos.xml',
        'security/ir.access.csv',
        'views/vistas.xml',
        'data/tareas.xml',
    ],
}
