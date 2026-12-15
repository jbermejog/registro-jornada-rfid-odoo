# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

import random
import sys
from collections import Counter
from modelo_protocolo import *

CORTES = [None, 'sesion', 'envio', 'antes_commit', 'tras_commit', 'acuse_sin_guardar', 'acuse_guardado', 'borrado']
cambia = lambda b, i: b[:i] + bytes([b[i] ^ 1]) + b[i + 1:]
MANIPULA = {
    'altera fichaje': lambda c, g, r: (c, g, [cambia(r[0], 30)] + r[1:]),
    'altera cierre': lambda c, g, r: (cambia(c, 40), g, r),
    'altera firma': lambda c, g, r: (c, cambia(g, 20), r),
    'quita 3 ultimos': lambda c, g, r: (c, g, r[:-3]),
    'quita intermedio': lambda c, g, r: (c, g, r[:2] + r[3:]),
    'reordena': lambda c, g, r: (c, g, [r[1], r[0]] + r[2:]),
    'inserta': lambda c, g, r: (c, g, r + [r[-1]]),
}
fallos = 0


def prueba(nombre, correcto, detalle=''):
    global fallos
    fallos += not correcto
    print('CORRECTO' if correcto else 'FALLO   ', nombre, detalle)


def contiene(objeto, dato):
    if isinstance(objeto, bytes):
        return objeto == dato
    if isinstance(objeto, dict):
        return any(contiene(v, dato) for v in objeto.values())
    if isinstance(objeto, (list, set, tuple)):
        return any(contiene(v, dato) for v in objeto)
    return False


def sincroniza(d, s, t, corte=None, mut=None):
    try:
        return d.synchronize(s, t, corte, mut)
    except SimulatedInterruption:
        return 'corte'
    except ProtocolError as e:
        return 'error: %s' % e


def cortes_aleatorios(con_manipulacion, semilla):
    random.seed(semilla)
    n = Counter()
    for _ in range(1000):
        s = Server(); d = Device(s); o = []; t = 0
        for _ in range(12):
            for _ in range(random.randint(3, 6) if con_manipulacion else random.randint(0, 6)):
                t += 60
                try:
                    o.append(d.record_event(t, random.choice((1, 2)), random.random() < .1))
                except SimulatedInterruption:
                    n['cortes'] += 1
            d._clean_confirmed()
            if con_manipulacion and len(d.records) >= 3 and random.random() < .5:
                n['alterados'] += 1
                antes = dict(s.events)
                r = sincroniza(d, s, t, None, random.choice(list(MANIPULA.values())))
                n['ya recibidos'] += r == 'repetido'
                n['aceptados'] += r not in ('no_integro', 'firma', 'repetido') or s.events != antes
            else:
                n['cortes'] += sincroniza(d, s, t, random.choice(CORTES)) == 'corte'
        for _ in range(3):
            sincroniza(d, s, t)
        g = [s.events[k] for k in sorted(s.events)]
        n['perdidos'] += len(set(o) - set(g)); n['duplicados'] += len(g) - len(set(g))
        n['bloqueados'] += bool(d.records); n['distintos'] += g != o
    return n


def cuarentena_con_cortes(semilla):
    random.seed(semilla)
    n = Counter()
    for _ in range(1000):
        s = Server(); d = Device(s); t = 0; nuevos = []
        for _ in range(3):
            for _ in range(random.randint(1, 4)):
                t += 1; d.record_event(t, 1)
            sincroniza(d, s, t, random.choice(CORTES))
        sincroniza(d, s, t)
        copia = dict(s.events), dict(s.heads), dict(s.acknowledgements)
        for _ in range(2):
            t += 1; d.record_event(t, 1)
        sincroniza(d, s, t)
        s.events, s.heads, s.acknowledgements = copia
        for _ in range(6):
            for _ in range(random.randint(1, 4)):
                t += 1
                nuevos.append(d.record_event(t, random.choice((1, 2)), record_class=random.choice((1, 2))))
            n['cortes'] += sincroniza(d, s, t, random.choice(CORTES)) == 'corte'
        for _ in range(3):
            sincroniza(d, s, t)
        n['no custodiados'] += len(set(nuevos) - set(s.quarantine_records.values()))
        n['asistencias creadas'] += len(set(nuevos) & set(s.events.values()))
        n['bloqueados'] += bool(d.records)
    return n


n = cortes_aleatorios(False, 7)
prueba('cortes aleatorios', not (n['perdidos'] or n['duplicados'] or n['bloqueados'] or n['distintos']), dict(n))
n = cortes_aleatorios(True, 11)
prueba('cortes y lotes alterados', not (n['perdidos'] or n['duplicados'] or n['bloqueados'] or n['distintos'] or n['aceptados']), dict(n))
n = cuarentena_con_cortes(3)
prueba('cuarentena con cortes', not (n['no custodiados'] or n['asistencias creadas'] or n['bloqueados']), dict(n))
for nombre, m in MANIPULA.items():
    s = Server(); d = Device(s); [d.record_event(i, 1) for i in range(8)]
    r = sincroniza(d, s, 9, None, m)
    prueba(nombre, r in ('no_integro', 'firma') and not s.events and len(d.records) == 8, r)

s = Server(); d = Device(s); d.record_event(1, 1); sincroniza(d, s, 2)
copia = dict(s.events), dict(s.heads), dict(s.acknowledgements)
d.record_event(3, 2); sincroniza(d, s, 4)
s.events, s.heads, s.acknowledgements = copia
q = [d.record_event(5, 1)]; r1 = sincroniza(d, s, 6)
q.append(d.record_event(7, 2)); r2 = sincroniza(d, s, 8)
prueba('copia antigua de Odoo en cuarentena', r1 == r2 == 'cuarentena', (r1, r2))
prueba('la cuarentena conserva los registros', all(contiene(vars(s), x) or contiene(d.records, x) for x in q),
       '%d de %d localizables' % (sum(contiene(vars(s), x) or contiene(d.records, x) for x in q), len(q)))
prueba('la cuarentena no crea asistencias', not any(x in s.events.values() for x in q))


def clase(c):
    s = Server(); d = Device(s)
    r = RECORD.pack(1, c, d.device_id, 1, 5, bytes(32), 1)
    d.records.append((r, sha256(b'REG1', d.genesis_hash, r)))
    return sincroniza(d, s, 9)


prueba('clases 1 y 2 admitidas', clase(1) == clase(2) == 'ok')
prueba('clases no definidas rechazadas', clase(0) != 'ok' and clase(99) != 'ok', (clase(0), clase(99)))
s = Server(); d = Device(s)
for i in range(100):
    d.record_event(i, 1); sincroniza(d, s, i, 'tras_commit'); sincroniza(d, s, i)
prueba('los retos usados no se acumulan', not s._nonces, len(s._nonces))
print('\nPruebas fallidas:', fallos)
sys.exit(bool(fallos))
