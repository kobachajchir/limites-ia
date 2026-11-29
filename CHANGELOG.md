# Historial de cambios

## [3.6.1] - 2026-11-28

- La skill **Coordinador** viene incluida en `skill/coordinador`, con `config/agent.json` genérico y los módulos `limites_ia_*.py` al día. El README explica cómo instalarla en Claude Code, Codex y Antigravity.

## [3.6.0] - 2026-11-28

- **Consumo por tarea** en la ficha de detalle (clic en una tarea de Coordinador): columna *Consumo 5 h · sem* por corrida y total aproximado del pensador y del ejecutor. Corridas seguidas sobre la misma cuenta no se cuentan dos veces.
- Historial de uso `uso_historial.jsonl` (4 días) con una foto por actualización. Al empezar o terminar una corrida se fuerza una actualización para tener la foto justo en ese momento.

## [3.5.0] - 2026-11-28

- Perfil **Automático** (predeterminado): el sistema sugiere el perfil según la tarea (UI, bug, backend, datos, documentación o general) y explica qué palabras lo delataron. Los perfiles propios pueden declarar `keywords`.
- `coord sugerir "<pedido>"` y `coord guide --tarea "<pedido>"`. Con perfil fijo, si la tarea parece de otro tipo, se sugiere el perfil adecuado.
- `coord delegate` acepta las pautas de cualquier perfil del nivel vigente en modo automático. Si el brief parece de otro tipo que el perfil usado, lo sugiere sin frenar el envío.
- El diálogo del perfil suma **Probá con un pedido**, con la sugerencia y la vista previa de las pautas en vivo.

## [3.4.0] - 2026-11-28

- **Expresividad del pensador**: selector de 5 niveles en la tarjeta del Coordinador, con perilla animada, descripción del nivel y explicación completa en el tooltip.
- **Perfiles de pre-instrucciones** (General, UI / diseño, Backend, Datos, Documentación, Corrección de bug y propios), con vista previa de las pautas. Comandos `coord guide`, `coord perfil` y `coord config --perfil/--expresividad`.
- Las pautas tienen versión: el pensador las lee una vez por chat y `coord delegate --pautas <versión>` frena el envío y muestra las nuevas si el ajuste cambió.
- Modelo y nivel de razonamiento visibles debajo de cada agente. Las flechas de selección se dibujan, ya que la fuente no tenía el carácter `▾` y mostraba un cuadradito.
- Íconos de Piensa (burbuja) y Ejecuta (rayo). En el tema transparente, el margen del logo superpuesto ya no corta el brillo de atrás.
- Codex ya no muestra dos filas *team*: una sesión que cambió de workspace a mitad de camino asigna sus límites a la cuenta que se vio en vivo con ese plan, y se repara el estado afectado.
- Instalación portable: carpeta `datos` junto al programa (o `LIMITES_IA_DATA`) y `crear-accesos.ps1`, para no depender del `AppData` aislado de las apps de la Tienda.

## [3.3.9] - 2026-11-28

- Una fila por tarea del Coordinador reúne los estados de consulta, ejecución y reintentos vinculados.
- El detalle conserva cada intento y ofrece botones para retomar las sesiones de los agentes en sus CLI.

## [3.3.8] - 2026-11-28

- Los iconos **Piensa** y **Ejecuta** abren la elección de modelo y razonamiento del agente mostrado.
- Las preferencias se guardan en el Coordinador. Las próximas corridas de Codex y Claude Code las pasan a su CLI y los traspasos manuales a Antigravity indican qué seleccionar en el IDE.

## [3.3.7] - 2026-11-28

- Saldo de resets otorgados por cuenta en las tarjetas de Codex, con acceso a su tipo y vencimiento.
- Contador general de resets en la barra de tareas desactivado por defecto, con una opción en el menú de bandeja.
- El Coordinador usa amarillo en **A pedido**, verde en **Activado** y rojo en **Desactivado**. Durante una corrida mantiene la animación celeste y azul.

## [3.3.6] - 2026-11-28

- Cada corrida del Coordinador abre una ficha con el proyecto, el título y los IDs de origen y destino cuando el IDE los informa.
- `--tema` y `--desde` permiten compartir `Coordinador: <tema>` entre el pensador y el ejecutor. La ficha ofrece acceso al chat de Codex y comandos para retomar sesiones.
- Antigravity permite asociar un chat con `coord chat <corrida> --sesion <id>` después del traspaso manual.
- Las corridas con reporte bloqueado se muestran como **Bloqueada**.

