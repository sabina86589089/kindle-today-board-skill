"""Read-through adapters for existing data. Never clone existing tasks."""
from datetime import timedelta
from html import escape as e
from urllib.parse import urlencode,quote,urlsplit
import family as f
import feeds
LABELS={'focus':'今日重点','topics':'运营选题','projects':'项目进度','news':'行业动态','tasks':'已有日程','guide':'固定提示','tomorrow':'明日准备','timetable':'课程表','photos':'照片与日历'}
def entries(root,data,now,mode,key):
 today=now.date();bundle=feeds.read_bundle(root);ed=bundle['editorial'];pr=bundle['projects'];edition=ed.get('date') or '未更新'
 if key=='focus':
  return [dict(title=ed.get('focus_title') or '尚无重点建议',body=[ed.get('priority') or '尚未接入今日简报',ed.get('priority_reason') or '尚无选择依据'],meta='简报日期 '+edition)]
 if key=='projects':return [dict(title=r['name'],body=['进度：'+r.get('progress','未更新'),'下一步：'+r.get('next','未更新'),'待解决：'+r.get('blocker','暂无')],meta='整理时间 '+pr.get('updated_at','未更新')) for r in pr.get('projects',[])]
 if key=='topics':return [dict(title=r['platform']+' · '+r['title'],body=[r.get('angle',''),r.get('action',''),r.get('status','')],meta='简报日期 '+edition) for r in ed.get('topics',[])]
 if key=='news':return [dict(title=r['title'],body=[r.get('summary',''),r.get('relevance','')],meta=r.get('date','')+' · '+r.get('source',''),url=r.get('url','')) for r in ed.get('news',[])]
 if key=='tasks':
  return [dict(title=r['title'],body=[f.MEMBERS.get(r.get('member'),'全家')+' · '+f.repeat_label(r)],meta=(r.get('time') or '今日')+' · 来自'+f.MODES.get(r.get('mode'),'原日程'),task=r) for r in sorted(data.get('tasks',[]),key=lambda t:t.get('time') or '99:99') if f.due(r,today)]
 if key=='timetable':return [dict(title=r['title'],body=['用品：'+(r.get('materials') or '未设置')],meta=r['time']+' · 每周课表') for r in f.courses_for(data,today)]
 if key=='tomorrow':
  day=today+timedelta(days=1)
  rows=[dict(title=r['title'],body=[r.get('materials') or '未设置用品'],meta=day.isoformat()+' '+r['time']+' · 课程') for r in f.courses_for(data,day)]
  rows += [dict(title=r['title'],body=[f.MEMBERS.get(r.get('member'),'全家')],meta=day.isoformat()+' '+(r.get('time') or '')+' · '+f.MODES.get(r.get('mode'),'原日程')) for r in data.get('tasks',[]) if f.due(r,day)]
  return rows
 if key=='guide':return [dict(title=f.SCENE_HINTS[mode][0],body=[f.scene_note(data,mode)],meta='当前场景的固定提示')]
 if key=='photos':
  photos=sorted(p.name for p in (root/'moods').glob('*') if p.suffix.lower() in ('.png','.jpg','.jpeg'))
  return [dict(title='照片 '+str(i+1),body=[],meta='已上传照片',image='mood/'+quote(name,safe='')) for i,name in enumerate(photos)] or [dict(title=now.strftime('%m月%d日'),body=['周'+'一二三四五六日'[now.weekday()]],meta='尚未上传照片，显示日历')]
 return []
def preview(root,data,now,mode,key):
 rows=entries(root,data,now,mode,key)
 if not rows:return '<p>暂无已录入内容</p>'
 r=rows[now.date().toordinal()%len(rows)] if key=='photos' else rows[0]
 if r.get('image'):return '<img alt="已上传照片" src="'+e(r['image'],quote=True)+'" style="max-width:100%;height:100px;object-fit:contain"><small>'+str(len(rows))+'张照片</small>'
 return '<p>'+e(r['title'][:28])+('…' if len(r['title'])>28 else '')+'</p><small>'+e(r['meta'][:42])+'</small>'+('<small>共 '+str(len(rows))+' 项</small>' if len(rows)>1 else '')
def detail(root,data,now,mode,key,csrf,page):
 original=entries(root,data,now,mode,key);rows=[]
 for record in original:
  chunks=[]
  for paragraph in record.get('body',[]):
   chunks.extend(paragraph[i:i+100] for i in range(0,len(paragraph),100))
  for offset in range(0,max(1,len(chunks)),2):
   part=dict(record,body=chunks[offset:offset+2])
   if len(chunks)>2:part['meta']=record['meta']+' · 内容 '+str(offset//2+1)+'/'+str((len(chunks)+1)//2)
   rows.append(part)
 total=max(1,len(rows));page=max(1,min(page,total))
 out='<h2>'+LABELS[key]+'</h2><p class="muted">'+str(page)+' / '+str(total)+'</p>'
 if rows:
  r=rows[page-1];out+='<article><h3>'+e(r['title'][:64])+'</h3><p class="muted">'+e(r['meta'])+'</p>'
  if r.get('image'):out+='<img alt="已上传照片" src="'+e(r['image'],quote=True)+'" style="display:block;max-width:100%;max-height:280px;margin:12px auto">'
  out+=''.join('<p>'+e(v)+'</p>' for v in r.get('body',[]) if v)
  if key=='tasks':
   task=r['task'];done=now.date().isoformat() in task.get('done',[])
   out+='<form method="post" action="family/action">'+f.hidden('csrf',csrf)+f.hidden('action','toggle')+f.hidden('id',task['id'])+f.hidden('return','?mode='+mode)+'<button class="button">'+('撤销完成' if done else '标记完成')+'</button></form>'
  u=r.get('url','');parts=urlsplit(u)
  if parts.scheme=='https' and parts.hostname:out+='<a class="button" href="'+e(u,quote=True)+'">查看原文</a>'
  out+='</article>'
 else:out+='<p>暂无已录入内容，不生成占位事项。</p>'
 out+='<nav><a class="button" href="?mode='+mode+'">返回场景</a>'
 for n,label in [(page-1,'上一项'),(page+1,'下一项')]:
  if 1<=n<=total:out+='<a class="button" href="?'+urlencode(dict(mode=mode,item='library:'+key,page=n))+'">'+label+'</a>'
 return out+'</nav>'
