"""Customer-facing weather location selection for one personal space."""
import json
from html import escape
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import devices

SEARCH = 'https://geocoding-api.open-meteo.com/v1/search'
PLACE = 'https://geocoding-api.open-meteo.com/v1/get'


def fetch(url):
    with urlopen(url, timeout=5) as response:
        return json.load(response)


def search(query):
    query = query.strip()
    if not 2 <= len(query) <= 80:
        raise ValueError('请输入至少两个字的城市名称')
    data = fetch(SEARCH + '?' + urlencode({'name': query, 'count': 5, 'language': 'zh'}))
    if not isinstance(data, dict) or data.get('error'):
        raise ValueError('暂时无法查询城市，请稍后重试')
    return [item for item in data.get('results', []) if isinstance(item, dict) and str(item.get('id', '')).isdigit()]


def choose(root, identifier):
    if not identifier.isascii() or not identifier.isdecimal() or len(identifier) > 12:
        raise ValueError('城市选择无效，请重新搜索')
    place = fetch(PLACE + '?' + urlencode({'id': identifier}))
    try:
        name = str(place['name']).strip()
        latitude, longitude = float(place['latitude']), float(place['longitude'])
        timezone = str(place['timezone'])
        ZoneInfo(timezone)
        if not name or not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            raise ValueError()
    except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError):
        raise ValueError('城市资料不完整，请重新选择') from None
    path = root / 'board.json'
    config = json.loads(path.read_text(encoding='utf-8'))
    config['weather'] = {'city': name, 'latitude': latitude, 'longitude': longitude}
    config['timezone'] = timezone
    temporary = root / 'board.json.new'
    temporary.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)
    return name


def page(root, csrf, results=None, query='', message=''):
    config = json.loads((root / 'board.json').read_text(encoding='utf-8'))
    city = config.get('weather', {}).get('city') or '尚未设置'
    html = devices.STYLE + '<a href="manage">← 返回场景设置</a><h1>设置天气城市</h1>'
    html += '<p>当前城市：<b>' + escape(city) + '</b></p><p class="muted">选择城市后，天气会按该城市的坐标更新；日期使用当地时区。已有安排不会删除。</p>'
    if message:
        html += '<p role="status">' + escape(message) + '</p>'
    html += '<form method="post" action="location">' + devices.field('csrf', csrf) + devices.field('action', 'search')
    html += '<label>搜索城市<input name="query" maxlength="80" value="' + escape(query, quote=True) + '" placeholder="例如：南京、上海、苏州" required></label><button>查找城市</button></form>'
    if results is not None:
        html += '<section><h2>选择搜索结果</h2>'
        if not results:
            html += '<p>没有找到匹配的城市，请输入更完整的地名。</p>'
        for item in results:
            label = ' · '.join(str(item.get(key, '')) for key in ('name', 'admin1', 'country') if item.get(key))
            html += '<form method="post" action="location">' + devices.field('csrf', csrf) + devices.field('action', 'choose') + devices.field('id', str(item['id']))
            html += '<button>' + escape(label) + '</button></form>'
        html += '</section>'
    return html + '<p class="muted">地点搜索与天气数据来自 Open-Meteo。</p></html>'
