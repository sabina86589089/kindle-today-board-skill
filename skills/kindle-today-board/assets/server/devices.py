"""Single-space device enrollment. Admin authorization is supplied by the host."""
import hashlib,json,secrets,time
from html import escape
from threading import RLock
LOCK=RLock()
def digest(value):return hashlib.sha256(value.encode()).hexdigest()
def read(root):
    try:return json.loads((root/'devices.json').read_text())
    except FileNotFoundError:return {'pending':[],'devices':[]}
def save(root,data):
    temp=root/'devices.json.new';temp.touch(mode=0o600,exist_ok=True);temp.chmod(0o600)
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2));temp.replace(root/'devices.json')
def start(root,now=None):
    now=time.time() if now is None else now
    with LOCK:
        data=read(root);data['pending']=[p for p in data['pending'] if p['expires']>now]
        if len(data['pending'])>=10:raise ValueError('待绑定设备过多，请等待已有配对码过期')
        used={p['code'] for p in data['pending']}
        code=str(secrets.randbelow(900000)+100000)
        while code in used:code=str(secrets.randbelow(900000)+100000)
        secret=secrets.token_urlsafe(24)
        data['pending'].append(dict(secret_hash=digest(secret),code=code,expires=now+600,state='pending'))
        save(root,data);return {'secret':secret,'code':code}
def claim(root,code,name,now=None):
    now=time.time() if now is None else now;name=name.strip();code=code.strip()
    if not 1<=len(name)<=24:raise ValueError('设备名称请填写1–24字')
    with LOCK:
        data=read(root);p=next((p for p in data['pending'] if secrets.compare_digest(p['code'],code) and p['expires']>now and p['state']=='pending'),None)
        if p is None:raise ValueError('配对码无效、已使用或已过期')
        token=secrets.token_urlsafe(32)
        device={'id':secrets.token_hex(12),'name':name,'token_hash':digest(token),'created_at':now,'revoked':False}
        data['devices'].append(device);p.update(state='paired',device_id=device['id'],token=token)
        save(root,data);return device

def authorize(root,token):
    if not token:return None
    with LOCK:return next((d for d in read(root)['devices'] if not d['revoked'] and secrets.compare_digest(d['token_hash'],digest(token))),None)
def revoke(root,identifier):
    with LOCK:
        data=read(root);device=next((d for d in data['devices'] if d['id']==identifier),None)
        if device is None:raise ValueError('设备不存在')
        device['revoked']=True
        for p in data['pending']:
            if p.get('device_id')==identifier:p.update(state='revoked',token='')
        save(root,data)
def poll(root,secret,now=None):
    now=time.time() if now is None else now
    with LOCK:
        p=next((p for p in read(root)['pending'] if secrets.compare_digest(p['secret_hash'],digest(secret))),None)
        if not p or p['expires']<=now:return {'state':'expired'}
        return {k:p[k] for k in ('state','code','token') if k in p}

