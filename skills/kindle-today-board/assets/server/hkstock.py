"""Hong Kong quotes and manually entered holdings; no brokerage account is linked."""

import json
import math
import os
import re
import sys
import tempfile
import time
from datetime import datetime, time as clock_time
from html import escape
from pathlib import Path
from threading import Lock
from zoneinfo import ZoneInfo


SYMBOLS = ("00700.HK", "09988.HK", "01810.HK")
FALLBACK_NAMES = {"00700.HK": "腾讯控股", "09988.HK": "阿里巴巴-W", "01810.HK": "小米集团-W"}
KEY_NAME = "tickflow-key.txt"
SETTINGS_NAME = "hkstock-settings.json"
MAX_SYMBOLS = 8
CACHE_NAME = "hkstock-cache.json"
POSITIONS_NAME = "hkstock-positions.json"
BAR_PREFIX = "hkstock-bars-"
DETAIL_PERIODS = {"day": ("日K", "1d"), "week": ("周K", "1w"),
                  "month": ("月K", "1M"), "year": ("年K", "1Y")}
LOCK = Lock()
LAST_ATTEMPT = {}


def normalize_symbol(value):
    value = str(value).strip().upper()
    if value.endswith('.HK'):
        value = value[:-3]
    if not re.fullmatch(r'[0-9]{1,5}', value) or int(value) == 0:
        raise ValueError('港股代码须为1至5位数字，例如00700或00981.HK')
    return value.zfill(5) + '.HK'


def watchlist(root):
    path = Path(root) / SETTINGS_NAME
    if not path.exists():
        return list(SYMBOLS)
    data = _read(path).get('symbols')
    if not isinstance(data, list) or len(data) > MAX_SYMBOLS:
        return list(SYMBOLS)
    try:
        import invest_ledger
        held=(invest_ledger.state(root,'hk') or {}).get('holdings',{})
        return list(dict.fromkeys([normalize_symbol(s) for s in data]+list(held)))
    except ValueError:
        return list(SYMBOLS)


def _private_save(root, name, data):
    root = Path(root)
    fd, temp = tempfile.mkstemp(prefix='.hkstock-', dir=root)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as file:
            json.dump(data, file, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temp, 0o600)
        os.replace(temp, root / name)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def save_watchlist(root, text):
    symbols = list(dict.fromkeys(normalize_symbol(s) for s in re.split(r'[,，;；\s]+', text.strip()) if s))
    if len(symbols) > MAX_SYMBOLS:
        raise ValueError('港股自选最多8只')
    held = set(positions(root)['holdings']) - set(symbols)
    if held:
        raise ValueError('这些股票仍有持仓，请先处理持仓再移出自选：' + '、'.join(sorted(held)))
    _private_save(root, SETTINGS_NAME, {'symbols': symbols})
    return symbols


def market_window(now=None):
    local = (now or datetime.now(ZoneInfo("Asia/Shanghai"))).astimezone(ZoneInfo("Asia/Shanghai"))
    current = local.time()
    return local.weekday() < 5 and (clock_time(9, 30) <= current < clock_time(12) or
                                   clock_time(13) <= current < clock_time(16))


def _client(root):
    key = (Path(root) / KEY_NAME).read_text(encoding="utf-8").strip()
    if not key.startswith("tk_"):
        raise ValueError("TickFlow Key 无效")
    vendor = str(Path(__file__).resolve().parent / "vendor")
    if vendor not in sys.path:
        sys.path.insert(0, vendor)
    from tickflow import TickFlow
    # The SDK otherwise advertises zstd even when a portable deployment has
    # no native zstandard decoder. Gzip is available on all supported hosts.
    return TickFlow(api_key=key, timeout=8, max_retries=0,
                    default_headers={'Accept-Encoding': 'gzip'})


