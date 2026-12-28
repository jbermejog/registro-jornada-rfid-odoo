# Deriva del reloj

Mide contra NTP cuánto se desvía el DS3231 en siete días sin red (RNF-03: menos de 2 s, entre 0 y 40 °C). Usa las órdenes `estado` y `hora` de la consola del [firmware](../../firmware/README.md), con una placa sin dar de alta, porque una dada de alta puede ajustar el reloj al sincronizar.

Al empezar, pone el reloj en hora y hace la medida inicial:

```bash
cd banco-pruebas/deriva
uv run deriva.py inicio /dev/cu.wchusbserial10 --reloj DS3231SN-2 --firmware af6bb19 --temperatura 21
```

Deja el reloj contando con su pila al menos siete días y haz la medida final, con el mismo `--reloj`:

```bash
uv run deriva.py mide /dev/cu.wchusbserial10 --reloj DS3231SN-2 --firmware af6bb19 --temperatura 20.5
```

**No uses la orden `hora` a mano durante el ensayo**: corregiría el reloj y el resultado no valdría, y el programa no puede detectarlo.

`--reloj` identifica el módulo físico: usa siempre el mismo nombre para el mismo módulo. Para repetir un ensayo, repite `inicio`. Antes de cambiar la hora anota una fila `ajuste`, así que, si después falla, `mide` se niega en lugar de comparar con el inicio anterior.

El nombre del puerto cambia según el equipo: `ls /dev/cu.wchusbserial*` muestra el tuyo. `--firmware` es el commit grabado en la placa. La temperatura es la ambiente, leída a mano al hacer cada medida: el programa no registra la de los días intermedios. El resto de opciones están en `uv run deriva.py mide --help`.

| Resultado | Significado |
|---|---|
| `PENDIENTE` | Es la medida inicial |
| `INTERMEDIO` | Han pasado menos de siete días |
| `CUMPLIDO` | La deriva más su cota de error es menor de 2 s |
| `NO_CUMPLIDO` | La deriva menos su cota de error es de 2 s o más |
| `NO_CONCLUYENTE` | El límite queda dentro de la cota de error |

El reloj solo da segundos enteros. Cada lectura acota su desfase entre el envío de la orden y la recepción de la respuesta, y las de 20 s lo estrechan. A esa cota se suma la de NTP, que es la mitad del retardo de red más la mitad de la variación entre las consultas de antes y después. No es una calibración trazable.

Cada medida deja en `ensayos/`:

- `evidencias/ID.json`: lecturas sin procesar, respuestas NTP, incidencias, como un reinicio de la placa, y el SHA-256 del contenido.
- `informes/ID.html`: informe legible.
- `medidas.csv`: una fila `ajuste` antes de cada puesta en hora y una fila por medida, que se escribe al final. `inicio_id` indica de qué inicio parte cada medida final.

`uv run deriva.py informe` muestra el último resultado, recalculado desde el CSV.

Pruebas, con una consola simulada:

```bash
uv run --no-project --with pyserial python3 -m unittest -v prueba_deriva
```
