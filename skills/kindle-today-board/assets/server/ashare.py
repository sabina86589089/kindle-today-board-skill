"""A-share watchlist. Quotes and personal positions are deliberately separate."""

import json
import os
import re
import time
import math
import tempfile
from datetime import datetime, time as clock_time
from threading import Lock
from html import escape
from pathlib import Path
from urllib.request import urlopen
from zoneinfo import ZoneInfo

CONFIG_NAME = "ashare.json"
CACHE_NAME = "ashare-cache.json"
POSITIONS_NAME = "ashare-positions.json"
CODE = re.compile(r"^[0-9]{6}$")
API = "https://api.mairuiapi.com/hsstock/real/time/{code}/{licence}"
FUND_API = "https://api.mairuiapi.com/fd/real/time/{code}/{licence}"
HISTORY_API = "https://api.mairuiapi.com/hsstock/history/{code}/{period}/n/{licence}?lt=36"
CALENDAR_API = "https://api.mairuiapi.com/tcalendar/list/{year}/{licence}"
PERIODS = {"5": "5 分", "15": "15 分", "30": "30 分", "60": "60 分",
           "d": "日 K", "w": "周 K", "m": "月 K", "y": "年 K"}
DISPLAY_PERIODS = {"line": ("分时", None), "1m": ("1分", None),
                   "5m": ("5分", "5"), "15m": ("15分", "15"),
                   "30m": ("30分", "30"), "60m": ("60分", "60"),
                   "day": ("日K", "d"), "week": ("周K", "w"),
                   "month": ("月K", "m"), "year": ("年K", "y")}
KNOWN_NAMES = {"000001": "平安银行", "002371": "北方华创", "603986": "兆易创新",
               "002230": "科大讯飞", "601138": "工业富联"}
ATTEMPTS = {}
ATTEMPT_LOCK = Lock()


def market_window(now=None):
    """Only poll A-share data on weekdays from 09:00 until 15:00 Beijing time."""
    zone = ZoneInfo("Asia/Shanghai")
    local = datetime.now(zone) if now is None else now.astimezone(zone)
    return local.weekday() < 5 and clock_time(9) <= local.time() < clock_time(15)


def quote_interval(code_count):
    """Leave room in the free daily quota even with eight watched stocks."""
    return max(300, 60 * code_count)


def exchange_open(root, licence, now=None, opener=urlopen):
    """Use the exchange calendar for weekdays; never query it outside the time window."""
    zone = ZoneInfo("Asia/Shanghai")
    local = datetime.now(zone) if now is None else now.astimezone(zone)
    if not market_window(local):
        return False
    year = local.year
    path = Path(root) / f"ashare-calendar-{year}.json"
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
        days = cache["days"]
        if not isinstance(days, list) or not all(isinstance(day, str) and re.fullmatch(r"\d{8}", day) for day in days):
            days = []
        age = time.time() - float(cache["fetched_at"])
    except (OSError, ValueError, KeyError, TypeError):
        days, age = [], float("inf")
    if not days or age > 30 * 86400:
        attempt_key = "calendar:" + str(path)
        with ATTEMPT_LOCK:
            if time.time() - ATTEMPTS.get(attempt_key, 0) < 3600:
                return local.strftime("%Y%m%d") in days
            ATTEMPTS[attempt_key] = time.time()
        try:
            with opener(CALENDAR_API.format(year=year, licence=licence), timeout=6) as response:
                fresh = json.load(response)
            if isinstance(fresh, list) and fresh and all(isinstance(day, str) and re.fullmatch(r"\d{8}", day) for day in fresh):
                days = fresh
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps({"fetched_at": time.time(), "days": days}), encoding="utf-8")
                os.replace(temp, path)
        except (OSError, ValueError, TypeError):
            pass
    return local.strftime("%Y%m%d") in days


def read(root):
    path = Path(root) / CONFIG_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    codes = data.get("codes", ["000001"])
    if not isinstance(codes, list):
        codes = ["000001"]
    import invest_ledger
    held=(invest_ledger.state(root,'a') or {}).get('holdings',{})
    codes=list(dict.fromkeys([c for c in codes if isinstance(c,str) and CODE.fullmatch(c)]+list(held)))
    return {"licence": str(data.get("licence", "")), "codes": codes}


