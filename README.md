# Límites IA

Widget para **Windows 11** que reúne el margen de uso de varias cuentas de IA en una píldora junto a la bandeja del sistema. Hecho en Python y Pillow, sin navegador embebido.

![Panel con datos de demostración](docs/panel-demo.png)

**Versión 3.1.0 · 28 de noviembre de 2026.** Proyecto independiente, sin afiliación con OpenAI, Anthropic o Google.

## Qué muestra

- Codex: uso de 5 horas y semanal, con filas por workspace Personal, Business y otros.
- Claude: límites exactos cuando hay una fuente disponible; estimación calibrada o estado sin datos como alternativa.
- Antigravity: grupos Gemini y Claude/GPT, sujetos a lo que exponga el servidor local.
- Porcentaje **libre**, cuenta regresiva y hora local del reinicio; incluye fecha si ocurre otro día.
- Panel con apertura y cierre animados, botones con feedback de presión y cierre por ✕, píldora o clic afuera.
- Temas Windows 11, claro y oscuro; tamaño, opacidad, disposición y desenfoque configurables desde el menú de la bandeja.
- Servidor MCP opcional para consultar límites desde los agentes.

## Requisitos e instalación

Probado con Windows 11 25H2 (build 26200.9974), Python **3.13.2 x64** y Pillow **13.0.0**. Otras versiones no están certificadas. No uses el Python 3.7 del PATH.

```powershell
git clone https://github.com/kobachajchir/limites-ia.git
cd limites-ia
py -3.13 -m pip install -r requirements.txt
py -3.13 .\LimitesIA.pyw
```

Si el launcher no encuentra 3.13, usá la ruta completa de `Python313\python.exe`. En algunas instalaciones `py -3` selecciona otro Python.

Instalación por usuario, con acceso directo en Inicio:

```powershell
.\instalar.ps1
# Opcional: conectar los agentes o iniciar con Windows
.\instalar.ps1 -Conectar -Inicio
```

El instalador copia el código a `%LOCALAPPDATA%\LimitesIA`. No requiere administrador. Desde aplicaciones empaquetadas, Windows puede redirigir esa ruta a `Packages\<aplicación>\LocalCache\Local\LimitesIA`; elegí una única instalación y no borres tu configuración. El lanzador reconoce ese caso y reutiliza la configuración existente de `LocalCache\Roaming`, conservando la ruta normal de las dependencias de Python.

## Uso y personalización

Hacé clic en la píldora o en el icono de bandeja para abrir el panel. El menú de clic derecho permite configurar cuentas, tamaño, estilo, opacidad, anclaje y datos manuales.

**Desenfoque del panel (Windows 11):** desactivado, suave (8 px), medio (16 px, predeterminado) o intenso (24 px). Se persiste como `blur_radius` en `config.json` (0–32). El efecto utiliza una **instantánea del fondo al abrir**, desenfocada con Pillow y conservada sólo en RAM. El fondo no se actualiza en vivo, no se guarda ni se transmite. No es Acrylic/Mica nativo. Claro y oscuro no utilizan esa captura. El menú de opacidad también afecta el texto.

Los botones responden al presionar y vuelven a su estado normal en 120 ms. El panel usa fade y desplazamiento de 190 ms. Si Windows desactiva las animaciones de interfaz, conserva el fade y la respuesta de color sin desplazamiento ni contracción.

La hora corresponde a la zona horaria local de Windows, en formato 24 h. Ejemplo: `2h 00m · 20:30`; un reinicio futuro muestra `3d 0h · 01/12 18:30`. Cuando el proveedor no informa un reinicio, se mantiene `sin uso` o `7 d móvil`: no se inventa una hora.

## Datos, conexiones y privacidad

| Proveedor | Fuente | Límites de compatibilidad |
| --- | --- | --- |
| Codex | `codex app-server`, métodos `account/read` y `account/rateLimits/read`; registros de sesiones como respaldo | Puede cambiar entre versiones del CLI. Los workspaces inactivos pueden mostrar el último dato guardado. |
| Claude | Endpoint OAuth de uso, statusline de Claude Code y caché; estimación calibrada como alternativa | El endpoint OAuth es interno/no documentado y puede cambiar. La statusline requiere una sesión que entregue los campos esperados. |
| Antigravity | Servidor local, `RetrieveUserQuotaSummary` | Endpoint interno, dependiente de la versión. Si la app está cerrada puede mostrar el último dato. |
| Manual | Porcentaje y reinicio ingresados por el usuario | No se sincroniza con el proveedor. |

