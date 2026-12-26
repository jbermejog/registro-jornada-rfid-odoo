# Verificador

Comprueba, sin Odoo, que los registros guardados en PostgreSQL son los que firmó el dispositivo (AM-08). La clave pública sale del acta de alta y no de la base de datos, porque la empresa podría cambiar las dos cosas a la vez.

Desde `odoo/`, exporta un dispositivo, con su `id` en la tabla `registro_jornada_dispositivo`:

```bash
docker compose exec -T postgres psql -U postgres -d registro_jornada -At -v id=1 \
  < ../banco-pruebas/verificador/exporta.sql > exportacion.json
```

Y compruébalo:

```bash
cd ../banco-pruebas/verificador
uv run --no-project --with cryptography python3 verificador.py ../../odoo/exportacion.json CLAVE_PUBLICA_04XY --acusada N
```

Compara la huella que muestra con la del acta. `N` es la línea `acusada` de la orden `estado` del dispositivo. Es opcional, pero sin ella no se detecta que falten los últimos lotes (AM-14).

| Resultado | Significado |
|---|---|
| `distinto` | Un campo de la tabla no coincide con el mensaje firmado |
| `falta` | El registro está en un lote firmado y no en la tabla |
| `sobra` | El registro está en la tabla y no en un lote firmado y admitido |
| `hueco`, `no enlaza` | Falta un lote intermedio, o la cadena no continúa |
| `no válido` | El mensaje de un lote no supera la firma o la cadena |

Termina con código 0 si no hay problemas y con 1 si los hay. Que el primer lote conservado no empiece en 1 es solo un aviso, porque ocurre tras el borrado a los cuatro años. No comprueba las asistencias de `hr_attendance`, que se pueden corregir de forma legítima.

La exportación contiene datos de la jornada: bórrala al terminar.

Pruebas:

```bash
uv run --no-project --with cryptography python3 -m unittest -v prueba_verificador
```
