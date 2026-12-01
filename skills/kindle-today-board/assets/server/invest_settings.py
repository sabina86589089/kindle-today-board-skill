"""Owner-only quote credentials and bounded connection checks.

This connects market data, never brokerage accounts. No saved credential or raw
provider exception is rendered or written to connection-state files.
"""
import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time
from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import ashare
import hkstock
from positions_ui import STYLE

CHECK_INTERVAL = 60
CHECK_LOCK = threading.Lock()


def _market(market):
    if market not in ('a', 'hk'):
        raise ValueError('请选择 A 股或港股行情')
    return market


def _private_write(root, name, value):
    root = Path(root)
    fd, temporary = tempfile.mkstemp(prefix='.invest-settings-', dir=root)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as file:
            file.write(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, root / name)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _credential(root, market):
    _market(market)
    if market == 'a':
        return ashare.read(root)['licence']
    try:
        return (Path(root) / hkstock.KEY_NAME).read_text(encoding='utf-8').strip()
    except (OSError, UnicodeError):
        return ''


def _symbols(root, market):
    return ashare.read(root)['codes'] if market == 'a' else hkstock.watchlist(root)


def save_credentials(root, market, credential, codes=None):
    _market(market)
    credential = credential.strip()
    if market == 'a':
        if codes is None:
            config=ashare.read(root) if (Path(root)/ashare.CONFIG_NAME).exists() else {'licence':'','codes':[]}
            if credential and not re.fullmatch(r'[A-Za-z0-9-]{10,100}',credential):raise ValueError('请填写有效的麦蕊 Licence')
            config['licence']=credential or config['licence']
            _private_write(root,ashare.CONFIG_NAME,config)
        else:ashare.save(root, credential, codes)
    elif credential:
        if not re.fullmatch(r'tk_[A-Za-z0-9_-]{7,253}', credential):
            raise ValueError('请从 TickFlow 控制台复制完整 API Key，不要包含空格或换行')
        _private_write(root, hkstock.KEY_NAME, credential + '\n')


def clear_credentials(root, market):
    _market(market)
    if market == 'a':
        config = ashare.read(root)
        config['licence'] = ''
        _private_write(root, ashare.CONFIG_NAME, config)
    else:
        (Path(root) / hkstock.KEY_NAME).unlink(missing_ok=True)


def _path(root, market):
    return Path(root) / ('invest-' + _market(market) + '-check.json')


def _read_state(root, market):
    try:
        value = json.loads(_path(root, market).read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _fingerprint(key, symbols):
    return hashlib.sha256((key + '|' + (symbols[0] if symbols else '')).encode()).hexdigest()


def connection_status(root, market):
    key = _credential(root, market)
    if not key:
        return {'state': 'not_configured'}
    state = _read_state(root, market)
    if state.get('fingerprint') != _fingerprint(key, _symbols(root, market)):
        return {'state': 'not_checked'}
    if state.get('state') == 'checking':
        try:
            age = time.time() - float(state.get('attempt_at', 0))
        except (TypeError, ValueError):
            age = CHECK_INTERVAL
        if not 0 <= age < CHECK_INTERVAL:
            return {'state': 'not_checked'}
    return {k: state[k] for k in ('state', 'checked_at', 'symbol', 'quote_time') if k in state}


def check_connection(root, market, cache_quote=False):
    key = _credential(root, market)
    symbols = _symbols(root, market)
    if not key:
        return {'state': 'not_configured'}
    if not symbols:
        return {'state': 'no_symbols'}
    now = time.time()
    with CHECK_LOCK:
        previous = _read_state(root, market)
        try:
            age = now - float(previous.get('attempt_at', 0))
        except (ValueError, TypeError):
            age = CHECK_INTERVAL
        if 0 <= age < CHECK_INTERVAL:
            return {'state': 'cooldown'}
        state = {'attempt_at': now, 'checked_at': now,
                 'fingerprint': _fingerprint(key, symbols), 'state': 'checking'}
        _private_write(root, _path(root, market).name, state)
    try:
        if market == 'a':
            quote = ashare.fetch(symbols[0], key)
        else:
            with hkstock._client(root) as client:
                rows = client.quotes.get(symbols=[symbols[0]])
            if not isinstance(rows, list) or len(rows) != 1:
                raise ValueError('invalid quote response')
            quote = hkstock._quote(rows[0], symbols=[symbols[0]])
        if not math.isfinite(float(quote['price'])) or float(quote['price']) <= 0:
            raise ValueError('invalid quote price')
        if cache_quote and _fingerprint(_credential(root,market),_symbols(root,market))==state['fingerprint']:
            _cache_success(root,market,symbols[0],quote,now)
        state.update(state='ok', symbol=symbols[0])
        stamp = str(quote.get('time', ''))
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}( \d{2}:\d{2}(:\d{2})?)?', stamp):
            state['quote_time'] = stamp
    except Exception:
        # Provider errors may contain auth URLs or the full API key. Keep none.
        state['state'] = 'failed'
    with CHECK_LOCK:
        _private_write(root, _path(root, market).name, state)
    return {k: state[k] for k in ('state', 'checked_at', 'symbol', 'quote_time') if k in state}