def _save(path, payload):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def positions(root):
    import invest_ledger
    book = invest_ledger.projection(root, 'hk')
    if book is not None:
        return book
    data = _read(Path(root) / POSITIONS_NAME)
    holdings = {}
    saved = data.get("holdings", {})
    for code, value in (saved if isinstance(saved, dict) else {}).items():
        try:
            shares, cost = int(value["shares"]), float(value["cost"])
            if normalize_symbol(code) == code and shares > 0 and math.isfinite(cost) and cost > 0:
                holdings[code] = {"shares": shares, "cost": cost}
        except (KeyError, TypeError, ValueError):
            pass
    try:
        cash = float(data.get("cash", 0))
        if not math.isfinite(cash) or cash < 0:
            cash = 0
    except (TypeError, ValueError):
        cash = 0
    return {"cash": cash, "holdings": holdings}


def save_position(root, code="", shares="", cost="", cash="", action="save"):
    import invest_ledger
    with invest_ledger.account_guard(root):
        if invest_ledger.state(root, 'hk') is not None:
            raise ValueError('已启用交易记账，请使用记录交易或资金变动，不能直接覆盖持仓')
        return _save_position(root,code,shares,cost,cash,action)


def _save_position(root, code="", shares="", cost="", cash="", action="save"):
    current = positions(root)
    if action == "cash":
        try:
            amount = float(cash)
        except (TypeError, ValueError):
            raise ValueError("现金金额无效")
        if not math.isfinite(amount) or not 0 <= amount <= 1e12:
            raise ValueError("现金金额无效")
        current["cash"] = round(amount, 2)
    else:
        code = normalize_symbol(code)
        if action != 'delete' and code not in watchlist(root):
            raise ValueError("股票不在港股自选中")
        if action == "delete":
            current["holdings"].pop(code, None)
        elif action == "save":
            try:
                quantity, price = int(shares), float(cost)
            except (TypeError, ValueError):
                raise ValueError("股数或成本价无效")
            if str(quantity) != str(shares).strip() or not 0 < quantity <= 100000000:
                raise ValueError("股数须为正整数")
            if not math.isfinite(price) or not 0 < price <= 1e8:
                raise ValueError("每股成本价须大于零")
            current["holdings"][code] = {"shares": quantity, "cost": round(price, 4)}
        else:
            raise ValueError("操作无效")
    _private_save(root, POSITIONS_NAME, current)
    return current


def positions_page(root, action, csrf, message="", cash_estimate=None):
    import invest_ledger, ledger_ui
    if invest_ledger.state(root, 'hk') is not None:
        return ledger_ui.page(root, 'hk', csrf, message)
    import ashare
    import positions_ui
    account = positions(root)
    symbols = watchlist(root)
    return positions_ui.page(market='hk', action=action, csrf=csrf,
                             holdings=account['holdings'], symbols=symbols,
                             cash=account['cash'], money=ashare.money,
                             names=FALLBACK_NAMES, message=message,
                             watchlist=symbols, cash_estimate=cash_estimate)


def _number(value):
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("无效行情数值")
    return number


def _quote(raw, symbols=None):
    symbol = str(raw["symbol"])
    if symbol not in (SYMBOLS if symbols is None else symbols) or raw.get("region") != "HK":
        raise ValueError("非自选港股")
    price = _number(raw["last_price"])
    previous = _number(raw["prev_close"])
    if price <= 0 or previous <= 0:
        raise ValueError("无效港股报价")
    ext = raw.get("ext") or {}
    name = str(ext.get("name") or FALLBACK_NAMES.get(symbol, symbol))[:40]
    stamp = int(raw["timestamp"])
    reported = datetime.fromtimestamp(stamp / 1000, ZoneInfo("Asia/Shanghai"))
    return {"code": symbol, "name": name, "price": price, "previous": previous,
            "open": _number(raw["open"]), "high": _number(raw["high"]),
            "low": _number(raw["low"]), "volume": _number(raw["volume"]),
            "amount": _number(raw["amount"]), "time": reported.strftime("%Y-%m-%d %H:%M")}


