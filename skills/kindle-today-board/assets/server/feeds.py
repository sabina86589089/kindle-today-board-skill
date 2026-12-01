"""Optional independent HTTPS brief source; failed refreshes keep the last snapshot."""
import hashlib
import json
import os
import time
from datetime import datetime
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

MAX_BYTES=2*1024*1024

def atomic_json(path,data):
    temp=path.with_name(path.name+'.new')
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    temp.replace(path)

def read_json(path,default):
    try:
        data=json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data,dict) else default
    except (OSError,ValueError):return default

def read_bundle(root,remote=None):
    if remote is None:remote=bool(os.environ.get('KINDLE_BOARD_FEED_URL'))
    if remote:
        cached=read_json(root/'remote-feed.json',{})
        source=os.environ.get('KINDLE_BOARD_FEED_URL','')
        if source and cached.get('source_id')!=hashlib.sha256(source.encode()).hexdigest():cached={}
        return {'editorial':cached.get('editorial',{}),'projects':cached.get('projects',{'updated_at':'','projects':[]})}
    return {'editorial':read_json(root/'editorial.json',{}),'projects':read_json(root/'projects.json',{'updated_at':'','projects':[]})}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('redirect not allowed')

def fetch_json(url):
    headers={'Accept':'application/json','User-Agent':'KindleBoard/1.0'}
    token=os.environ.get('KINDLE_BOARD_FEED_TOKEN')
    if token:headers['Authorization']='Bearer '+token
    with build_opener(NoRedirect).open(Request(url,headers=headers),timeout=10) as response:
        raw=response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ValueError('oversize feed')
        return json.loads(raw)

def validate(data,today):
    from publish_brief import validate as basic_validate
    if not isinstance(data,dict):raise ValueError('invalid bundle')
    editorial,projects=basic_validate(data['editorial'],data['projects'])
    if editorial['date']>today:raise ValueError('future edition')
    for obj in (editorial,projects):
        for key,value in obj.items():
            if key not in ('topics','news','projects') and not isinstance(value,str):raise ValueError('invalid text')
    for rows,required in ((projects['projects'],('name','progress','next')),(editorial['topics'],('platform','title','angle')),(editorial['news'],('title','summary','url','date','source'))):
        if len(rows)>200:raise ValueError('too many entries')
        for row in rows:
            if not isinstance(row,dict) or any(not isinstance(row.get(k),str) for k in required):raise ValueError('missing entry fields')
            if any(not isinstance(v,str) for v in row.values()):raise ValueError('invalid entry text')
    projects.setdefault('updated_at',editorial['updated_at'])
    return {'editorial':editorial,'projects':projects}

class Worker:
    def __init__(self,root,url,fetch=fetch_json):
        parsed=urlsplit(url)
        if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:raise ValueError('晨报数据源必须是 HTTPS 地址')
        self.root=root;self.url=url;self.fetch=fetch;self.next_run=0
        self.source_id=hashlib.sha256(url.encode()).hexdigest()
    def tick(self,now,clock=None):
        clock=time.monotonic() if clock is None else clock
        if clock<self.next_run:return
        previous=read_json(self.root/'sync-status.json',{})
        if previous.get('source_id')!=self.source_id:previous={}
        state={'source_id':self.source_id,'checked_at':now.isoformat(),'last_success':previous.get('last_success','')}
        try:
            bundle=validate(self.fetch(self.url),now.date().isoformat())
            old=read_json(self.root/'remote-feed.json',{})
            if old.get('source_id')==self.source_id and bundle['editorial']['date']<old.get('editorial',{}).get('date',''):raise ValueError('older edition')
            bundle.update(source_id=self.source_id,received_at=now.isoformat())
            atomic_json(self.root/'remote-feed.json',bundle)
            state.update(state='current' if bundle['editorial']['date']==now.date().isoformat() else 'stale',last_success=now.isoformat(),edition=bundle['editorial']['date'],message='同步成功；内容日期以来源为准')
            self.next_run=clock+900
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            state.update(state='error',message='同步失败，保留上次内容；一分钟后重试')
            self.next_run=clock+60
        atomic_json(self.root/'sync-status.json',state)