## [3.3.5] - 2026-11-28

- Desenfoque de fondo más fuerte en Windows 11 y composición que evita dejar pasar el escritorio nítido por la opacidad de ventana.
- Desplegable animado de comunicación con mensajes, palabras por agente y tokens informados por corrida.
- Vista previa animada de anclaje al arrastrar la píldora sobre la barra de tareas.

## [3.3.4] - 2026-11-28

- Selector animado en una ranura para **A pedido**, **Activado** y **Desactivado**, con explicación y lista de corridas.
- Los modos actualizan el bloque global de los agentes con la skill instalada. Se conserva el resto de sus reglas.
- Ambos logos usan el color del estado. En ejecución, el brillo recorre la línea entre ellos del celeste al azul.

## [3.3.3] - 2026-11-28

- Los logos del Coordinador se normalizan al mismo tamaño visible y se separan con un recorte alrededor del pensador, arriba y al frente.
- Halo verde conectado, rojizo apagado y destello celeste a azul durante una corrida, con variante fija para movimiento reducido.

## [3.3.2] - 2026-11-28

- El contador de la píldora usa los resets otorgados y disponibles para canje que informa Codex por cuenta.
- El detalle muestra tipo y vencimiento cuando Codex los informa. Los reinicios programados conservan su lugar en el panel de límites.

## [3.3.1] - 2026-11-28

- Tooltips del panel con el estado de actualización, el modo del Coordinador y la acción disponible.
- Flecha hacia la izquierda para abrir el lateral del Coordinador y hacia la derecha para plegarlo.

## [3.3.0] - 2026-11-28

- El panel reutiliza el fondo y actualiza sólo los píxeles del control al pasar el mouse o presionar. Los fades reutilizan el bitmap de Windows.
- Logos del pensador y el ejecutor superpuestos, recorte transparente o del color del tema y separador centrado. Espacio uniforme entre anillos.
- Avisos directos de la skill mediante un mensaje local de Windows. El CLI sigue normalmente con la app cerrada.
- Píldora con contador de próximos reinicios y lista flotante por cuenta, ventana y vencimiento.

## [3.2.0] - 2026-11-28

- Integración con la skill Coordinador. Permite elegir los roles y cambiar el modo global desde Límites IA.
- Sección en la píldora para ver quién piensa y quién ejecuta, con brillo azul durante una corrida verificada.
- Panel lateral con estados recientes y selector de carpetas de trabajo.
- Soporte de movimiento reducido y seguimiento de corridas interrumpidas o en espera de entrega.

## [3.1.0] - 2026-11-28

### Corregido

- Un evento `leave` tardío podía volver a mostrar el panel después de completar el cierre. `panel_event` y `render_panel` ahora respetan `panel_open`.
- La animación tiene un único temporizador cancelable, reloj monotónico y transición desde el alfa/posición actuales al interrumpir el cierre.
- Los renders de hover no restablecen alfa y posición durante una transición.
- Soltar el botón fuera de su área o perder captura cancela la acción.
- El lanzador conserva la configuración de instalaciones virtualizadas por apps empaquetadas sin cambiar la carpeta de dependencias de Python.

### Agregado

- Cierre animado por clic izquierdo o derecho fuera del panel y de la píldora, mediante `WH_MOUSE_LL` en `UIThread`.
- Instalación y retiro del hook por mensajes de control; referencia persistente al callback y propagación por `CallNextHookEx`.
- Protección de 400 ms ante el toggle de bandeja posterior al cierre externo.
- Feedback de presión de botones, variante de movimiento reducido y altura adaptada a la pantalla.
- Desenfoque configurable del fondo del panel Windows 11 mediante instantánea en RAM.
- Hora local del reinicio y fecha cuando corresponde, junto a la cuenta regresiva.
- README, instalador, matriz de compatibilidad, documentación técnica y pruebas reproducibles.

## Base importada

La instalación recibida se identificaba como v3 en la interfaz y como 2.0.0 en `__version__`.
No se dispone del historial anterior; 3.1.0 es la primera versión bajo este control de versiones.
Los lectores `core.py` y `live.py` se conservan sin cambios en esta versión.
