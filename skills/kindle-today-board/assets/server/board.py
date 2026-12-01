#!/usr/bin/env python3
import argparse
import family
import feeds
import devices
import display_modes
import installation
import location_settings
import screen_settings
import scene_modules
import ashare
import hkstock
import json
import mimetypes
import os
import secrets
import time
from threading import Thread
from datetime import datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from urllib.request import urlopen
from zoneinfo import ZoneInfo

CODE_ROOT = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("KINDLE_BOARD_DATA_DIR", str(CODE_ROOT))).expanduser().resolve()
LAYOUT_JS = (CODE_ROOT / "layout.js").read_text(encoding="utf-8")
REFRESH_JS = (CODE_ROOT / "refresh.js").read_text(encoding="utf-8")
MOODS = ROOT / "moods"
weather_cache = {}
weather_details = {}
PROJECTS = ROOT / "projects.json"
CONFIG = ROOT / "board.json"
WEATHER = "https://api.open-meteo.com/v1/forecast"



def persistent_form_token(root):
    path = root / "form-token"
    try:
        token = path.read_text(encoding="ascii").strip()
        if len(token) == 48 and all(c in "0123456789abcdef" for c in token):
            return token
    except FileNotFoundError:
        pass
    token = secrets.token_hex(24)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as file:
        file.write(token)
    return token

def refresh_weather(location, zone, today):
    if location["latitude"] is None or location["longitude"] is None:
        return
    key = (location["latitude"], location["longitude"], zone, today)
    entry = weather_cache.get(key)
    now = time.monotonic()
    if entry and now < entry[0]:
        return
    query = urlencode({
        "latitude": key[0], "longitude": key[1], "timezone": zone,
        "current": "temperature_2m,weather_code,apparent_temperature,relative_humidity_2m,wind_speed_10m",
        "daily": "temperature_2m_min,temperature_2m_max,weather_code,precipitation_probability_max",
        "forecast_days": 3,
    })
    try:
        with urlopen(WEATHER + "?" + query, timeout=5) as response:
            forecast = json.load(response)
        current, daily = forecast["current"], forecast["daily"]
        code = current["weather_code"]
        labels = {
            0: "晴", 1: "大致晴朗", 2: "多云", 3: "阴", 45: "雾", 48: "雾",
            51: "毛毛雨", 53: "毛毛雨", 55: "毛毛雨", 56: "冻毛毛雨", 57: "冻毛毛雨",
            61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "冻雨",
            71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒",
            80: "阵雨", 81: "阵雨", 82: "强阵雨", 85: "阵雪", 86: "阵雪",
            95: "雷暴", 96: "雷暴伴冰雹", 99: "雷暴伴冰雹",
        }
        value = (
            f'{labels.get(code, "天气")} · 当前 {current["temperature_2m"]:.0f}°C'
            f' · {daily["temperature_2m_min"][0]:.0f}–{daily["temperature_2m_max"][0]:.0f}°C'
        )
        upcoming = []
        for index in (1, 2):
            if index >= len(daily.get("time", [])):
                break
            upcoming.append({
                "date": daily["time"][index],
                "condition": labels.get(daily.get("weather_code", [])[index], "天气")
                if index < len(daily.get("weather_code", [])) else "天气",
                "low": daily["temperature_2m_min"][index],
                "high": daily["temperature_2m_max"][index],
                "rain_chance": daily.get("precipitation_probability_max", [None] * 3)[index],
            })
        weather_details[key] = {
            "condition": labels.get(code, "天气"),
            "temperature": current["temperature_2m"],
            "feels_like": current.get("apparent_temperature"),
            "humidity": current.get("relative_humidity_2m"),
            "wind_kmh": current.get("wind_speed_10m"),
            "rain_chance": daily.get("precipitation_probability_max", [None])[0],
            "today_low": daily["temperature_2m_min"][0],
            "today_high": daily["temperature_2m_max"][0],
            "upcoming": upcoming,
            "data_time": current["time"],
        }
        weather_cache[key] = (now + 900, value, current["time"], False)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        if entry and entry[2]:
            weather_cache[key] = (now + 60, entry[1], entry[2], True)
        else:
            weather_cache[key] = (now + 60, "天气暂不可用", None, True)


