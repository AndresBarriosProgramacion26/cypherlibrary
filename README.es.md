# CypherLibrary (LIV) · La biblioteca sin un punto único de censura

[English](README.md) · [Português](README.pt-BR.md) · [Cómo ayudar](#cómo-ayudar)

**En una frase:** LIV es una biblioteca descentralizada. Quienes participan guardan y comparten copias entre pares; cada copia se verifica mediante un hash y se puede leer sin conexión. No necesitas una cuenta ni un servidor central.

**[Descargar LIV (instalador para Windows y otras opciones)](https://scorpioncodebr.github.io/cypherlibrary/#baixar)** · **[Visitar el sitio y leer en el navegador](https://scorpioncodebr.github.io/cypherlibrary/)**. En el sitio, **Baixar** significa «Descargar».

![Estantería del lector LIV con varias obras](docs/screenshot-shelf.png)

*La apariencia del lector sigue en desarrollo y puede variar respecto de la captura.*

**La conexión a la red es voluntaria y viene desactivada.** Al principio, tu estantería es local. Si activas la red, puede encontrar otras estanterías LIV, intercambiar catálogos y mostrar obras disponibles para descargar. Se comprueba el hash de cada copia. Las obras que añades pueden llegar de la misma manera a otras estanterías. Consulta [cómo funciona la conexión (en inglés)](README.md#connect-to-the-network-opt-in).

**Qué no promete LIV:** todavía **no hay una red activa de voluntarios**. Solo participan las estanterías que la gente conecta. El descubrimiento tiene límites: si tu proveedor usa NAT de operadora (CGNAT), otras estanterías quizá no puedan conectarse directamente a la tuya, aunque tú sí puedes descargar desde las que estén accesibles. Una obra se puede descargar cuando hay en línea un nodo que conserva una copia. Si ningún nodo la conserva, deja de estar disponible. El instalador de Windows **aún no tiene firma digital**: SmartScreen puede mostrar un aviso. El sitio publica la huella SHA-256 para que puedas comprobar el archivo.

## Cómo ayudar

- **Mantén una estantería.** Instala LIV, activa la red solo si quieres y conserva copias de las obras que te interese preservar. Lee [cómo operar un nodo voluntario (en inglés)](README.md#run-a-volunteer-node).
- **Prueba el instalador en un equipo Windows real.** Si algo falla o resulta confuso, anota tu versión de Windows y el paso exacto para reportarlo en [GitHub Issues](https://github.com/ScorpionCodeBr/cypherlibrary/issues).
- **Propón una obra de dominio público.** Indica la procedencia de la copia y en qué país verificaste los derechos. Si tienes dudas, usa el formulario «Public-domain work» en GitHub Issues.
- **Traduce el README, el sitio o el lector.** Se agradecen otras lenguas. Conserva las advertencias y los límites del original.
- **Aporta código** al lector, EPUB, la accesibilidad o la sincronización. La [guía de contribución (en inglés)](CONTRIBUTING.md) explica cómo preparar el entorno y ejecutar las pruebas.
- **Ayuda a revisar la seguridad.** El [modelo de amenazas (en inglés)](docs/THREAT_MODEL.md) explica garantías y límites; el proyecto aún no tiene una revisión independiente.

¿Buscas por dónde empezar? Consulta las [tareas para una primera contribución](GOOD_FIRST_ISSUES.md).
