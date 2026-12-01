"""Opt-in scene compositions and shared, user-entered reminder records."""
from datetime import datetime
from html import escape as e
from urllib.parse import urlencode
import secrets
import family as f
import module_library as library
MODULES={'weather':'天气','medication':'用药提醒','study_reminder':'学习提醒','task_reminder':'任务提醒','todo':'待办事项','message':'家人留言','quote':'每日短句','journal':'日常日志','portfolio':'资产概况','holdings':'股票持仓与K线','investment_observation':'投资观察'}
MODULES.update(library.LABELS)
GROUPS={'work':('工作内容',['focus','topics','projects','news']),'reminders':('提醒日程',['medication','study_reminder','task_reminder','todo','tasks']),'life':('生活学习',['weather','timetable','tomorrow','guide','photos','message','quote']),'journal':('日志',['journal']),'invest':('投资内容',['portfolio','holdings','investment_observation'])}
INVESTMENT={'portfolio':'portfolio','holdings':'holdings','investment_observation':'source'}
KINDS=('medication','study_reminder','task_reminder','todo')
LAYOUTS={'large':('大字双栏 · 2格',2),'standard':('均衡四格 · 4格',4),'feature':('左宽右窄 · 4格',4),'sidebar':('左主右三 · 4格',4),'compact':('均衡六格 · 6格',6)}
MINI={'large':'<tr><td></td><td></td></tr>','standard':'<tr><td></td><td></td></tr><tr><td></td><td></td></tr>','feature':'<colgroup><col width="56%"><col width="44%"></colgroup><tr><td></td><td></td></tr><tr><td></td><td></td></tr>','sidebar':'<colgroup><col width="56%"><col width="44%"></colgroup><tr><td rowspan="3"></td><td></td></tr><tr><td></td></tr><tr><td></td></tr>','compact':'<tr><td></td><td></td></tr><tr><td></td><td></td></tr><tr><td></td><td></td></tr>'}
DEFAULTS={'elders':['medication','weather','message'],'study':['study_reminder','timetable','tomorrow','weather'],'work':['focus','topics','projects','news'],'family':['tasks','tomorrow','message','weather'],'door':['tasks','guide','tomorrow','weather'],'leisure':['photos','quote'],'invest':['portfolio','holdings','investment_observation']}
CSS='<style>*{box-sizing:border-box}body{margin:0 auto;padding:12px 24px;max-width:600px;font:16px/1.4 sans-serif;color:#111;background:white}h1{font-size:23px;margin:4px 0 8px}p{font-size:14px}.module-options{font-size:0}.option{display:inline-block;width:50%;font-size:15px;vertical-align:top;border-bottom:1px solid #aaa;padding:10px 0}input[type=checkbox]{width:21px;height:21px;vertical-align:middle;margin-right:10px}a,button{display:inline-block;border:1px solid #555;background:white;color:#111;text-decoration:none;padding:7px 10px;font-size:15px;margin:4px 6px 4px 0}nav{text-align:right;margin-top:10px}label.field{display:block;margin:7px 0}label.field input,select{font-size:16px;padding:6px;max-width:100%}.muted{font-size:12px;color:#555}.entry{border-bottom:1px solid #aaa;padding:9px 0}.entry b{display:block;font-size:19px}.error{border:1px solid #111;padding:7px}</style>'
def hidden(k,v):return '<input type="hidden" name="'+k+'" value="'+e(str(v),quote=True)+'">'
def url(mode,**kwargs):return 'scene-modules?'+urlencode(dict(mode=mode,**kwargs))
def start(mode,csrf,action):return '<form method="post" action="scene-modules">'+hidden('mode',mode)+hidden('csrf',csrf)+hidden('action',action)
def chosen(data,mode):return data.get('custom_modules',{}).get(mode)
def records(data,kind,today):return sorted([r for r in data.get('reminders',[]) if r['kind']==kind and not r.get('archived') and f.due(r,today)],key=lambda r:(r['time'],r['id']))
def apply(root,form,today):
 mode=form.get('mode');action=form.get('action')
 if action=='modules' and form.get('operation')=='restore':action='restore'
 if mode not in f.MODES:raise ValueError('场景无效')
 with f.LOCK:
  data=f.read(root)
  if action=='modules':
   selected=[k for k in MODULES if form.get('show_'+k)=='1']
   layout=form.get('layout','standard')
   if layout not in LAYOUTS:raise ValueError('布局模板无效')
   if not 1<=len(selected)<=LAYOUTS[layout][1]:raise ValueError('所选布局最多显示'+str(LAYOUTS[layout][1])+'个模块，请先减少勾选')
   data.setdefault('custom_modules',{})[mode]=selected
   data.setdefault('custom_layouts',{})[mode]=layout
   primary=form.get('primary','')
   if primary and primary not in selected:raise ValueError('主内容必须是已选模块')
   data.setdefault('custom_primary',{})[mode]=primary or selected[0]
  elif action=='restore':
   data.setdefault('custom_modules',{}).pop(mode,None)
   data.setdefault('custom_layouts',{}).pop(mode,None)
   data.setdefault('custom_primary',{}).pop(mode,None)
  elif action=='save_journal':
   title=form.get('title','').strip();body=form.get('body','').strip()
   if not 1<=len(title)<=40 or not 1<=len(body)<=500:raise ValueError('请填写日志标题和内容（最多500字）')
   data.setdefault('journal',[]).append(dict(id=secrets.token_hex(8),date=today.isoformat(),title=title,body=body))
  elif action in ('save_reminder','complete','undo'):
   items=data.setdefault('reminders',[]);identifier=form.get('id','')
   old=next((r for r in items if r['id']==identifier),None)
   if action in ('complete','undo'):
    if old is None or old['kind'] not in (chosen(data,mode) or []):raise ValueError('提醒不在当前场景中')
    if not f.due(old,today):raise ValueError('不是今日提醒，请刷新')
    done=set(old.get('done',[]));stamp=today.isoformat()
    if action=='complete':done.add(stamp)
    else:done.discard(stamp)
    old['done']=sorted(done)[-90:]
   else:
    kind=form.get('kind');title=form.get('title','').strip();dose=form.get('dose','').strip();time=form.get('time','');date=form.get('date') or today.isoformat();repeat=form.get('repeat','daily')
    if kind not in KINDS or not 1<=len(title)<=40 or len(dose)>60:raise ValueError('请填写提醒名称（最多40字）')
    if identifier and old is None:raise ValueError('原提醒不存在')
    if old and old['kind']!=kind:raise ValueError('不能修改提醒类别')
    if repeat not in ('daily','once','weekdays'):raise ValueError('重复规则无效')
    datetime.strptime(date,'%Y-%m-%d')
    if time:datetime.strptime(time,'%H:%M')
    if kind=='medication' and (not dose or not time):raise ValueError('用药提醒请按医嘱填写用量和时间')
    record=dict(id=identifier or secrets.token_hex(8),kind=kind,title=title,dose=dose if kind=='medication' else '',time=time,date=date,repeat=repeat,done=old.get('done',[]) if old else [])
    if old:items[items.index(old)]=record
    else:items.append(record)
  else:raise ValueError('操作无效')
  f.save(root,data)
 return mode

