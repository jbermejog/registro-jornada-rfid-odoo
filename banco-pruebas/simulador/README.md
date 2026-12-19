# Simulador del dispositivo

Hace de dispositivo por HTTPS real, con `odoo/secretos/ca.crt` como única autoridad. Usa el `Device` del [modelo](../modelo/README.md) y cambia su servidor por las peticiones `/sesion` y `/lote`. Puede cortar la conexión a mitad de envío, descartar el acuse y alterar un lote.

Con Docker en marcha y `odoo/secretos/` creado:

```bash
cd banco-pruebas/simulador
uv run --no-project --with cryptography python3 -m unittest -v prueba_simulador
```

Las pruebas levantan un Odoo desechable en el puerto 8444, con su propia base de datos, y lo borran al terminar. No tocan la base de desarrollo. Tardan algo más de un minuto, porque respetan el límite de peticiones de nginx.
