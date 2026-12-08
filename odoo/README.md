# Módulo de Odoo

Módulo en Python que registra los dispositivos y sus claves, recibe los lotes por un canal autenticado sobre TLS, verifica la secuencia y el hash encadenado, descarta los duplicados y crea las asistencias en `hr_attendance`. Se despliega con Docker Compose.

Se desarrolla en la segunda fase del trabajo (objetivo OE4). El manifiesto del módulo declarará `'license': 'LGPL-3'`.