def page(root,mode,csrf,today,view='',kind='',identifier='',page=1,error='',form=None):
 data=f.read(root)
 if mode not in f.MODES:raise ValueError('场景无效')
 head='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>场景内容</title>'+CSS+'<h1>'+e(f.MODES[mode])+' · 内容模块</h1>'+('<p class="error">'+e(error)+'</p>' if error else '')
 back='<nav><a href="'+url(mode)+'">返回模块设置</a><a href="./?mode='+mode+'">回到看板</a></nav>'
 if view=='journal':
  return head+'<p>记录今天的事情，所有标签共用。</p>'+start(mode,csrf,'save_journal')+'<label class="field">标题 <input name="title" maxlength="40" required></label><label class="field">内容 <textarea name="body" maxlength="500" required style="display:block;width:100%;height:160px;font:17px sans-serif"></textarea></label><button>保存日志</button></form>'+back+'</html>'
 if view=='edit' and kind in KINDS:
  r=next((r for r in data.get('reminders',[]) if r['id']==identifier and r['kind']==kind),{})
  out=head+'<h2>'+MODULES[kind]+'</h2>'+start(mode,csrf,'save_reminder')+hidden('kind',kind)+hidden('id',r.get('id',''))
  out+='<label class="field">'+('药品名称' if kind=='medication' else '提醒名称')+' <input name="title" maxlength="40" required value="'+e(r.get('title',''),quote=True)+'"></label>'
  if kind=='medication':out+='<label class="field">医嘱用量 <input name="dose" maxlength="60" required value="'+e(r.get('dose',''),quote=True)+'"></label><p class="muted">按本人医嘱录入；每个服用时间建一条，程序不推算剂量。</p>'
  out+='<label class="field">时间 <input type="time" name="time" '+('required ' if kind=='medication' else '')+'value="'+e(r.get('time',''),quote=True)+'"></label><label class="field">开始日期 <input type="date" name="date" required value="'+e(r.get('date',today.isoformat()),quote=True)+'"></label><label class="field">重复 <select name="repeat">'+''.join('<option value="'+k+'"'+(' selected' if r.get('repeat','daily')==k else '')+'>'+v+'</option>' for k,v in [('daily','每天'),('once','仅当天'),('weekdays','工作日')])+'</select></label><button>保存提醒</button></form>'+back
  return out+'</html>'
 if view=='records' and kind in KINDS:
  rows=[r for r in data.get('reminders',[]) if r['kind']==kind and not r.get('archived')];pages=max(1,(len(rows)+2)//3);page=min(max(1,page),pages)
  out=head+'<p>'+MODULES[kind]+' · '+str(len(rows))+'条（所有场景共用）</p><a href="'+url(mode,view='edit',kind=kind)+'">添加提醒</a>'
  for r in rows[(page-1)*3:page*3]:out+='<div class="entry"><b>'+e(r['title'])+'</b>'+e((r['time'] or '当天')+' · '+f.REPEATS[r['repeat']]+' '+r.get('dose',''))+'<a href="'+url(mode,view='edit',kind=kind,id=r['id'])+'">编辑</a></div>'
  if not rows:out+='<p>尚无提醒，请先添加。</p>'
  out+='<p>第 '+str(page)+' / '+str(pages)+' 页</p>'+''.join('<a href="'+url(mode,view='records',kind=kind,page=n)+'">'+label+'</a>' for n,label in [(page-1,'上一页'),(page+1,'下一页')] if 1<=n<=pages)
  return out+back+'</html>'
 selected=chosen(data,mode)
 layout=data.get('custom_layouts',{}).get(mode,'standard')
 if layout not in LAYOUTS:layout='standard'
 if form and form.get('layout') in LAYOUTS:layout=form['layout']
 if form is not None:selected=[k for k in MODULES if form.get('show_'+k)=='1']
 out=head+'<p>先选布局，再选内容模块。首次保存会使用自选布局，原场景数据保留。提醒在各场景共享，完成状态同步。投资模块使用演示行情。</p>'+start(mode,csrf,'modules')
 group='invest' if mode=='invest' else 'work' if mode=='work' else 'reminders' if mode=='elders' else 'life'
 out+='<div class="layout-choices"><b>页面布局</b><div>'+''.join('<label class="layout-tile"><input type="radio" name="layout" value="'+key+'" onchange="countModules()"'+(' checked' if key==layout else '')+'><span><table class="mini mini-'+key+'">'+MINI[key]+'</table><small>'+label+'</small></span></label>' for key,(label,capacity) in LAYOUTS.items())+'</div></div>'
 out+='<div class="module-groups">'+''.join('<button type="button" onclick="showModuleGroup(\''+key+'\')" id="group-button-'+key+'"'+(' class="chosen-group"' if key==group else '')+'>'+title+'</button>' for key,(title,keys) in GROUPS.items())+'</div>'
 out+='<label class="layout-choice">主内容 <select name="primary" id="primary"></select></label>'
 out+='<div class="module-options">'
 for group_key,(title,keys) in GROUPS.items():
  out+='<div class="module-group" id="group-'+group_key+'" style="display:'+('block' if group_key==group else 'none')+'">'
  for k in keys:
   out+='<label class="option"><input type="checkbox" name="show_'+k+'" value="1"'+(' checked' if k in (selected if selected is not None else DEFAULTS[mode]) else '')+'>'+MODULES[k]+'</label>'
  out+='</div>'
 out+='</div><p class="module-count" id="module-count"></p><script>function countModules(){var a=document.querySelectorAll(".module-options input"),n=0,names=[],limits={large:2,standard:4,feature:4,sidebar:4,compact:6},limit=limits[document.querySelector("input[name=layout]:checked").value],primary=document.getElementById("primary"),old=primary.value;while(primary.options.length)primary.remove(0);for(var i=0;i<a.length;i++){if(a[i].checked){n++;names.push(a[i].parentNode.textContent);var option=document.createElement("option");option.value=a[i].name.substring(5);option.text=a[i].parentNode.textContent;primary.add(option);}}for(var i=0;i<a.length;i++){a[i].disabled=n>=limit&&!a[i].checked;}if(old){primary.value=old;}document.getElementById("module-count").textContent="已选 "+n+" / "+limit+"："+names.join("、")+(n>=limit?"。请先取消一个，再添加新模块。":"");document.getElementById("save-modules").disabled=n<1||n>limit;}function showModuleGroup(key){var names=["work","reminders","journal","life","invest"];for(var i=0;i<names.length;i++){document.getElementById("group-"+names[i]).style.display=names[i]===key?"block":"none";document.getElementById("group-button-"+names[i]).className=names[i]===key?"chosen-group":"";}}var boxes=document.querySelectorAll(".module-options input");for(var i=0;i<boxes.length;i++){boxes[i].onclick=countModules;}</script>'
 out+='<style>.layout-choices{margin:6px 0}.layout-choices>b{font-size:14px}.layout-tile{display:inline-block;width:19%;vertical-align:top;text-align:center;margin-right:1%}.layout-tile input{position:absolute;opacity:0;width:1px;height:1px}.layout-tile span{display:block;border:1px solid #888;padding:3px;height:77px}.layout-tile input:checked+span{border:2px solid #111;background:#eee}.layout-tile small{display:block;font-size:10px;line-height:1.1;margin-top:3px}.mini{table-layout:fixed;border-collapse:collapse;width:100%;height:46px}.mini td{border:1px solid #333}.mini-feature td:first-child,.mini-sidebar td:first-child{background:#ddd}.layout-choice{display:block;margin:7px 0;font-size:15px}.layout-choice select{margin-left:8px}.module-groups{margin:10px 0}.module-groups button{width:18%;padding:8px 0;margin-right:1%;font-size:14px}.module-groups .chosen-group{background:#111;color:white}.module-count{margin-top:8px;font-size:13px}.module-options{min-height:180px!important;padding-bottom:0!important}</style>'
 out+='<style>.module-options{padding-bottom:120px}.settings-footer{position:fixed;left:24px;right:24px;bottom:12px;max-width:552px;margin:0 auto;background:white;border-top:1px solid #888;padding-top:10px}.settings-footer .muted{font-size:12px;line-height:1.4;margin:0 0 10px}.settings-actions{display:table;width:100%;table-layout:fixed}.settings-actions>div{display:table-cell;vertical-align:bottom}.settings-actions .secondary{width:42%;text-align:left}.settings-actions .primary{text-align:right;white-space:nowrap}.settings-actions a,.settings-actions button{height:40px;line-height:20px;padding:9px 12px;margin:0;vertical-align:bottom;font-size:15px;box-sizing:border-box}.settings-actions .primary button{margin-left:8px;background:#111;color:white;border-color:#111;font-weight:bold}@media(max-width:480px){.settings-actions a,.settings-actions button{padding-left:9px;padding-right:9px;font-size:14px}.settings-footer .muted{font-size:11px}}</style>'
 out+='<footer class="settings-footer"><p class="muted">提醒仅在屏幕展示，不响铃、不推送。内容配置在同一空间共享。</p><div class="settings-actions"><div class="secondary"><button type="submit" name="operation" value="restore">恢复原布局</button></div><div class="primary"><a href="./?mode='+mode+'">回到看板</a><button id="save-modules" type="submit" name="operation" value="save">保存模块</button></div></div></footer></form>'
 return out+'<script>countModules();document.getElementById("primary").value="'+e((data.get('custom_primary',{}).get(mode) or ''),quote=True)+'";</script></html>'

def investment_view(selected,item,page,mode):
 import investment
 html=investment.render([INVESTMENT[k] for k in selected if k in INVESTMENT],item,page)
 # Keep navigation in the chosen scene, including every stock/period link.
 return html.replace('?mode=invest','?mode='+mode).replace('&amp;item=','&amp;item=investment:')

def render(root,now,mode,csrf,weather,quote,item='',page=1):
 data=f.read(root);today=now.date();selected=chosen(data,mode) or []
 if item.startswith('investment:') and any(k in INVESTMENT for k in selected):
  return investment_view(selected,item[len('investment:'):],page,mode)
 if selected and all(k in INVESTMENT for k in selected):
  return investment_view(selected,'',page,mode)
 layout=data.get('custom_layouts',{}).get(mode,'standard')
 if layout not in LAYOUTS:layout='standard'
 primary=data.get('custom_primary',{}).get(mode)
 if primary in selected:selected=[primary]+[key for key in selected if key!=primary]
 style='<style>.custom-grid{width:100%;table-layout:fixed;border-collapse:collapse;margin-top:10px}.custom-grid td{width:50%;vertical-align:top;border:1px solid #888;padding:12px}.layout-standard td,.layout-feature td,.layout-large td{height:228px}.layout-sidebar .side-cell{height:155px}.layout-compact td{height:150px}.layout-feature col:first-child{width:56%}.layout-feature col:last-child{width:44%}.layout-sidebar col:first-child{width:56%}.layout-sidebar col:last-child{width:44%}.layout-sidebar .primary-cell{vertical-align:top}.layout-sidebar .side-cell{padding:8px 10px}.layout-sidebar .side-cell .custom-body{min-height:50px;font-size:15px;max-height:76px;overflow:hidden}.layout-sidebar .side-cell h3{margin:0 0 4px;padding-bottom:3px}.layout-sidebar .side-cell .custom-actions{margin-top:3px}.layout-sidebar .side-cell .custom-actions a{font-size:12px;padding:3px 6px}.layout-large td{width:50%}.layout-compact td{padding:7px 9px}.layout-compact h3{margin:0 0 5px;padding-bottom:3px}.layout-compact .custom-body{font-size:15px;min-height:65px;max-height:104px;overflow:hidden}.layout-compact .custom-body p{margin:2px 0}.layout-compact .custom-actions{margin-top:3px}.layout-compact .custom-actions a{padding:3px 6px;font-size:12px}.layout-large .custom-body{font-size:23px;min-height:190px}@media(min-height:740px){.layout-standard td,.layout-feature td,.layout-large td{height:305px}.layout-sidebar .side-cell{height:205px}.layout-compact td{height:202px}}.custom-grid h3{font-size:15px;border-bottom:1px solid #aaa;padding-bottom:8px;margin-bottom:12px}.custom-body{font-size:19px;min-height:120px}.custom-body small{display:block;font-size:12px;margin:6px 0}.custom-actions{text-align:right;margin-top:14px}.custom-actions a{display:inline-block;border:1px solid #555;padding:7px;font-size:14px;color:#111;text-decoration:none}.reminder-row{border-bottom:1px solid #aaa;padding:12px 0}.reminder-row b{display:block;font-size:21px}.reminder-row p{font-size:17px}.reminder-row form{text-align:right}.reminder-row button{background:white;border:1px solid #555;padding:8px 12px;font-size:16px}@media(max-height:700px){.custom-body{min-height:90px;font-size:17px}.custom-grid td{padding:9px}.custom-grid h3{margin-bottom:8px}}</style>'
 head=style+'<header class="desk-header"><p>'+now.strftime('%m月%d日')+' · '+e(f.MODES[mode])+'</p></header>'
 if item=='journal' and 'journal' in selected:
  rows=list(reversed(data.get('journal',[])));pages=max(1,(len(rows)+2)//3);page=max(1,min(page,pages))
  out=head+'<h2>日常日志</h2><p>第 '+str(page)+' / '+str(pages)+' 页</p>'
  for record in rows[(page-1)*3:page*3]:out+='<article class="entry"><small>'+e(record['date'])+'</small><h3>'+e(record['title'])+'</h3><p>'+e(record['body'])+'</p></article>'
  if not rows:out+='<p>还没有记录。</p>'
  out+='<nav><a class="button" href="?mode='+mode+'">返回场景</a><a class="button" href="'+url(mode,view='journal')+'">写日志</a>'+''.join('<a class="button" href="?'+urlencode(dict(mode=mode,item='journal',page=n))+'">'+label+'</a>' for n,label in [(page-1,'上一页'),(page+1,'下一页')] if 1<=n<=pages)+'</nav>'
  return out
 if item.startswith('library:') and item[8:] in selected and item[8:] in library.LABELS:
  return head+library.detail(root,data,now,mode,item[8:],csrf,page)
 if item in KINDS and item in selected:
  rows=records(data,item,today);pages=max(1,(len(rows)+2)//3);page=max(1,min(page,pages));out=head+'<h2>'+MODULES[item]+'</h2>'
  for r in rows[(page-1)*3:page*3]:
   done=today.isoformat() in r.get('done',[])
   out+='<div class="reminder-row"><b>'+e(r['title'])+'</b><p>'+e((r['time'] or '当天')+' '+r.get('dose',''))+'</p><small>'+('已服用' if item=='medication' and done else '已完成' if done else '待服用' if item=='medication' else '待完成')+'</small>'+start(mode,csrf,'undo' if done else 'complete')+hidden('id',r['id'])+hidden('kind',item)+'<button>'+('撤销记录' if done else '确认已服用' if item=='medication' else '完成')+'</button></form></div>'
  if not rows:out+='<p>今天没有已设置的提醒。</p>'
  out+='<nav><a class="button" href="?mode='+mode+'">返回场景</a><a class="button" href="'+url(mode,view='records',kind=item)+'">管理提醒</a>'+''.join('<a class="button" href="?'+urlencode(dict(mode=mode,item=item,page=n))+'">'+label+'</a>' for n,label in [(page-1,'上一页'),(page+1,'下一页')] if 1<=n<=pages)+'</nav>'
  return out
 cards=[]
 for key in selected:
  if key in KINDS:
   rows=records(data,key,today);done=sum(today.isoformat() in r.get('done',[]) for r in rows)
   text='<small>今日 '+str(len(rows))+' 项 · 已'+('服用' if key=='medication' else '完成')+' '+str(done)+' 项</small>'
   text+=''.join('<p>'+e((r['time']+' ' if r['time'] else '')+r['title'][:14])+'</p>' for r in rows[:2]) if rows else '<p>尚无今日提醒</p>'
   actions='<a href="?'+urlencode(dict(mode=mode,item=key))+'">查看 / 记录</a>'
  elif key=='journal':
   rows=data.get('journal',[]);latest=rows[-1] if rows else None
   text='<p>'+e(latest['title'][:28])+'</p><small>'+e(latest['date'])+' · 共 '+str(len(rows))+' 条</small>' if latest else '<p>还没有记录</p>'
   actions='<a href="?'+urlencode(dict(mode=mode,item='journal'))+'">查看 / 记录</a>'
  elif key in library.LABELS:
   text=library.preview(root,data,now,mode,key)
   actions='<a href="?'+urlencode(dict(mode=mode,item='library:'+key))+'">查看详情</a>'
  elif key in INVESTMENT:
   import investment
   import ashare
   if (root / ashare.CONFIG_NAME).exists():
    quotes,warning=ashare.snapshot(root)
    text='<p>自选观察 · '+str(len(ashare.read(root)['codes']))+' 只</p>'
    text+=''.join('<small>'+e(r['name'])+'　'+f'{r["price"]:.2f}'+' 元 · '+e(r['time'])+'</small>' for r in quotes[:2])
    if warning:text+='<small>'+e(warning)+'</small>'
    target=''
   else:
    totals=investment.metrics()
    if key=='portfolio':
     text='<p>总资产 '+investment.money(totals['total'])+' 元</p><small>持仓浮盈亏 '+investment.signed(totals['pnl'])+' 元</small>';target='portfolio'
    elif key=='holdings':
     positions=[s for s in investment.STOCKS if s['shares']>0]
     text='<p>'+str(len(positions))+'只持仓</p><small>市值 '+investment.money(totals['value'])+' 元</small>';target='holdings'
    else:
     text=''.join('<small>'+e(label)+'</small><p>'+e(value)+'</p>' for label,value,detail in investment.observations());target='analysis'
    text+='<small>演示数据 · 未接入实时行情</small>'
   actions='<a href="?'+urlencode(dict(mode=mode,item='investment:'+target))+'">查看详情</a>'
  else:
   text=e(weather if key=='weather' else (data.get('message') or '暂无家人留言') if key=='message' else (quote or '给自己留一点从容。'))
   actions=''
  title='A 股自选观察' if key in INVESTMENT and (root / 'ashare.json').exists() else MODULES[key]
  cards.append('<h3>'+title+'</h3><div class="custom-body">'+text+'</div><div class="custom-actions">'+actions+'</div>')
 out=head+'<table class="custom-grid layout-'+layout+'">'
 if layout in ('feature','sidebar'):out+='<colgroup><col><col></colgroup>'
 out+='<tbody>'
 if layout=='sidebar' and len(cards)==4:
  out+='<tr><td class="primary-cell" rowspan="3">'+cards[0]+'</td><td class="side-cell">'+cards[1]+'</td></tr>'
  for card in cards[2:]:out+='<tr><td class="side-cell">'+card+'</td></tr>'
 else:
  for i in range(0,len(cards),2):out+='<tr>'+''.join('<td'+(' colspan="2"' if len(cards[i:i+2])==1 else '')+'>'+c+'</td>' for c in cards[i:i+2])+'</tr>'
 return out+'</tbody></table><nav><a class="button" href="'+url(mode)+'">配置内容</a></nav>'
