"""Estado de lectura, historial local y deduplicación de avisos de cuota."""
import json
import math
import os
import time
from pathlib import Path

from . import core, usage_ledger

DAY = 86400
KEEP = 30 * DAY
WINDOW_NAMES = {'5h': '5 h', 'week': 'Semana'}


def windows(row):
    return row['account'].get('windows') or tuple(WINDOW_NAMES.items())


def observation(d):
    return (d.get('updated_at') and not d.get('problem') and d.get('source') in ('exacto', 'reported', 'local')
            and (d.get('used_pct') is not None or d.get('metric')))


def source_name(account, data):
    if data.get('observation'):
        return data['observation']
    if data.get('source') == 'estimado':
        return 'Estimación local'
    if data.get('source') == 'manual':
        return 'Carga manual'
    return {
        'codex_live': 'Codex app-server', 'codex': 'Sesiones locales de Codex',
        'claude_exact': 'Barra de estado de Claude Code', 'antigravity': 'Servidor local de Antigravity',
        'copilot': 'GitHub Copilot CLI', 'gemini_cli': 'Sesiones locales de Gemini CLI',
        'deepseek': 'DeepSeek API', 'grok': 'API de administración de xAI', 'openrouter': 'OpenRouter API',
    }.get(account.get('type'), account.get('name', 'Proveedor'))


def ordered(rows, cfg):
    order = {key: i for i, key in enumerate(cfg.get('bar_account_order') or ())}
    favorites = set(cfg.get('bar_favorites') or ())
    def position(row):
        key = core.row_key(row['account'])
        return key not in favorites, order.get(key, len(order))
    return sorted(rows, key=position)


