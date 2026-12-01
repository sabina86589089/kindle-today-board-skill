"""Immersive, read-only desk displays for an older Kindle browser."""
import calendar
import clock_calendar
from html import escape
from pathlib import Path

REFRESH_JS = Path(__file__).with_name('refresh.js').read_text(encoding='utf-8')
TAB_CSS = ('.mode-tabs{position:absolute;z-index:4;top:0;left:2%;width:96%;'
           'display:table;table-layout:fixed;background:#fff;border-bottom:1px solid #222}'
           '.mode-tabs a{display:table-cell;text-align:center;font-size:16px;'
           'padding:10px 1px;color:#111;text-decoration:none;vertical-align:middle}'
           '.mode-tabs .selected{font-weight:bold;border-bottom:3px solid #111}'
           '.mode-tabs .screen-settings-link{width:38px;border-left:1px solid #aaa;'
           'padding:0;line-height:0}.mode-tabs svg{display:block;margin:auto}'
           '.mode-tabs .native-menu-space{display:table-cell;width:26px}')
LANDSCAPE_ICON = ('<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" '
                  'viewBox="0 0 28 28" aria-hidden="true"><rect x="2" y="6" '
                  'width="24" height="16" rx="1" fill="none" stroke="black" '
                  'stroke-width="2"/><path d="M11 19h6" stroke="black" stroke-width="2"/></svg>')
PORTRAIT_ICON = ('<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" '
                 'viewBox="0 0 28 28" aria-hidden="true"><rect x="6" y="2" '
                 'width="16" height="24" rx="1" fill="none" stroke="black" '
                 'stroke-width="2"/><path d="M11 23h6" stroke="black" stroke-width="2"/></svg>')

WALLPAPERS = (
    ('eiffel.jpg', '巴黎 · 埃菲尔铁塔'),
    ('forbidden-city.jpg', '北京 · 故宫'),
    ('taj-mahal.jpg', '阿格拉 · 泰姬陵'),
)


def shell(content, seconds, style, extra_script=''):
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Kindle 桌面显示</title><style>*{box-sizing:border-box}'
            'html,body{margin:0;width:100%;height:100%;background:#fff;color:#111}'
            'body{font-family:sans-serif}a{color:#111;text-decoration:none}' + TAB_CSS + style +
            '.lunar-day{display:block;font-size:12px;line-height:1.25;font-weight:normal}' +
            '</style></head><body><div class="board-content" data-refresh-seconds="' +
            str(seconds) + '">' + content + '</div><script>' + REFRESH_JS +
            '</script><script>' + extra_script + '</script></body></html>')


