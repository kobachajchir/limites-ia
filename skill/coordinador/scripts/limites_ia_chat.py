"""Metadatos y enlaces de chats del Coordinador, compartidos con la skill."""
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID

PREFIX = "Coordinador: "
ID = re.compile(r"[A-Za-z0-9._-]{8,100}\Z")


def session_id(value):
    return value if isinstance(value, str) and ID.fullmatch(value) else None


def uuid_id(value):
    if not session_id(value):
        return None
    try:
        return str(UUID(value))
    except ValueError:
        return None


def text(value, limit):
    if not isinstance(value, str):
        return None
    return " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())[:limit] or None


def topic_title(value=None, *, plan=None, fallback=None, cwd=None):
    name = text(value, 140)
    if not name and plan:
        try:
            with open(plan, encoding="utf-8-sig") as handle:
                for _ in range(15):
                    line = handle.readline(400)
                    if line.startswith("# "):
                        name = text(line[2:], 100)
                        break
        except OSError:
            pass
    if not name:
        name = text((fallback or "").partition("\n")[0], 90) or (Path(cwd).name if cwd else "Tarea")
    name = re.sub(r"^coordinador:\s*", "", name, count=1, flags=re.I)
    return PREFIX + (name[:76].strip() or "Tarea")


def origin_id(explicit=None, agent=None):
    if explicit:
        return session_id(explicit)
    keys = {
        "codex": ("CODEX_THREAD_ID", "CODEX_SESSION_ID"),
        "claude": ("CLAUDE_CODE_SESSION_ID",),
        "antigravity": ("ANTIGRAVITY_CONVERSATION_ID",),
    }
    return next((candidate for key in keys.get(agent, ()) if (candidate := session_id(os.environ.get(key)))), None)


@dataclass(frozen=True)
class Chat:
    cwd: str | None = None
    title: str | None = None
    session: str | None = None
    origin: str | None = None
    origin_agent: str | None = None


def from_metadata(data):
    cwd = data.get("cwd")
    if not isinstance(cwd, str) or len(cwd) > 1024 or not os.path.isabs(cwd) or any(ord(c) < 32 for c in cwd):
        cwd = None
    return Chat(cwd, text(data.get("title"), 100), session_id(data.get("session_id")),
                session_id(data.get("origin_chat")), text(data.get("sender"), 24))


def uri(agent, session):
    identifier = uuid_id(session)
    if not identifier:
        return None
    if agent == "codex":
        return "codex://threads/" + identifier
    if agent == "claude":
        return "vscode://anthropic.claude-code/open?" + urlencode({"session": identifier})
    return None


def resume_argv(agent, chat):
    ident = session_id(chat.session) if agent == "antigravity" else uuid_id(chat.session)
    if not ident:
        return None
    return {"codex": ("codex", "resume", ident), "claude": ("claude", "--resume", ident),
            "antigravity": ("agy", f"--conversation={ident}")}.get(agent)


def resume_command(agent, chat):
    argv = resume_argv(agent, chat)
    if not argv:
        return None
    command = ' '.join(argv)
    if chat.cwd:
        path = chat.cwd.replace("'", "''")
        command = f"Set-Location -LiteralPath '{path}'; if ($?) {{ {command} }}"
    return command


def open_cli(agent, chat, fallback=None):
    argv = resume_argv(agent, chat)
    if not argv or not chat.cwd:
        raise ValueError("La corrida todavía no tiene un proyecto y un chat reanudable.")
    executable = shutil.which(argv[0]+'.exe') or shutil.which(argv[0]) or (fallback() if fallback else None)
    if not executable:
        raise FileNotFoundError(f"No se encontró {argv[0]} en esta PC.")
    return subprocess.Popen((executable, *argv[1:]), cwd=chat.cwd,
                            creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))


def rename_codex(executable, cwd, ident, title, timeout=5):
    """Renombrar mediante el protocolo oficial, sin abrir un turno de modelo."""
    ident = uuid_id(ident)
    if not ident or not title.startswith(PREFIX):
        return False
    deadline = time.monotonic()+timeout
    events = queue.Queue()
    try:
        with subprocess.Popen([executable, "app-server"], cwd=cwd, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
            def read():
                for line in process.stdout:
                    try:
                        payload = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(payload, dict) and "id" in payload:
                        events.put(payload)
                events.put(None)

            def send(message):
                process.stdin.write((json.dumps(message)+"\n").encode("utf-8"))
                process.stdin.flush()

            def request(n, method, params):
                send(dict(id=n, method=method, params=params))
                while time.monotonic() < deadline:
                    item = events.get(timeout=max(.01, deadline-time.monotonic()))
                    if item is None:
                        return None
                    if item.get("id") == n:
                        return item.get("result")
                return None

            threading.Thread(target=read, daemon=True).start()
            try:
                if request(1, "initialize", {"clientInfo": {"name": "limites-ia-coordinador", "version": "1"}}) is None:
                    return False
                send({"method": "initialized"})
                thread = request(2, "thread/read", {"threadId": ident})
                if not isinstance(thread, dict):
                    return False
                current = (thread.get("thread") or {}).get("name")
                if isinstance(current, str) and current and not current.startswith(PREFIX):
                    return False
                if current == title:
                    return True
                return request(3, "thread/name/set", {"threadId": ident, "name": title}) is not None
            finally:
                if process.poll() is None:
                    process.terminate()
    except (OSError, queue.Empty):
        return False