def snapshot(root):
    import invest_managed_quotes
    shared=invest_managed_quotes.client_for(root,'hk')
    if shared is not None:return shared.snapshot(watchlist(root))
    root = Path(root)
    cache_path = root / CACHE_NAME
    cache = _read(cache_path)
    symbols = watchlist(root)
    rows = cache.get("rows", [])
    if not isinstance(rows, list):
        rows = []
    cached_symbols = cache.get('symbols', [r.get('code') for r in rows if isinstance(r, dict)])
    rows = [r for r in rows if isinstance(r, dict) and r.get('code') in symbols]
    key_exists = (root / KEY_NAME).is_file()
    local=datetime.now(ZoneInfo('Asia/Shanghai'))
    close_day=local.strftime('%Y-%m-%d') if local.weekday()<5 and local.time()>=clock_time(16,11) else None
    by_old={r['code']:r for r in rows}
    completed_batch=bool(close_day and all(code in by_old for code in symbols) and cache.get('fetched_at',0)>=local.replace(hour=16,minute=11,second=0,microsecond=0).timestamp())
    closing_codes=[code for code in symbols if close_day and not completed_batch and by_old.get(code,{}).get('close_refreshed_day')!=close_day]
    # At installation only, allow one fetch outside trading hours to seed the page.
    normal_due=not rows or cached_symbols!=symbols or (market_window() and time.time()-cache.get('fetched_at',0)>=300)
    due = key_exists and bool(symbols) and (normal_due or bool(closing_codes))
    attempt_key=str(cache_path)+':close:'+close_day if closing_codes else str(cache_path)
    if due:
        with LOCK:
            if time.time() - LAST_ATTEMPT.get(attempt_key, 0) < (300 if closing_codes else 60):
                due = False
            else:
                LAST_ATTEMPT[attempt_key] = time.time()
    if due:
        try:
            with _client(root) as client:
                fetched = []
                requested=symbols if normal_due else closing_codes
                for offset in range(0, len(requested), 5):
                    fetched.extend(client.quotes.get(symbols=requested[offset:offset + 5]))
            normalized = [_quote(raw, symbols) for raw in fetched]
            by_symbol = {row["code"]: row for row in normalized}
            if by_symbol:
                if close_day:
                    for row in by_symbol.values():row['close_refreshed_day']=close_day
                by_old.update(by_symbol)
                rows = [by_old[code] for code in symbols if code in by_old]
                complete_close=bool(close_day and all(by_old.get(code,{}).get('close_refreshed_day')==close_day for code in symbols))
                cache_stamp=time.time() if not closing_codes or complete_close else cache.get('fetched_at',0)
                _save(cache_path, {"fetched_at": cache_stamp, "rows": rows, 'symbols': symbols})
        except Exception:
            return rows, "行情更新失败，显示上次报价" if rows else "港股接口暂不可用"
    if not key_exists:
        return rows, "尚未配置港股行情 Key"
    import ashare
    return rows,' · '.join(part for part in ('TickFlow 港股行情 · 港元',ashare.closing_notice(rows,'hk',local)) if part)


