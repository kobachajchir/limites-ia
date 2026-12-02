# Seguridad y privacidad

No publiques credenciales, logs de sesiones, `config.json`, `state.json`, archivos de login,
capturas de datos reales ni backups de configuración. `.gitignore` excluye los nombres habituales,
pero no sustituye la revisión de archivos antes de publicar.

Los lectores se ejecutan localmente. Codex utiliza app-server y su sesión existente;
Claude entrega el uso mediante su barra de estado y el historial local de Desktop.
El inicio de sesión lo realiza el cliente de Claude. Antigravity usa un servidor local
con token CSRF. Las credenciales no deben registrarse en stdout/stderr.
Las APIs internas pueden cambiar sin aviso. No compartas un volcado completo de procesos:
sus líneas de comandos pueden contener tokens.

El hook de mouse sólo está activo con el panel abierto. Procesa posiciones y botones
para detectar un clic externo; no registra movimientos, no guarda un historial y siempre
propaga el evento. El desenfoque toma una captura limitada al panel al abrir, la conserva
en RAM y no la transmite ni la escribe en disco. Las capturas de pruebas usan datos ficticios.

Para un problema de seguridad, evitá adjuntar secretos a un issue público. Contactá al
mantenedor mediante un canal privado disponible en su perfil de GitHub. No hay SLA ni
garantía de soporte; se mantiene la versión más reciente.

Para mostrar la actividad del Coordinador, el widget lee el estado de la corrida y
del agente en las carpetas seleccionadas. Usa el resultado del reporte cuando hace falta
distinguir éxito, fallo y entrega parcial. Conservá los archivos completos de `.coord`,
prompts y logs fuera del repositorio. Los cambios de modo ejecutan el CLI de la skill instalada
y pueden modificar las reglas globales de los agentes.

Con el adaptador configurado, la skill avisa a la ventana de Límites IA mediante
un mensaje de Windows que contiene ID de corrida, estado, rol, agente, PID y
nombre de proyecto. La recepción valida los valores y sólo puede cambiar el indicador
visual. Los avisos se mantienen en memoria durante la sesión del widget.
