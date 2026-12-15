# Límites IA

**Límites IA** es un widget de escritorio para **Windows 11** que reúne el uso y las cuotas de asistentes de IA como **Codex, Claude y Google Antigravity**, además de saldos de API. Muestra los datos disponibles y la actividad del Coordinador desde la barra de tareas o un control flotante.

[Instalación](#instalación) · [Uso y personalización](#uso-y-personalización) · [Coordinador](#coordinador) · [Historial de cambios](CHANGELOG.md)

### Vista del widget

![Panel de límites con el Coordinador plegado y saldos de demostración](docs/panel-demo.png)

![Panel de límites con el Coordinador abierto](docs/coordinador-demo.png)

![Píldora flotante con los anillos de cuota, el acceso al Coordinador y el control para contraerla](docs/pildora-flotante-demo.png)

## Funciones principales

- **Codex.** Ventanas de 5 horas y semanal por workspace, saldo y vencimiento de los resets otorgados y acceso a la preferencia de modo Fast.
- **Claude.** Límites exactos cuando hay datos disponibles, con una estimación calibrada cuando corresponde.
- **Google Antigravity.** Límites por grupo de modelos Gemini y Claude/GPT, según los datos disponibles en el servidor local.
- **GitHub Copilot.** Detección de Copilot CLI y cuotas que informe su sesión autenticada.
- **Gemini CLI.** Detección automática y tokens registrados en este equipo durante las últimas 24 horas y los últimos 7 días.
- **DeepSeek API.** Saldo por moneda y disponibilidad de la API.
- **Grok (xAI).** Crédito prepago del equipo en la API de administración.
- **OpenRouter.** Presupuesto disponible de la clave y gasto mensual.
- **Píldora y panel.** Porcentaje disponible, cuenta regresiva y hora local del próximo reinicio. El control flotante se puede contraer en un círculo compacto con las cuentas dispuestas en anillo.
- **Personalización.** Temas Claro y Oscuro opacos y un tema Windows 11 con transparencia y desenfoque ajustables. El tamaño y la disposición se configuran desde la bandeja.
- **Coordinador.** Panel lateral para elegir roles, seguir la actividad y aplicar las reglas de la skill a los agentes detectados. Su acceso en la píldora se puede ocultar desde el menú.
- **MCP opcional.** Los agentes conectados pueden consultar los límites desde su cliente.

## Instalación

Necesitás **Windows 11**, **Git** y **Python 3.13 de 64 bits**. El paso de dependencias instala Pillow desde `requirements.txt`.

### Instalación por usuario

```powershell
git clone https://github.com/kobachajchir/limites-ia.git
cd limites-ia
py -3.13 -m pip install -r requirements.txt
.\instalar.ps1
```

El instalador copia el widget a `%LOCALAPPDATA%\LimitesIA` y crea un acceso directo en el menú Inicio. Podés usar `-Inicio` para abrirlo al iniciar Windows y `-Conectar` para configurar las integraciones. Si el lanzador de Python no encuentra 3.13, usá la ruta completa de `python.exe` para instalar las dependencias y pasala al instalador con `-Python`.

### Ejecución directa e instalación portable

Después de instalar las dependencias, podés ejecutar el widget desde la carpeta del repositorio.

```powershell
py -3.13 .\LimitesIA.pyw
```

Para usar la instalación portable, recomendada si usás las versiones de Claude o Codex de Microsoft Store, guardá el repositorio fuera de `AppData` y creá una subcarpeta `datos`. `crear-accesos.ps1` crea los accesos del menú Inicio y del arranque de Windows. Usá `-SinInicio` si querés solamente el acceso del menú Inicio.

```powershell
.\crear-accesos.ps1
```

La carpeta `datos` guarda la configuración, el estado y la calibración. También podés indicar una ubicación con `LIMITES_IA_DATA`. Para configurar el MCP y la barra de estado de Claude, consultá [Datos, conexiones y privacidad](#datos-conexiones-y-privacidad).

Las aplicaciones empaquetadas de Windows pueden redirigir la instalación por usuario a `Packages\<aplicación>\LocalCache\Local\LimitesIA`. El lanzador reutiliza la configuración existente de `LocalCache\Roaming` cuando detecta esa instalación.

## Uso y personalización

Hacé clic en una burbuja de cuenta o en el icono de la bandeja para abrir el panel. Con clic derecho podés configurar las cuentas, el tamaño, el estilo, la opacidad y el anclaje.

En **Configurar píldora…**, elegí qué cuentas aparecen en la píldora. El menú **Mostrar en la barra** controla todas las cuentas de un proveedor a la vez. El panel de límites sigue mostrando las cuentas configuradas y los proveedores detectados.

Si falla una consulta, el icono del proveedor muestra un **!** rojo abajo a la derecha y su tarjeta se tiñe de rojo. El motivo aparece en la tarjeta y al pasar el mouse por su burbuja. Cuando hay más tarjetas de las que entran en pantalla, usá las flechas al pie del panel para pasar de página.

- **Diagnóstico.** Hacé clic en el estado de una tarjeta o en la burbuja con **!**. El detalle indica la fuente y la hora de cada lectura. **Reintentar** consulta esa cuenta y mantiene el último valor disponible con su fecha.
- **Avisos.** Desde el detalle podés activar avisos de Windows por cuota baja o renovación. Elegí el porcentaje restante por ventana. El umbral inicial es 15 %.
- **Historial.** Elegí 24 horas, 7 días o 30 días. Usá **Siguiente serie** para recorrer las ventanas, los saldos y las unidades disponibles. Los cortes indican períodos sin lecturas.
- **Configurar píldora…** Usá **Mostrar** o **Quitar** para cambiar la visibilidad de la cuenta seleccionada. **Fijar** la coloca al principio y **Subir** y **Bajar** cambian el orden. Cuando guardás tu selección, las cuentas detectadas más adelante quedan disponibles para agregar.

### Conectar Claude

- **Claude Desktop.** El widget toma la última muestra del historial local de uso. Si la tarjeta ofrece **Ver uso**, abrí el indicador de uso debajo del cuadro de mensaje en la pestaña **Code** de Claude Desktop. Límites IA recoge las nuevas muestras automáticamente. El historial puede informar un porcentaje sin la hora de reinicio. [Uso en Claude Desktop](https://code.claude.com/docs/en/desktop#check-usage)
- **Claude Code en terminal.** Si hace falta, la tarjeta ofrece **Iniciar sesión** o **Conectar**. El inicio de sesión abre el flujo de Claude Code para ese perfil. El widget vuelve a leer cuando termina y recibe los porcentajes cuando la barra de estado publica una nueva observación. Claude Code entrega estos datos cuando el plan y la sesión los incluyen. [Barra de estado de Claude Code](https://code.claude.com/docs/en/statusline#rate-limit-usage)

### Saldos y presupuestos de API

Guardá las credenciales en las variables de entorno de tu usuario de Windows. Límites IA detecta los proveedores al actualizar y consulta los datos de las cuentas de API.

| Proveedor | Variables | Datos |
|---|---|---|
| DeepSeek | `DEEPSEEK_API_KEY` | Saldo por moneda y disponibilidad de la API |
| Grok (xAI) | `XAI_MANAGEMENT_KEY` y `XAI_TEAM_ID` | Crédito prepago del equipo |
| OpenRouter | `OPENROUTER_API_KEY` | Presupuesto disponible de la clave y gasto mensual |

Si solo está configurada `XAI_API_KEY`, aparece la integración de Grok con las indicaciones para conectar su lectura de facturación. Las consultas de los tres proveedores son de solo lectura.

### Píldora flotante y modo compacto

Arrastrá la píldora fuera de la barra de tareas para dejarla flotando. En el escritorio toma el color de fondo de las tarjetas del tema activo. Para volver a anclarla, arrastrala sobre la barra y soltala cuando aparezca **Anclar**.

El botón **Contraer control** aparece en la píldora horizontal flotante. Al pulsarlo, las burbujas de las cuentas se agrupan en un círculo. Hacé clic en el círculo para **Expandir control**. El cambio entre ambas formas está animado cuando Windows tiene activadas las animaciones.

En el menú de clic derecho, **Mostrar Coordinador** controla si aparece el acceso al Coordinador en la píldora. Las secciones visibles se separan automáticamente y el panel lateral sigue accesible desde el encabezado de Límites IA.

### Apariencia del panel

**Desenfoque del panel (Windows 11)** permite elegir Desactivado, Suave (18 px), Medio (36 px, predeterminado) o Intenso (64 px). El panel compone una instantánea desenfocada del fondo en RAM. Con desenfoque, la opción Opacidad cambia el tinte del panel y el texto mantiene su contraste. En los temas **Claro** y **Oscuro**, las superficies son opacas.

El panel aparece con una transición breve y los botones responden al presionarlos. Al pulsar **Cerrar**, el panel se cierra de inmediato. El widget respeta la configuración de animaciones de Windows.

Dejá el mouse sobre un botón para ver su acción y su estado. **Actualizar** gira una vez. El engranaje gira brevemente al abrir la configuración. La flecha expande o pliega el lateral del Coordinador dentro de la misma ventana. El rayo cambia la preferencia predeterminada de modo Fast en Codex. La onda dorada aparece al activar Fast o abrir el panel con el modo activo.

La hora corresponde a la zona horaria local de Windows, en formato 24 h. Ejemplo: `2h 00m · 20:30`; un reinicio futuro muestra `3d 0h · 01/12 18:30`. Cuando el proveedor no informa un reinicio, se mantiene `sin uso` o `7 d móvil`: no se inventa una hora.

## Coordinador

La flecha a la izquierda del título **Límites IA** abre el lateral del Coordinador. Al pie del lateral, **Aplicar** instala la skill donde haga falta y sincroniza las reglas globales de los agentes detectados con el modo elegido. Una vez aplicada a todos, queda visible el estado con el número de agentes. Abrí una sesión nueva en cada agente para que lea la regla actualizada.

La sección junto a los anillos muestra dos logos del mismo tamaño visible. El **pensador va arriba y delante** y el **ejecutor abajo y detrás**. La separación deja ver el fondo en el tema transparente y usa el color del tema en claro y oscuro. En reposo, ambos logos usan el color del modo: amarillo para **A pedido**, verde para **Activado** y rojo para **Desactivado** o sin disponibilidad. Durante una corrida, el halo se desplaza del pensador en celeste hacia el ejecutor en azul. Con movimiento reducido, ambos colores quedan fijos.

Los logos superpuestos de la píldora también abren el lateral. Usá **Roles…**, encima de los logos, para elegir el agente que planifica y el que ejecuta.

En **Carpetas…**, junto a **Comunicación entre IAs**, elegí dónde guardar los planes, mensajes e informes nuevos. El Coordinador los agrupa por proyecto y sigue usando el directorio de trabajo de cada tarea. Si no elegís una carpeta común, guarda los datos en `.coord` dentro de cada proyecto. Podés agregar proyectos al historial para incluir su actividad anterior en el panel.

Hacé clic en **Piensa** o **Ejecuta** para elegir el modelo y el nivel de razonamiento del agente que aparece en ese rol. **Predeterminado del agente** conserva las preferencias normales de su CLI. Codex usa el catálogo de modelos que guarda su cliente para la cuenta activa. Claude Code admite sus alias y también permite escribir un ID. Para el traspaso manual a Antigravity, elegí las preferencias guardadas en el selector del IDE antes de enviar el encargo. Gemini CLI permite elegir el modelo y su nivel se configura en ese cliente.

Debajo de cada agente se ven su **modelo y nivel de razonamiento**, los elegidos en el Coordinador o los predeterminados de su CLI.

### Expresividad y perfiles del pensador

El selector de **Expresividad** de la tarjeta define cuánto detalla el pensador al escribirle al ejecutor. Hacé clic en un punto o arrastrá la perilla para elegir el nivel.

| Nivel | Extensión por sección | Qué incluye |
|---|---|---|
| 1 · Mínima | ≈90 palabras | Objetivo y aceptación; el ejecutor decide el cómo |
| 2 · Concisa | ≈160 | Objetivo, rutas clave y aceptación |
| 3 · Normal | ≈260 | Contexto, restricciones y aceptación |
| 4 · Detallada | ≈480 | Suma el porqué de las decisiones, casos borde y qué no hacer |
| 5 · Exhaustiva | ≈850 | Todo explícito: pasos, ejemplos y criterios medibles |

El chip de **perfil** elige pre-instrucciones según el tipo de tarea. **Automático** es el predeterminado: el sistema lee el pedido y elige entre General, **UI / diseño**, Backend, Datos, Documentación o Corrección de bug. Por ejemplo, *botón* o *pantalla* llevan a UI, y *error* o *no funciona* a Corrección de bug; si hay pistas de ambos tipos, gana el bug. Si fijás un perfil y la tarea parece de otro tipo, te lo **sugiere** sin frenar el envío. En el diálogo, **Probá con un pedido** muestra qué perfil elegiría. Los perfiles propios pueden declarar `keywords` para que el automático los elija. El diálogo muestra la vista previa de las pautas y permite crear perfiles propios. Con **UI / diseño**, el pensador describe cada elemento del layout:

- la jerarquía, con un esquema ASCII;
- textos, tamaños, espaciados, tipografía y colores;
- estados, animaciones y accesibilidad;
- criterios de aceptación visuales.

El pensador lee las pautas **una sola vez por chat** con `coord guide --tarea "<pedido>"`, y las vuelve a pedir sólo si llega una tarea de otro tipo, que devuelve una versión, y las toma como reglas fijas hasta que las cambies. Para delegar, envía `coord delegate … --pautas <versión>`. Si cambiaste el perfil o el nivel desde el widget, `delegate` **no envía la tarea** y le devuelve las pautas nuevas. Así la verificación ocurre en cada encargo, desde cualquier IDE. `coord guide --check <versión>` comprueba la versión en una línea, sin repetir las pautas.

Desde la terminal: `coord sugerir "<pedido>"`, `coord guide --tarea "<pedido>"`, `coord config --perfil auto|ui|… --expresividad 4`, `coord perfil list | show | add | remove`.

**Comunicación entre IAs**, debajo de las corridas, cuenta los mensajes registrados y muestra el porcentaje de palabras enviadas por cada agente. Los tokens informados son los totales de corrida e incluyen contexto y trabajo. El panel no calcula tokens exclusivos de comunicación ni costos de facturación. La lista abarca las corridas observadas durante la sesión y hasta 24 corridas recientes por carpeta seleccionada.

Para recibir **avisos directos** desde el Coordinador instalado en esta PC, ejecutá una vez:

```powershell
py -3.13 .\conectar_coordinador.py
```

El comando conecta las copias de la skill encontradas y guarda el `coord.py` original como `coord.py.limites-ia.bak`. Usá `--coord` para indicar la ruta de otra copia. Cuando Límites IA está abierto, muestra los avisos incluso desde carpetas que no agregaste. Cuando está cerrado, el Coordinador sigue trabajando normalmente. La lectura de archivos `.coord` sigue disponible como respaldo.

### Ver y retomar el chat de una corrida

En **Coordinador → Tareas recientes**, cada fila reúne la consulta, la ejecución y los reintentos vinculados. Hacé clic para ver la lista de corridas y sus estados. Seleccioná una corrida para ver su proyecto y los IDs de origen y de destino. **Abrir Claude Code CLI** y **Abrir Codex CLI** retoman la sesión de cada agente en una terminal. La ficha también conserva el acceso al chat de escritorio de Codex, el enlace de VS Code de Claude y el comando para copiar cuando hay un ID disponible.

**Consumo de la tarea.** La ficha muestra cuánto % de los límites de 5 h y semanal gastó cada corrida (columna *Consumo 5 h · sem*) y, abajo, el total del pensador y del ejecutor. Ningún proveedor informa el consumo de una tarea suelta: Límites IA guarda una foto del % de cada cuenta en cada actualización (`datos/uso_historial.jsonl`, 4 días) y resta la del final menos la del inicio. Es aproximado: resolución de 1 %, incluye otro uso en paralelo de la misma cuenta y no se calcula si la ventana se reinició en el medio. Las corridas anteriores a esta versión muestran *sin datos*.

`delegate --desde <id-de-corrida>` vincula la consulta con la ejecución y `continue` conserva ese vínculo. Para corridas antiguas, Límites IA agrupa una consulta y una ejecución cuando hay una sola coincidencia del mismo título y proyecto dentro de una hora. Para Antigravity, podés buscar la conversación por título con `Ctrl+K` y vincular su ID desde el CLI de la skill. Si actualizás desde una versión anterior, volvé a ejecutar `conectar_coordinador.py` para activar estos vínculos en todas las copias de la skill.

Pasá el mismo `--tema` a `consult` y `delegate` para usar `Coordinador: <tema>` en ambos chats. `delegate --desde <id-de-corrida>` hereda el título de la consulta y `continue` conserva el tema de la sesión. Si tu IDE muestra un ID de origen y no lo pasa al CLI, agregá `--chat-origen <id>`. Desde el proyecto, `py -3.13 <ruta-a-coord.py> chat <id-de-corrida>` consulta los datos. Agregá `--sesion <id-del-chat>` para vincular el chat de Antigravity después del traspaso manual.

El panel usa el CLI de la skill para guardar roles y cambiar los modos globales:

| Modo | Cuándo se coordina |
| --- | --- |
| A pedido | La skill coordina cuando lo pedís en el chat. |
| Activado | Los agentes leen la skill al empezar tareas de varios pasos. |
| Desactivado | Cada agente trabaja por su cuenta. Las corridas que ya arrancaron pueden terminar. |

El selector muestra debajo la explicación del modo elegido y las corridas. Los tres modos actualizan un bloque en las reglas globales de los agentes que tienen la skill instalada. Se conserva el resto de cada archivo. Abrí una sesión nueva para que el agente lea el cambio. La app recibe avisos con metadatos de la skill.

La integración admite los agentes registrados en la skill actual, **Claude Code, Codex, Antigravity y Gemini CLI**. Para usar ChatGPT web como pensador, prepará el plan allí y pasalo al agente que va a ejecutarlo. El widget podrá observar esa ejecución si se inicia con la skill en una carpeta configurada. El navegador no expone una corrida de planificación a la skill. Cambiar roles no cambia la cuenta, el plan ni el workspace autenticado en cada agente.

Límites IA busca la skill instalada en las carpetas de usuario de los agentes. Si la guardaste en otra ubicación, podés indicar el script con `LIMITES_IA_COORD_SCRIPT`. Para observar actividad el widget lee la configuración global, el estado local de los procesos y archivos de metadatos de las carpetas seleccionadas. Los botones abren o copian el acceso a sesiones existentes.

### Instalar la skill Coordinador

En el panel del Coordinador, hacé clic en **Instalar skill** y elegí los agentes que van a usarla.
El asistente copia la skill incluida y configura el agente y el intérprete de Python en cada copia.
Para instalarla en más agentes, abrí **Roles y carpetas… → Instalar skill en otros agentes…**.

El repositorio incluye la skill en [`skill/coordinador`](skill/coordinador): `SKILL.md`, el CLI `scripts/coord.py`, los módulos `limites_ia_*.py` y el registro de agentes `config/agents.json`. Copiala a la carpeta de skills de cada agente que vaya a usarla:

```powershell
Copy-Item -Recurse .\skill\coordinador "$HOME\.claude\skills\coordinador"           # Claude Code
Copy-Item -Recurse .\skill\coordinador "$HOME\.codex\skills\coordinador"            # Codex
Copy-Item -Recurse .\skill\coordinador "$HOME\.gemini\config\skills\coordinador"    # Antigravity
```

En cada copia, editá `config\agent.json`: `host_agent` es el agente dueño de esa carpeta (`claude`, `codex`, `antigravity` o `gemini-cli`) y `python` es la ruta de tu Python 3.13. La configuración de roles, modo y perfiles es global y vive en `~/.agent-coordinator/config.json`. Después corré `py -3.13 .\conectar_coordinador.py`, que actualiza los módulos de cada copia desde `limites_ia/coord_*.py` y conecta los avisos al widget. Comprobá la instalación con `python scripts\coord.py doctor`.

## Resets otorgados

Las tarjetas de Codex y Claude tienen un botón con reloj para ver la cantidad, el tipo de reset y los vencimientos en hora local. El menú de bandeja ofrece **Resets otorgados** para ver todas las cuentas y **Mostrar contador general de resets en la píldora** para ver el total registrado.

**Claude.** Usá **Abrir Uso de Claude** desde el detalle y consultá los resets en tu cuenta. Con **Editar saldo manual** podés registrar el tipo, la cantidad y el vencimiento que figuran allí. El vencimiento es opcional. El registro se guarda por cuenta y se actualiza manualmente después de cada canje. [Ayuda de Claude](https://support.claude.com/en/articles/17007452-what-is-a-limit-reset)

**Codex.** El saldo se lee mediante `rateLimitResetCredits` de Codex app-server. El panel indica cuántos resets quedaron sin detallar cuando corresponde. Para canjearlos, usá los controles de Codex. [Ayuda oficial de Codex](https://help.openai.com/en/articles/20001498-how-resets-work-in-codex)

Un **+** indica que el total cubre sólo parte de las cuentas. **—** indica saldo pendiente. Los reinicios automáticos de 5 horas y semanales siguen en las tarjetas de cuota.

## Datos, conexiones y privacidad

| Proveedor | Fuente | Límites de compatibilidad |
| --- | --- | --- |
| Codex | `codex app-server`, métodos `account/read` y `account/rateLimits/read`; registros de sesiones como respaldo | Puede cambiar entre versiones del CLI. Los workspaces inactivos pueden mostrar el último dato guardado. |
| Claude | Barra de estado de Claude Code, historial local de Claude Desktop y estimaciones calibradas | La barra de estado depende del plan y de la sesión. El formato interno del historial de Claude Desktop puede cambiar. |
| Antigravity | Servidor local, `RetrieveUserQuotaSummary` | Endpoint interno, dependiente de la versión. Si la app está cerrada puede mostrar el último dato. |
| Manual | Porcentaje y reinicio ingresados por el usuario | No se sincroniza con el proveedor. |

La configuración y cachés viven en `%APPDATA%\LimitesIA`: `config.json`, `state.json`, `claude_rate_limits.json` y el icono de bandeja. No deben subirse a GitHub. La ruta también puede estar virtualizada según el proceso que lance el programa.

Codex utiliza su login mediante app-server. Claude gestiona el inicio de sesión en su propio cliente y el widget lee únicamente datos locales de uso y el estado de conexión del CLI. Antigravity utiliza el token CSRF de su servidor local. Revisá la guía antes de compartir archivos de diagnóstico. [Seguridad y privacidad](SECURITY.md)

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

Límites IA es un proyecto independiente para Windows, sin afiliación con OpenAI, Anthropic o Google.

Código bajo [MIT](LICENSE). Las marcas e imágenes de terceros conservan sus derechos: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Para reportar un fallo, indicá Windows, Python, Pillow, versión del proveedor, pasos y si el dato era en vivo o almacenado. Quitá identificadores de cuenta, tokens y rutas personales de las evidencias.
