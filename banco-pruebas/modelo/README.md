# Modelo del protocolo

Modelo de simulación de [docs/protocolo.md](../../docs/protocolo.md) y banco que lo comprueba con cortes y lotes alterados. Usa criptografía real y simula el almacenamiento, la red y la base de datos.

```bash
cd banco-pruebas/modelo
uv run --no-project --with cryptography python3 banco_modelo.py
```

El banco termina con «Pruebas fallidas: 0» si todo es correcto. Los resultados y los límites de la prueba están en el apartado 8 del protocolo.

