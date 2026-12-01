"""Small, server-rendered family planner for old Kindle WebKit."""
import json
import secrets
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from threading import RLock
from urllib.parse import urlencode

MEMBERS = {'all':'全家', 'me':'我', 'partner':'先生', 'child':'孩子', 'parents':'父母'}
MODES = {'work':'工作', 'family':'家庭', 'study':'学习', 'leisure':'休闲', 'elders':'长辈', 'door':'出门', 'invest':'投资'}
DISPLAY_MODES = {'clock':'时钟'}
TAB_MODES = dict(MODES, **DISPLAY_MODES)
VISIBLE_TAB_MODES = {key:label for key,label in TAB_MODES.items() if key!='leisure'}
DEFAULT_SCENES = ['work','family','study','clock']
SCENE_HINTS = {
 'invest':('模拟演示','虚构股票与持仓，尚未接入行情服务。'),
 'family':('日常提示','共用的安排放在这里：接送、采购、家务和要带的物品。'),
 'study':('学习建议','先完成当天任务，再整理一处错题；结束后检查明天的用品。'),
 'elders':('生活提示','出门先看天气，随身带好钥匙和手机；有安排时提前留出时间。'),
 'door':('出门检查','钥匙、手机、随身物品；出门前再检查门窗和电器。'),
 'leisure':('休闲短句','留一点时间，做一件自己喜欢的小事。'),
 'work':('工作偏好','先完成最接近交付的事项，再展开下一件事。')}

MODULES = {
 'invest': {'portfolio':'持仓总览','holdings':'我的持仓','source':'投资观察'},
 'work': {'weather':'天气','focus':'今日重点','topics':'运营选题','projects':'项目进展','news':'行业动态','quote':'每日一句'},
 'family': {'weather':'天气','tasks':'今日安排','guide':'固定提示','tomorrow':'明日安排','message':'家庭留言'},
 'study': {'weather':'天气','tasks':'学习任务','timetable':'今日课表','guide':'学习提示','tomorrow':'明日准备','message':'家庭留言'},
 'elders': {'weather':'天气','tasks':'今日提醒','guide':'生活提示','tomorrow':'明日安排','message':'家人留言'},
 'door': {'weather':'天气','tasks':'出行安排','guide':'必带与检查','tomorrow':'明日出行'},
 'leisure': {'weather':'天气','photos':'照片或日历','quote':'每日短句'}
}
REPEATS = {'once':'仅当天','daily':'每天','weekdays':'周一至周五','weekends':'周末','weekly':'每周指定日'}

def modules_for(data, mode):
    configured=data.get('scene_content',{}).get(mode,{}).get('modules')
    return list(MODULES[mode]) if configured is None else [k for k in configured if k in MODULES[mode]]

def courses_for(data, day):
    return sorted([c for c in data.get('courses',[]) if c['weekday']==day.weekday()
                   and c.get('start', '0000-00-00')<=day.isoformat()
                   and (not c.get('end') or day.isoformat()<=c['end'])],key=lambda c:c['time'])

def repeat_label(task):
    if task.get('repeat')=='weekly': return '每周'+ '、'.join('一二三四五六日'[n] for n in task.get('weekdays',[]))
    return REPEATS.get(task.get('repeat'),'仅当天')

LOCK = RLock()

def read(root):
    try:
        data=json.loads((root/'family.json').read_text())
        if not isinstance(data.get('tasks'),list): raise ValueError('invalid tasks')
        return data
    except FileNotFoundError:
        return {'tasks':[], 'message':''}

def add_photo(root, raw):
    if not 0 < len(raw) <= 4*1024*1024: raise ValueError('照片请小于4MB')
    if raw.startswith(b'\x89PNG\r\n\x1a\n'): suffix='.png'
    elif raw.startswith(b'\xff\xd8\xff'): suffix='.jpg'
    else: raise ValueError('请选择PNG或JPEG图片')
    directory=root/'moods';directory.mkdir(exist_ok=True)
    target=directory/('photo-'+secrets.token_hex(8)+suffix)
    target.write_bytes(raw)
    return target.name