def history(root, code, period="day"):
    if code not in watchlist(root):
        return [], "股票不在港股自选中"
    if period not in DETAIL_PERIODS:
        return [], "不支持的 K 线周期"
    import invest_managed_quotes
    shared=invest_managed_quotes.client_for(root,'hk')
    if shared is not None:return shared.history(code,period)
    root = Path(root)
    api_period = DETAIL_PERIODS[period][1]
    suffix = "" if period == "day" else "-" + api_period
    path = root / (BAR_PREFIX + code.replace(".", "-") + suffix + ".json")
    cache = _read(path)
    bars = cache.get("bars", [])
    if not isinstance(bars, list):
        bars = []
    due = (root / KEY_NAME).is_file() and (not bars or
           (market_window() and time.time() - cache.get("fetched_at", 0) >= 1800))
    if due:
        with LOCK:
            if time.time() - LAST_ATTEMPT.get(str(path), 0) < 60:
                due = False
            else:
                LAST_ATTEMPT[str(path)] = time.time()
    if due:
        try:
            with _client(root) as client:
                data = client.klines.get(code, period=api_period, count=36)
            required = ("timestamp", "open", "high", "low", "close")
            if not isinstance(data, dict) or not all(isinstance(data.get(k), list) for k in required):
                raise ValueError("K 线格式无效")
            count = min(len(data[k]) for k in required)
            fresh = []
            for i in range(count):
                bar = {"t": datetime.fromtimestamp(int(data["timestamp"][i]) / 1000,
                                                   ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d"),
                       "o": _number(data["open"][i]), "h": _number(data["high"][i]),
                       "l": _number(data["low"][i]), "c": _number(data["close"][i])}
                if 0 < bar["l"] <= min(bar["o"], bar["c"]) <= max(bar["o"], bar["c"]) <= bar["h"]:
                    fresh.append(bar)
            if fresh:
                bars = fresh
                _save(path, {"fetched_at": time.time(), "bars": bars})
        except Exception:
            return bars, "K 线更新失败，显示上次数据" if bars else "K 线暂不可用"
    return bars, "TickFlow " + DETAIL_PERIODS[period][0] + " · 港元"


def render_list(root, style, layout, top, tabs, prepared=None, page=1):
    import ashare
    rows, note = prepared if prepared is not None else snapshot(root)
    account = positions(root)
    by_code = {row["code"]: row for row in rows}
    symbols = watchlist(root)
    pages = max(1, (len(symbols) + 3) // 4)
    page = max(1, min(pages, page))
    visible = symbols[(page - 1) * 4:page * 4]
    listing = '<section class="invest-holdings live-watch"><h3>我的自选 · ' + str(len(symbols)) + ' 只' + tabs + '</h3>'
    listing += '<table class="holding-table"><colgroup><col width="23%"><col width="17%"><col width="21%"><col width="24%"><col width="15%"></colgroup><thead><tr><th>股票 / 数量</th><th>现价 / 成本</th><th>持仓市值</th><th>持仓盈亏 / 收益率</th><th>操作</th></tr></thead><tbody>'
    for code in visible:
        row = by_code.get(code)
        holding = account['holdings'].get(code)
        own = ashare.position_metrics(holding, row)
        if row:
            listing += ('<tr><td><b>' + escape(row["name"]) + '</b><small>' + code + ' · '
                        + (str(holding['shares']) + ' 股' if holding else '未持有') + '</small></td>'
                        + '<td>' + ashare.price_text(row['price'],code,'hk') + '<small>成本 ' + (ashare.price_text(holding['cost'],code,'hk',cost=True) if holding else '—') + '</small></td>'
                        + '<td class="holding-value">' + (ashare.money(own['value']) if own else '—') + '</td>'
                        + '<td>' + (f'{own["pnl"]:+,.2f}' if own else '—') + '<small>'
                        + (ashare.percent(own["return_pct"]) if own else '—') + '</small></td>'
                        + '<td><a href="?mode=invest&amp;item=hkstock:' + code + '">K线 →</a></td></tr>')
        else:
            listing += ('<tr><td><b>' + escape(FALLBACK_NAMES.get(code, code)) + '</b><small>' + code + ' · '
                        + (str(holding['shares']) + ' 股' if holding else '未持有') + '</small></td>'
                        + '<td>—<small>成本 ' + (ashare.price_text(holding['cost'],code,'hk',cost=True) if holding else '—') + '</small></td>'
                        + '<td class="holding-value">—</td><td>—<small>—</small></td>'
                        + '<td><a href="?mode=invest&amp;item=hkstock:' + code + '">详情 →</a></td></tr>')
    listing += '</tbody></table></section>'
    stamp = max((row["time"] for row in rows), default="")
    footer = ('<footer class="invest-bottom"><div class="invest-note">'
              + escape(note+' · '+ashare.quote_time(rows))
              + '<br>' + ('手动持仓 · 按最近报价估算 · 港元' if account['holdings'] else '暂无港股持仓与资产数据') + '</div>')
    footer += '<div class="invest-buttons">第 ' + str(page) + ' / ' + str(pages) + ' 页'
    footer += ('<a href="?mode=invest&amp;item=hk&amp;page=' + str(page - 1) + '">上一页</a>' if page > 1 else '<span>上一页</span>')
    footer += ('<a href="?mode=invest&amp;item=hk&amp;page=' + str(page + 1) + '">下一页</a>' if page < pages else '<span>下一页</span>')
    footer += '</div></footer>'
    return style + layout + top + listing + footer


def render_detail(root, item):
    import ashare
    parts = item.split(":")
    code = parts[1] if len(parts) > 1 else ""
    period = parts[2] if len(parts) > 2 else "day"
    if code not in watchlist(root) or period not in DETAIL_PERIODS:
        return '<p>找不到这只港股。</p><a href="?mode=invest&amp;item=hk">返回港股</a>'
    rows, note = snapshot(root)
    row = next((r for r in rows if r["code"] == code), None)
    bars, history_note = history(root, code, period)
    account = positions(root)
    holding = account["holdings"].get(code)
    own = ashare.position_metrics(holding, row)
    totals = ashare.portfolio_metrics(account, rows)
    name = escape(row["name"] if row else FALLBACK_NAMES.get(code, code))
    style = ('<style>.quote-overview{display:table;width:100%;table-layout:fixed;margin:5px 0 8px}.quote-primary,.quote-metrics{display:table-cell;vertical-align:middle}.quote-primary{width:43%;padding-right:10px}.quote-primary strong{display:block;font-size:37px;line-height:1.15}.quote-primary em{display:block;font-style:normal;font-size:19px;font-weight:bold;margin-top:4px;white-space:nowrap}.quote-metrics{width:57%}.quote-metrics table{width:100%;border-collapse:collapse;table-layout:fixed}.quote-metrics td{padding:3px 0 3px 7px;font-size:15px;white-space:nowrap}.quote-metrics span{color:#555;margin-right:5px}.quote-time{font-size:12px;color:#444;margin:0 0 6px}'
             '.period-tabs{margin:10px 0 0;font-size:0}.period-tabs a,.period-tabs span{display:inline-block;width:20%;font-size:14px;text-align:center;padding:7px 0;border:1px solid #aaa;color:#111;text-decoration:none}.period-tabs .selected{background:#111;color:#fff;font-weight:bold}.period-tabs .unavailable{color:#888}'
             '.position-stats{width:100%;table-layout:fixed;border-collapse:collapse;margin-top:6px}.position-stats td{width:50%;padding:5px 12px;border-bottom:1px solid #aaa;vertical-align:top}.position-stats td:first-child{padding-left:0;border-right:1px solid #aaa}.position-stats td:last-child{padding-left:20px}.position-stats small{display:block;font-size:12px;color:#444;margin-bottom:2px}.position-stats b{display:block;font-size:21px;line-height:1.2}.price-chart-empty{height:270px;padding-top:110px;text-align:center;font-size:19px}'
             '.invest-bottom{display:table;width:100%;table-layout:fixed;border-top:0;padding-top:8px;margin-top:10px}.invest-note{display:table-cell;width:55%;vertical-align:bottom;font-size:12px;color:#444;line-height:1.4}.invest-buttons{display:table-cell;width:45%;text-align:right;vertical-align:bottom}.invest-buttons a{display:inline-block;border:1px solid #555;padding:7px 9px;font-size:15px;color:#111;text-decoration:none}'
             '@media(max-width:650px) and (max-height:900px){.price-chart{height:218px!important}.price-chart-empty{height:218px;padding-top:78px}.period-tabs{margin-top:6px}.period-tabs a,.period-tabs span{padding:5px 0}.position-stats td{padding-top:3px;padding-bottom:3px}.position-stats b{font-size:18px}.position-stats small{font-size:11px}.quote-overview{margin-bottom:4px}.quote-time{margin-bottom:3px}.invest-bottom{margin-top:5px;padding-top:5px}}'
             '@media(min-width:700px) and (min-height:900px){.quote-primary strong{font-size:48px}.quote-primary em{font-size:24px}.quote-metrics td{font-size:19px;padding-top:6px;padding-bottom:6px}.quote-time{font-size:16px}.period-tabs a,.period-tabs span{font-size:18px;padding:9px 0}.price-chart{height:365px!important}.price-chart-empty{height:365px;padding-top:150px}.position-stats small{font-size:16px}.position-stats b{font-size:27px}.position-stats td{padding-top:8px;padding-bottom:8px}.invest-note{font-size:15px}.invest-buttons a{font-size:18px}}'
             '@media(max-width:480px){.quote-primary strong{font-size:30px}.quote-primary em{font-size:16px}.quote-metrics td{font-size:12px;padding-left:3px}.quote-metrics span{margin-right:2px}}</style>')
    out = style + '<section style="padding-top:12px"><h2>' + name + ' · ' + code + '</h2>'
    if row:
        change = (row["price"] / row["previous"] - 1) * 100
        amount = row["price"] - row["previous"]
        def quote_price(key):
            try:
                return ashare.price_text(row[key],code,'hk')
            except (KeyError, TypeError, ValueError):
                return '—'
        def metric(label, value):
            return '<td><span>' + label + '</span><b>' + escape(value) + '</b></td>'
        out += ('<div class="quote-overview"><div class="quote-primary"><strong>'
                + ashare.price_text(row['price'],code,'hk') + '</strong><em>' + f'{ashare.price_text(amount,code,"hk",signed=True)}　{change:+.2f}%'
                + '</em></div><div class="quote-metrics"><table><tbody><tr>'
                + metric('高', quote_price('high')) + metric('开', quote_price('open'))
                + '</tr><tr>' + metric('低', quote_price('low')) + metric('昨收', quote_price('previous'))
                + '</tr><tr>' + metric('量', ashare.compact_number(row.get('volume'), '股'))
                + metric('额', ashare.compact_number(row.get('amount'), '港元'))
                + '</tr></tbody></table></div></div>')
        out += '<p class="quote-time">最近报价：' + escape(row["time"][:16]) + ' · TickFlow 行情 · 单位：港元</p>'
    else:
        out += '<p>当前暂无港股报价</p>'
    def period_button(key, label):
        if key not in DETAIL_PERIODS:
            return '<span class="unavailable" title="当前港股接口未接入此周期">' + label + '</span>'
        return '<a class="' + ('selected' if key == period else '') + '" href="?mode=invest&amp;item=hkstock:' + code + ':' + key + '">' + label + '</a>'
    out += '<nav class="period-tabs">' + ''.join(period_button(key, label) for key, (label, _) in ashare.DISPLAY_PERIODS.items()) + '</nav>'
    out += ashare.classic_chart(bars, DETAIL_PERIODS[period][0],lambda value:ashare.price_text(value,code,'hk'))
    if bars:
        chart_note = '历史区间，与上方报价不同期' if row and bars[-1]['t'][:10] < row['time'][:10] else 'K 线区间以图中日期为准'
        out += '<p class="muted">' + DETAIL_PERIODS[period][0] + ' · ' + escape(bars[-12]['t'][:10] if len(bars) >= 12 else bars[0]['t'][:10]) + ' 至 ' + escape(bars[-1]['t'][:10]) + ' · ' + chart_note + '</p>'
    else:
        out += '<p class="muted">' + escape(history_note) + '</p>'
    def stat(label, value):
        return '<td><small>' + label + '</small><b>' + escape(str(value)) + '</b></td>'
    out += ('<table class="position-stats"><tbody><tr>'
            + stat('持仓盈亏', f'{own["pnl"]:+,.2f} 港元' if own else '—')
            + stat('持仓收益率', ashare.percent(own["return_pct"]) if own else '—')
            + '</tr><tr>' + stat('持仓数量', str(holding['shares']) + ' 股' if holding else '0 股')
            + stat('成本价', ashare.price_text(holding['cost'],code,'hk',cost=True) if holding else '—')
            + '</tr><tr>' + stat('持仓市值', ashare.money(own['value']) + ' 港元' if own else '—')
            + stat('占总资产', f'{own["value"] / totals["total"] * 100:.2f}%' if own and account.get('cash_confirmed',True) and totals['complete'] and totals['total'] else '—')
            + '</tr></tbody></table></section>')
    return out + '<footer class="invest-bottom"><div class="invest-note">' + escape(note or history_note) + '<br>' + ('手动持仓 · 按最近报价估算' if holding else '仅自选观察 · 无持仓与成本') + '</div><div class="invest-buttons"><a href="?mode=invest&amp;item=hk">返回港股自选</a></div></footer>'