def _cache_success(root,market,symbol,quote,stamp):
    # Only validated market data enters caches; keys and raw errors never do.
    previous=float(quote.get('previous',0))
    if quote.get('code')!=symbol or not math.isfinite(previous) or previous<=0:raise ValueError('invalid quote')
    quote=dict(quote)
    if market=='a':
        if ashare.is_fund(symbol) and quote.get('name')==symbol:quote['name']=ashare.fund_names(root,_credential(root,market)).get(symbol,symbol)
        cache=ashare._cache(root);quote['fetched_at']=stamp;cache[symbol]=quote
        _private_write(root,ashare.CACHE_NAME,cache)
    else:
        path=Path(root)/hkstock.CACHE_NAME
        try:cache=json.loads(path.read_text())
        except (OSError,ValueError):cache={}
        symbols=_symbols(root,market)
        by_code={row['code']:row for row in cache.get('rows',[]) if isinstance(row,dict) and row.get('code') in symbols}
        by_code[symbol]=quote
        rows=[by_code[code] for code in symbols if code in by_code]
        # Checking one symbol must not pretend the other cached quotes were refreshed.
        cache_stamp=stamp if len(symbols)==1 else cache.get('fetched_at',0)
        _private_write(root,hkstock.CACHE_NAME,{'rows':rows,'symbols':[row['code'] for row in rows],'fetched_at':cache_stamp})

def status_text(state):
    return {
        'not_configured': '尚未配置凭据',
        'not_checked': '已保存，尚未检查连接',
        'checking': '正在检查连接',
        'cooldown': '请稍等，连接检查每 60 秒最多一次',
        'no_symbols': '请先添加一只自选股票，再检查连接',
        'ok': '上次连接检查通过',
        'failed': '连接未成功，请核对凭据、网络、额度和行情权限',
    }.get(state.get('state'), '尚未检查连接')


def apply(root, form):
    action = form.get('action', '')
    if action not in ('save_a', 'save_hk', 'check_a', 'check_hk', 'clear_a', 'clear_hk'):
        raise ValueError('请选择有效的行情设置操作')
    kind, market = action.split('_', 1)
    if kind == 'save':
        save_credentials(root, market, form.get('credential', ''),
                         codes=form.get('codes') if market == 'a' else None)
        return '已保存设置。点击「检查连接」后再确认行情是否可用。'
    if kind == 'clear':
        if form.get('confirmed') != 'yes':
            raise ValueError('请先勾选确认移除行情凭据')
        clear_credentials(root, market)
        return '已移除行情凭据，自选、持仓与现金均已保留。'
    result = check_connection(root, market)
    return status_text(result) + ('；取得 ' + result['symbol'] + ' 的有效报价。' if result['state'] == 'ok' else '。')


