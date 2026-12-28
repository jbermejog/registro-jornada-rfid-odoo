# Banco de pruebas

Banco de pruebas de una jornada simulada sin conexión, con cortes de red y de alimentación durante la sincronización. Mide fichajes perdidos, duplicados y registros manipulados detectados, la deriva del reloj tras siete días sin red y la autonomía de la batería.

Se desarrolla en la tercera fase del trabajo (objetivo OE5). El [modelo del protocolo](modelo/README.md), que comprueba las reglas antes de construir el sistema, corresponde a la segunda, igual que el [simulador del dispositivo](simulador/README.md) y el [verificador](verificador/README.md), que comprueba los registros guardados sin depender de Odoo. El [ensayo de deriva](deriva/README.md) mide el reloj contra NTP. El simulador habla con Odoo por HTTPS. Trabaja solo con datos sintéticos y tarjetas de ensayo no asociadas a ninguna persona.
