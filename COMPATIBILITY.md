# Compatibilidad comprobada

En 3.3.6 se verificó que Codex CLI/app-server **0.167.0-alpha.3.2** encuentra por ID
un chat real del Coordinador y devuelve su título de escritorio. En Claude Code
**2.1.332** se comprobó la disponibilidad de `--name` y `--resume`. La asociación
de chats de Antigravity se probó con metadatos temporales. La prueba Win32 abrió
la ficha de una corrida y comprobó los IDs y la ruta del proyecto.

En 3.3.2 se consultó `rateLimitResetCredits` con detalle mediante Codex app-server
en el cliente instalado. Una sesión local devolvió saldo y filas con vencimiento.
Las pruebas también cubren saldos sin detalle y cuentas sin lectura actual.

En 3.2.0 se verificó la integración con la copia instalada de la skill
**coordinador**, que usa `config`, `modo on|auto|off` y `.coord/*/meta.json`.
Se probaron los cambios de roles y modos con el CLI real y archivos temporales.
La interfaz leyó estados de prueba con un PID real. No se lanzó una tarea contra un agente.

Fecha de validación: **28/11/2026**. Programa: **3.1.0**.

Las versiones siguientes corresponden a esta PC y esta ejecución. No expresan una
garantía para nuevas versiones, otros planes ni otras cuentas. La versión de un
modelo (GPT, Claude, Gemini) no identifica la versión del cliente ni de su endpoint.

## Entorno de interfaz

| Componente | Versión | Validación |
| --- | --- | --- |
| Windows 11 | 25H2, build 26200.9974 | Ventanas layered, hook de mouse, animación y captura de fondo reales |
| Python | 3.13.2 x64 | Pruebas ejecutadas con ruta completa a Python313 |
| Pillow | 13.0.0 | Render, supermuestreo y desenfoque |
| tkinter | Incluido en Python 3.13.2 | Bucle principal y temporizadores |

El registro de Windows puede conservar `ProductName=Windows 10 Home`; se registran
la versión y build reales del sistema para evitar esa identificación heredada.

## Proveedores

| Cliente detectado | Versión | Resultado observado |
| --- | --- | --- |
| Codex CLI / app-server | 0.167.0-alpha.3.2 | La consulta del lector devolvió valores exactos y reinicios para un workspace activo; otro workspace conservó datos exactos anteriores. No se valida que ambos estén en vivo. |
| Claude Code | 2.1.330 | El lector `claude_exact` devolvió ambas ventanas con valores y reinicios, sin indicador de último dato. No se modificó el lector ni se validó un nuevo login. |
| Antigravity (metadatos del ejecutable instalado) | 2.36.0 | Se observaron valores almacenados para ambos grupos; uno sin hora de reinicio. **No se confirmó consulta en vivo del endpoint en esta sesión.** |

El sondeo utiliza la configuración local existente y publica aquí sólo disponibilidad
de las fuentes, sin porcentajes personales, identificadores, tokens ni archivos de estado.
La respuesta exacta de los servicios puede cambiar independientemente de la versión del cliente.

## Repetir después de una actualización

1. Registrar versión exacta de Windows, Python, Pillow y del cliente de cada proveedor.
2. Ejecutar las pruebas indicadas en [docs/TESTING.md](docs/TESTING.md).
3. Abrir cada proveedor, actualizar el widget y comprobar si el chip indica dato en vivo o último dato.
4. Comparar porcentajes y reinicios con la interfaz del proveedor; no confundir una caché con una consulta nueva.
5. Agregar una fila fechada a este archivo y una entrada en el changelog cuando cambie un lector.

No se probaron nuevas autenticaciones, el instalador en una PC limpia, todas las
combinaciones de monitores/DPI ni la configuración de los agentes mediante `conectar.py`.