STYLE='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>设备绑定</title><style>body{font:18px/1.6 sans-serif;color:#222;max-width:640px;margin:25px auto;padding:0 20px}h1{font-size:28px}h2{font-size:21px}select,input,button{font:inherit;padding:10px;box-sizing:border-box;max-width:100%;background:white;border:1px solid #777}label{display:block;margin:12px 0}input{display:block;width:100%}button{margin:8px 0}section{border-top:1px solid #ccc;margin:24px 0;padding-top:12px}a{color:inherit;word-break:break-all}.code{font-size:52px;letter-spacing:8px;text-align:center}.muted{font-size:14px;color:#555}</style>'''
def field(k,v):return '<input type="hidden" name="'+k+'" value="'+escape(v,quote=True)+'">'
def form(csrf,action):return '<form method="post" action="devices/action">'+field('csrf',csrf)+field('action',action)
def manage(root,csrf,created=None):
    html=STYLE+'<a href="manage">← 场景设置</a><h1>连接一块新屏幕</h1><p>设备共用这个个人空间的数据，但可以单独选择顶部场景。设备可以看内容和勾选任务，配置由管理端完成。</p>'
    if created:
        url='/enroll/'+created['secret']
        html+='<section><h2>设备准备页已生成</h2><p>在待绑定设备上打开这个地址。首次安装助手将负责写入它。</p><a href="'+url+'">打开设备准备页 →</a><p class="muted">地址：'+escape(url)+'</p><p>十分钟内有效。请勿发送给无关人员。</p></section>'
    html+='<section><h2>1. 准备设备</h2><p>已完成安装准备的设备才能使用此步骤。它不执行越狱或固件安装。</p>'+form(csrf,'start')+'<button>生成设备准备页</button></form></section>'
    html+='<section><h2>2. 输入屏幕上的配对码</h2>'+form(csrf,'claim')+'<label>六位配对码<input name="code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" required></label><label>设备名称<input name="name" maxlength="24" placeholder="例如：书桌 Kindle" required></label><button>绑定到当前空间</button></form></section>'
    html+='<section><h2>3. 选择展示内容</h2><p>绑定完成后设备自动进入看板。</p><a href="manage">选择顶部场景和内容卡片 →</a></section><section><h2>已绑定设备</h2>'
    entries=[d for d in read(root)['devices'] if not d['revoked']]
    for d in entries:
        connection=('最近连接：'+str(max(0,int((time.time()-d['last_seen'])/60)))+' 分钟前') if d.get('last_seen') else '尚未收到设备连接'
        html+='<p><b>'+escape(d['name'])+'</b></p><p class="muted">'+connection+' · '+escape(d.get('client') or '客户端版本待确认')+'</p>'+scene_form(csrf,d)+form(csrf,'revoke')+field('id',d['id'])+'<button>撤销这台设备</button></form>'
    if not entries:html+='<p>尚无通过配对绑定的设备。原来手工配置的 Kindle 不在此列表中。</p>'
    return html+'</section></html>'
def enrollment(state):
    if state['state']=='pending':return STYLE+'<meta http-equiv="refresh" content="5"><h1>绑定今日看板</h1><p>请在手机管理页的“设备绑定”中输入：</p><p class="code">'+escape(state['code'])+'</p><p>配对码十分钟有效。绑定成功后会自动进入看板。</p></html>'
    return STYLE+'<h1>配对已结束</h1><p>配对已过期或被撤销。请在管理页重新生成设备准备页。</p></html>'

def seen(root,identifier,client='',now=None):
    now=time.time() if now is None else now
    with LOCK:
        data=read(root);record=next((d for d in data['devices'] if d['id']==identifier and not d['revoked']),None)
        if record is None:return
        if now-record.get('last_seen',0)<60:return
        record['last_seen']=now
        record['client']=client[:80]
        save(root,data)

def configure(root,identifier,scenes):
    from family import VISIBLE_TAB_MODES
    if len(scenes)>5 or len(set(scenes))!=len(scenes) or any(s not in VISIBLE_TAB_MODES for s in scenes):raise ValueError('请选择最多五个不同场景，全部留空则跟随空间设置')
    with LOCK:
        data=read(root);record=next((d for d in data['devices'] if d['id']==identifier and not d['revoked']),None)
        if record is None:raise ValueError('设备不存在或已撤销')
        record['scenes']=scenes
        save(root,data)

def scene_form(csrf,record):
    from family import VISIBLE_TAB_MODES
    scenes=record.get('scenes',[])
    html=form(csrf,'scenes')+field('id',record['id'])+'<p class="muted">这台屏幕的顶部场景；全部留空则跟随空间。此设置只控制展示，不隔离数据权限。</p>'
    for i in range(5):
        current=scenes[i] if i<len(scenes) else ''
        html+='<label>位置 '+str(i+1)+'<select name="slot'+str(i+1)+'">'
        html+=''.join('<option value="'+key+'"'+(' selected' if current==key else '')+'>'+label+'</option>' for key,label in dict({'':'不单独指定'},**VISIBLE_TAB_MODES).items())+'</select></label>'
    return html+'<button>保存这台屏幕的场景</button></form>'