def wallpaper(now, offset=1, exit_mode='work'):
    offset = (offset - 1) % len(WALLPAPERS)
    index = (int(now.timestamp() // 3) + offset) % len(WALLPAPERS)
    image, title = WALLPAPERS[index]
    content = ('<a class="wallpaper" href="?mode=' + escape(exit_mode, quote=True) +
               '" aria-label="点击返回看板"><img src="wallpaper/' + image +
               '" alt="' + escape(title) + '"><img alt="" style="opacity:0"></a>')
    style = ('.board-content,.wallpaper{display:block;width:100%;height:100%;'
             'overflow:hidden}.wallpaper{position:relative}'
             '.wallpaper img{display:block;position:absolute;top:0;left:0;'
             'width:100%;height:100%;object-fit:cover;margin:0;'
             '-webkit-transition:opacity 1s ease;transition:opacity 1s ease}')
    images = '[' + ','.join('"wallpaper/' + name + '"' for name, _ in WALLPAPERS) + ']'
    script = ('(function(){var photos=' + images + ',index=' + str(index) +
              ',slots=document.querySelector(".wallpaper").getElementsByTagName("img"),'
              'active=0,busy=false;'
              'function next(){if(busy)return;busy=true;var following=(index+1)%photos.length;'
              'var incoming=slots[1-active],outgoing=slots[active];'
              'incoming.onload=function(){incoming.onload=null;incoming.style.opacity="1";'
              'outgoing.style.opacity="0";setTimeout(function(){active=1-active;'
              'index=following;busy=false},1100)};'
              'incoming.onerror=function(){busy=false};incoming.src=photos[following]}'
              'setInterval(next,3000)'
              '}());')
    return shell(content, 300, style, script)


def _metric(value, suffix=''):
    return '—' if value is None else f'{value:.0f}{suffix}'


def _weather_facts(details):
    if not details:
        return ''
    facts = (
        ('体感', _metric(details.get('feels_like'), '°C')),
        ('湿度', _metric(details.get('humidity'), '%')),
        ('风速', _metric(details.get('wind_kmh'), ' km/h')),
        ('今日降雨概率', _metric(details.get('rain_chance'), '%')),
        ('今日温度', _metric(details.get('today_low'), '°') + '–' +
         _metric(details.get('today_high'), '°')),
    )
    rows = ''.join('<tr><th scope="row">' + label + '</th><td>' + value +
                   '</td></tr>' for label, value in facts)
    return '<table class="weather-facts"><tbody>' + rows + '</tbody></table>'


def _upcoming(details):
    forecasts = (details or {}).get('upcoming', [])
    cards = []
    for index, item in enumerate(forecasts[:2]):
        label = '明天' if index == 0 else '后天'
        date = str(item.get('date', ''))[5:].replace('-', '/')
        condition = escape(str(item.get('condition', '天气')))
        temperature = (_metric(item.get('low'), '°') + '–' +
                       _metric(item.get('high'), '°'))
        rain = _metric(item.get('rain_chance'), '%')
        cards.append('<article class="forecast-card"><div><b>' + label + '</b> ' +
                     escape(date) + '</div><strong>' + condition + '</strong>' +
                     '<span>' + temperature + '</span><small>降雨 ' + rain +
                     '</small></article>')
    return '<div class="upcoming">' + ''.join(cards) + '</div>' if cards else ''


def clock(now, city, forecast, details=None, stale=False, tabs_html=''):
    headings = ''.join('<th>' + day + '</th>' for day in '一二三四五六日')
    rows = clock_calendar.rows(now)
    content = (tabs_html + '<main class="clock"><div class="clock-top">'
               '<a class="orientation-switch" href="?mode=clock&amp;view=clock-landscape" '
               'aria-label="横屏显示" title="横屏显示">' + LANDSCAPE_ICON + '</a>'
               '<div class="clock-date">' + now.strftime('%Y年%m月%d日') +
               ' · 星期' + '一二三四五六日'[now.weekday()] + '</div>'
               '<div class="clock-time">' + now.strftime('%H:%M') + '</div>'
               '<div class="clock-weather">' + escape(city) + ' · ' +
               escape(forecast) + '</div>' + _weather_facts(details) +
               ('<small>上次天气数据</small>' if stale else '') + '</div>'
               '<div class="clock-month"><h2>' + now.strftime('%Y年%m月') +
               '</h2><table><thead><tr>' + headings + '</tr></thead><tbody>' +
               rows + '</tbody></table></div></main>')
    style = ('html,body{overflow:hidden}'
             '.board-content{position:relative;width:100%;height:100%;'
             'padding:48px 18px 8px;overflow:hidden}'
             '.clock{height:100%;display:block;width:100%}'
             '.clock-top{position:relative;border-bottom:2px solid #111;'
             'text-align:center;padding:8px 0}'
             '.orientation-switch{position:absolute;right:0;top:0;display:block;'
             'width:40px;height:40px;padding:6px;line-height:0;background:#fff}'
             '.clock-date{font-size:17px;font-weight:bold}.clock-time{font-size:82px;'
             'font-weight:bold;line-height:1.05;letter-spacing:-4px;margin:6px 0}'
             '.clock-weather{font-size:16px;line-height:1.2}'
             '.weather-facts{width:100%;table-layout:fixed;border-collapse:collapse;'
             'margin:6px 0;font-size:13px}'
             '.weather-facts th,.weather-facts td{padding:4px 5px;vertical-align:middle}'
             '.weather-facts th{width:58%;text-align:left;font-size:14px;'
             'font-weight:normal;color:#555}'
             '.weather-facts td{text-align:right;font-size:18px;font-weight:bold}'
             '.clock-month h2{font-size:20px;margin:8px 0 4px;text-align:center}'
             '.clock-month table{width:100%;table-layout:fixed;border-collapse:collapse}'
             '.clock-month th{font-size:14px;padding:4px 0;border-bottom:1px solid #555}'
             '.clock-month td{text-align:center;font-size:19px;height:50px}'
             '.clock-month td.today{background:#111;color:#fff;font-weight:bold}'
             '@media(min-width:700px) and (min-height:900px){'
             '.mode-tabs a{font-size:20px;padding:12px 1px}'
             '.board-content{padding:60px 24px 10px}'
             '.clock-date{font-size:21px}.clock-time{font-size:98px}'
             '.clock-weather{font-size:20px}.weather-facts th{font-size:18px}'
             '.weather-facts td{font-size:22px}.weather-facts th,.weather-facts td{padding:5px}'
             '.clock-month h2{font-size:24px}.clock-month th{font-size:17px}'
             '.clock-month td{font-size:24px}}'
             '@media(max-height:700px){.board-content{padding-top:43px}'
             '.clock-time{font-size:72px}.weather-facts th,.weather-facts td{padding:2px 4px}'
             '.clock-month td{height:32px;font-size:17px}}'
             '@media(max-width:480px){.clock-date{font-size:15px}'
             '.clock-weather{font-size:15px}}')
    script = ('(function(){var board=document.querySelector(".board-content"),'
              'time=board.querySelector(".clock-time"),'
              'calendar=board.querySelector(".clock-month table"),'
              'rows=calendar.getElementsByTagName("tbody")[0].getElementsByTagName("tr"),'
              'cells=calendar.getElementsByTagName("td");'
              'function fit(){time.style.marginTop="";time.style.marginBottom="";'
              'for(var i=0;i<cells.length;i++)cells[i].style.height="";'
              'var height=window.innerHeight||document.documentElement.clientHeight;'
              'var free=Math.floor(height-22-calendar.getBoundingClientRect().bottom);'
              'var base=cells.length?cells[0].getBoundingClientRect().bottom-'
              'cells[0].getBoundingClientRect().top:38;'
              'if(free>4){var top=Math.min(24,Math.floor(free*.35));'
              'time.style.marginTop=(6+Math.floor(top/2))+"px";'
              'time.style.marginBottom=(6+top-Math.floor(top/2))+"px";'
              'var grow=Math.floor((free-top)/rows.length);'
              'for(var j=0;j<cells.length;j++)cells[j].style.height=(base+grow)+"px"}'
              'else if(free<0){var shrink=Math.max(-10,Math.floor(free/rows.length));'
              'for(var k=0;k<cells.length;k++)cells[k].style.height=Math.max(26,base+shrink)+"px"}}'
              'fit();window.addEventListener("resize",fit,false)}());')
    return shell(content, 60, style, script)


def clock_landscape(now, city, forecast, details=None, stale=False):
    """Landscape desk clock; rotate only when the device browser stays portrait."""
    headings = ''.join('<th>' + day + '</th>' for day in '一二三四五六日')
    rows = clock_calendar.rows(now)
    content = ('<main class="landscape-clock"><section class="landscape-left">'
               '<p class="landscape-date">' + now.strftime('%Y年%m月%d日') +
               ' · 星期' + '一二三四五六日'[now.weekday()] + '</p>'
               '<strong class="landscape-time">' + now.strftime('%H:%M') + '</strong>'
               '<p class="landscape-city">' + escape(city) + '</p>'
               '<p class="landscape-weather">' + escape(forecast) + '</p>' +
               _weather_facts(details) +
               '<p class="weather-source">Open-Meteo · ' +
               ('上次天气数据' if stale else '天气数据 ' +
                escape(str((details or {}).get('data_time', ''))[-5:])) + '</p>'
               '<a class="orientation-switch" href="?mode=clock&amp;view=clock" '
               'aria-label="竖屏显示" title="竖屏显示">' + PORTRAIT_ICON + '</a></section>'
               '<section class="landscape-right"><h2>' + now.strftime('%Y年%m月') +
               '</h2><table><thead><tr>' + headings + '</tr></thead><tbody>' +
               rows + '</tbody></table>' + _upcoming(details) + '</section></main>')
    style = ('.board-content{position:relative;width:100%;height:100%;overflow:hidden}'
             '.landscape-clock{width:100%;height:100%;display:table;table-layout:fixed;'
             'padding:28px}'
             '.board-content.rotated .landscape-clock{padding-left:55px}'
             '.landscape-left,.landscape-right{display:table-cell;vertical-align:top}'
             '.landscape-left{width:45%;vertical-align:middle;padding:8px 15px 8px 0;'
             'border-right:2px solid #111}.landscape-right{width:55%;padding:0 0 0 16px}'
             '.landscape-date{font-size:21px;margin:8px 0 17px;font-weight:bold;'
             'text-align:center}'
             '.landscape-time{display:block;font-size:106px;line-height:1.08;'
             'letter-spacing:-5px;margin:5px 0 28px;text-align:center}'
             '.landscape-city{font-size:27px;font-weight:bold;margin:10px 0 4px}'
             '.landscape-weather{font-size:20px;line-height:1.3;margin:0}'
             '.landscape-left .weather-facts{width:85%;table-layout:fixed;'
             'border-top:1px solid #777;border-bottom:1px solid #777;'
             'margin:14px 0 0;font-size:18px}'
             '.landscape-left .weather-facts th,.landscape-left .weather-facts td{padding:5px 3px}'
             '.landscape-left .weather-facts th{width:53%;text-align:left;font-size:17px;'
             'font-weight:normal;color:#555}'
             '.landscape-left .weather-facts td{text-align:right;font-size:22px;font-weight:bold}'
             '.weather-source{font-size:14px;color:#555;margin:9px 0 0 48px}'
             '.landscape-left .orientation-switch{position:absolute;bottom:28px;left:28px;'
             'display:block;width:40px;height:40px;padding:6px;line-height:0;background:#fff}'
             '.board-content.rotated .orientation-switch{left:55px}'
             '.landscape-right h2{text-align:center;font-size:25px;margin:4px 0 8px}'
             '.landscape-right table{width:100%;table-layout:fixed;border-collapse:collapse}'
             '.landscape-right th{font-size:18px;padding:5px 0;border-bottom:1px solid #555}'
             '.landscape-right td{text-align:center;font-size:24px;height:44px}'
             '.landscape-right td.today{background:#111;color:#fff;font-weight:bold}'
             '.upcoming{display:table;width:100%;table-layout:fixed;margin-top:11px;'
             'border-top:1px solid #555}.forecast-card{display:table-cell;width:50%;'
             'padding:8px 8px 0 3px;vertical-align:top}'
             '.forecast-card+ .forecast-card{border-left:1px solid #888;padding-left:12px}'
             '.forecast-card div{font-size:17px}.forecast-card strong{display:block;'
             'font-size:25px;margin:7px 0 2px}.forecast-card span{font-size:20px}'
             '.forecast-card small{display:block;font-size:14px;margin-top:5px}'
             '@media(max-width:650px){'
             '.landscape-weather{font-size:16px;white-space:nowrap}'
             '.landscape-left .weather-facts{width:100%}'
             '.landscape-left .weather-facts th{width:45%;font-size:16px}'
             '.landscape-left .weather-facts td{font-size:19px;white-space:nowrap}'
             '.weather-source{font-size:12px}}')
    script = ('(function(){var el=document.querySelector(".board-content"),'
              'calendar=el.querySelector(".landscape-right table"),'
              'upcoming=el.querySelector(".upcoming"),'
              'source=el.querySelector(".weather-source"),'
              'rows=calendar.getElementsByTagName("tbody")[0].getElementsByTagName("tr"),'
              'cells=calendar.getElementsByTagName("td");'
              'function fit(){var i;for(i=0;i<cells.length;i++)cells[i].style.height="";'
              'var end=upcoming?upcoming.offsetTop+upcoming.offsetHeight:'
              'calendar.offsetTop+calendar.offsetHeight;'
              'var free=el.clientHeight-28-end;'
              'var base=cells.length?cells[0].offsetHeight:44;'
              'var grow=Math.floor(free/rows.length);'
              'if(grow>0){for(i=0;i<cells.length;i++)cells[i].style.height=(base+grow)+"px"}'
              'else if(grow<0){for(i=0;i<cells.length;i++)'
              'cells[i].style.height=Math.max(27,base+grow)+"px"}}'
              'function orient(){var w=window.innerWidth||document.documentElement.clientWidth;'
              'var h=window.innerHeight||document.documentElement.clientHeight;'
              'if(w<h){var prop=typeof el.style.webkitTransform!=="undefined"?'
              '"webkitTransform":(typeof el.style.transform!=="undefined"?"transform":null);'
              'if(prop){el.style.position="absolute";el.style.left=w+"px";'
              'el.style.top="0px";el.style.width=h+"px";el.style.height=w+"px";'
              'el.style.webkitTransformOrigin="0 0";el.style.transformOrigin="0 0";'
              'el.style[prop]="rotate(90deg)";'
              'if(el.className.indexOf("rotated")<0)el.className+=" rotated"}}'
              'else{el.className=el.className.replace(/ rotated/g,"");'
              'el.style.position="relative";'
              'el.style.left="0px";el.style.width="100%";el.style.height="100%";'
              'el.style.webkitTransform="";el.style.transform=""}}'
              'function layout(){orient();fit()}'
              'layout();window.addEventListener("resize",layout,false)}());')
    return shell(content, 60, style, script)
