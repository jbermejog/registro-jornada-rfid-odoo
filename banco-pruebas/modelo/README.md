# Modelo del protocolo

Modelo de simulación de [docs/protocolo.md](../../docs/protocolo.md) y banco que lo comprueba con cortes y lotes alterados. Usa criptografía real y simula el almacenamiento, la red y la base de datos.

```bash
cd banco-pruebas/modelo
uv run --no-project --with cryptography python3 banco_modelo.py
```

Para regenerar los [vectores de prueba](../vectores/v1.json), que comparten el firmware y el módulo de Odoo:

```bash
uv run --no-project --with cryptography python3 genera_vectores.py
```

Las claves de los vectores son públicas y solo de ensayo. Los retos y las firmas cambian en cada ejecución, así que las firmas se comprueban verificándolas.

El banco termina con «Pruebas fallidas: 0» si todo es correcto. Los resultados y los límites de la prueba están en el apartado 8 del protocolo.

