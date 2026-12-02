"""Lecturas de saldo y cuota mediante las APIs oficiales de cada proveedor."""
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from decimal import Decimal, InvalidOperation

from . import core


API_ACCOUNTS = (
    ('DEEPSEEK_API_KEY', {'type': 'deepseek', 'name': 'DeepSeek API', 'color': '#5289ff',
                         'windows': (('balance', 'Saldo'), ('access', 'API'))}),
    ('XAI_MANAGEMENT_KEY', {'type': 'grok', 'name': 'Grok · API de xAI', 'color': '#8a99af',
                            'windows': (('prepaid', 'Prepago'),)}),
    ('OPENROUTER_API_KEY', {'type': 'openrouter', 'name': 'OpenRouter', 'color': '#5aab87',
                            'windows': (('budget', 'Clave'), ('monthly_spend', 'Mes'))}),
)


def _env(name):
    value = os.environ.get(name)
    if value:
        return value.strip()
    if os.name == 'nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as env:
                value, _ = winreg.QueryValueEx(env, name)
        except OSError:
            return ''
        if isinstance(value, str):
            return value.strip()
    return ''


def discover():
    return [dict(account) for key, account in API_ACCOUNTS
            if _env(key) or (account['type'] == 'grok' and _env('XAI_API_KEY'))]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect())
_cache = {}
_locks = {account['type']: threading.Lock() for _, account in API_ACCOUNTS}


def _read(url, token):
    request = urllib.request.Request(url, headers={'Authorization': f'Bearer {token}', 'Accept': 'application/json'})
    payload, error, wait = None, None, 0
    try:
        with _opener.open(request, timeout=8) as response:
            payload = json.loads(response.read(2_000_000))
        if not isinstance(payload, dict):
            payload, error = None, 'Respuesta inesperada del proveedor'
    except urllib.error.HTTPError as exc:
        error = {401: 'Clave de API rechazada', 403: 'La clave no tiene permiso de lectura',
                 429: 'El proveedor limitó las consultas'}.get(exc.code, f'Error HTTP {exc.code}')
        if exc.code in (429, 503):
            value = exc.headers.get('Retry-After', '')
            try:
                wait = int(value) if value.isdecimal() else parsedate_to_datetime(value).timestamp() - time.time()
            except (TypeError, ValueError, OverflowError):
                wait = 120
    except (urllib.error.URLError, OSError):
        error = 'No se pudo conectar con el proveedor'
    except ValueError:
        error = 'Respuesta de uso ilegible'
    return payload, error, max(0, wait)


def _get(provider, url, token, now, force):
    identity = url, hashlib.sha256(token.encode()).digest()
    with _locks[provider]:
        cached = _cache.get(provider)
        if cached and cached[0] == identity and (now < cached[4] or (not force and now-cached[1] < 120)):
            return cached[1:]
        payload, error, wait = _read(url, token)
        _cache[provider] = (identity, now, payload, error, now + wait)
        return _cache[provider][1:]


def _amount(value):
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and abs(amount) <= Decimal('1000000000000000') else None


def _money(amount, currency='USD'):
    return f'{currency} {amount:,.2f}'.translate(str.maketrans(',.', '.,'))


def _reported(metric, ts, amounts=None):
    return dict(core._empty('reported'), updated_at=ts, metric=metric, amounts=amounts)


def _failure(account, error, *, source='error', retry_at=None):
    return {key: dict(core._empty(source, error), retry_at=retry_at) for key, _ in account['windows']}


def deepseek_usage(account, now, *, force=False):
    token = _env('DEEPSEEK_API_KEY')
    if not token:
        return _failure(account, 'Configurá DEEPSEEK_API_KEY', source='sin datos')
    ts, payload, error, retry_at = _get('deepseek', 'https://api.deepseek.com/user/balance', token, now, force)
    if error:
        return _failure(account, error, retry_at=retry_at)
    entries = payload.get('balance_infos')
    balances = []
    amounts = {}
    for entry in entries if isinstance(entries, list) else ():
        if isinstance(entry, dict) and entry.get('currency') in ('USD', 'CNY'):
            amount = _amount(entry.get('total_balance'))
            if amount is not None:
                balances.append(_money(amount, entry['currency']))
                amounts[entry['currency']] = float(amount)
    if not balances:
        return _failure(account, 'DeepSeek no informó el saldo')
    available = payload.get('is_available')
    access = ('Saldo suficiente' if available is True else
              'Saldo insuficiente' if available is False else 'Disponibilidad no informada')
    return {'balance': _reported(' · '.join(balances), ts, amounts), 'access': _reported(access, ts)}


def grok_usage(account, now, *, force=False):
    token, team = _env('XAI_MANAGEMENT_KEY'), _env('XAI_TEAM_ID')
    if not token or not team:
        return _failure(account, 'Configurá XAI_MANAGEMENT_KEY y XAI_TEAM_ID', source='sin datos')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', team):
        return _failure(account, 'XAI_TEAM_ID inválido')
    url = 'https://management-api.x.ai/v1/billing/teams/' + urllib.parse.quote(team, safe='') + '/prepaid/balance'
    ts, payload, error, retry_at = _get('grok', url, token, now, force)
    if error:
        return _failure(account, error, retry_at=retry_at)
    total = payload.get('total')
    cents = _amount(total.get('val')) if isinstance(total, dict) else None
    if cents is None:
        return _failure(account, 'xAI no informó el crédito prepago')
    return {'prepaid': _reported(_money(cents/100), ts, {'USD': float(cents/100)})}


def openrouter_usage(account, now, *, force=False):
    token = _env('OPENROUTER_API_KEY')
    if not token:
        return _failure(account, 'Configurá OPENROUTER_API_KEY', source='sin datos')
    ts, payload, error, retry_at = _get('openrouter', 'https://openrouter.ai/api/v1/key', token, now, force)
    if error:
        return _failure(account, error, retry_at=retry_at)
    data = payload.get('data')
    if not isinstance(data, dict):
        return _failure(account, 'OpenRouter no informó el estado de la clave')
    cap, remaining = _amount(data.get('limit')), _amount(data.get('limit_remaining'))
    metric = (f'{_money(remaining)} disponibles' if remaining is not None else
              'Clave sin tope' if 'limit' in data and data['limit'] is None else 'Tope no informado')
    budget = _reported(metric, ts, {'USD': float(remaining)} if remaining is not None else None)
    if cap is not None and cap > 0 and remaining is not None:
        budget['used_pct'] = float(min(100, max(0, (cap-remaining)*100/cap)))
    spent = _amount(data.get('usage_monthly'))
    return {'budget': budget, 'monthly_spend': _reported(_money(spent), ts, {'USD': float(spent)}) if spent is not None
            else core._empty(detail='Gasto mensual no informado')}