def save(root, data):
    target=root/'family.json';temp=root/'family.json.new'
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    temp.replace(target)

def due(task, day):
    if task.get('date') and day.isoformat() < task['date']: return False
    if task.get('end') and day.isoformat()>task['end']: return False
    if task.get('repeat')=='weekly': return day.weekday() in task.get('weekdays',[])
    if task.get('repeat')=='daily': return True
    if task.get('repeat')=='weekdays': return day.weekday()<5
    if task.get('repeat')=='weekends': return day.weekday()>=5
    return task.get('date')==day.isoformat()

def tasks_for(data, day, mode, member='all'):
    return sorted([t for t in data['tasks'] if t.get('mode')==mode and due(t,day)
                   and (member=='all' or t.get('member') in ('all',member))],key=lambda t:t.get('time') or '99:99')

def active_scenes(data):
    selected = data.get('scenes', DEFAULT_SCENES)
    return [k for k in selected if k in VISIBLE_TAB_MODES][:5] or DEFAULT_SCENES

def scene_label(data, mode):
    return data.get('scene_content', {}).get(mode, {}).get('label') or TAB_MODES[mode]

def scene_note(data, mode):
    return data.get('scene_content', {}).get(mode, {}).get('note', SCENE_HINTS[mode][1])

def tabs(mode, data=None):
    data=data or {}
    return '<nav class="mode-tabs">'+''.join('<a class="'+('selected' if k==mode else '')+'" href="?mode='+k+('&amp;from='+mode if k=='wallpaper' and mode in TAB_MODES and mode!='wallpaper' else '')+'">'+escape(scene_label(data,k))+'</a>' for k in active_scenes(data))+'<a class="screen-settings-link" href="screen-settings" aria-label="设置" title="设置"><svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 3h6l.5 3 2 1.2 2.8-1 3 5-2.3 2v2.3l2.3 2-3 5-2.8-1-2 1.2L15 24H9l-.5-3.3-2-1.2-2.8 1-3-5 2.3-2v-2.3l-2.3-2 3-5 2.8 1 2-1.2Z" transform="translate(1 -1) scale(.9)" fill="none" stroke="black" stroke-width="1.6"/><circle cx="12" cy="12" r="3.2" fill="none" stroke="black" stroke-width="1.6"/></svg></a><span class="native-menu-space" aria-hidden="true"></span></nav>'


