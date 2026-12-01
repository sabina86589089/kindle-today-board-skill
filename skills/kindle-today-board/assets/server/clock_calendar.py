"""Calendar dates shared with the standalone clock's published lunar table."""
import calendar,json
from datetime import date
from html import escape
from pathlib import Path
DATA=json.loads(Path(__file__).with_name('clock_lunar_days.json').read_text())
ORIGIN=date.fromisoformat(DATA['origin'])

def rows(now):
    result=[]
    for week in calendar.monthcalendar(now.year,now.month):
        cells=[]
        for day in week:
            content=''
            if day:
                offset=(date(now.year,now.month,day)-ORIGIN).days
                lunar=DATA['days'][offset] if 0<=offset<len(DATA['days']) else ''
                content=str(day)+'<small class="lunar-day">'+escape(lunar)+'</small>'
            cells.append('<td'+(' class="today"' if day==now.day else '')+'>'+content+'</td>')
        result.append('<tr>'+''.join(cells)+'</tr>')
    return ''.join(result)