class QuotaMonitor:
    def __init__(self):
        self.path = Path(core.CONFIG_DIR) / 'cuotas_estado.json'
        self.history_path = self.path.with_name('cuotas_historial.jsonl')
        self.state = core._read_json(self.path, {}) or {}
        self.series = {}
        self._pruned = 0
        try:
            with self.history_path.open(encoding='utf-8') as stream:
                for line in stream:
                    try:
                        point = json.loads(line)
                        if point['t'] >= time.time()-KEEP:
                            self.series.setdefault(point['account'], []).append(point)
                    except (ValueError, TypeError, KeyError):
                        continue
        except OSError:
            pass

    def consume(self, rows, preferences, notify, now=None):
        now = now or time.time()
        events = []
        self._prune(now)
        for row in rows:
            key = core.row_key(row['account'])
            state = self.state.setdefault(key, {})
            state['attempt'] = now
            data = row['data']
            latest = state.setdefault('windows', {})
            for win, label in windows(row):
                d = data.get(win) or {}
                if 'observed_reset' in d:
                    d.update(used_pct=max(0, min(100, d['observed_pct'])), resets_at=d['observed_reset'],
                             detail=d['observed_detail'] or 'último dato · ventana finalizada', previous=True)
                saved = latest.setdefault(win, {})
                good = saved.get('reading')
                if observation(d):
                    stale = (d.get('detail') or '').startswith(('último dato', 'inactivo'))
                    recent_desktop = d.get('observation') == 'Claude Desktop' and now-d['updated_at'] <= 180
                    fresh = (not stale or recent_desktop) and not d.get('previous')
                    fresh = fresh and (not d.get('resets_at') or d['resets_at'] > now)
                    if good is None or d['updated_at'] >= good['updated_at']:
                        saved['reading'] = {field: d.get(field) for field in
                                            ('used_pct', 'metric', 'updated_at', 'source', 'resets_at', 'observation',
                                             'valid_until')}
                        self._record(key, win, d, saved, events)
                        if fresh and d['source'] != 'local' and now-d['updated_at'] <= 300:
                            self._alert(row['account']['name'], label, d, preferences.get(key, {}).get(win, {}),
                                        saved, notify)
                else:
                    if saved.get('sample') and not saved.get('gap'):
                        events.append({'account': key, 'win': win, 't': now, 'gap': True})
                        saved['gap'] = True
                    if good:
                        data[win] = dict(good, detail='último dato · ' + (d.get('detail') or 'sin lectura nueva'),
                                         problem=d.get('problem') or (d.get('detail') if d.get('source') == 'error' else None),
                                         stale=True, retry_at=d.get('retry_at'))
            self.present(row, now)
        self._append(events)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix('.tmp')
            temp.write_text(json.dumps(self.state, ensure_ascii=False), encoding='utf-8')
            os.replace(temp, self.path)
        except OSError:
            pass

    def present(self, row, now):
        for win, _ in windows(row):
            d = row['data'].get(win) or {}
            reset = d.get('resets_at')
            deadline = d.get('valid_until')
            if d.get('observation') == 'Claude Desktop' and d.get('updated_at'):
                span = core.H5 if win == '5h' else core.WEEK
                deadline = deadline or d['updated_at'] + span
            elif row['account'].get('type') == 'antigravity' and d.get('updated_at') and d.get('stale'):
                deadline = deadline or d['updated_at'] + (core.H5 if win == '5h' else core.WEEK)
            if deadline and deadline <= now:
                d['previous'] = True
                d['detail'] = 'último dato · lectura vencida'
            if reset and reset <= now and (observation(d) or d.get('stale')):
                d['previous'] = True
                d['detail'] = 'último dato · ventana finalizada'

    def _record(self, key, win, d, saved, events):
        stamp = d['updated_at']
        if stamp <= (saved.get('sample') or 0):
            return
        values = dict(d.get('amounts') or {})
        if d.get('used_pct') is not None:
            values['% restante'] = max(0, 100-d['used_pct'])
        if not values:
            return
        prior = saved.get('reset')
        reset = d.get('resets_at')
        events.append({'account': key, 'win': win, 't': stamp, 'values': values,
                       'reset': bool(reset and prior and prior <= stamp < reset)})
        saved.update(sample=stamp, reset=reset, gap=False)

    def _alert(self, name, label, d, pref, saved, notify):
        pct = d.get('used_pct')
        stamp, reset = d['updated_at'], d.get('resets_at')
        if pct is None or stamp <= saved.get('alert_sample', 0):
            return
        if d.get('detail') == 'reiniciado':
            return
        previous = saved.get('cycle')
        renewed = bool(previous and reset and previous <= stamp < reset)
        if renewed:
            saved['low_sent'] = False
            if pref.get('renew'):
                notify(name, f'{label} · Cuota renovada')
        low = 100-pct <= pref.get('threshold', 15)
        if not reset and not previous and not low:
            saved['low_sent'] = False
        if pref.get('low') and low and not saved.get('low_sent'):
            if notify(name, f'{label} · Queda {max(0, 100-pct):.0f} %'):
                saved['low_sent'] = True
        saved.update(cycle=reset or previous, alert_sample=stamp)

    def _append(self, events):
        if not events:
            return
        for event in events:
            self.series.setdefault(event['account'], []).append(event)
        try:
            self.history_path.parent.mkdir(parents=True, exist_ok=True)
            with self.history_path.open('a', encoding='utf-8') as stream:
                for event in events:
                    stream.write(json.dumps(event, ensure_ascii=False) + '\n')
        except OSError:
            pass

    def _prune(self, now):
        if now-self._pruned < DAY:
            return
        self._pruned = now
        self.series = {key: [p for p in points if p['t'] >= now-KEEP] for key, points in self.series.items()}
        try:
            self.history_path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.history_path.with_suffix('.tmp')
            with temp.open('w', encoding='utf-8') as stream:
                for points in self.series.values():
                    for point in points:
                        stream.write(json.dumps(point, ensure_ascii=False) + '\n')
            os.replace(temp, self.history_path)
        except OSError:
            pass

    def history(self, row, all_rows, ledger, since):
        account = row['account']
        key = core.row_key(account)
        points = self.series.get(key, [])
        # Sólo importar una cuenta histórica cuando la clave del Coordinador es inequívoca.
        legacy = usage_ledger.account_key(account)
        if sum(usage_ledger.account_key(r['account']) == legacy for r in all_rows) == 1:
            first = {win: min((p['t'] for p in points if p['win'] == win), default=math.inf)
                     for win in WINDOW_NAMES}
            imported = []
            seen = set()
            for snap in ledger.snaps:
                reading = snap['acc'].get(legacy) or {}
                stamp = reading.get('t5')
                if not reading.get('live') or not isinstance(stamp, (int, float)) or stamp < since or stamp in seen:
                    continue
                seen.add(stamp)
                # Las muestras antiguas sólo guardan una hora de origen para 5 h.
                if stamp < first['5h'] and reading.get('5h') is not None:
                    imported.append({'win': '5h', 't': stamp, 'values': {'% restante': 100-reading['5h']}})
            points = imported + points
        return sorted((p for p in points if p['t'] >= since), key=lambda p: p['t'])