La configuración y cachés viven en `%APPDATA%\LimitesIA`: `config.json`, `state.json`, `claude_rate_limits.json` y el icono de bandeja. No deben subirse a GitHub. La ruta también puede estar virtualizada según el proceso que lance el programa.

Codex utiliza su login mediante app-server. Para consultar el endpoint de Claude, el lector existente **sí lee el token OAuth local del CLI y lo envía a `api.anthropic.com`**; no lo muestra ni lo incluye en el repositorio. Podés desactivar esa consulta con `"use_api": false` en la cuenta Claude y usar la statusline. Antigravity utiliza el token CSRF de su servidor local. Revisá [SECURITY.md](SECURITY.md) antes de compartir archivos de diagnóstico.

Las conexiones MCP son opcionales:

```powershell
py -3.13 .\conectar.py
# Desconectar
py -3.13 .\conectar.py --quitar
# Elegir integraciones
py -3.13 .\conectar.py --solo claude codex antigravity statusline
```

`conectar.py` cambia las configuraciones locales de los agentes y guarda copias `.limites-ia.bak`. No lo ejecutes si sólo querés el widget. La configuración de otra statusline se conserva. Para abrir dos workspaces Codex en vivo, podés usar `codex-login.ps1 personal` y `codex-login.ps1 business` y elegir el workspace correspondiente en cada login.

## Compatibilidad y validación

[COMPATIBILITY.md](COMPATIBILITY.md) distingue **versiones detectadas**, **pruebas de interfaz** y **lectura en vivo confirmada**. Que una app esté instalada no demuestra que sus endpoints funcionen. No se garantiza compatibilidad con futuras actualizaciones ni que todos los proveedores publiquen ventanas equivalentes.

Para repetir las pruebas sin mover el mouse ni tocar credenciales:

```powershell
py -3.13 -m unittest discover -s tests
py -3.13 tests/windows_smoke.py
```

La prueba de interfaz crea ventanas reales de demostración, usa `PostMessageW` y `root.after`, instala/desinstala el hook y simula puntos externos mediante el mismo filtro del hook. No genera clics físicos. Escribirá capturas y `results.json` en un directorio temporal (o en el directorio indicado como argumento). No debe ejecutarse sobre una sesión CI sin escritorio interactivo.

## Desarrollo

```text
LimitesIA.pyw             Entrada del widget
limites_ia/app.py         Estado, eventos, geometría y animaciones
limites_ia/ui.py          Pillow, ventanas layered e hilo de mensajes Win32
limites_ia/views.py       Vistas y áreas de hit testing
limites_ia/winshell.py    Bandeja y barra de tareas
limites_ia/widget.py      Diálogos heredados de tkinter
limites_ia/core.py        Configuración y normalización de datos
limites_ia/live.py        Lectores por proveedor
tests/                   Regresiones y prueba de interfaz en Windows
```

Los callbacks Win32 y `WH_MOUSE_LL` pertenecen al hilo `UIThread`. El hilo principal procesa la cola con tkinter. No traslades el bucle de las ventanas layered a tkinter: puede abortar Python 3.13 por el manejo del GIL. Declarar `argtypes/restype` es obligatorio para handles de 64 bits.

El bug del cierre y su reproducción están documentados en [docs/TESTING.md](docs/TESTING.md). Los cambios de cada versión están en [CHANGELOG.md](CHANGELOG.md). Se usa versionado semántico para el programa; la versión del esquema de configuración se mantiene separada.

## Licencia y contribuciones

Código bajo [MIT](LICENSE). Las marcas e imágenes de terceros conservan sus derechos: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Para reportar un fallo, indicá Windows, Python, Pillow, versión del proveedor, pasos y si el dato era en vivo o almacenado. Quitá identificadores de cuenta, tokens y rutas personales de las evidencias.