def page(root, csrf, message='', return_market='a'):
    return_market = 'hk' if return_market == 'hk' else 'a'
    token = '<input type="hidden" name="csrf" value="' + escape(csrf, quote=True) + '">'
    token += '<input type="hidden" name="return_market" value="' + return_market + '">'
    def form(action, content):
        return '<form method="post" action="invest-settings">' + token + '<input type="hidden" name="action" value="' + action + '">' + content + '</form>'
    extra = '.settings-status{font-size:14px;color:#486457;margin:0 0 14px}.settings-actions{margin-top:12px}.secondary{background:#eaf0e9;color:#225342}.settings-remove{margin-top:18px;font-size:13px;color:#57675f}.settings-remove summary{cursor:pointer}.settings-remove[open] summary{margin-bottom:16px}.market-name{font-size:13px;color:#64766b;font-weight:400}.quote-time{display:block;font-size:12px;margin-top:4px}'
    html = '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>行情连接设置</title><style>' + STYLE + extra + '</style></head><body><main><a class="back" href="' + ('hkstock-positions' if return_market == 'hk' else 'ashare-positions') + '">← 返回持仓管理</a><header><small>Kindle 投资看板</small><h1>连接你的行情</h1></header><p class="intro">这里连接股价和 K 线，不会读取券商账户、成交或持仓。持仓与现金在持仓管理中填写。</p>'
    if message:
        html += '<p class="status" role="status">' + escape(message) + '</p>'
    for market, title, provider, key_label in [('a', 'A 股行情', '麦蕊', 'Licence'), ('hk', '港股行情', 'TickFlow', 'API Key')]:
        state = connection_status(root, market)
        html += '<section><h2 class="section-title">' + title + '<span class="market-name">' + provider + '</span></h2><div class="panel"><p class="settings-status">' + escape(status_text(state))
        checked = state.get('checked_at')
        if isinstance(checked, (int, float)) and math.isfinite(checked) and checked > 0:
            try:
                stamp = datetime.fromtimestamp(checked, ZoneInfo('Asia/Shanghai')).strftime('%m-%d %H:%M')
                html += '<span class="quote-time">检查时间 ' + stamp + '</span>'
            except (ValueError, OverflowError, OSError):
                pass
        html += '</p>'
        fields = '<label>' + provider + ' ' + key_label + '<input type="password" name="credential" autocomplete="off" maxlength="256" placeholder="' + ('已保存；留空保留，需要更换时再填写' if _credential(root, market) else '从官方控制台复制') + '"></label>'
        if market == 'a':
            fields += '<label>自选股票代码<textarea name="codes" rows="2" placeholder="例如：002371, 002230" required>' + escape(', '.join(ashare.read(root)['codes'])) + '</textarea></label><p class="hint">最多 8 只，填写六位代码，用逗号分隔。有持仓的股票需先处理持仓，才能移出自选。</p>'
        fields += '<button class="primary">保存设置</button>'
        html += form('save_' + market, fields)
        html += '<div class="settings-actions">' + form('check_' + market, '<button class="primary secondary">检查连接</button>') + '</div>'
        html += '<p class="intro" style="margin:12px 0 0">每次检查只查询一只自选股票；每个市场每分钟最多检查一次，不会下单。</p>'
        html += '<details class="settings-remove"><summary>移除已保存凭据</summary>' + form('clear_' + market, '<label class="confirmation"><input type="checkbox" name="confirmed" value="yes" required>确认移除凭据，停止自动更新行情</label><button class="primary secondary">移除凭据</button>') + '</details></div></section>'
    html += '<footer><p>凭据只保存在运行服务的设备上，不在网页中回显。行情失败时保留上次成功的数据与报价时间；保存凭据不等于连接成功。</p><p><a href="https://www.mairuiapi.com/gratis" target="_blank" rel="noopener noreferrer">麦蕊官方</a> · <a href="https://tickflow.org/" target="_blank" rel="noopener noreferrer">TickFlow 官方</a></p></footer></main></body></html>'
    return html