def run_feed(update):
    while True:
        try:
            update(json.loads(CONFIG.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError):
            print("定时更新失败，请检查数据源配置", flush=True)
        time.sleep(15)


def update_weather(config):
    zone = config["timezone"]
    refresh_weather(config["weather"], zone, datetime.now(ZoneInfo(zone)).date().isoformat())


def short(value, limit):
    value = " ".join(value.split())
    return escape(value if len(value) <= limit else value[:limit - 1] + "…")


def dashboard(access_path, view="home", page=1, mode="work", member="all", csrf="", selected_item="", scene_order=None, return_mode=""):
    scene_data = family.read(ROOT)
    if scene_order:
        scene_data = dict(scene_data, scenes=scene_order)
    enabled_scenes = family.active_scenes(scene_data)
    mode = mode if mode in enabled_scenes else enabled_scenes[0]
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    zone = config["timezone"]
    now = datetime.now(ZoneInfo(zone))
    today = now.date().isoformat()
    refresh = max(15, int(config["refresh_seconds"]))
    interval = max(refresh, int(config["mood_seconds"]))
    location = config["weather"]
    weather_key = (location["latitude"], location["longitude"], zone, today)
    _, weather_text, weather_time, stale = weather_cache.get(
        weather_key, (0, "正在获取天气", None, False)
    )
    if location["latitude"] is None or location["longitude"] is None:
        weather_text = "尚未设置天气城市"
    if mode == "wallpaper" or view == "wallpaper":
        fallback = next((scene for scene in enabled_scenes if scene != "wallpaper"), "work")
        exit_mode = return_mode if return_mode in enabled_scenes and return_mode != "wallpaper" else fallback
        return display_modes.wallpaper(now, page, exit_mode)
    if mode == "clock" or view in ("clock", "clock-landscape"):
        if view == "clock-landscape":
            return display_modes.clock_landscape(now, location["city"] or "天气", weather_text,
                                                 weather_details.get(weather_key), stale)
        tabs_html = family.tabs("clock", scene_data)
        return display_modes.clock(now, location["city"] or "天气", weather_text,
                                   weather_details.get(weather_key), stale, tabs_html)
    if mode == "invest":
        # Reuse the standalone product's data, calculations and compact rows.
        # Keep the board's scene navigation and its existing local edit routes.
        import invest_customer_ui
        html = invest_customer_ui.display(ROOT, selected_item, page,
                                          pair_link='invest-account', manage=True)
        marker = '<div class="board-content" data-customer-invest="true" data-refresh-seconds="60">'
        return html.replace(marker, marker + family.tabs("invest", scene_data), 1)
    forecast = escape(weather_text)
    weather_status = "Open-Meteo"
    if weather_time:
        weather_status += " · 数据 " + weather_time[-5:]
    if stale and weather_time:
        weather_status += " · 上次数据"
    title = escape(config["title"])
    city = escape(location["city"] or "天气")
    weekday = "一二三四五六日"[now.weekday()]
    mood_cards = config["moods"]
    mood = ""
    if mood_cards:
        card = mood_cards[now.date().toordinal() % len(mood_cards)]
        image_name = card.get("image", "")
        picture = (
            f'<img src="/{access_path}/mood/{quote(image_name, safe="")}" alt="">'
            if image_name and (MOODS / Path(image_name).name).is_file() else ""
        )
        mood = f'<section class="mood">{picture}<p>{short(card["text"], 68)}</p></section>'
    bundle = feeds.read_bundle(ROOT)
    brief = bundle['projects']
    projects = []
    for item in brief["projects"]:
        projects.append(
            f'<article><h3>{short(item["name"], 38)}</h3>'
            f'<p>{short(item["progress"], 72)}</p>'
            f'<p><strong>下一步</strong> {short(item["next"], 90)}</p>'
            f'<p><strong>待解决</strong> {short(item.get("blocker", "暂无已核实的阻塞信息"), 90)}</p>'
            f'<p class="muted">证据时间 {short(item.get("evidence_at", "待核实"), 30)} · {short(item.get("state", "状态待核实"), 18)}</p></article>'
        )
    project_time = escape(brief["updated_at"])
    project_status = f"整理于 {project_time}" if project_time else "等待项目简报"
    if project_time and not project_time.startswith(today):
        project_status += " · 显示上次简报"
    editorial = bundle['editorial']
    edition = editorial.get("date", "")
    edition_label = escape(edition) if edition == today else (
        "上期 " + escape(edition) if edition else "等待晨报"
    )
    topics = []
    for topic in editorial.get("topics", [])[:3]:
        topics.append(
            f'<article><h3>{escape(topic["platform"])} · {short(topic["title"], 56)}</h3>'
            f'<p>{short(topic["angle"], 105)}</p><p><strong>当前动作</strong> {short(topic.get("action", "按选题准备素材"), 90)}</p><p class="muted">{short(topic.get("status", "内容建议"), 36)}</p></article>'
        )
    news = []
    for item in editorial.get("news", []):
        parsed = urlsplit(item["url"])
        source = escape(item["source"])
        if parsed.scheme == "https" and parsed.hostname:
            source = f'<a href="{escape(item["url"], quote=True)}">{source}</a>'
        detail = item.get("detail", "")
        paragraphs = ''.join(f'<p>{escape(part.strip())}</p>' for part in detail.split('\n') if part.strip())
        news.append(
            f'<article class="news-detail"><h3>{short(item["title"], 56)}</h3>'
            f'<p class="muted">发布于 {escape(item["date"])} · {source}</p>'
            f'<p class="news-lead">{short(item["summary"], 88)}</p>'
            f'{paragraphs}'
            f'<p><strong>与你的关系</strong> {short(item.get("relevance", "可先查看来源，尚无已核实的直接影响。"), 95)}</p></article>'
        )
    priority_text = editorial.get("priority") or "暂无已核实的重点，先查看项目下一步。"
    focus_label = "今天最重要的事" if edition == today else "上次建议 · 待更新"
    focus_hint = "点开看动作和选择理由" if edition == today else "依据 " + (edition or "暂无记录")
    reason = editorial.get("priority_reason", "尚未整理选择依据，不代表存在紧急截止日期。")
    evidence = editorial.get("priority_evidence", "暂无新的核实记录。")
    focus_entries = [
        f'<article><h3>具体动作</h3><p>{short(priority_text or "暂无重点", 180)}</p></article>',
        f'<article><h3>为什么先做</h3><p>{short(reason, 180)}</p></article>',
        f'<article><h3>判断依据</h3><p>{short(evidence, 200)}</p><p class="muted">整理于 {short(editorial.get("updated_at", edition), 30)}</p></article>',
    ]
    daily_quote = editorial.get("daily_quote")
    quote_content = f'<section class="daily-quote"><p>{short(daily_quote, 60)}</p></section>' if daily_quote else mood
    groups = {
        "focus": (focus_label, focus_entries, edition_label, "暂无重点"),
        "topics": ("选题", topics, edition_label, "暂无选题"),
        "project": ("项目详情", projects, project_status, "暂无项目简报"),
        "story": ("新闻详情", news, edition_label, "暂无已核实的新闻"),
        "mood": ("每日一句", [quote_content] if quote_content else [], edition_label if daily_quote else today, "今天给自己留一点空白。"),
    }
    if view in ("projects", "news"):
        is_project = view == "projects"
        rows = brief["projects"] if is_project else editorial.get("news", [])
        size = 8 if is_project else 10
        count = max(1, (len(rows) + size - 1) // size)
        page = min(max(1, page), count)
        start = (page - 1) * size
        label = "项目与运营" if is_project else "行业动态目录"
        target = "project" if is_project else "story"
        listing = ""
        for i, row in enumerate(rows[start:start + size], start):
            title_text = row["name"] if is_project else row["title"]
            subtitle = row.get("state", "状态待核实") if is_project else row["date"] + " · " + row["source"]
            listing += f'<a class="catalog-row" href="?view={target}&amp;page={i+1}"><b>{short(title_text, 35)}</b><small>{short(subtitle, 44)}</small></a>'
        previous = f'<a class="button" href="?view={view}&amp;page={page-1}">上一页</a>' if page > 1 else ""
        following = f'<a class="button" href="?view={view}&amp;page={page+1}">下一页</a>' if page < count else ""
        info = project_status if is_project else edition_label
        content = (f'<header><h2>{label}</h2><p class="muted">{info} · {len(rows)}项 · {page}/{count}</p></header>'
                   + (listing or '<p>暂无已核实内容</p>')
                   + f'<nav><a class="button" href="./">回首页</a>{previous}{following}</nav>')
    elif view in groups:
        label, entries, status, empty = groups[view]
        decision = editorial.get("decision") if edition == today else None
        if view == "topics" and decision:
            entries = entries + [
                f'<article><h3>等你拍板</h3><p>{short(decision, 110)}</p></article>'
            ]
        total = len(entries)
        page = min(max(1, page), max(1, total))
        item = entries[page - 1] if total else f"<p>{empty}</p>"
        previous = f'<a class="button" href="?view={view}&amp;page={page - 1}">上一条</a>' if page > 1 else ""
        following = f'<a class="button" href="?view={view}&amp;page={page + 1}">下一条</a>' if page < total else ""
        counter = f" · {page}/{total}" if total > 1 else ""
        back = ""
        if view in ("project", "story"):
            catalog = "projects" if view == "project" else "news"
            catalog_page = (page - 1) // (8 if view == "project" else 10) + 1
            back = f'<a class="button" href="?view={catalog}&amp;page={catalog_page}">返回目录</a>'
        content = (
            f'<header><h2>{label}</h2><p class="muted">{status}{counter}</p></header>'
            f'{item}<nav><a class="button" href="./">回首页</a>{back}{previous}{following}</nav>'
        )
    else:
        project_rows = "".join(
            f'<div class="project-card {"large-row" if i >= 3 else ""}"><b>{short(item["name"], 12)}</b><span>{short(item.get("short_next") or item["next"], 18)}</span></div>'
            for i,item in enumerate(brief["projects"][:5])
        ) or '<p>等待项目简报</p>'
        topic_rows = "".join(
            f'<div class="topic-card"><small>{short(item["platform"], 6)}</small><span>{short(item.get("short_title") or item["title"], 16)}</span></div>'
            for i, item in enumerate(editorial.get("topics", [])[:3])
        ) or '<p>等待选题更新</p>'
        headlines = editorial.get("news", [])
        headline = "".join(
            f'<div class="news-card {"large-row" if i >= 2 else ""}"><b>{short(item["title"], 30)}</b>'
            f'<small>{short(item["source"], 10)} · {escape(item["date"][-5:])}</small></div>'
            for i,item in enumerate(headlines[:4])
        ) or '<p>暂无已核实新闻</p>'
        focus_title = editorial.get("focus_title") or priority_text
        modules = family.modules_for(scene_data, "work")
        def work_card(title, body, label, target):
            return (f'<section class="module-box"><h3 class="module-title">{title}</h3>'
                    f'<div class="module-body">{body}</div>'
                    f'<div class="module-actions"><a href="?view={target}">{label} →</a></div></section>')
        cards = [
            ("focus", work_card(focus_label, f'<div class="focus-link">{short(focus_title, 34)}</div><span class="hint">{escape(focus_hint)}</span>', "查看安排", "focus")),
            ("topics", work_card("今天发什么", topic_rows, "查看选题", "topics")),
            ("projects", work_card("项目下一步", project_rows, "全部项目", "projects")),
            ("news", work_card("行业动态", headline, "新闻目录", "news")),
        ]
        cards = [(key, html) for key, html in cards if key in modules]
        grid = '<table class="desk-grid" role="presentation"><colgroup><col width="56%"><col width="44%"></colgroup><tbody>' if cards else ''
        for i in range(0, len(cards), 2):
            pair = cards[i:i+2]
            grid += '<tr>' + ''.join('<td class="tile '+('focus-tile' if key=='focus' else '')+'"'+(' colspan="2"' if len(pair)==1 else '')+'>'+html+'</td>' for key,html in pair) + '</tr>'
        if cards: grid += '</tbody></table>'
        content = f'<header class="desk-header"><p>{now:%m月%d日} · 周{weekday}<span class="clock">{now:%H:%M}</span></p>'
        if "weather" in modules: content += f'<p class="desk-weather">{city} · {forecast}</p>'
        content += '</header>' + grid
        if "quote" in modules: content += f'<p class="quote-line">{short(daily_quote or "先把眼前的一步做好。", 32)}</p>'
        content += f'<footer class="desk-footer"><a href="manage?scene=work">场景设置</a><span>简报 {edition_label} {short(editorial.get("updated_at", "")[-5:], 5)}</span></footer>'

    if scene_modules.chosen(scene_data,mode) is not None:
        content = scene_modules.render(ROOT,now,mode,csrf,weather_text,daily_quote,selected_item,page)
    elif mode != "work":
        content = family.render(ROOT, now, mode, member, page, csrf, weather_text, daily_quote, selected_item, location["city"])
    content = family.tabs(mode, scene_data) + content
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">

<title>{title}</title><style>
*{{box-sizing:border-box}}
body{{background:#fff;color:#141414;margin:0;font:16px/1.32 sans-serif}}
.board-content{{display:block;max-width:100%;margin:0 auto;padding:16px 24px}}
header,section,article,nav{{display:block}}
header{{border-bottom:2px solid #181818;padding-bottom:7px}}
h1{{font-size:54px;line-height:1;margin:3px 0 5px}}
h2{{font-size:23px;line-height:1.15;margin:0 0 4px}}
h3{{font-size:18px;line-height:1.25;margin:0 0 5px}}
p{{margin:3px 0;overflow-wrap:break-word;word-wrap:break-word}}
.muted{{font-size:12px;color:#444}}
.focus{{padding:7px 0;border-bottom:1px solid #999;font-size:15px}}
.focus b{{font-size:12px}}
article,.mood{{padding:12px 0 5px}}
.news-detail h3{{font-size:25px;line-height:1.35;margin:8px 0 14px}}
.news-detail p{{font-size:18px;line-height:1.55;margin:12px 0}}
.news-detail .muted{{font-size:14px;color:#444}}
.news-detail .news-lead{{font-weight:bold}}
.mood img{{display:block;max-width:100%;max-height:130px}}
nav{{margin-top:7px;font-size:0}}
.button{{display:inline-block;vertical-align:top;margin:0 4px 4px 0;padding:8px 9px;
border:1px solid #222;text-align:center;color:#111;text-decoration:none;font-size:15px;font-weight:bold}}
.home-nav .button{{width:31%;padding:10px 3px}}
.summary{{border-bottom:1px solid #888;padding:10px 0}}
.summary h3{{margin:0 0 5px}}
.summary small{{font-size:11px;font-weight:normal}}
.summary-row{{display:block;color:#111;text-decoration:none;font-size:17px;line-height:1.4;padding:6px 0}}
.clock{{float:right;font-weight:bold;font-size:19px}}
header h2{{margin:8px 0;font-size:21px}}
@media (max-width:480px){{.board-content{{padding:16px 24px}} .summary-row{{font-size:14px;padding:4px 0}} .summary{{padding:7px 0}} header h2{{font-size:18px}}}}


@media (max-height:320px){{.board-content{{padding-top:6px}} h1{{font-size:42px}}
.focus{{padding:4px 0}} .button{{padding-top:5px;padding-bottom:5px}}}}

.desk-header p{{font-size:16px;margin:0 0 8px}}
.desk-header .desk-weather{{font-size:17px;margin-bottom:3px}}
.desk-grid{{width:100%;table-layout:fixed;border-collapse:collapse;margin-top:14px}}
.tile{{vertical-align:top;padding:14px 16px;border:1px solid #777;word-wrap:break-word}}
.tile h3{{font-size:14px;font-weight:normal;color:#444;margin:0 0 14px}}
.focus-tile{{height:230px}}
.focus-link{{display:block;font-size:25px;line-height:1.5;font-weight:bold;color:#111;text-decoration:none}}
.hint{{display:block;font-size:12px;margin-top:18px;color:#444}}
.topic-card,.project-card,.news-card{{display:block;color:#111;text-decoration:none;margin-bottom:14px}}
.topic-card small{{display:block;font-size:12px;color:#444;margin-bottom:4px}}
.topic-card span{{font-size:18px;line-height:1.4;display:block}}
.project-card b{{font-size:16px;line-height:1.3;display:block;margin-bottom:5px}}
.project-card span{{font-size:15px;line-height:1.4;display:block}}
.news-card b{{font-size:21px;line-height:1.5;display:block;font-weight:normal}}
.news-card small{{display:block;font-size:12px;color:#444;margin-top:12px}}
.more{{font-size:13px;color:#333;text-decoration:none}}
.desk-footer{{display:block;margin-top:14px;font-size:11px;color:#444}}
.desk-footer a{{float:right;font-size:14px;color:#111;text-decoration:none}}
@media(max-width:480px){{.tile{{padding:10px}}.tile h3{{margin-bottom:10px}}.topic-card,.project-card{{margin-bottom:10px}}.focus-link{{font-size:21px}}.topic-card span{{font-size:16px}}.focus-tile{{height:220px}}.project-card span{{font-size:14px}}.news-card b{{font-size:18px}}.desk-header .desk-weather{{font-size:15px}}}}
.catalog-row{{display:block;text-decoration:none;color:#111;border-bottom:1px solid #888;padding:4px 0}}
.catalog-row b{{display:block;font-size:21px;line-height:1.25}}
.catalog-row small{{display:block;font-size:14px;margin-top:3px;color:#444}}
@media (max-height:800px){{.catalog-row b{{font-size:18px}}.catalog-row small{{font-size:12px}}}}
article p{{margin:12px 0;font-size:19px;line-height:1.5}}
article .muted{{font-size:12px}}
.daily-quote{{padding:65px 15px;font-size:27px;line-height:1.8}}
.quote-line{{font-size:13px;margin-top:12px;color:#333}}
.desk-footer{{margin-top:7px}}
{family.CSS}
.desk-grid .tile{{padding:0;vertical-align:top}}
.desk-grid .module-box{{position:relative;padding:12px 14px 58px;min-height:210px}}
.desk-grid .module-title{{margin:0 0 12px;padding:0 0 8px;border-bottom:1px solid #aaa;font-size:15px;font-weight:bold;color:#111;text-align:left}}
.desk-grid .module-body{{padding:0}}
.desk-grid .module-actions{{position:absolute;bottom:10px;left:14px;right:14px;text-align:right}}
.desk-grid .module-actions a{{display:inline-block;border:1px solid #444;padding:6px 9px;font-size:14px;line-height:18px;color:#111;text-decoration:none;background:#fff}}
.desk-grid .topic-card,.desk-grid .project-card,.desk-grid .news-card{{margin-bottom:10px}}
.desk-grid .topic-card:last-child,.desk-grid .project-card:last-child,.desk-grid .news-card:last-child{{margin-bottom:0}}
.desk-grid .hint{{margin-top:12px}}
.desk-grid tr:first-child{{height:38%}}
.desk-grid tr:last-child{{height:62%}}
.desk-grid .large-row{{display:none}}
@media(min-height:900px){{.desk-grid .large-row{{display:block}}}}
@media(max-height:720px){{.desk-grid .module-box{{padding:10px 12px 52px;min-height:190px}}.desk-grid tr:first-child .module-box{{padding-bottom:43px;min-height:160px}}.desk-grid .module-title{{margin-bottom:9px;padding-bottom:6px}}.desk-grid tr:first-child .module-title{{margin-bottom:6px}}.desk-grid tr:first-child .topic-card{{margin-bottom:6px}}.desk-grid tr:first-child .topic-card small{{margin-bottom:2px}}.desk-grid .focus-link{{font-size:22px;line-height:1.35}}.desk-grid .topic-card span{{font-size:17px;line-height:1.3}}.desk-grid tr:first-child .topic-card span{{font-size:16px;line-height:1.2}}.desk-grid .project-card span{{font-size:15px}}.desk-grid .news-card b{{font-size:19px;line-height:1.35}}.desk-grid .module-actions{{bottom:8px;left:12px;right:12px}}}}
@media(max-width:480px){{.desk-grid .module-box{{padding:9px 10px 50px;min-height:175px}}.desk-grid .module-title{{font-size:14px}}.desk-grid .focus-link{{font-size:20px}}.desk-grid .topic-card span{{font-size:15px}}.desk-grid .project-card span{{font-size:14px}}.desk-grid .news-card b{{font-size:17px}}}}
@media(min-width:700px) and (min-height:900px){{
body{{font-size:20px}}
.mode-tabs a{{font-size:21px}}
.desk-header p,.desk-header .desk-weather{{font-size:21px}}
.desk-grid .module-title,.scene-card h3{{font-size:18px}}
.desk-grid .focus-link{{font-size:30px;line-height:1.28}}
.desk-grid .topic-card span,.desk-grid .news-card b{{font-size:22px;line-height:1.3}}
.desk-grid .project-card b,.desk-grid .project-card span{{font-size:19px}}
.desk-grid .module-actions a{{font-size:17px}}
.scene-card a,.scene-primary .plan-row b{{font-size:23px}}
.scene-primary h2{{font-size:26px}}
.family-bottom p,.family-bottom a{{font-size:19px}}
}}
</style></head><body><div class="board-content" data-refresh-seconds="{refresh}">{content}</div><script>{LAYOUT_JS}</script><script>{REFRESH_JS}</script></body></html>"""


def feed_status():
    now = datetime.now(ZoneInfo(feeds.read_json(CONFIG, {}).get("timezone", "Asia/Shanghai")))
    try:
        data = feeds.read_bundle(ROOT)['editorial']
        edition = data.get("date", "")
        valid = bool(data.get("focus_title") and data.get("priority"))
        if not data: return {"today": now.date().isoformat(), "editorial_date": "", "state": "unavailable"}
        return {"today": now.date().isoformat(), "editorial_date": edition,
                "updated_at": data.get("updated_at", ""),
                "state": "current" if edition == now.date().isoformat() and valid else "stale",
                "morning_schedule": "外部源每15分钟同步，失败1分钟重试" if os.environ.get('KINDLE_BOARD_FEED_URL') else "本地晨报文件；由已配置的生产任务更新",
                "requires": "服务主机常在线且设备可访问；外部源负责产生新内容" if os.environ.get('KINDLE_BOARD_FEED_URL') else "服务主机常在线；当前项目晨报仍由Codex任务提供",
                "source_mode": "https" if os.environ.get('KINDLE_BOARD_FEED_URL') else "local",
                "sync": feeds.read_json(ROOT/'sync-status.json',{}) if os.environ.get('KINDLE_BOARD_FEED_URL') else {}}
    except (OSError, ValueError, TypeError):
        return {"today": now.date().isoformat(), "editorial_date": "", "state": "unavailable"}


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        pass

    def send_content(self, status, media_type, body):
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        request = urlsplit(self.path)
        parts = request.path.split("/", 2)
        if len(parts)!=3:
            self.send_error(404); return
        is_admin=secrets.compare_digest(parts[1],self.server.access_path)
        device=None if is_admin else devices.authorize(ROOT,parts[1])
        if (not is_admin and not device) or parts[2] not in ('family/action','family/photo','devices/action','install/action','install/check','screen-settings','scene-modules','location','ashare-settings','invest-settings','invest-account','ashare-positions','hkstock-positions'):
            self.send_error(404); return
        if not is_admin and parts[2] not in ('family/action','screen-settings','scene-modules'):
            self.send_error(403); return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if parts[2] == "family/photo":
                if not secrets.compare_digest(self.headers.get("X-Form-Token", ""), self.server.form_token):
                    self.send_error(403); return
                if not 0 < length <= 4*1024*1024: raise ValueError("照片请小于4MB")
                name = family.add_photo(ROOT, self.rfile.read(length))
                self.send_content(200, "application/json", json.dumps({"name": name}).encode())
                return
            limit=600000 if parts[2]=="install/check" else 16384
            if not 0 < length <= limit: raise ValueError("表单大小无效")
            form = {k:v[0] for k,v in parse_qs(self.rfile.read(length).decode(), keep_blank_values=True).items()}
            if not secrets.compare_digest(form.get("csrf", ""), self.server.form_token):
                self.send_error(403); return
            if parts[2] == 'invest-account':
                import ledger_ui
                market = form.get('market', 'a')
                if market not in ('a', 'hk'):
                    self.send_error(400);return
                status, preview = 200, None
                try:
                    message, preview = ledger_ui.apply(ROOT, market, form)
                    if preview is None:
                        form = {'view':'records'} if form.get('action') == 'void' else {}
                except ValueError as error:
                    status, message = 400, str(error)
                self.send_content(status,'text/html; charset=utf-8',ledger_ui.page(ROOT,market,self.server.form_token,message,preview,form).encode());return
            if parts[2] in ('ashare-settings', 'invest-settings'):
                import invest_settings
                status = 200
                try:
                    if parts[2] == 'ashare-settings':
                        invest_settings.save_credentials(ROOT, 'a', form.get('licence', ''), codes=form.get('codes', ''))
                        message = '已保存 A 股设置。点击「检查连接」后确认行情是否可用。'
                    else:
                        message = invest_settings.apply(ROOT, form)
                except ValueError as error:
                    status, message = 400, str(error)
                self.send_content(status,'text/html; charset=utf-8',invest_settings.page(ROOT,self.server.form_token,message,return_market=form.get('return_market','a')).encode());return
            if parts[2] in ('ashare-positions', 'hkstock-positions'):
                import positions_ui
                market = hkstock if parts[2] == 'hkstock-positions' else ashare
                estimate = None
                status = 200
                try:
                    if form.get('action') == 'estimate':
                        if form.get('confirmed') != 'yes':
                            raise ValueError('请先确认账户符合本金估算条件')
                        estimate = positions_ui.estimate_cash(form.get('capital', ''), market.positions(ROOT)['holdings'])
                        message = ''
                    elif market is hkstock and form.get('action') == 'watchlist':
                        hkstock.save_watchlist(ROOT, form.get('symbols', ''))
                        message = '已保存港股自选。'
                    else:
                        market.save_position(ROOT,form.get('code',''),form.get('shares',''),form.get('cost',''),form.get('cash',''),form.get('action','save'))
                        message = '已保存现金余额。' if form.get('action') == 'cash' else '已保存持仓信息。'
                except ValueError as error:
                    status, message = 400, str(error)
                html = market.positions_page(ROOT, parts[2], self.server.form_token, message, cash_estimate=estimate)
                self.send_content(status,'text/html; charset=utf-8',html.encode());return
            if parts[2]=='scene-modules':
                today=datetime.now(ZoneInfo('Asia/Shanghai')).date()
                try:mode=scene_modules.apply(ROOT,form,today)
                except ValueError as error:
                    mode=form.get('mode','work')
                    if mode not in family.MODES:mode='work'
                    self.send_content(400,'text/html; charset=utf-8',scene_modules.page(ROOT,mode,self.server.form_token,today,error=str(error),form=form if form.get('action')=='modules' else None).encode());return
                action=form.get('action')
                if action=='save_journal':target='?'+urlencode(dict(mode=mode,item='journal'))
                elif action=='save_reminder':target=scene_modules.url(mode,view='records',kind=form.get('kind',''))
                elif action in ('complete','undo'):target='?'+urlencode(dict(mode=mode,item=form.get('kind','')))
                else:target='?mode='+mode
                self.send_response(303);self.send_header('Location','/'+parts[1]+'/'+target);self.send_header('Content-Length','0');self.end_headers();return
            if parts[2]=='screen-settings':
                current=device.get('scenes') or family.active_scenes(family.read(ROOT)) if device else family.active_scenes(family.read(ROOT))
                try:selected=screen_settings.selection(form)
                except ValueError as error:
                    self.send_content(400,'text/html; charset=utf-8',screen_settings.page(current,self.server.form_token,str(error),form,device=bool(device)).encode());return
                if device:devices.configure(ROOT,device['id'],selected)
                else:
                    family.apply(ROOT,dict(action='scenes',**{'slot'+str(i+1):k for i,k in enumerate(selected)}),datetime.now(ZoneInfo('Asia/Shanghai')).date())
                self.send_response(303);self.send_header('Location','/'+parts[1]+'/?mode='+selected[0]);self.send_header('Content-Length','0');self.end_headers();return
            if parts[2]=='install/check':
                log=form.get('log','')
                if not log or len(log)>50000:raise ValueError('请提供不超过50000字的最近一次安装日志')
                self.send_content(200,'text/html; charset=utf-8',installation.report_page(self.server.form_token,installation.inspect_log(log)).encode());return
            if parts[2]=='location':
                action=form.get('action','')
                try:
                    if action=='search':
                        query=form.get('query','')
                        html=location_settings.page(ROOT,self.server.form_token,location_settings.search(query),query)
                    elif action=='choose':
                        city=location_settings.choose(ROOT,form.get('id',''))
                        html=location_settings.page(ROOT,self.server.form_token,message='已设置为 '+city+'，天气会在下次更新时显示。')
                    else:raise ValueError('无效的城市设置操作')
                except (ValueError,OSError) as error:
                    html=location_settings.page(ROOT,self.server.form_token,query=form.get('query',''),message=str(error))
                self.send_content(200,'text/html; charset=utf-8',html.encode());return
            if parts[2]=='install/action':
                installation.check(form)
                address=installation.origin(form.get('server_url',''))
                name=form.get('name','').strip()
                if not 1<=len(name)<=24:raise ValueError('设备名称请填写1–24字')
                installation.build(CODE_ROOT,address,'preflight-token-no-access')
                pending=devices.start(ROOT)
                registered=devices.claim(ROOT,pending['code'],name)
                try:
                    token=devices.poll(ROOT,pending['secret'])['token']
                    package=installation.build(CODE_ROOT,address,token)
                except Exception:
                    devices.revoke(ROOT,registered['id']);raise
                self.send_response(200)
                self.send_header('Content-Type','application/zip')
                self.send_header('Content-Disposition','attachment; filename="KindleBoard-Device.zip"')
                self.send_header('Content-Length',str(len(package)))
                self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer')
                self.end_headers();self.wfile.write(package);return
            if parts[2]=='devices/action':
                action=form.get('action');target='devices'
                if action=='start':target+='?enroll='+devices.start(ROOT)['secret']
                elif action=='claim':devices.claim(ROOT,form.get('code',''),form.get('name',''))
                elif action=='revoke':devices.revoke(ROOT,form.get('id',''))
                elif action=='scenes':devices.configure(ROOT,form.get('id',''),[form.get('slot'+str(i)) for i in range(1,6) if form.get('slot'+str(i))])
                else:raise ValueError('无效设备操作')
                self.send_response(303);self.send_header('Location','/'+self.server.access_path+'/'+target)
                self.send_header('Content-Length','0');self.end_headers();return
            if not is_admin and form.get('action')!='toggle':
                self.send_error(403); return
            family.apply(ROOT, form, datetime.now(ZoneInfo("Asia/Shanghai")).date())
            target = form.get("return", "manage")
            if target.startswith("manage?"):
                scene = parse_qs(urlsplit(target).query).get("scene", [""])[0]
                target = "manage?" + urlencode({"scene": scene}) if scene in family.MODES else "manage"
            elif target != "manage":
                params = parse_qs(target.lstrip("?"))
                target = "?" + urlencode({k:params.get(k,[v])[0] for k,v in (("mode","family"),("member","all"),("page","1"))})
            self.send_response(303)
            self.send_header("Location", "/" + parts[1] + "/" + (target if is_admin or target.startswith("?") else ""))
            self.send_header("Content-Length", "0")
            self.end_headers()
        except (ValueError, OSError, KeyError, TypeError) as error:
            self.send_content(400, "text/plain; charset=utf-8", ("保存失败：" + str(error)).encode())

    def do_GET(self):
        request = urlsplit(self.path)
        parts = request.path.split("/", 2)
        if len(parts)==3 and parts[1]=='enroll':
            state=devices.poll(ROOT,parts[2])
            if state['state']=='paired':
                self.send_response(303);self.send_header('Location','/'+state['token']+'/')
                self.send_header('Referrer-Policy','no-referrer');self.send_header('Cache-Control','no-store')
                self.send_header('Content-Length','0');self.end_headers()
            else:self.send_content(200,'text/html; charset=utf-8',devices.enrollment(state).encode())
            return
        if len(parts)!=3:
            self.send_error(404);return
        is_admin=secrets.compare_digest(parts[1],self.server.access_path)
        device=None if is_admin else devices.authorize(ROOT,parts[1])
        if not is_admin and not device:
            self.send_error(404);return
        route = "/" + parts[2]
        if not is_admin and route not in ('/','/health.gif','/screen-settings','/scene-modules') and not route.startswith(('/mood/','/wallpaper/')):
            self.send_error(403);return
        if route == '/scene-modules':
            params=parse_qs(request.query);mode=params.get('mode',['family'])[0]
            try:
                number=params.get('page',['1'])[0];number=int(number) if number.isdecimal() and len(number)<5 else 1
                html=scene_modules.page(ROOT,mode,self.server.form_token,datetime.now(ZoneInfo('Asia/Shanghai')).date(),params.get('view',[''])[0],params.get('kind',[''])[0],params.get('id',[''])[0],number)
                self.send_content(200,'text/html; charset=utf-8',html.encode())
            except ValueError as error:self.send_content(400,'text/plain; charset=utf-8',str(error).encode())
            return
        if route in ('/ashare-settings', '/invest-settings'):
            if not is_admin:
                self.send_error(403);return
            self.send_content(200,'text/html; charset=utf-8',ashare.settings_page(ROOT,'ashare-settings',self.server.form_token,return_market=parse_qs(request.query).get('market',['a'])[0]).encode());return
        if route == '/ashare-positions':
            if not is_admin:
                self.send_error(403);return
            self.send_content(200,'text/html; charset=utf-8',ashare.positions_page(ROOT,'ashare-positions',self.server.form_token).encode());return
        if route == '/hkstock-positions':
            if not is_admin:
                self.send_error(403);return
            self.send_content(200,'text/html; charset=utf-8',hkstock.positions_page(ROOT,'hkstock-positions',self.server.form_token).encode());return
        if route == '/invest-account':
            if not is_admin:
                self.send_error(403);return
            import ledger_ui
            market=parse_qs(request.query).get('market',['a'])[0]
            if market not in ('a','hk'):
                self.send_error(400);return
            self.send_content(200,'text/html; charset=utf-8',ledger_ui.page(ROOT,market,self.server.form_token).encode());return
        if route == '/screen-settings':
            current=(device.get('scenes') if device else None) or family.active_scenes(family.read(ROOT))
            self.send_content(200,'text/html; charset=utf-8',screen_settings.page(current,self.server.form_token,device=bool(device)).encode());return
        if route == "/health.gif":
            marker = ROOT / "reconnect-once.pending"
            if device and marker.exists():
                marker.unlink()
                self.send_content(503, "text/plain; charset=utf-8", b"Reconnect once")
                return
            if device:devices.seen(ROOT,device['id'],parse_qs(request.query).get('client',[''])[0])
            self.send_content(200, "image/gif", bytes.fromhex("47494638396101000100800000ffffff00000021f90401000000002c00000000010001000002024401003b"))
        elif route == "/feed-status.json":
            self.send_content(200, "application/json; charset=utf-8", json.dumps(feed_status(), ensure_ascii=False).encode())
        elif route == '/installer/mac.zip':
            archive=CODE_ROOT/'desktop-assets'/'KindleBoard-Installer-Mac.zip'
            if not archive.is_file():
                self.send_content(503,'text/plain; charset=utf-8','安装助手尚未部署，请联系本地服务维护者。'.encode());return
            raw=archive.read_bytes()
            self.send_response(200);self.send_header('Content-Type','application/zip')
            self.send_header('Content-Disposition','attachment; filename="KindleBoard-Installer-Mac.zip"')
            self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store')
            self.end_headers();self.wfile.write(raw)
        elif route == '/install/check':
            self.send_content(200,'text/html; charset=utf-8',installation.report_page(self.server.form_token).encode())
        elif route == '/install':
            address='http://'+self.headers.get('Host','')
            self.send_content(200,'text/html; charset=utf-8',installation.page(address,self.server.form_token).encode())
        elif route == '/location':
            self.send_content(200,'text/html; charset=utf-8',location_settings.page(ROOT,self.server.form_token).encode())
        elif route == '/devices':
            secret=parse_qs(request.query).get('enroll',[''])[0]
            state=devices.poll(ROOT,secret) if secret else {}
            created={'secret':secret} if state.get('state')=='pending' else None
            self.send_content(200,'text/html; charset=utf-8',devices.manage(ROOT,self.server.form_token,created).encode())
        elif route == "/manage":
            today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
            self.send_content(200, "text/html; charset=utf-8", family.manage(ROOT, today, self.server.form_token, parse_qs(request.query).get("scene", [""])[0]).encode())
        elif route == "/":
            try:
                params = parse_qs(request.query)
                view = params.get("view", ["home"])[0]
                number = params.get("page", ["1"])[0]
                page = int(number) if number.isascii() and number.isdecimal() and len(number) < 5 else 1
                body = dashboard(parts[1], view, page, params.get("mode", ["work"])[0], params.get("member", ["all"])[0], self.server.form_token, params.get("item", [""])[0], device.get("scenes") if device else None, params.get("from", [""])[0]).encode()
            except (OSError, ValueError, KeyError, TypeError) as error:
                print(f"读取看板配置失败：{error}", flush=True)
                self.send_content(500, "text/plain; charset=utf-8", "请检查 Mac 上的 board.json".encode())
                return
            if not is_admin:
                import re
                body=re.sub(rb'<a\b[^>]*href="manage[^\"]*"[^>]*>.*?</a>',b'',body)
            self.send_content(200, "text/html; charset=utf-8", body)
        elif route in ("/device/index.html", "/device/offline.html"):
            file = ROOT / "device" / route.rsplit("/", 1)[1]
            self.send_content(200, "text/html; charset=utf-8", file.read_bytes())
        elif route.startswith("/mood/"):
            name = unquote(route[len("/mood/"):])
            path = MOODS / name
            if (
                name == Path(name).name
                and path.resolve().parent == MOODS
                and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif"}
                and path.is_file()
            ):
                self.send_content(200, mimetypes.guess_type(name)[0], path.read_bytes())
            else:
                self.send_error(404)
        elif route.startswith("/wallpaper/"):
            name = unquote(route[len("/wallpaper/"):])
            allowed = {item[0] for item in display_modes.WALLPAPERS}
            path = CODE_ROOT / 'wallpapers' / name
            if name in allowed and path.is_file():
                self.send_content(200, 'image/jpeg', path.read_bytes())
            else:
                self.send_error(404)
        else:
            self.send_error(404)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Kindle 今日看板")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8765, type=int)
    args = parser.parse_args()
    if not CONFIG.exists():
        parser.error('数据目录缺少 board.json，请先运行 init_data.py --data-dir 目录')
    source_worker = feeds.Worker(ROOT, os.environ['KINDLE_BOARD_FEED_URL']) if os.environ.get('KINDLE_BOARD_FEED_URL') else None
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        server.form_token = persistent_form_token(ROOT)
        server.access_path = os.environ.get("KINDLE_BOARD_ACCESS_CODE") or secrets.token_hex(12)
        display_host = args.host if args.host != "0.0.0.0" else "Mac的IPv4地址"
        print(f"http://{display_host}:{server.server_port}/{server.access_path}/", flush=True)
        Thread(target=run_feed, args=(update_weather,), daemon=True).start()
        if source_worker:
            Thread(target=run_feed, args=(lambda config: source_worker.tick(datetime.now(ZoneInfo(config['timezone']))),), daemon=True).start()
        server.serve_forever()
