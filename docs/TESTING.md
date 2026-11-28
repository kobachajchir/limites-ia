# Pruebas y causa del fallo de cierre

## Causa reproducida antes de la corrección

1. Abrir el panel y colocar el estado de hover sobre `close`.
2. Enviar `WM_LBUTTONDOWN` y `WM_LBUTTONUP` al centro de `panel_hits['close']` con `PostMessageW`.
3. Esperar a que finalice el cierre (190 ms).
4. Entregar un `WM_MOUSELEAVE` pendiente después de `hide()`.

Resultado anterior: **`panel_open=False`, `panel.visible=True`**.
El registro mostró el evento `click`, una secuencia descendente de alfa hasta 0 y,
después del `leave`, una actualización a alfa 244 (opacidad de prueba 0.96).

`panel_event('leave')` cambiaba `hover_btn` y, al no haber animación pendiente,
llamaba a `render_panel()`. Ese método llamaba a `panel.update(..., 255*opacity)`.
`Layered.update()` muestra automáticamente una ventana oculta. El cierre se había
completado correctamente y el render tardío lo deshacía.

Esto descarta como causa de esta reproducción un clic perdido por captura,
coordenadas con escala incorrecta, margen de sombra desfasado y una animación que
nunca ejecuta `hide()`. La entrega tardía se reproduce de forma explícita, sin
mover el mouse; no se afirma haber registrado la interacción física original del usuario.

## Corrección

- `panel_event` y `render_panel` retornan si el panel está cerrado.
- Se limpia el hover al cerrar y se cancela el feedback pendiente.
- Un único `after` controla la animación y se cancela al interrumpirla.
- El render no restablece geometría/alfa durante una transición.
- La apertura prepara la imagen antes de mostrar el primer frame transparente.
- El cierre interrumpido continúa desde alfa y posición actuales, con reloj monotónico.

## Clic fuera

`WH_MOUSE_LL` se instala y retira desde `UIThread`, mediante `WM_APP+71`.
El callback conserva su referencia `WINFUNCTYPE`, filtra clic izquierdo/derecho,
comprueba los rectángulos visibles de panel y píldora, encola `outside` y llama
siempre a `CallNextHookEx`. No roba el clic a otras aplicaciones.

El hilo tkinter comprueba nuevamente la posición y ejecuta el mismo cierre animado.
Los comandos `toggle` de bandeja se ignoran durante 400 ms después del cierre externo.
El clic sobre la píldora conserva su comportamiento de alternar directamente.

## Validación ejecutada

Se usa un proceso separado con configuración ficticia y sin conectar cuentas ni bandeja.
Las ventanas y llamadas Win32 son reales; las coordenadas externas se entregan al
mismo filtro del hook. **No se usaron `SetCursorPos`, `mouse_event` ni clics físicos.**

La prueba `tests/windows_smoke.py` verifica:

- ✕ por mensajes Win32, hover, feedback de presión y `leave` tardío.
- `render_panel`, `tick` y `keep_top` posteriores no reabren el panel.
- Clic interno y píldora excluidos del filtro externo.
- Outside animado, y secuencia outside + toggle a 100 ms.
- Clic en píldora con el panel abierto.
- Interrupción abrir/cerrar/abrir y liberación fuera del botón.
- Cuatro niveles de desenfoque y captura desde el mismo proceso.
- Hit testing en tres estilos y escalas 1, 1.3 y 1.75.
- Formato de hora local y fecha futura.
- Hooks balanceados y terminación del hilo UI.

Resultado registrado: **33 comprobaciones correctas**, **11 hooks instalados y 11
retirados**, sin texto en stderr. Los cierres animados registraron múltiples alfas
descendentes hasta 0 y terminaron con `panel_open=False`, `visible=False` y hook retirado.
Además, 3 pruebas unitarias comprueban el cambio de fecha, la ausencia de reinicio y
la composición del blur sin tapar el margen de sombra.

```powershell
py -3.13 -m unittest discover -s tests
py -3.13 tests/windows_smoke.py
```

La segunda orden requiere escritorio Windows interactivo. La CI sólo compila y
ejecuta pruebas unitarias; no equivale a la prueba de interfaz real.
Los resultados y capturas son locales; no subir imágenes con datos de cuentas reales.

## Coordinador en 3.2.0

La prueba Windows usa un proyecto temporal con una corrida de ejemplo. Verifica que
el proceso activo inicie el brillo, que dos fases dibujen posiciones distintas, que
el separador de la píldora abra el lateral y que una corrida terminada detenga el
movimiento. También prueba los cambios externos de modo y roles y el cierre por clic
afuera con el lateral abierto. Se mantienen las 33 comprobaciones de la versión 3.1.0.

Las pruebas unitarias cubren los metadatos de corridas interrumpidas, la espera de
entrega, los resultados parciales y la selección de carpetas.

## Píldoras y rendimiento en 3.3.0

La prueba de Windows verifica el ancho compacto, la separación uniforme, el contador de
ventanas, la apertura y cierre de la lista de reinicios y el aviso de actividad desde
otro proceso. Prueba que el aviso marque un proyecto que no figura en la configuración
y que el emisor vuelva normalmente si el widget está cerrado.

En esta PC, con cinco cuentas y escala 1,30, dibujar un cuadro de presión con el panel
lateral abierto pasó de una mediana de 246 ms para el panel completo a 0,37 ms para
preparar los píxeles del botón. La medición incluye la conversión a BGRA y no incluye
el compositor de Windows. El segmento del Coordinador pasó de 146 a 38 px.