def apply(root, form, today):
    with LOCK:
        data=read(root);action=form.get('action','')
        if action in ('add','edit'):
            title=form.get('title','').strip()
            if not title or len(title)>60: raise ValueError('事项请填写1–60字')
            member=form.get('member','all'); mode=form.get('mode','family')
            repeat=form.get('repeat','once');date=form.get('date') or today.isoformat()
            if member not in MEMBERS or mode not in ('family','study','elders','door'): raise ValueError('成员或模式无效')
            if repeat not in REPEATS: raise ValueError('重复规则无效')
            datetime.strptime(date,'%Y-%m-%d')
            time=form.get('time','')
            if time: datetime.strptime(time,'%H:%M')
            days=[i for i in range(7) if form.get('weekday_'+str(i))=='1']
            if repeat=='weekly' and not days: raise ValueError('请至少选择一个星期')
            end=form.get('end','')
            if end:
                datetime.strptime(end,'%Y-%m-%d')
                if end<date: raise ValueError('结束日期不能早于开始日期')
            task=dict(end=end,weekdays=days,id=secrets.token_hex(6),title=title,member=member,mode=mode,repeat=repeat,date=date,time=time,highlight=form.get('highlight')=='1',done=[])
            if action=='edit':
                old=next((t for t in data['tasks'] if t['id']==form.get('id')),None)
                if old is None: raise ValueError('事项已不存在')
                task.update(id=old['id'],done=old.get('done',[]))
                data['tasks'][data['tasks'].index(old)]=task
            else: data['tasks'].append(task)
        elif action in ('toggle','delete'):
            task=next((t for t in data['tasks'] if t['id']==form.get('id')),None)
            if task is None: raise ValueError('事项已不存在')
            if action=='delete': data['tasks'].remove(task)
            else:
                if not due(task,today): raise ValueError('这条不是今日计划，请刷新页面')
                stamp=today.isoformat();done=task.setdefault('done',[])
                if stamp in done: done.remove(stamp)
                else: done.append(stamp)
                task['done']=sorted(done)[-90:]
        elif action=='scenes':
            selected=[form.get('slot'+str(i),'') for i in range(1,6)]
            selected=[k for k in selected if k]
            if not selected or any(k not in VISIBLE_TAB_MODES for k in selected) or len(set(selected)) != len(selected):
                raise ValueError('请选择1–5个不同的场景')
            data['scenes']=selected
        elif action=='scene_content':
            mode=form.get('mode','')
            if mode not in MODES: raise ValueError('场景无效')
            label=form.get('label','').strip() or MODES[mode]
            note=form.get('note','').strip()
            if len(label)>4 or len(note)>80: raise ValueError('Tab名称最多4字，提示最多80字')
            settings=data.setdefault('scene_content',{}).setdefault(mode,{})
            settings.update(label=label,note=note)
            if form.get('modules_present')=='1':
                selected=[k for k in MODULES[mode] if form.get('module_'+k)=='1']
                if not selected: raise ValueError('至少保留一个内容模块')
                settings['modules']=selected
        elif action=='course_add':
            title=form.get('title','').strip(); materials=form.get('materials','').strip()
            day=int(form.get('weekday','-1'));time=form.get('time','')
            start=form.get('start') or today.isoformat();end=form.get('end','')
            if not title or len(title)>30 or len(materials)>80 or day not in range(7): raise ValueError('请填写课程、星期，课程名最多30字，用品最多80字')
            datetime.strptime(time,'%H:%M');datetime.strptime(start,'%Y-%m-%d')
            if end:
                datetime.strptime(end,'%Y-%m-%d')
                if end<start: raise ValueError('结束日期不能早于开始日期')
            data.setdefault('courses',[]).append(dict(id=secrets.token_hex(6),title=title,weekday=day,time=time,start=start,end=end,materials=materials))
        elif action=='course_delete':
            data['courses']=[c for c in data.get('courses',[]) if c['id']!=form.get('id')]
        elif action=='message': data['message']=form.get('message','').strip()[:120]
        else: raise ValueError('操作无效')
        save(root,data)

def hidden(name,value): return '<input type="hidden" name="'+name+'" value="'+escape(str(value),quote=True)+'">'

