---
name: coordinador
description: >-
  Coordinates two AI agents so one THINKS (plans, reviews) and the other EXECUTES
  (edits files, runs commands, uses apps and CLIs), keeping the tokens exchanged
  between them to a minimum. Works between Claude Code, Codex, Antigravity (Gemini)
  and Gemini CLI, with any other skill. Use when the user says "coordiná", "modo
  coordinador", "delegá", "que lo ejecute Codex", "pensá con Claude y ejecutá con
  Codex", "que lo haga Antigravity", "consultale a Claude", or asks to split thinking
  and execution between agents or to save tokens/quota on one of them.
---

# Coordinador: pensador / ejecutor

`C` = `<python> scripts/coord.py` (con `python` de `config/agent.json`; rutas relativas a esta skill).

## 0. ¿Está encendido?

Corré `C config`. Muestra el "Modo coordinador", el pensador y el ejecutor, "Preguntar
cada vez", el "Modo apps" y **tu rol**.

- **off**: no delegues. Hacé la tarea vos y avisá en una línea que el modo está apagado.
  Si el usuario pide coordinar explícitamente, preguntale si querés encenderlo
  (`C modo auto` u `on`), o usá `--force` sólo para esa corrida si él lo dice.
- **auto**: coordiná sólo si el usuario lo pide.
- **on**: también coordiná, sin que lo pida, las tareas que no sean triviales. Las
  chicas hacelas vos.
- Cambiar el modo modifica los archivos de reglas globales de los agentes. Hacelo sólo
  cuando el usuario lo pida: `C modo on | auto | off`.

## 1. Preguntas previas (SIEMPRE antes de delegar nada)

**Regla:** no delegues hasta tener resueltos los dos puntos de abajo. Cada punto se
resuelve si el usuario lo dijo **explícitamente en el pedido actual**, o si la
configuración dice que no se pregunta. Lo que dijo en pedidos anteriores de la
conversación **no cuenta**: volvé a preguntar.

**A. Roles.** ¿Quién piensa y quién ejecuta? Sólo se saltea si "Preguntar cada vez" = no.
Opciones: actual (`<pensador> piensa → <ejecutor> ejecuta`) / invertir / otra combinación / sin delegar.

**B. Incompatibilidades del sandbox.** Antes de preguntar, revisá si la tarea necesita algo
que el sandbox del ejecutor no permite. En Codex (`workspace-write`) eso es:
- usar **apps de escritorio** o ventanas (Calculadora, GIMP, Office, navegador con interfaz);
- **red**: `pip install`, `git clone`, descargas, APIs;
- **escribir fuera de** `--cwd`.

Si la tarea necesita alguna de esas cosas y "Modo apps" = preguntar, nombrá cuál y ofrecé:
- **El ejecutor escribe y el pensador corre** (recomendado). El ejecutor hace el
  script o el código dentro del sandbox; el pensador lo ejecuta y lo verifica.
- **El pensador prepara y el ejecutor sigue en el sandbox.** Para red: el pensador hace
  los `pip install`/`git clone` antes de delegar.
- **Ejecutor sin sandbox**, con `--sandbox danger-full-access` en esa corrida. Puede ser
  que la terminal del pensador lo bloquee, así que avisalo.
- **Sin delegar**: el pensador hace todo.

Hacé **una sola** pregunta con todo lo que falte resolver (A, B o ambas juntas) y esperá
la respuesta. Si el usuario dice "decidí vos", usá lo actual para A y lo recomendado para B.
Guardá una respuesta como valor por defecto sólo si el usuario lo pide ("siempre", "por defecto"):
`C config --thinker X --executor Y`, `C config --gui pensador-corre`.

Agentes: `claude`, `codex`, `antigravity`, `gemini-cli`.

Si sos el **pensador**, seguí el modo A. Si sos el **ejecutor**, el modo B. Si no sos
ninguno de los dos, preguntá si querés actuar como pensador.

## 2. Modo A: vos pensás, el otro ejecuta

1. Entendé el pedido y planificá. Leé sólo lo indispensable.
   **Una sola vez por chat, corré `C guide --tarea "<pedido del usuario>"`**: con el perfil
   **automático** (predeterminado) el sistema elige el perfil según la tarea (UI, bug, backend, datos,
   docs o general) y te dice por qué; si el perfil está fijado y la tarea parece de otro tipo, te lo
   sugiere. Si en el mismo chat llega una tarea de **otro tipo**, volvé a correrlo con ese pedido.
   Devuelve las pautas de cómo escribirle al ejecutor
   según el **perfil** (p. ej. `ui`: describir cada elemento del layout) y la **expresividad**
   (1 mínima … 5 exhaustiva) que eligió el usuario, con una **versión**. Son reglas fijas para todo
   el chat: no las vuelvas a leer en cada tarea. Al delegar pasá `--pautas <versión>`; si el usuario
   las cambió, `delegate` no envía y te muestra las nuevas (reescribí y reintentá). Para chequear sin
   gastar tokens: `C guide --check <versión>`. Si el usuario pide otro perfil o nivel para esta tarea, usá
   `C guide --perfil X --expresividad N` (guardarlo como valor por defecto: `C config --perfil X --expresividad N`).
