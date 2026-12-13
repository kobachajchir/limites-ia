"""Ficha de la aplicación, compartida por Configuración y el menú de bandeja."""
import tkinter as tk
import webbrowser
from tkinter import messagebox

from PIL import ImageTk

from . import __version__, winshell

LABEL = 'Acerca de Límites IA…'
REPOSITORY = 'https://github.com/kobachajchir/limites-ia'


def _hex(color):
    return '#%02x%02x%02x' % color[:3]


def show_about(app):
    from . import core, views

    current = getattr(app, '_about_window', None)
    if current is not None and current.winfo_exists():
        current.lift()
        winshell.force_front(winshell.toplevel_hwnd(current))
        return

    theme = views.theme(app.cfg.get('style', 'win11'))
    surface = theme['panel_bg']
    bg, fg, subtle = (_hex(theme[key]) for key in ('panel_bg', 'text', 'sub'))
    card = _hex(views.solid(surface, theme['card']))
    link = '#18498f' if theme['light'] else '#a7ceff'
    link_fill = '#dfebfc' if theme['light'] else '#263c57'
    link_hover = '#cfe1f8' if theme['light'] else '#345272'

    window = app._about_window = tk.Toplevel(app.root)
    window.title('Acerca de Límites IA')
    window.configure(background=bg)
    window.attributes('-topmost', True)
    window.resizable(False, False)
    window.bind('<Escape>', lambda _: window.destroy())

    body = tk.Frame(window, background=bg, padx=28, pady=24)
    body.pack(fill='both', expand=True)
    rows = [{'account': {'type': provider, 'color': core.PALETTE[i]}, 'data': {}}
            for i, provider in enumerate(('codex', 'claude_exact', 'antigravity'))]
    logo = views.compact_pill(rows, theme, 1.15, False)
    badge = tk.Label(body, background=bg, borderwidth=0)
    badge.image = ImageTk.PhotoImage(logo, master=window)
    badge.configure(image=badge.image)
    badge.grid(row=0, column=0, rowspan=2, padx=(0, 14), sticky='w')
    tk.Label(body, text='Límites IA', font=('Segoe UI', 20, 'bold'), foreground=fg,
             background=bg).grid(row=0, column=1, sticky='sw')
    tk.Label(body, text=f'Versión {__version__}  ·  Widget para Windows', font=('Segoe UI', 10),
             foreground=subtle, background=bg).grid(row=1, column=1, sticky='nw')
    description = 'Consultá el uso y los límites de tus cuentas de IA y accedé al Coordinador desde el escritorio.'
    tk.Label(body, text=description, wraplength=330, justify='left', font=('Segoe UI', 11),
             foreground=fg, background=bg).grid(row=2, column=0, columnspan=2, sticky='w', pady=(14, 18))

    credit = tk.Frame(body, background=card, padx=14, pady=10)
    credit.grid(row=3, column=0, columnspan=2, sticky='ew')
    tk.Label(credit, text='Desarrollado por', font=('Segoe UI', 9), foreground=subtle,
             background=card).pack(anchor='w')
    tk.Label(credit, text='Koba Chajchir', font=('Segoe UI', 11, 'bold'), foreground=fg,
             background=card).pack(anchor='w')

    def open_repository():
        try:
            if webbrowser.open_new_tab(REPOSITORY):
                return
        except webbrowser.Error:
            pass
        messagebox.showinfo('Repositorio de Límites IA', REPOSITORY, parent=window)

    actions = tk.Frame(body, background=bg)
    actions.grid(row=4, column=0, columnspan=2, sticky='ew', pady=(20, 0))
    github = tk.Button(actions, text='Ver en GitHub ↗', command=open_repository, cursor='hand2',
                       background=link_fill, foreground=link, activebackground=link_hover,
                       activeforeground=link, relief='flat', borderwidth=0, padx=14, pady=7,
                       highlightthickness=1, highlightbackground=bg, highlightcolor=link,
                       font=('Segoe UI', 10, 'bold'))
    github.bind('<Enter>', lambda _: github.configure(background=link_hover))
    github.bind('<Leave>', lambda _: github.configure(background=link_fill))
    github.pack(side='left')
    tk.Button(actions, text='Cerrar', command=window.destroy, background=card, foreground=fg,
              activebackground=_hex(views.solid(surface, theme['pill_hover'])), activeforeground=fg,
              relief='flat', borderwidth=0, padx=14, pady=7, highlightthickness=1,
              highlightbackground=bg, highlightcolor=link, font=('Segoe UI', 10)).pack(side='right')
    window.update_idletasks()
    window.lift()
    winshell.force_front(winshell.toplevel_hwnd(window))
    github.focus_set()