def render(root, now, mode, member, page, csrf, forecast, quote, item="", city="南京"):
    data=read(root);today=now.date();member='all';modules=modules_for(data,mode)
    head='<header class="desk-header"><p>'+now.strftime('%m月%d日')+' · 周'+'一二三四五六日'[now.weekday()]+'</p>'+('<p class="desk-weather">'+escape(city)+' · '+escape(forecast)+'</p>' if 'weather' in modules else '')+'</header>'

    if mode=='invest':
        import investment
        return investment.render(modules,item,page)
    if mode=='leisure':
        images=sorted(p.name for p in (root/'moods').glob('*') if p.suffix.lower() in ('.png','.jpg','.jpeg'))
        from urllib.parse import quote as urlquote
        art=('<img class="relax-image" src="mood/'+urlquote(images[(today.toordinal()+page-1)%len(images)])+'">') if images else '<div class="quiet-date">'+now.strftime('%d')+'<small>'+now.strftime('%Y · %m')+'</small></div>'
        leisure_quotes=['留一点时间，做一件自己喜欢的小事。','把手机放一会儿，看看窗外。','一张照片，也能留住平常的一天。','今天也可以慢慢吃一顿饭。','给家人留一句简单的问候。','翻几页书，让思绪走远一点。','忙完这一段，记得起身走走。']
        switch=('<a class="button" href="?mode=leisure&amp;page='+str(page+1)+'">换一张</a>' if images else '<a class="button" href="manage?scene=leisure">添加照片</a>')
        if 'photos' not in modules: art='';switch=''
        highlighted=sorted((t for t in data['tasks'] if t.get('highlight') and due(t,today)),key=lambda t:(today.isoformat() in t.get('done',[]),t.get('time') or '99:99'))
        focus_block=('<p class="leisure-focus"><small>今天的重点</small><b>'+escape(highlighted[0]['title'][:36])+('…' if len(highlighted[0]['title'])>36 else '')+'</b></p>') if highlighted and 'photos' in modules else ''
        quote_text=data.get('scene_content',{}).get('leisure',{}).get('note') or leisure_quotes[today.toordinal()%len(leisure_quotes)]
        if item=='quote': return head+'<article><h2>今日短句</h2><p>'+escape(quote_text)+'</p></article><a class="button" href="?mode=leisure">返回休闲</a>'
        quote_block=('<p class="relax-quote"><a style="color:inherit;text-decoration:none" href="?mode=leisure&amp;item=quote">'+escape(quote_text[:36]+('…' if len(quote_text)>36 else ''))+'</a></p>') if 'quote' in modules else ''
        return '<div class="leisure-view">'+head+art+focus_block+quote_block+'<nav>'+switch+'<a class="button" href="manage?scene=leisure">场景设置</a></nav>'+('' if images or 'photos' not in modules else '<p class="muted">尚未添加照片，当前显示日期。</p>')+'</div>'
    if item=='tomorrow':
        day=today+timedelta(days=1)
        entries=[(t.get('time') or '明日',t['title']) for t in tasks_for(data,day,mode)]
        if mode=='study':
            entries=[(c['time']+' '+c['title'],c.get('materials') or '未设置用品') for c in courses_for(data,day)]+entries
        total=max(1,len(entries));page=min(max(1,page),total)
        content='<h2>明天提前看 · '+day.strftime('%m月%d日')+'</h2>'
        for label,title in entries[page-1:page]:
            content+='<article><p class="muted">'+escape(label)+'</p><p>'+escape(title)+'</p></article>'
        if not entries: content+='<p>明天暂无已录入安排。</p>'
        content+='<nav><a class="button" href="?mode='+mode+'">返回'+MODES[mode]+'</a>'
        content+=''.join('<a class="button" href="?'+urlencode({'mode':mode,'item':'tomorrow','page':n})+'">'+label+'</a>' for n,label in ((page-1,'上一页'),(page+1,'下一页')) if 1<=n<=total)
        return head+content+'</nav>'
    if item=='timetable':
        courses=courses_for(data,today);size=1;total=max(1,(len(courses)+size-1)//size);page=min(max(page,1),total)
        content='<h2>今日课表</h2>'
        for c in courses[(page-1)*size:page*size]:
            content+='<div class="course-detail"><b>'+escape(c['time']+' '+c['title'])+'</b><p>'+escape((c.get('materials') or '未设置用品')[:80])+'</p></div>'
        if not courses: content+='<p>今天没有已设置的课程。</p>'
        content+='<nav><a class="button" href="?mode=study">返回学习</a>'+''.join('<a class="button" href="?mode=study&amp;item=timetable&amp;page='+str(n)+'">'+label+'</a>' for n,label in ((page-1,'上一页'),(page+1,'下一页')) if 1<=n<=total)+'</nav>'
        return head+content

    if item == 'guide':
        return head+'<article><h2>'+SCENE_HINTS[mode][0]+'</h2><p>'+escape(scene_note(data,mode))+'</p></article><a class="button" href="?mode='+mode+'">返回场景</a>'
    if item == 'note':
        return head+'<article><h2>家庭留言</h2><p>'+escape(data.get('message') or '暂无留言')+'</p></article><a class="button" href="?mode='+mode+'">返回计划</a>'
    if item:
        task=next((t for t in data['tasks'] if t['id']==item and t['mode']==mode),None)
        if task:
            return head+'<article><h2>'+escape(task['title'])+'</h2><p>'+MEMBERS[task['member']]+' · '+escape(task.get('time') or '未指定时间')+'</p><p>'+repeat_label(task)+'</p></article><a class="button" href="?'+urlencode({'mode':mode,'member':member,'page':page})+'">返回计划</a>'

    preview_limit=18 if mode=='elders' else (60 if mode=='study' else 30)
    card_limit=18 if mode=='elders' else 28
    rows=tasks_for(data,today,mode,member); completed=sum(today.isoformat() in t.get('done',[]) for t in rows)
    if (mode=='study' and rows and set(modules).issubset({'weather','tasks'})
            and all(t.get('import_source')=='handwritten-study-2026-11-18' and t.get('period') for t in rows)):
        rows=sorted(rows,key=lambda t:t.get('plan_order',99))
        style='<style>.study-daily{margin-top:8px}.study-daily h2{font-size:24px;margin:0 0 4px}.study-daily .muted{margin:0 0 5px}.study-plan{width:100%;table-layout:fixed;border-collapse:collapse}.study-plan th{text-align:left;font-size:21px;padding:7px 3px 3px;border-bottom:1px solid #555}.study-plan td{border-bottom:1px solid #bbb;padding:5px 3px;font-size:19px;line-height:1.15;vertical-align:middle}.study-plan tr:last-child td{border-bottom:0}.study-plan .study-time{font-size:16px;color:#444;white-space:nowrap}.study-plan .study-action{text-align:right}.study-plan .study-action form{margin:0}.study-plan .study-action button{margin:0;padding:4px 5px;font-size:14px;background:white;border:1px solid #555}.study-plan .finished{text-decoration:line-through;color:#777}.study-daily .scene-footer{margin-top:6px}@media(max-width:480px){.study-plan td{font-size:17px;padding-top:4px;padding-bottom:4px}.study-plan .study-time{font-size:14px}.study-plan th{font-size:19px;padding-top:5px}}</style>'
        content='<section class="study-daily"><h2>今日学习安排</h2><p class="muted">'+str(completed)+' / '+str(len(rows))+' 项完成</p><table class="study-plan"><colgroup><col width="31%"><col width="55%"><col width="14%"></colgroup>'
        period=''
        for task in rows:
            if task['period']!=period:
                period=task['period'];content+='<tr><th colspan="3">'+escape(period)+'</th></tr>'
            done=today.isoformat() in task.get('done',[])
            content+='<tr><td class="study-time">'+escape(task.get('time_label') or task.get('time') or '—')+'</td><td'+(' class="finished"' if done else '')+'>'+escape(task['title'])+'</td><td class="study-action"><form method="post" action="family/action">'+hidden('csrf',csrf)+hidden('action','toggle')+hidden('id',task['id'])+hidden('return','?mode=study')+'<button type="submit">'+('撤销' if done else '完成')+'</button></form></td></tr>'
        content+='</table><footer class="scene-footer"><a class="more" href="manage?scene=study">场景设置 →</a></footer></section>'
        return '<div class="scene-study scene-view">'+head+style+content+'</div>'
    page_size=1 if mode=='elders' or (mode=='study' and 'timetable' in modules) else (3 if mode=='study' else 2)
    pages=max(1,(len(rows)+page_size-1)//page_size);page=min(max(1,page),pages)
    content='<h2>'+{'study':'专注这一项','family':'今天的安排','elders':'今天记得','door':'出门前看一眼'}[mode]+'</h2><p class="muted">'+str(completed)+' / '+str(len(rows))+' 项完成</p>'
    for task in rows[(page-1)*page_size:page*page_size]:
        done=today.isoformat() in task.get('done',[])
        ret='?'+urlencode({'mode':mode,'member':member,'page':page})
        content+='<form class="plan-row" method="post" action="family/action">'+hidden('csrf',csrf)+hidden('action','toggle')+hidden('id',task['id'])+hidden('return',ret)+'<button class="done-button" type="submit">'+('撤销' if done else '完成')+'</button><small>'+escape(task.get('time') or '今日')+' · '+MEMBERS[task['member']]+'</small><b'+(' class="finished"' if done else '')+'><a href="?'+urlencode({'mode':mode,'member':member,'page':page,'item':task['id']})+'">'+escape(task['title'] if len(task['title'])<=preview_limit else task['title'][:preview_limit-1]+'…')+'</a></b></form>'
    if not rows: content+='<div class="empty-plan"><b>'+{'study':'今日尚无已设置的学习任务','family':'今天暂无已设置的日程','elders':'今天暂无已设置的提醒','door':'今天暂无已设置的出行'}[mode]+'</b><p>固定事项设置一次，以后按日期自动出现。</p><a class="more" href="manage?scene='+mode+'#plans">设置这个场景 →</a></div>'
    if pages>1:
        content+='<nav>'+''.join('<a class="button" href="?'+urlencode({'mode':mode,'member':member,'page':n})+'">'+label+'</a>' for n,label in ((page-1,'上一页'),(page+1,'下一页')) if 1<=n<=pages)+'<span class="muted">'+str(page)+' / '+str(pages)+'</span></nav>'
    if 'tasks' not in modules: content=''
    main=content
    cards=[]
    if mode=='study' and 'timetable' in modules:
        courses=courses_for(data,today)
        summary='；'.join(c['time']+' '+c['title'] for c in courses[:2]) or '今天没有已设置的课程'
        cards.append('<section class="scene-card"><h3>今日课表 · '+str(len(courses))+'节</h3><a href="?mode=study&amp;item=timetable">'+escape(summary[:45]+('…' if len(summary)>45 else ''))+' →</a></section>')
    note_text=scene_note(data,mode)
    if note_text and 'guide' in modules:
        cards.append('<section class="scene-card guide-card"><h3>'+SCENE_HINTS[mode][0]+'</h3><a href="?'+urlencode({'mode':mode,'item':'guide'})+'">'+escape(note_text[:card_limit]+('…' if len(note_text)>card_limit else ''))+'</a></section>')
    tomorrow=tasks_for(data,today+timedelta(days=1),mode,member)
    tomorrow_text='；'.join(t['title'] for t in tomorrow[:2])
    if mode=='study':
        courses=courses_for(data,today+timedelta(days=1))
        tomorrow_text='；'.join(c.get('materials') or c['title'] for c in courses[:2]) or tomorrow_text
    tomorrow_text=tomorrow_text or '暂无已录入安排'
    note=data.get('message') or '暂无家庭留言'
    if 'tomorrow' in modules:
        cards.append('<section class="scene-card"><h3>'+('明日书包' if mode=='study' else '明天提前看')+'</h3><a href="?'+urlencode({'mode':mode,'item':'tomorrow'})+'">'+escape(tomorrow_text[:card_limit]+('…' if len(tomorrow_text)>card_limit else ''))+'</a></section>')
    if 'message' in modules:
        cards.append('<section class="scene-card"><h3>家庭留言</h3><a href="?'+urlencode({'mode':mode,'item':'note'})+'">'+escape(note[:card_limit]+('…' if len(note)>card_limit else ''))+'</a></section>')
    # Study keeps its timetable beside the main task, with quieter cards below.
    # Table layout works on the device's older WebKit without CSS Grid.
    side=''.join(cards)
    if mode in ('family','study','door') and main and side:
        content='<table class="scene-layout"><tr><td class="scene-primary">'+main+'</td><td class="scene-secondary">'+side+'</td></tr></table>'
    else:
        content='<div class="scene-stack">'+main+side+'</div>'
    content+='<footer class="scene-footer"><a class="more" href="manage?scene='+mode+'">场景设置 →</a></footer>'
    return '<div class="scene-'+mode+' '+('elder-view' if mode=='elders' else 'scene-view')+'">'+head+content+'</div>'

def manage(root,today,csrf,scene=''):
    from settings import render as render_settings
    return render_settings(root,today,csrf,scene)

CSS='''


.mode-tabs{display:table;width:100%;table-layout:fixed;margin:0 0 12px;border-bottom:1px solid #222}
.mode-tabs a{display:table-cell;text-align:center;color:#111;text-decoration:none;font-size:17px;padding:9px 0}
.mode-tabs .screen-settings-link{width:40px;padding:0;vertical-align:middle;line-height:0;border-left:1px solid #aaa}.mode-tabs .screen-settings-link svg{display:block;margin:0 auto}.mode-tabs .native-menu-space{display:table-cell;width:32px}.mode-tabs .selected{font-weight:bold;border-bottom:3px solid #111}
.course-detail{padding:12px 0;border-bottom:1px solid #aaa}.course-detail b{font-size:21px}.course-detail p{font-size:17px;margin-top:7px}.scene-view h2,.elder-view h2{margin-top:8px}.scene-guide{padding:6px 0;border-bottom:1px solid #aaa}.scene-guide h3{font-size:13px;color:#555}.scene-guide a{font-size:16px;line-height:1.4;color:#222;text-decoration:none}.elder-view .plan-row b{font-size:25px}.elder-view .desk-weather{font-size:21px}
.plan-row a{color:#111;text-decoration:none}.plan-row{padding:7px 0;border-bottom:1px solid #aaa;min-height:73px}.plan-row b{display:block;font-size:20px;line-height:1.3;margin-right:58px}.plan-row small{font-size:13px}.done-button{float:right;margin-top:10px;border:1px solid #222;background:white;padding:8px;font-size:14px}.finished{text-decoration:line-through;color:#555}
.family-bottom{width:100%;table-layout:fixed;margin:8px 0;border-top:1px solid #777}.family-bottom td{vertical-align:top;width:50%;padding:0 10px 5px 0}.family-bottom a{color:#222;text-decoration:none;font-size:15px}.family-bottom h3{font-size:13px;color:#555;margin:7px 0 4px}.family-bottom p{font-size:15px}.empty-plan{padding:22px 8px;line-height:1.6}.empty-plan p{font-size:16px;margin-top:10px}
.quiet-date{font-size:110px;text-align:center;padding:25px 0 10px}.quiet-date small{display:block;font-size:20px}.relax-quote{text-align:center;font-size:25px;line-height:1.7;padding:20px 15px}.relax-image{display:block;max-width:100%;height:260px;object-fit:contain;margin:15px auto}
.board-content{padding-top:4px;padding-bottom:4px}.mode-tabs~.desk-header p{margin-bottom:5px}.desk-grid{margin-top:10px}.focus-tile{height:180px}.tile{padding:10px}.tile h3{margin-bottom:10px}.focus-link{font-size:23px;line-height:1.4}.topic-card,.project-card{margin-bottom:10px}.hint{margin-top:12px}
@media(max-width:480px){.mode-tabs a{font-size:16px;padding:7px 0}.focus-link{font-size:21px}.topic-card span{font-size:15px}.tile{padding:10px}.plan-row b{font-size:19px}.family-bottom{margin-top:8px}}
@media(min-height:680px){.tile{vertical-align:middle}.focus-link{font-size:26px}.topic-card span{font-size:20px}.project-card span{font-size:17px}.news-card b{font-size:23px}.plan-row b{font-size:23px}.scene-guide a{font-size:18px}.family-bottom p,.family-bottom a{font-size:17px}}
.extra-row{display:none}
@media(min-height:740px){.extra-row{display:block}.news-card b{font-size:21px}.news-card.extra-row b{font-size:17px}.news-card.extra-row{margin-top:18px}.news-card.extra-row small{margin-top:5px}}
'''

CSS += """
.scene-layout{width:100%;table-layout:fixed;border-collapse:collapse;margin-top:12px}
.scene-layout td{vertical-align:top}
.scene-primary{width:55%;padding:14px 16px 12px 0;border-right:1px solid #777}
.scene-secondary{width:45%;padding:0 0 0 16px}
.scene-card{padding:14px 0;border-bottom:1px solid #aaa;word-wrap:break-word}
.scene-card:last-child{border-bottom:0}
.scene-card h3{font-size:13px;font-weight:normal;color:#444;margin:0 0 9px}
.scene-card a{font-size:18px;line-height:1.55;color:#111;text-decoration:none;display:block}
.scene-primary h2{font-size:22px;margin:0 0 9px}
.scene-primary .plan-row{padding:15px 0;min-height:120px}
.scene-primary .plan-row b{font-size:22px;line-height:1.5;margin-right:0;clear:both;padding-top:7px}
.scene-primary .done-button{float:none;display:block;margin:10px 0 0;padding:8px 18px}
.scene-primary .plan-row{position:relative;padding-bottom:53px}
.scene-primary .done-button{position:absolute;bottom:9px;left:0}
.scene-primary .empty-plan{padding:18px 0;font-size:22px;line-height:1.5}
.scene-primary .empty-plan p{font-size:15px;line-height:1.6}
.scene-primary .button{font-size:13px;padding:8px 6px}
.scene-footer{border-top:1px solid #777;margin-top:12px;padding:10px 0 2px;text-align:right}
.scene-study .scene-primary{width:57%}.scene-study .scene-secondary{width:43%}
.scene-study .scene-primary .plan-row b{font-size:26px}
.scene-door .scene-primary{width:48%}.scene-door .scene-secondary{width:52%}
.scene-door .guide-card a{font-size:23px;line-height:1.65}
.scene-door .desk-weather{font-size:23px;font-weight:bold}
.scene-stack .scene-card{padding:14px 0}.scene-stack .scene-card a{font-size:22px}
.elder-view .desk-header p{font-size:23px}.elder-view h2{font-size:26px}
.elder-view .plan-row{padding:18px 0;min-height:120px}.elder-view .plan-row b{font-size:30px}
.elder-view .plan-row small{font-size:19px}.elder-view .done-button{font-size:19px;padding:12px}
.elder-view .scene-card h3{font-size:18px}.elder-view .scene-card a{font-size:24px}
.leisure-view .desk-header{border-bottom:0;text-align:center;padding:0}
.leisure-focus{margin:8px auto;padding:9px 12px;border-top:1px solid #888;border-bottom:1px solid #888;text-align:center;max-width:520px}.leisure-focus small{display:block;font-size:13px}.leisure-focus b{display:block;font-size:21px;line-height:1.35}
.leisure-view .desk-header p{font-size:14px}
.leisure-view .relax-image{height:300px;margin:12px auto;max-width:100%}
.leisure-view .relax-quote{font-size:21px;padding:12px 10px;line-height:1.5}
.leisure-view nav{text-align:center}.leisure-view>.muted{text-align:center}
@media(max-height:680px){
.scene-card{padding:9px 0}.scene-card a{font-size:16px;line-height:1.4}
.scene-card h3{margin-bottom:6px}.scene-primary{padding-top:9px}
.scene-primary .plan-row b{font-size:20px}.scene-study .scene-primary .plan-row b{font-size:23px}
.scene-primary .empty-plan{font-size:19px}.scene-primary .plan-row{min-height:108px}
.scene-door .guide-card a{font-size:20px}.scene-footer{padding-top:7px;margin-top:8px}
.elder-view .scene-card{padding:8px 0}.elder-view .scene-card a{font-size:21px}
.leisure-view .relax-image{height:230px}.leisure-view .relax-quote{font-size:19px}
}
"""

CSS += """
.elder-view .scene-card{padding:10px 0}.elder-view .scene-card h3{margin-bottom:4px}
.elder-view .empty-plan{padding:15px 0}.elder-view .empty-plan p{font-size:18px}
@media(max-height:680px){.elder-view .desk-header p{font-size:20px;margin-bottom:4px}.elder-view .scene-card{padding:6px 0}.elder-view .scene-card a{font-size:21px;line-height:1.3}.elder-view .plan-row{min-height:100px;padding:12px 0}.elder-view .plan-row b{font-size:26px}.elder-view h2{font-size:24px}.elder-view .scene-card h3{font-size:16px}}
"""