2. **Escribí el plan UNA sola vez en un archivo, por secciones.** Es lo normal para
   cualquier tarea de más de un paso. `C plan new --title "<título>"` crea
   `.coord/plan.md` con esta plantilla:
   ```
   ## COMUN   → contexto, rutas y restricciones que valen para todas las tareas
   ## T1: <nombre>   → OBJETIVO / PASOS (si importan) / ACEPTACIÓN (comandos)
   ## T2: <nombre>   → …
   ```
   Poné rutas y nombres, no contenido pegado: el ejecutor lee los archivos.
3. **Delegá por referencia, nunca copiando el plan:**
   `C delegate --plan .coord/plan.md --section T1 --pautas <versión> [--skill <skill>]`
   El prompt que se manda tiene unas 25 palabras ("tu tarea es la sección T1, leela
   con `.coord/seccion.py T1`"). El ejecutor lee sólo COMUN y T1, aunque el plan sea largo.
   - Para tareas independientes podés mandar varias juntas con `--section T1 T2`.
   - Si la tarea dura más de unos 5 minutos o tu terminal tiene límite de tiempo, agregá
     `--background` y después `C wait <id>` (repetilo mientras devuelva 3 = sigue en curso).
   - Para una tarea suelta de un solo paso alcanza con `C delegate --brief "…"` (250 palabras como máximo).
4. Leé **sólo el reporte compacto** (estado, resumen, archivos, checks). Si es
   crítico, verificá con **un** comando barato de ACEPTACIÓN; no releas todo.
5. Para seguir, **reanudá la misma sesión** del ejecutor, que ya tiene COMUN en contexto:
   - para pasar a la siguiente sección, `C continue <id> --section T2`;
   - para corregir, `C continue <id> --brief "<qué corregir, 80 palabras como máximo>"`.
   Si cambia el plan, **editá la sección del archivo** y mandá `continue --section T2`
   para que la relea. No reexpliques el cambio en el brief.
6. `C plan status` muestra cada sección con su último estado. Al usuario dale el
   resultado, lo que verificaste y los tokens que gastó el ejecutor.

Para ver el progreso, corré `C tail <id>`: muestra una línea por comando o archivo. Hacelo
sólo si el usuario quiere mirar o si la tarea parece trabada. Con `--watch` lo ves en vivo.

## 3. Modo B: vos ejecutás, el otro piensa

1. `C consult --question "<objetivo + contexto mínimo + rutas>"` devuelve PLAN, RIESGOS y ACEPTACIÓN.
2. Ejecutá el plan vos y verificá con los comandos de ACEPTACIÓN.
3. Si te trabás, mandá `C continue <id> --brief "<qué pasó, 80 palabras como máximo>"`.
   Consultá al principio y cuando te trabes, no en cada paso.

## 4. Reglas para ahorrar tokens (siempre)

- El plan se escribe una vez y se referencia por sección (`--plan … --section Tn`); nunca se copia en el brief.
- Mandá rutas, nunca contenidos ni logs pegados.
- Hacé un delegate por unidad de trabajo coherente; evitá ir y venir con microtareas.
- Corregí con `continue`, no con un `delegate` nuevo: el otro agente no re-lee nada.
- No le pidas explicaciones al ejecutor. El contrato le exige un JSON corto, y el log
  completo queda en `.coord/<id>/log.jsonl` por si hace falta.
- No delegues lo que resolvés vos en 1 o 2 comandos: delegar también cuesta.

## 5. Particularidades

- **Antigravity** no tiene modo sin interfaz. `C` lo abre en la carpeta y copia al
  portapapeles un prompt de 2 líneas que apunta al brief. El usuario lo pega con Ctrl+V,
  y el reporte vuelve por archivo: `C wait <id>`.
- **Codex** ejecuta en el sandbox `workspace-write`, sin red. Si la tarea necesita
  `pip install` o `git clone`, hacelo vos antes o avisale al usuario.
- **Apps de escritorio** (Calculadora, GIMP, Office…): el sandbox de Codex no ve tu
  escritorio. Usá `--sandbox danger-full-access` sólo en esa corrida y sólo con el OK
  del usuario: así Codex corre sin aislamiento.
- **Claude** como ejecutor usa `acceptEdits`. Para que pueda correr comandos sin
  aprobación, configurá `extra_args` en `~/.agent-coordinator/config.json`.
- La primera delegación de una conversación que modifique archivos se confirma con el usuario.
- Cada copia instalada tiene `scripts/coord.py`. La configuración es global
  (`~/.agent-coordinator/config.json`) y la comparten todos los agentes.

Otros comandos: `C list`, `C skills --agent codex`, `C doctor`,
`C config --swap | --ask off | --model codex=<modelo>`.

<!-- limites-ia-chat:start -->
### Chats de una tarea coordinada

Con el adaptador de Límites IA, elegí un tema breve para `C consult --tema "<tema>"`
y `C delegate --tema "<tema>"`. También podés heredar el tema de una consulta con
`C delegate --desde <id-de-corrida>`; `C continue` conserva el tema de la sesión.
Si el IDE te da el ID del chat de origen y el CLI no lo recibe automáticamente,
pasalo con `--chat-origen`. `C chat <id>` muestra proyecto y chats registrados.

Para un traspaso manual a Antigravity, titulá la conversación `Coordinador: <tema>`
y vinculala con `C chat <id-de-corrida> --sesion <id-del-chat>` cuando el IDE te dé su ID.
<!-- limites-ia-chat:end -->