def save(root, licence, codes):
    licence = licence.strip()
    if not licence:
        licence = read(root)["licence"]
    if licence and not re.fullmatch(r"[A-Za-z0-9-]{10,100}", licence):
        raise ValueError("请填写有效的麦蕊 Licence")
    parsed = list(dict.fromkeys(re.findall(r"\b\d{6}\b", codes)))
    if not parsed or len(parsed) > 8:
        raise ValueError("请填写 1–8 个六位股票代码")
    # Refuse malformed fragments rather than silently dropping them.
    if re.sub(r"\b\d{6}\b|[\s,，、;；]+", "", codes):
        raise ValueError("股票代码请用逗号分隔，每项为六位数字")
    removed = set(positions(root)['holdings']) - set(parsed)
    if removed:
        raise ValueError('这些股票仍有持仓，请先处理持仓再移出自选：' + '、'.join(sorted(removed)))
    path = Path(root) / CONFIG_NAME
    fd, temp = tempfile.mkstemp(prefix=".ashare-settings-", dir=Path(root))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump({"licence": licence, "codes": parsed}, file, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temp, 0o600)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def positions(root):
    import invest_ledger
    book = invest_ledger.projection(root, 'a')
    if book is not None:
        return book
    try:
        data = json.loads((Path(root) / POSITIONS_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    result = {}
    for code, value in data.get("holdings", {}).items():
        try:
            shares, cost = int(value["shares"]), float(value["cost"])
            if CODE.fullmatch(code) and shares > 0 and math.isfinite(cost) and cost > 0:
                cost_date = str(value.get("cost_date", ""))
                result[code] = {"shares": shares, "cost": cost,
                                "demo": value.get("demo") is True,
                                "cost_date": cost_date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cost_date) else ""}
        except (TypeError, ValueError, KeyError):
            pass
    try:
        cash = float(data.get("cash", 0))
        if not math.isfinite(cash) or cash < 0: cash = 0
    except (TypeError, ValueError):
        cash = 0
    return {"cash": cash, "holdings": result}


def save_position(root, code="", shares="", cost="", cash="", action="save"):
    import invest_ledger
    with invest_ledger.account_guard(root):
        if invest_ledger.state(root, 'a') is not None:
            raise ValueError('已启用交易记账，请使用记录交易或资金变动，不能直接覆盖持仓')
        return _save_position(root,code,shares,cost,cash,action)


def _save_position(root, code="", shares="", cost="", cash="", action="save"):
    current = positions(root)
    if action == "cash":
        try: amount = float(cash)
        except (TypeError, ValueError): raise ValueError("现金金额无效")
        if not math.isfinite(amount) or not 0 <= amount <= 1e12:
            raise ValueError("现金金额无效")
        current["cash"] = round(amount, 2)
    else:
        if not CODE.fullmatch(code or "") or code not in read(root)["codes"]:
            raise ValueError("请先把股票代码加入自选")
        if action == "delete":
            current["holdings"].pop(code, None)
        elif action == "save":
            try: quantity, price = int(shares), float(cost)
            except (TypeError, ValueError): raise ValueError("股数或成本价无效")
            if str(quantity) != str(shares).strip() or not 0 < quantity <= 100000000:
                raise ValueError("股数须为正整数")
            if not math.isfinite(price) or not 0 < price <= 1e8:
                raise ValueError("每股成本价须大于零")
            current["holdings"][code] = {"shares": quantity, "cost": round(price, 4),
                                         "demo": False, "cost_date": ""}
        else:
            raise ValueError("操作无效")
    root = Path(root)
    fd, temp = tempfile.mkstemp(prefix=".ashare-positions-", dir=root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(current, file, ensure_ascii=False)
            file.flush(); os.fsync(file.fileno())
        os.chmod(temp, 0o600)
        os.replace(temp, root / POSITIONS_NAME)
    finally:
        if os.path.exists(temp): os.unlink(temp)
    return current


def position_metrics(position, quote):
    if not position or not quote:
        return None
    shares, cost = position["shares"], position["cost"]
    value = shares * quote["price"]
    basis = position.get('basis', shares * cost)
    pnl = value - basis
    return {"value": value, "basis": basis, "pnl": pnl,
            "return_pct": pnl / basis * 100 if basis else None}


def portfolio_metrics(holdings, quotes):
    by_code = {row["code"]: row for row in quotes}
    items = {code: position_metrics(pos, by_code.get(code)) for code, pos in holdings["holdings"].items()}
    complete = all(value is not None for value in items.values())
    if not complete or (not items and not holdings['cash'] and not holdings.get('ledger')):
        return {"complete": False, "missing": [code for code, value in items.items() if value is None]}
    value = sum(item["value"] for item in items.values())
    basis = sum(item["basis"] for item in items.values())
    pnl = sum(item["pnl"] for item in items.values())
    return {"complete": True, "value": value, "basis": basis, "pnl": pnl,
            "return_pct": pnl / basis * 100 if basis else None,
            "total": value + holdings["cash"]}


def money(value):
    from decimal import Decimal, ROUND_HALF_UP
    return format(Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP), ',.2f')


def percent(value):
    return f'{value:+.2f}%' if value is not None else '—'

def price_text(value,code='',market='a',cost=False,signed=False):
    """Price units retain ticks; account money still uses cents via money()."""
    from decimal import Decimal,ROUND_HALF_UP,InvalidOperation
    try:number=Decimal(str(value))
    except (InvalidOperation,TypeError,ValueError):return '—'
    if not number.is_finite():return '—'
    minimum=3 if is_fund(code) or (market=='hk' and abs(number)<10) else 2
    digits=max(minimum,min(4,max(0,-number.normalize().as_tuple().exponent))) if cost or market=='hk' else minimum
    result=format(number.quantize(Decimal(1).scaleb(-digits),rounding=ROUND_HALF_UP),',.'+str(digits)+'f')
    return ('+' if signed and number>=0 else '')+result


def positions_page(root, action, csrf, message="", cash_estimate=None):
    import invest_ledger, ledger_ui
    if invest_ledger.state(root, 'a') is not None:
        return ledger_ui.page(root, 'a', csrf, message)
    import positions_ui
    config = read(root)
    account = positions(root)
    return positions_ui.page(market='a', action=action, csrf=csrf,
                             holdings=account['holdings'], symbols=config['codes'],
                             cash=account['cash'], money=money, message=message,
                             cash_estimate=cash_estimate)


def fetch_history(code, period, licence, opener=urlopen):
    if not CODE.fullmatch(code) or period not in PERIODS:
        raise ValueError("股票代码或周期无效")
    if not re.fullmatch(r"[A-Za-z0-9-]{10,100}", licence):
        raise ValueError("Licence 无效")
    url = HISTORY_API.format(code=code, period=period, licence=licence)
    with opener(url, timeout=6) as response:
        data = json.load(response)
    if not isinstance(data, list):
        raise ValueError("K 线接口未返回列表")
    bars = []
    for bar in data[-36:]:
        try:
            record = {key: float(bar[key]) for key in ("o", "h", "l", "c")}
            record["t"] = str(bar["t"])[:19]
            if record["l"] <= 0 or record["h"] < record["l"] or not record["t"]:
                continue
            bars.append(record)
        except (KeyError, TypeError, ValueError):
            continue
    return bars


def history(root, code, period):
    settings = read(root)
    import invest_managed_quotes
    shared=invest_managed_quotes.client_for(root,'a')
    if shared is not None:
        if code not in settings['codes']:return [],'股票不在自选列表中'
        return shared.history(code,period)
    if code not in settings["codes"] or period not in PERIODS:
        return [], "股票或周期不在自选列表中"
    path = Path(root) / ("ashare-bars-" + code + "-" + period + ".json")
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    if not settings["licence"]:
        return cache.get("bars", []), "未配置 Licence，走势不会更新"
    if not exchange_open(root, settings["licence"]):
        return cache.get("bars", []), "非交易时段或休市，走势暂停更新"
    if time.time() - cache.get("fetched_at", 0) < 1800:
        return cache.get("bars", []), ""
    with ATTEMPT_LOCK:
        attempt_key = "history:" + code + ":" + period
        if time.time() - ATTEMPTS.get(attempt_key, 0) < 1800:
            return cache.get("bars", []), "走势暂不可用"
        ATTEMPTS[attempt_key] = time.time()
    try:
        bars = fetch_history(code, period, settings["licence"])
        if bars:
            path.write_text(json.dumps({"fetched_at": time.time(), "bars": bars}), encoding="utf-8")
            return bars, ""
        return cache.get("bars", []), "接口暂无走势数据"
    except (OSError, ValueError, KeyError, TypeError):
        return cache.get("bars", []), "走势更新失败，显示上次数据" if cache.get("bars") else "走势暂不可用"


def candle_svg(bars):
    if not bars:
        return '<p class="watch-empty">暂无真实 K 线数据</p>'
    minimum = min(b["l"] for b in bars)
    maximum = max(b["h"] for b in bars)
    spread = max(maximum - minimum, 0.01)
    def y(price): return 174 - (price - minimum) / spread * 150
    width = min(700, max(400, len(bars) * 20))
    step = width / len(bars)
    marks = []
    for index, bar in enumerate(bars):
        x = 26 + (700 - width) / 2 + (index + .5) * step
        top, bottom = y(max(bar["o"], bar["c"])), y(min(bar["o"], bar["c"]))
        marks.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{y(bar["h"]):.1f}" y2="{y(bar["l"]):.1f}" stroke="#111"/>')
        body_width = min(step * .56, 28)
        marks.append(f'<rect x="{x-body_width/2:.1f}" y="{top:.1f}" width="{body_width:.1f}" height="{max(bottom-top, 1.5):.1f}" fill="{"#111" if bar["c"] < bar["o"] else "white"}" stroke="#111"/>')
    return ('<svg class="watch-chart" viewBox="0 0 752 205" preserveAspectRatio="xMidYMid meet" role="img" aria-label="真实 K 线图">'
            + ''.join(marks) + f'<text x="4" y="15" font-size="13">{maximum:.2f}</text><text x="4" y="197" font-size="13">{minimum:.2f}</text></svg>')


def classic_chart(bars, label, price_formatter=None):
    """The original detail chart geometry, filled only with provider bars."""
    if not bars:
        return '<div class="price-chart-empty">当前周期暂无真实 K 线数据</div>'
    shown = bars[-12:]
    low = min(bar["l"] for bar in shown) - .05
    high = max(bar["h"] for bar in shown) + .05
    def y(price): return 166 - (price - low) / (high - low) * 150
    svg = '<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="' + escape(label) + '走势图" viewBox="0 0 520 190" class="price-chart" preserveAspectRatio="xMidYMid meet" style="display:block;width:100%;height:270px">'
    for value in (high, (high + low) / 2, low):
        yy = y(value)
        tick=price_formatter(value) if price_formatter else f'{value:.2f}'
        svg += f'<line x1="48" y1="{yy:.1f}" x2="478" y2="{yy:.1f}" stroke="#aaa"/><text x="0" y="{yy+4:.1f}" font-size="12">{escape(tick)}</text>'
    step = 400 / max(1, len(shown) - 1)
    for index, bar in enumerate(shown):
        x = 64 + index * step
        top = min(y(bar["o"]), y(bar["c"]))
        body_height = max(2, abs(y(bar["o"]) - y(bar["c"])))
        body_width = min(16, step * .58)
        fill = 'white' if bar["c"] >= bar["o"] else 'black'
        svg += f'<line x1="{x:.1f}" y1="{y(bar["h"]):.1f}" x2="{x:.1f}" y2="{y(bar["l"]):.1f}" stroke="black"/><rect x="{x-body_width/2:.1f}" y="{top:.1f}" width="{body_width:.1f}" height="{body_height:.1f}" fill="{fill}" stroke="black"/>'
    return svg + '<text x="48" y="180" font-size="12">' + escape(shown[0]["t"][5:10]) + '</text><text x="430" y="180" font-size="12">' + escape(shown[-1]["t"][5:10]) + '</text></svg>'


def compact_number(value, unit):
    """Show large trade totals in a narrow e-ink market overview."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if number >= 100000000:
        return f"{number / 100000000:.2f} 亿{unit}"
    if number >= 10000:
        return f"{number / 10000:.2f} 万{unit}"
    return f"{number:,.0f} {unit}"


def is_fund(code):
    return str(code).startswith(('15','16','50','51','52','56','58'))

def stock_names(root,licence,opener=urlopen):
    """Official stock catalogue; independent of price updates and market hours."""
    path=Path(root)/'ashare-names.json'
    try:data=json.loads(path.read_text())
    except (OSError,ValueError):data={}
    names=data.get('names',{}) if isinstance(data,dict) else {}
    if not isinstance(names,dict):names={}
    stamp=time.time()
    if names and stamp-data.get('fetched_at',0)<86400:return names
    if not licence:return names
    key=(str(Path(root).resolve()),'stock-names')
    with ATTEMPT_LOCK:
        if stamp-ATTEMPTS.get(key,0)<300:return names
        ATTEMPTS[key]=stamp
    try:
        with opener('https://api.mairuiapi.com/hslt/list/'+licence,timeout=5) as response:rows=json.load(response)
        if not isinstance(rows,list):return names
        fresh={}
        for row in rows:
            if not isinstance(row,dict):continue
            code=re.sub(r'^(?:sh|sz|bj)','',str(row.get('dm','')).split('.')[0],flags=re.I)
            name=str(row.get('mc','')).strip()
            if CODE.fullmatch(code) and name and name!=code:fresh[code]=name[:40]
        if fresh:
            import hkstock
            hkstock._private_save(root,path.name,{'names':fresh,'fetched_at':stamp})
            return fresh
    except (OSError,ValueError,TypeError):pass
    return names

def cached_stock_names(root):
    names=dict(KNOWN_NAMES)
    for filename in ('ashare-names.json','fund-names.json'):
        try:data=json.loads((Path(root)/filename).read_text())
        except (OSError,ValueError):continue
        if isinstance(data,dict) and isinstance(data.get('names'),dict):
            names.update({c:str(n)[:40] for c,n in data['names'].items() if CODE.fullmatch(c) and n and n!=c})
    try:metadata=json.loads((Path(root)/'stock-names.json').read_text())
    except (OSError,ValueError):metadata={}
    if isinstance(metadata,dict):
        for key,item in metadata.items():
            code=key[2:] if key.startswith('a:') else ''
            if CODE.fullmatch(code) and isinstance(item,dict) and item.get('name') and item['name']!=code:names[code]=str(item['name'])[:40]
    return names

def fund_names(root,licence,opener=urlopen):
    """Official listed-fund catalogue, shared between lookups in this account."""
    path=Path(root)/'fund-names.json'
    try:data=json.loads(path.read_text())
    except (OSError,ValueError):data={}
    names=data.get('names',{}) if isinstance(data,dict) else {}
    if not isinstance(names,dict):names={}
    stamp=time.time()
    if names and stamp-data.get('fetched_at',0)<86400:return names
    key=(str(Path(root).resolve()),'fund-names')
    with ATTEMPT_LOCK:
        if stamp-ATTEMPTS.get(key,0)<300:return names
        ATTEMPTS[key]=stamp
    if not licence:return names
    try:
        with opener('https://api.mairuiapi.com/fd/list/all/'+licence,timeout=5) as response:rows=json.load(response)
        if not isinstance(rows,list):return names
        fresh={str(row.get('dm','')).split('.')[0]:str(row.get('mc',''))[:40] for row in rows if isinstance(row,dict) and CODE.fullmatch(str(row.get('dm','')).split('.')[0]) and row.get('mc')}
        if fresh:
            import hkstock
            hkstock._private_save(root,path.name,{'names':fresh,'fetched_at':stamp})
            return fresh
    except (OSError,ValueError,TypeError):pass
    return names

def fetch(code, licence, opener=urlopen):
    if not CODE.fullmatch(code):
        raise ValueError("股票代码无效")
    if not re.fullmatch(r"[A-Za-z0-9-]{10,100}", licence):
        raise ValueError("Licence 无效")
    api=FUND_API if is_fund(code) else API
    with opener(api.format(code=code, licence=licence), timeout=5) as response:
        data = json.load(response)
    if isinstance(data, list):
        data = data[0] if len(data) == 1 else None
    if not isinstance(data, dict) or data.get("p") is None or not data.get("t"):
        raise ValueError("行情接口未返回价格和时间")
    price = float(data["p"])
    previous = float(data["yc"])
    if price <= 0 or previous <= 0:
        raise ValueError("行情价格无效")
    return {"code": code, "name": str(data.get("n") or KNOWN_NAMES.get(code) or code)[:24],
            "price": price, "previous": previous, "time": str(data["t"])[:19],
            "open": data.get("o"), "high": data.get("h"), "low": data.get("l"),
            "volume_shares": data.get("pv"), "turnover_amount": data.get("cje")}


def _cache(root):
    try:
        value = json.loads((Path(root) / CACHE_NAME).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def snapshot(root, force=False):
    rows,warning=_snapshot_quotes(root,force)
    names=cached_stock_names(root)
    settings=read(root)
    import invest_managed_quotes
    if settings['licence'] and invest_managed_quotes.client_for(root,'a') is None:
        # Always consult the daily cache so renamed securities can refresh too.
        if any(not is_fund(c) for c in settings['codes']):names.update(stock_names(root,settings['licence']))
        if any(is_fund(c) for c in settings['codes']):names.update(fund_names(root,settings['licence']))
    resolved=[dict(row,name=names.get(row['code'],row.get('name') or row['code'])) for row in rows]
    notice=closing_notice(resolved,'a')
    return resolved,' · '.join(part for part in (warning,notice) if part)

def _snapshot_quotes(root, force=False):
    import invest_managed_quotes
    shared=invest_managed_quotes.client_for(root,'a')
    if shared is not None:return shared.snapshot(read(root)['codes'])
    settings = read(root)
    cached = _cache(root)
    if not settings["licence"]:
        return [cached[c] for c in settings["codes"] if c in cached], "未配置免费 Licence，行情不会自动更新"
    off_hours=not exchange_open(root, settings["licence"])
    local=datetime.now(ZoneInfo('Asia/Shanghai'))
    close_day=None
    if local.weekday()<5 and local.time()>=clock_time(15,1) and exchange_open(root,settings['licence'],now=local.replace(hour=10,minute=0,second=0)):
        close_day=local.strftime('%Y-%m-%d')
    pending_close=bool(close_day and any(cached.get(c,{}).get('close_refreshed_day')!=close_day for c in settings['codes']))
    if off_hours and all(c in cached for c in settings["codes"]) and not pending_close:
        return [cached[c] for c in settings["codes"] if c in cached], "非交易时段或休市，行情暂停更新"
    now = time.time()
    interval = quote_interval(len(settings["codes"]))
    if not force and not pending_close and all(c in cached and now - cached[c].get("fetched_at", 0) < interval for c in settings["codes"]):
        return [cached[c] for c in settings["codes"]], ""
    errors = []
    updated = False
    for code in settings["codes"]:
        closing=bool(close_day and cached.get(code,{}).get('close_refreshed_day')!=close_day)
        if off_hours and code in cached and not closing:continue
        if not closing and not force and code in cached and now - cached[code].get("fetched_at", 0) < interval:
            continue
        with ATTEMPT_LOCK:
            attempt_key = (str(Path(root).resolve()),code,'close',close_day) if closing else (str(Path(root).resolve()), code)
            if not force and now - ATTEMPTS.get(attempt_key, 0) < interval:
                continue
            ATTEMPTS[attempt_key] = now
        try:
            quote = dict(fetch(code, settings["licence"]))
            if is_fund(code) and quote.get("name")==code:quote["name"]=fund_names(root,settings["licence"]).get(code,code)
            quote["fetched_at"] = now
            if closing:quote['close_refreshed_day']=close_day
            cached[code] = quote
            updated = True
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            errors.append(code)
    if updated:
        path = Path(root) / CACHE_NAME
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(cached, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, path)
    rows = [cached[c] for c in settings["codes"] if c in cached]
    return rows, ("部分行情获取失败，显示上次数据：" + "、".join(errors)) if errors else ("非交易时段，显示最近报价" if off_hours else "")

def quote_time(rows):
    stamps=sorted({str(row['time'])[:19] for row in rows if row.get('time')})
    return '报价时间：'+(stamps[0] if len(stamps)==1 else stamps[0]+' 至 '+stamps[-1] if stamps else '暂无报价')

def closing_notice(rows,market,local=None):
    local=local or datetime.now(ZoneInfo('Asia/Shanghai'))
    ready=clock_time(16,11) if market=='hk' else clock_time(15,1)
    if local.weekday()>=5 or local.time()<ready or not rows:return ''
    boundary=clock_time(16,10) if market=='hk' else clock_time(15)
    for row in rows:
        try:
            reported=datetime.fromisoformat(str(row.get('time','')))
            if reported.tzinfo:reported=reported.astimezone(ZoneInfo('Asia/Shanghai'))
            if reported.date()==local.date() and reported.time().replace(tzinfo=None)>=boundary:continue
        except (TypeError,ValueError):pass
        return '收盘价未确认，保留接口最近报价；已补拉不等于接口已返回最终价'
    return ''


def render(root, item="", page=1):
    if item.startswith("hkstock:"):
        import hkstock
        return hkstock.render_detail(root, item)
    settings = read(root)
    rows, warning = snapshot(root)
    account = positions(root)
    totals = portfolio_metrics(account, rows)
    demo_account = bool(account['holdings']) and all(item['demo'] for item in account['holdings'].values())
    hk_selected = item == "hk"
    style = '<style>.watch-head{margin:12px 0 18px}.watch-head h2{font-size:25px;margin:0 0 5px}.watch-head p{font-size:14px;margin:0}.watch-table{width:100%;border-collapse:collapse;table-layout:fixed}.watch-table th{text-align:left;border-bottom:2px solid #222;font-size:15px;padding:9px 4px}.watch-table td{border-bottom:1px solid #999;padding:17px 4px;font-size:19px}.watch-table small{display:block;font-size:13px;color:#444}.watch-table td:nth-child(n+2),.watch-table th:nth-child(n+2){text-align:right}.watch-table a,.watch-back{color:#111}.watch-note{font-size:13px;line-height:1.5;margin-top:10px;padding-top:5px}.watch-empty{font-size:21px;margin:32px 0}.watch-chart{display:block;width:100%;height:235px;border-top:1px solid #aaa;border-bottom:1px solid #aaa}.watch-periods a{display:inline-block;border:1px solid #888;padding:8px 16px;margin:8px 8px 12px 0;text-decoration:none;color:#111;font-size:16px}.watch-periods .active{background:#222;color:white}.watch-period-label{font-size:14px;margin:6px 0;color:#333}.watch-price{font-size:38px;font-weight:bold;margin:8px 0}.watch-facts{font-size:17px;line-height:1.8}.watch-detail-footer{display:table;width:100%;margin-top:14px;border-top:1px solid #aaa;padding-top:10px}.watch-detail-footer span,.watch-detail-footer a{display:table-cell;vertical-align:middle}.watch-detail-footer span{font-size:13px;color:#444}.watch-detail-footer a{width:140px;text-align:center;border:1px solid #555;color:#111;text-decoration:none;padding:9px;font-size:16px}</style>'
    head = '<div class="watch-head"><h2>A 股自选观察</h2><p>只显示行情；当前没有持仓，不计算资产和盈亏。</p></div>'
    if item in ("source", "source:hk"):
        if item == "source:hk":
            return style + '<h2>港股数据说明</h2><p>行情来源：TickFlow。价格单位为港元，显示接口提供的最近报价时间；自选行情与证券账户无关。</p><p><a href="?mode=invest&amp;item=hk">返回港股自选</a></p>'
        return style + head + '<p>行情来源：麦蕊官方接口。价格以接口返回的交易时间为准，休市时显示最近一个交易时点；每 5 分钟至多请求一次。自选观察与证券账户无关。</p><p><a href="?mode=invest">返回自选</a></p>'
    if item == "portfolio:hk":
        import hkstock
        hk_rows, _ = hkstock.snapshot(root)
        hk_account = hkstock.positions(root)
        hk_totals = portfolio_metrics(hk_account, hk_rows)
        if not hk_account.get('cash_confirmed',True):
            body='现金余额未填写，总资产待确认；已录入的持仓保留。'
        elif hk_totals['complete']:
            body = ('港股总资产 ' + money(hk_totals['total']) + ' 港元；持仓本金 ' + money(hk_totals['basis'])
                    + ' 港元；持仓盈亏 ' + f'{hk_totals["pnl"]:+,.2f}' + ' 港元（' + percent(hk_totals["return_pct"]) + '）。')
        else:
            body = '港股持仓尚未录入，或部分股票暂无报价，暂不计算总资产与盈亏。'
        return style + '<h2>港股资产状态</h2><p>' + body + '</p><p>港元现金：' + (money(hk_account['cash']) if hk_account.get('cash_confirmed',True) else '未填写') + '。按手动录入的持仓和最近报价估算；未连接券商账户。</p><p><a href="?mode=invest&amp;item=hk">返回港股自选</a></p>'
    if item == "portfolio":
        if not account.get('cash_confirmed',True):
            body='<p>现金余额未填写，总资产待确认；已录入的持仓保留。</p>'
        elif not account['holdings']:
            body = '<p>尚未录入持仓；这不是券商账户数据。</p>'
        elif totals['complete']:
            body = '<p>' + ('演示持仓，' if demo_account else '') + '按最近报价估算：A股总资产 ' + money(totals['total']) + ' 元；持仓本金 ' + money(totals['basis']) + ' 元；持仓盈亏 ' + f'{totals["pnl"]:+,.2f}' + ' 元（' + percent(totals["return_pct"]) + '）。</p>'
        else:
            body = '<p>已有 ' + str(len(account['holdings'])) + ' 只手动持仓；部分股票暂无报价，暂不计算资产总额与总盈亏。</p>'
        return style + '<h2>A股资产状态</h2>' + body + '<p>A股可用现金：' + (money(account['cash']) if account.get('cash_confirmed',True) else '未填写') + ' 元。港股持仓与现金另以港元显示，不与 A 股资产相加。</p><p>未连接同花顺或银河证券；请在 Mac 管理页录入和核对。</p><p><a href="?mode=invest">返回投资</a></p>'
    if item.startswith("stock:"):
        parts = item.split(":")
        code = parts[1] if len(parts) > 1 else ""
        requested = parts[2] if len(parts) > 2 else "day"
        period = {"d": "day", "w": "week", "m": "month"}.get(requested, requested)
        if code not in settings["codes"] or period not in DISPLAY_PERIODS:
            return style + '<p>找不到这只自选股票或周期。</p><a href="?mode=invest">返回自选</a>'
        row = next((r for r in rows if r["code"] == code), None)
        holding = account['holdings'].get(code)
        own = position_metrics(holding, row)
        period_label, api_period = DISPLAY_PERIODS[period]
        bars, detail_warning = history(root, code, api_period) if api_period else ([], "当前接口尚未开通这一周期")
        detail_style = '<style>.quote-main{font-size:17px;line-height:1.35}.quote-main b{font-size:25px}.period-tabs{margin:10px 0 0;font-size:0}.period-tabs a,.period-tabs span{display:inline-block;width:20%;font-size:14px;text-align:center;padding:7px 0;border:1px solid #aaa;color:#111;text-decoration:none}.period-tabs .selected{background:#111;color:#fff;font-weight:bold}.period-tabs .unavailable{color:#888}.position-stats{width:100%;table-layout:fixed;border-collapse:collapse;margin-top:6px}.position-stats td{width:50%;padding:5px 12px;border-bottom:1px solid #aaa;vertical-align:top}.position-stats td:first-child{padding-left:0;border-right:1px solid #aaa}.position-stats td:last-child{padding-left:20px}.position-stats small{display:block;font-size:12px;color:#444;margin-bottom:2px}.position-stats b{display:block;font-size:21px;line-height:1.2}.price-chart-empty{height:270px;padding-top:110px;text-align:center;font-size:19px}.invest-bottom{display:table;width:100%;table-layout:fixed;border-top:1px solid #aaa;padding-top:8px;margin-top:10px}.invest-note{display:table-cell;width:55%;vertical-align:bottom;font-size:12px;color:#444;line-height:1.4}.invest-buttons{display:table-cell;width:45%;text-align:right;vertical-align:bottom}.invest-buttons a{display:inline-block;border:1px solid #555;padding:7px 9px;font-size:15px;color:#111;text-decoration:none}@media(max-height:700px){.price-chart{height:210px!important}.price-chart-empty{height:210px;padding-top:80px}.position-stats b{font-size:19px}}@media(max-width:480px){.quote-main{font-size:15px}.quote-main b{font-size:21px}.position-stats b{font-size:18px}.period-tabs a,.period-tabs span{font-size:12px}}</style>'
        detail_style += '<style>.quote-overview{display:table;width:100%;table-layout:fixed;margin:5px 0 8px}.quote-primary,.quote-metrics{display:table-cell;vertical-align:middle}.quote-primary{width:43%;padding-right:10px}.quote-primary strong{display:block;font-size:37px;line-height:1.15}.quote-primary em{display:block;font-style:normal;font-size:19px;font-weight:bold;margin-top:4px;white-space:nowrap}.quote-metrics{width:57%}.quote-metrics table{width:100%;border-collapse:collapse;table-layout:fixed}.quote-metrics td{padding:3px 0 3px 7px;font-size:15px;white-space:nowrap}.quote-metrics span{color:#555;margin-right:5px}.quote-time{font-size:12px;color:#444;margin:0 0 6px}@media(max-width:480px){.quote-primary strong{font-size:30px}.quote-primary em{font-size:16px}.quote-metrics td{font-size:12px;padding-left:3px}.quote-metrics span{margin-right:2px}}</style>'
        detail_style += '<style>.invest-bottom{border-top:0}@media(max-width:650px) and (max-height:900px){.price-chart{height:218px!important}.price-chart-empty{height:218px;padding-top:78px}.period-tabs{margin-top:6px}.period-tabs a,.period-tabs span{padding:5px 0}.position-stats td{padding-top:3px;padding-bottom:3px}.position-stats b{font-size:18px}.position-stats small{font-size:11px}.quote-overview{margin-bottom:4px}.quote-time{margin-bottom:3px}.invest-bottom{margin-top:5px;padding-top:5px}}@media(min-width:700px) and (min-height:900px){.quote-primary strong{font-size:48px}.quote-primary em{font-size:24px}.quote-metrics td{font-size:19px;padding-top:6px;padding-bottom:6px}.quote-time{font-size:16px}.period-tabs a,.period-tabs span{font-size:18px;padding:9px 0}.price-chart{height:365px!important}.price-chart-empty{height:365px;padding-top:150px}.position-stats small{font-size:16px}.position-stats b{font-size:27px}.position-stats td{padding-top:8px;padding-bottom:8px}.invest-note{font-size:15px}.invest-buttons a{font-size:18px}}</style>'
        out = style + detail_style + '<section style="padding-top:12px"><h2>' + escape(row["name"] if row else cached_stock_names(root).get(code, code)) + ' · ' + code + '</h2>'
        if row:
            delta = (row["price"] / row["previous"] - 1) * 100
            amount = row["price"] - row["previous"]
            def quote_price(key):
                try:
                    return price_text(row[key],code)
                except (KeyError, TypeError, ValueError):
                    return '—'
            def metric(label, value):
                return '<td><span>' + label + '</span><b>' + escape(value) + '</b></td>'
            out += ('<div class="quote-overview"><div class="quote-primary"><strong>'
                    + price_text(row['price'],code) + '</strong><em>' + f'{price_text(amount,code,signed=True)}　{delta:+.2f}%'
                    + '</em></div><div class="quote-metrics"><table><tbody><tr>'
                    + metric('高', quote_price('high')) + metric('开', quote_price('open'))
                    + '</tr><tr>' + metric('低', quote_price('low'))
                    + metric('昨收', quote_price('previous')) + '</tr><tr>'
                    + metric('量', compact_number(row.get('volume_shares'), '股'))
                    + metric('额', compact_number(row.get('turnover_amount'), '元'))
                    + '</tr></tbody></table></div></div>')
            out += '<p class="quote-time">最近报价：' + escape(row["time"][:16]) + ' · 麦蕊行情 · 单位：元</p>'
        else:
            out += '<p>当前暂无报价</p>'
        def period_button(key, label, api):
            cached = api and (Path(root) / ('ashare-bars-' + code + '-' + api + '.json')).exists()
            if not api or (not settings['licence'] and not cached):
                return '<span class="unavailable" title="暂无真实行情">' + label + '</span>'
            return '<a class="' + ('selected' if key == period else '') + '" href="?mode=invest&amp;item=stock:' + code + ':' + key + '">' + label + '</a>'
        out += '<nav class="period-tabs">' + ''.join(period_button(key, label, api) for key, (label, api) in DISPLAY_PERIODS.items()) + '</nav>'
        out += classic_chart(bars, period_label,lambda value:price_text(value,code))
        if bars:
            chart_note = '历史区间，与上方报价不同期' if row and bars[-1]["t"][:10] < row["time"][:10] else 'K 线区间以图中日期为准'
            out += '<p class="muted">' + period_label + ' · ' + escape(bars[-12]["t"][:10] if len(bars) >= 12 else bars[0]["t"][:10]) + ' 至 ' + escape(bars[-1]["t"][:10]) + ' · ' + chart_note + '</p>'
        else:
            out += '<p class="muted">' + escape(detail_warning) + '</p>'
        def stat(label, value):
            return '<td><small>' + label + '</small><b>' + escape(str(value)) + '</b></td>'
        out += ('<table class="position-stats"><tbody><tr>'
                + stat('持仓盈亏', f'{own["pnl"]:+,.2f} 元' if own else '—')
                + stat('持仓收益率', percent(own["return_pct"]) if own else '—')
                + '</tr><tr>' + stat('持仓数量', str(holding['shares']) + ' 股' if holding else '0 股')
                + stat('成本价', price_text(holding['cost'],code,cost=True) if holding else '—')
                + '</tr><tr>' + stat('持仓市值', money(own['value']) + ' 元' if own else '—')
                + stat('占总资产', f'{own["value"] / totals["total"] * 100:.2f}%' if own and account.get('cash_confirmed',True) and totals['complete'] and totals['total'] else '—')
                + '</tr></tbody></table>')
        out += '</section>'
        note = warning or detail_warning or '麦蕊行情 · 手动持仓'
        return out + '<footer class="invest-bottom"><div class="invest-note">' + escape(note) + '<br>' + (('演示持仓 · 成本取 ' + holding['cost_date'] + ' 收盘价' if holding.get('cost_date') else '演示持仓 · 按最近报价估算') if holding and holding['demo'] else '手动持仓 · 按最近报价估算' if holding else '仅自选观察 · 无持仓与成本') + '</div><div class="invest-buttons"><a href="?mode=invest">返回自选</a></div></footer>'
    # Keep the asset, observation, and watchlist modules; market currencies stay separate.
    layout = '<style>.invest-top{width:100%;table-layout:fixed;border-collapse:collapse;margin-top:10px}.invest-top td{width:50%;border:1px solid #777;vertical-align:top;padding:0}.invest-top .module-box{position:relative;padding:10px 12px 46px;min-height:205px}.invest-top .module-title{font-size:16px;border-bottom:1px solid #aaa;padding-bottom:7px;margin:0 0 10px}.invest-top .module-actions{position:absolute;bottom:9px;right:12px}.invest-top .module-actions a,.holding-table a,.invest-buttons a{display:inline-block;border:1px solid #555;padding:6px 8px;color:#111;text-decoration:none;font-size:14px}.asset-label{font-size:13px;color:#444}.asset-total{font-size:28px;font-weight:bold;margin:8px 0}.asset-line{font-size:15px;line-height:1.6}.observation-line{margin-bottom:12px}.observation-line small{display:block;font-size:13px;color:#444}.observation-line b{font-size:18px}.invest-holdings{margin-top:14px}.invest-holdings h3{font-size:18px;margin:0 0 8px}.holding-table{width:100%;table-layout:fixed;border-collapse:collapse}.holding-table th{text-align:right;font-size:13px;font-weight:normal;border-bottom:1px solid #555;padding:7px 3px}.holding-table td{text-align:right;border-bottom:1px solid #aaa;padding:13px 3px;font-size:17px}.holding-table th:first-child,.holding-table td:first-child{text-align:left}.holding-table small{display:block;font-size:13px;color:#444;margin-top:3px}.holding-empty{height:60px}.invest-bottom{display:table;width:100%;table-layout:fixed;border-top:1px solid #aaa;padding-top:8px;margin-top:10px}.invest-note{display:table-cell;width:52%;font-size:12px;color:#444;vertical-align:bottom}.invest-buttons{display:table-cell;width:48%;text-align:right;vertical-align:bottom;font-size:14px}.invest-buttons a,.invest-buttons span{display:inline-block;margin-left:6px;padding:7px 8px;border:1px solid #888}.invest-buttons span{color:#777}@media(max-width:480px){.invest-top .module-box{padding-left:9px;padding-right:9px}.asset-total{font-size:23px}.asset-line,.observation-line b{font-size:14px}.holding-table td{font-size:14px}.holding-table small{font-size:11px}.holding-table a{font-size:12px;padding:5px 3px}.invest-note{font-size:10px}}</style>'
    def card(title, body, target, label, class_name):
        return '<td class="' + class_name + '"><section class="module-box"><h3 class="module-title">' + title + '</h3><div class="module-body">' + body + '</div><div class="module-actions"><a href="?mode=invest&amp;item=' + target + '">' + label + ' →</a></div></section></td>'
    layout += '<style>.invest-top .module-box{height:auto;min-height:250px;padding-bottom:66px}.invest-top .module-title{font-size:18px}.asset-label,.observation-line small{font-size:15px}.asset-total{font-size:34px;line-height:1.2}.asset-line{font-size:17px;margin-top:5px}.asset-line span{float:left}.asset-line b{float:right}.observation-line{margin-bottom:17px}.observation-line b{display:block;font-size:20px;white-space:nowrap}.invest-holdings h3{font-size:20px;margin-bottom:10px}.holding-table th{font-size:15px;white-space:nowrap}.holding-table td{font-size:19px;padding:9px 3px;line-height:1.2}.holding-table small{font-size:15px}.holding-table a{font-size:15px}.invest-bottom{border-top:0;margin-top:9px}.invest-note{font-size:13px;line-height:1.45}@media(max-width:480px){.invest-top .module-box{height:auto;min-height:250px}.asset-label,.observation-line small{font-size:13px}.asset-line{font-size:15px}.observation-line b{font-size:16px}.holding-table td{font-size:16px}.holding-table small{font-size:13px}.holding-table a{font-size:12px}}</style>'
    layout += '<style>.invest-top>tbody>tr>td{width:100%}.invest-top tr+tr>td{border-top:0}.invest-top .module-box{min-height:0;padding:7px 12px 44px}.invest-top .module-title{margin-bottom:5px;padding-bottom:4px}.invest-top .module-actions{bottom:7px}.asset-market+.asset-market{border-top:1px solid #aaa;margin-top:8px;padding-top:8px}.asset-market-head{display:table;width:100%;table-layout:fixed}.asset-market-head span,.asset-market-head b{display:table-cell;vertical-align:middle}.asset-market-head span{font-size:16px}.asset-market-head b{text-align:right;font-size:28px;line-height:1.15}.asset-stats{width:100%;table-layout:fixed;border-collapse:collapse;margin-top:6px}.invest-top .asset-stats td{width:50%;border:0;padding:2px 8px 2px 0;font-size:15px}.asset-stats b{font-size:16px;margin-left:6px}.asset-market-note{display:block;font-size:14px;color:#555;margin-top:3px}.observe-brief{display:table;width:100%;table-layout:fixed;padding:5px 0}.observe-brief strong,.observe-brief span{display:table-cell;vertical-align:middle}.observe-brief strong{width:33%;font-size:28px}.observe-brief span{font-size:15px;line-height:1.4}@media(max-width:480px){.asset-market-head span,.invest-top .asset-stats td{font-size:13px}.asset-market-head b{font-size:24px}.asset-stats b{font-size:14px}.asset-market-note,.observe-brief span{font-size:12px}.observe-brief strong{font-size:24px}}</style>'
    layout += '<style>.invest-top .module-box{padding-bottom:9px}.invest-top .module-title{padding-right:115px;min-height:27px}.invest-top .module-actions{top:7px;bottom:auto}.invest-top .module-actions a{padding:4px 7px;font-size:13px}.invest-top .asset-stats td{color:#555}.invest-top .asset-stats b{font-size:18px;font-weight:800;color:#111}@media(max-height:850px){.invest-top .asset-stats td{padding-top:0;padding-bottom:0;line-height:1.2}.asset-market+.asset-market{margin-top:4px;padding-top:4px}}@media(max-width:480px){.invest-top .asset-stats b{font-size:16px}}</style>'
    layout += '<style>.invest-slight .holding-table td{padding-top:7px;padding-bottom:7px}.invest-tight .invest-top .module-box{padding-top:4px;padding-bottom:2px}.invest-tight .invest-top .module-title{margin-bottom:2px;padding-bottom:2px}.invest-tight .asset-market+.asset-market{margin-top:2px;padding-top:2px}.invest-tight .invest-top .asset-stats td{padding-top:0;padding-bottom:0;line-height:1.1}.invest-tight .observe-brief{padding:0}.invest-tight .invest-holdings{margin-top:6px}.invest-tight .holding-table th{padding-top:3px;padding-bottom:3px}.invest-tight .holding-table td{padding-top:3px;padding-bottom:3px}.invest-tight .invest-bottom{margin-top:4px;padding-top:3px}.invest-tighter .invest-top .asset-market-head b{font-size:25px}.invest-tighter .invest-top .asset-stats td{font-size:13px}.invest-tighter .invest-top .asset-stats b{font-size:16px}.invest-tighter .holding-table td{padding-top:1px;padding-bottom:1px;font-size:16px}.invest-tighter .holding-table small{font-size:12px}</style>'
    layout += '<style>.invest-top .module-title{min-height:40px;padding-top:5px;padding-bottom:8px}.invest-top .module-actions{top:8px;right:12px}.invest-top .module-actions a{white-space:nowrap}.asset-market-head b{font-size:26px}.invest-top .asset-stats td{font-size:14px;padding-top:3px;padding-bottom:3px;white-space:nowrap}.invest-top .asset-stats b{float:right;margin-left:4px;font-size:15px;font-weight:700}.asset-market+.asset-market{margin-top:10px;padding-top:9px}@media(max-width:480px){.invest-top .module-actions{right:9px}.invest-top .asset-stats td{font-size:12px}.invest-top .asset-stats b{font-size:13px}.asset-market-head b{font-size:24px}}.invest-tight .invest-top .module-title{min-height:36px;padding-top:3px;padding-bottom:6px}.invest-tighter .invest-top .asset-stats b{font-size:14px}</style>'
    import hkstock
    hk_snapshot = hkstock.snapshot(root)
    hk_account = hkstock.positions(root)
    hk_totals = portfolio_metrics(hk_account, hk_snapshot[0])
    def asset_stat(label, value):
        return '<td>' + label + '<b>' + value + '</b></td>'
    def market_asset(label, symbol, currency_account, currency_totals, quotes):
        complete = currency_totals['complete']
        holdings = currency_account['holdings']
        cash_known=currency_account.get('cash_confirmed',True)
        def amount(value, signed=False, with_symbol=False):
            prefix = symbol if with_symbol else ''
            if signed:
                return ('+' if value >= 0 else '−') + prefix + money(abs(value))
            return prefix + money(value)
        total_value = amount(currency_totals['total'], with_symbol=True) if complete else (amount(currency_account['cash'], with_symbol=True) if not holdings and currency_account['cash'] else '—')
        if not cash_known:total_value='—'
        value = amount(currency_totals['value']) if complete else '—'
        cash = amount(currency_account['cash']) if holdings or currency_account['cash'] else '—'
        if not cash_known:cash='未填写'
        basis = amount(currency_totals['basis']) if complete else (amount(sum(p['shares'] * p['cost'] for p in holdings.values())) if holdings else '—')
        pnl = amount(currency_totals['pnl'], signed=True) if complete else '—'
        returns = percent(currency_totals["return_pct"]) if complete else '—'
        by_code = {row['code']: row for row in quotes}
        daily_known = complete and bool(holdings) and all(by_code.get(code, {}).get('previous') for code in holdings)
        daily = (amount(sum((by_code[code]["price"] - by_code[code]["previous"]) * position["shares"] for code, position in holdings.items()), signed=True)
                 if daily_known else '—')
        return ('<section class="asset-market"><div class="asset-market-head"><span>' + label + '</span><b>' + total_value + '</b></div>'
                + '<table class="asset-stats"><tbody><tr>' + asset_stat('持仓市值', value) + asset_stat('现金', cash)
                + '</tr><tr>' + asset_stat('持仓本金', basis) + asset_stat('持仓盈亏', pnl)
                + '</tr><tr>' + asset_stat('收益率', returns) + asset_stat('持仓按昨收涨跌', daily)
                + '</tr></tbody></table></section>')
    asset = market_asset('A股总资产 · 人民币', '¥', account, totals, rows) + market_asset('港股总资产 · 港元', 'HK$', hk_account, hk_totals, hk_snapshot[0])
    watch_rows = hk_snapshot[0] if hk_selected else rows
    valid_moves = [(row, (row['price'] / row['previous'] - 1) * 100)
                   for row in watch_rows if row.get('previous') and row.get('price')]
    market = '港股' if hk_selected else 'A股'
    watch_count = len(hkstock.watchlist(root)) if hk_selected else len(settings['codes'])
    stamp = max((str(row.get('time', '')) for row in watch_rows), default='')
    average = f'{sum(move for _, move in valid_moves) / len(valid_moves):+.2f}%' if valid_moves else '—'
    observe = ('<div class="observe-brief"><strong>' + average + '</strong><span>' + market + '自选平均涨跌幅 · '
               + str(watch_count) + ' 只<br>最近报价 ' + escape(stamp[5:16] if stamp else '—') + '</span></div>')
    source_item = 'source:hk' if hk_selected else 'source'
    portfolio_item = 'portfolio:hk' if hk_selected else 'portfolio'
    top = ('<table class="invest-top"><tbody><tr>' + card('我的资产', asset, portfolio_item, '资产状态', 'asset-card')
           + '</tr><tr>' + card('投资观察', observe, source_item, '数据说明', 'observation-card') + '</tr></tbody></table>')
    per_page = 4
    requested_page = int(page)
    pages = max(1, (len(settings["codes"]) + per_page - 1) // per_page)
    page = max(1, min(int(page), pages))
    visible = settings["codes"][(page - 1) * per_page:page * per_page]
    by_code = {row["code"]: row for row in rows}
    tabs = ('<span class="market-tabs"><a href="?mode=invest"' + (' class="selected"' if not hk_selected else '')
            + '>A股</a><a href="?mode=invest&amp;item=hk"' + (' class="selected"' if hk_selected else '')
            + '>港股</a></span>')
    layout += '<style>.market-tabs{float:right;white-space:nowrap;font-size:15px;font-weight:normal}.market-tabs a{display:inline-block;color:#111;text-decoration:none;padding:1px 9px;border:1px solid #777}.market-tabs a+a{border-left:0}.market-tabs .selected{background:#222;color:#fff;font-weight:bold}.invest-holdings h3:after{content:"";display:block;clear:both}@media(max-width:480px){.market-tabs{font-size:13px}.market-tabs a{padding:1px 6px}}</style>'
    listing = '<section class="invest-holdings live-watch"><h3>我的自选 · ' + (str(len(settings["codes"])) if not hk_selected else '0') + ' 只' + tabs + '</h3>'
    if hk_selected:
        return hkstock.render_list(root, style, layout, top, tabs, hk_snapshot, page=requested_page)
    listing += '<table class="holding-table"><colgroup><col width="23%"><col width="17%"><col width="21%"><col width="24%"><col width="15%"></colgroup><thead><tr><th>股票 / 数量</th><th>现价 / 成本</th><th>持仓市值</th><th>持仓盈亏 / 收益率</th><th>操作</th></tr></thead><tbody>'
    for code in visible:
        row = by_code.get(code)
        holding = account['holdings'].get(code)
        own = position_metrics(holding, row)
        if row:
            listing += '<tr><td><b>' + escape(row["name"]) + '</b><small>' + code + ' · ' + (str(holding['shares']) + ' 股' + (' · 演示' if holding['demo'] else '') if holding else '未持有') + '</small></td><td>' + price_text(row['price'],code) + '<small>成本 ' + (price_text(holding['cost'],code,cost=True) if holding else '—') + '</small></td><td class="holding-value">' + (money(own['value']) if own else '—') + '</td><td>' + (f'{own["pnl"]:+,.2f}' if own else '—') + '<small>' + (percent(own["return_pct"]) if own else '—') + '</small></td><td><a href="?mode=invest&amp;item=stock:' + code + ':d">K线 →</a></td></tr>'
        else:
            listing += '<tr><td><b>' + escape(cached_stock_names(root).get(code,code)) + '</b><small>' + code + ' · ' + (str(holding['shares']) + ' 股' if holding else '未持有') + '</small></td><td>—<small>成本 ' + (price_text(holding['cost'],code,cost=True) if holding else '—') + '</small></td><td class="holding-value">—</td><td>—<small>—</small></td><td><a href="?mode=invest&amp;item=stock:' + code + ':d">详情 →</a></td></tr>'
    listing += '</tbody></table>'
    listing += '</section>'
    controls = '<footer class="invest-bottom"><div class="invest-note">' + escape((warning or '麦蕊行情 · 价格单位：元')+' · '+quote_time(rows)) + '<br>' + ('演示持仓 · 11月13日收盘价作成本' if demo_account else '手动持仓 · 最近报价估算' if account['holdings'] else '暂无持仓与资产数据') + '</div><div class="invest-buttons">第 ' + str(page) + ' / ' + str(pages) + ' 页'
    controls += ('<a href="?mode=invest&amp;page=' + str(page - 1) + '">上一页</a>' if page > 1 else '<span>上一页</span>')
    controls += ('<a href="?mode=invest&amp;page=' + str(page + 1) + '">下一页</a>' if page < pages else '<span>下一页</span>')
    controls += '</div></footer>'
    return style + layout + top + listing + controls


def settings_page(root, action, csrf, message="", return_market="a"):
    import invest_settings
    return invest_settings.page(root, csrf, message, return_market=return_market)
