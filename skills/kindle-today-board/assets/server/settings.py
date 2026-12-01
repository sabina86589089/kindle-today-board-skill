"""Scene-oriented configuration UI for phone/desktop."""
import json
import os
import feeds
from html import escape
import family as f

def form_start(csrf,action,scene='',extra=''):
    target='manage'+('?scene='+scene if scene else '')
    return '<form method="post" action="family/action">'+f.hidden('csrf',csrf)+f.hidden('action',action)+f.hidden('return',target)+extra

def options(values,current):
    return ''.join('<option value="'+escape(str(k),quote=True)+'"'+(' selected' if str(k)==str(current) else '')+'>'+escape(v)+'</option>' for k,v in values.items())

def plan_fields(today,scene,task=None):
    t=task or {};days=t.get('weekdays',[])
    return (f.hidden('mode',scene)+'<label>事项<input name="title" maxlength="60" required value="'+escape(t.get('title',''),quote=True)+'"></label>'
        +'<label>负责人<select name="member">'+options(f.MEMBERS,t.get('member','all'))+'</select></label>'
        +'<div class="two"><label>开始日期<input name="date" type="date" required value="'+escape(t.get('date',today.isoformat()),quote=True)+'"></label>'
        +'<label>结束日期（可选）<input name="end" type="date" value="'+escape(t.get('end',''),quote=True)+'"></label></div>'
        +'<label>时间（可选）<input type="time" name="time" value="'+escape(t.get('time',''),quote=True)+'"></label>'
        +'<label>重复<select name="repeat">'+options(f.REPEATS,t.get('repeat','once'))+'</select></label>'
        +'<label class="check"><input type="checkbox" name="highlight" value="1"'+(' checked' if t.get('highlight') else '')+'> 在休闲日期旁标为今日重点</label>'
        +'<fieldset><legend>选择“每周指定日”时，勾选星期</legend>'+''.join('<label class="check"><input type="checkbox" name="weekday_'+str(n)+'" value="1"'+(' checked' if n in days else '')+'>周'+v+'</label>' for n,v in enumerate('一二三四五六日'))+'</fieldset>')

MODULE_HELP={
 'portfolio':'模拟资产、持仓盈亏与日涨跌，非实际账户。',
 'holdings':'虚构股票、数量与成本，点击查看模拟明细。',
 'watch':'虚构股票价格与涨跌幅；不连接行情接口。',
 'source':'根据模拟仓位和盈亏显示观察依据，不生成买卖指令。',
 'weather':'天气服务定时获取；以看板显示的更新时间为准。',
 'focus':'根据项目晨报推荐一件优先事项，点击查看理由。',
 'topics':'公众号、小红书、短视频的选题建议，随晨报更新。',
 'projects':'项目晨报中的下一步；不是项目系统的实时同步。',
 'news':'晨报收录的行业动态，保留原发布时间。',
 'tasks':'你录入的安排；重复计划按日期自动出现，完成后可勾选。',
 'timetable':'录入每周课程和学期范围，自动切换当天课表。',
 'guide':'你设置的固定提示，不会每日自动改写。',
 'tomorrow':'根据已录入计划计算明日安排；学习场景优先展示课程用品。',
 'message':'家人手动更新；在开启留言的场景共享显示。',
 'photos':'上传自己的照片，按天轮换，也可在屏幕手动切换。',
 'quote':'每日短句；休闲场景可设置固定短句，留空按日轮换。'}

def setup_guide(root,data,today,mode):
    modules=f.modules_for(data,mode);steps=[]
    def add(key,title,status,anchor,action):
        enabled=key in modules
        steps.append('<a class="setup-step" href="#'+(anchor if enabled else 'display')+'"><b>'+title+'</b><span>'+escape(status if enabled else '模块未开启；已有内容仍保留')+'</span><small>'+(action if enabled else '去开启模块')+' →</small></a>')
    if mode in ('family','study','elders','door'):
        tasks=[t for t in data['tasks'] if t['mode']==mode]
        count=len(f.tasks_for(data,today,mode))
        add('tasks','设置日常安排',('已保存 '+str(len(tasks))+' 项 · 今日 '+str(count)+' 项') if tasks else '尚无安排；固定事项只需设置一次','plans','管理安排')
    if mode=='study':
        courses=data.get('courses',[])
        add('timetable','录入每周课表',('已录入 '+str(len(courses))+' 节课程') if courses else '还未录入课表','courses','管理课程和用品')
    if mode in ('family','study','elders'):
        add('message','给家人留句话','已有留言' if data.get('message','').strip() else '还没有留言；可随时用手机修改','message','编辑留言')
    if mode=='leisure':
        photos=[p for p in (root/'moods').glob('*') if p.suffix.lower() in ('.png','.jpg','.jpeg')]
        add('photos','准备你的相册',('已添加 '+str(len(photos))+' 张照片') if photos else '还没有照片，屏幕暂时显示日历','photos','上传照片')
        add('quote','选择陪伴文字','可设置固定短句，留空则按日轮换','display','设置短句')
    if mode=='door':add('guide','设置出门检查','请按自己的习惯填写钥匙、雨具等必带物品','display','编辑检查提示')
    if mode=='work':
        try: edition=feeds.read_bundle(root)['editorial'].get('date','')
        except (OSError,ValueError):edition=''
        status=('晨报日期 '+str(edition)+' · '+('今日内容' if edition==today.isoformat() else '待更新')) if edition else '尚未收到项目晨报'
        source_label='独立数据源每15分钟同步；上游负责生成内容' if os.environ.get('KINDLE_BOARD_FEED_URL') else '当前由本机定时任务生成；不是实时项目接口'
        steps.append('<div class="setup-step"><b>项目与运营晨报</b><span>'+escape(status)+'</span><small>'+source_label+'</small></div>')
        if os.environ.get('KINDLE_BOARD_FEED_URL'):
            sync=feeds.read_json(root/'sync-status.json',{})
            steps.append('<p class="muted">'+escape(sync.get('message','等待首次同步'))+' · 最近成功 '+escape(sync.get('last_success') or '尚无')+'</p>')
    return '<section class="setup-guide"><h2>先把内容准备好</h2><p class="muted">按需配置，不必填满所有卡片。已有数据会保留，重复安排无需每天重填。</p>'+''.join(steps)+'</section>'

def render(root,today,csrf,scene=''):
    data=f.read(root);selected=f.active_scenes(data)
    import ashare
    live_invest=(root / ashare.CONFIG_NAME).exists()
    head='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>场景设置</title><style>
*{box-sizing:border-box}body{max-width:760px;margin:28px auto;padding:0 20px;font:17px/1.6 sans-serif;color:#222;background:#fafafa}h1{font-size:28px}h2{font-size:21px;margin-top:28px}label{display:block;margin:12px 0}input,select,textarea,button{font:inherit;padding:9px;max-width:100%;border:1px solid #aaa;border-radius:5px;background:white}input:not([type=checkbox]),textarea,select{width:100%}button{margin:12px 0;cursor:pointer}a{color:#222}fieldset{border:1px solid #ccc;margin:14px 0;padding:10px}legend,.muted{font-size:14px;color:#555}.check{display:inline-block;margin:6px 15px 6px 0}details,.card{padding:14px 18px;margin:12px 0;background:white;border:1px solid #ddd;border-radius:8px}.card{display:block;text-decoration:none}.card b{font-size:20px}.card p{margin:5px 0}.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}.course{border-bottom:1px solid #ddd;padding:10px 0}summary{cursor:pointer}.preview{display:inline-block;margin:12px 0}@media(max-width:480px){.two{display:block}}
.setup-step{display:block;padding:14px 16px;background:#fff;border:1px solid #ddd;border-left:4px solid #333;border-radius:6px;margin:10px 0;text-decoration:none}.setup-step b,.setup-step span,.setup-step small{display:block}.setup-step span{margin:5px 0;font-size:16px}.setup-step small{color:#555;font-size:13px}.module-option{display:block;border-bottom:1px solid #eee;padding:10px 0;margin:0}.module-option small{display:block;margin:4px 0 0 25px;color:#555;font-size:14px;line-height:1.5}.setup-guide h2{margin-bottom:5px}
</style>''' 
    descriptions={
      'invest':('A 股自选观察：仅展示股票行情，不计算未持有股票的资产。' if live_invest else '模拟股票看板：持仓总览、持仓、自选与数据状态。所有数据均为虚构样本。'),
      'work':'今日重点、项目、运营选题与新闻。来自当前已接入的项目晨报。',
      'family':'共同日程、接送、采购、家务与留言。重复安排只设置一次。',
      'study':'每周课表、今日学习任务、完成情况与明日用品。',
      'elders':'大字日期天气与当天提醒；一次显示一项。',
      'door':'出行安排、必带物品和天气，只显示出门专用内容。',
      'leisure':'照片或日历、每日短句，按天轮换。'}
    if scene not in f.MODES:
        html=head+'<a href="./">← 返回看板</a><h1>让这块屏适合你的日常</h1><p>先选顶部场景，再进入各场景配置内容。已有安排会保留，不需要每天重填。</p><p><a href="location">设置天气城市 →</a></p><p><a href="ashare-settings">设置 A 股自选行情 →</a></p><p><a href="ashare-positions">录入 A 股持仓 →</a></p><p><a href="hkstock-positions">录入港股持仓 →</a></p><p><a href="install">给另一台 Kindle 安装 →</a></p><p><a href="devices">设备绑定与管理 →</a></p><h2>顶部显示哪些场景</h2>'+form_start(csrf,'scenes')
        for i in range(1,6):
            html+='<label>位置 '+str(i)+'<select name="slot'+str(i)+'">'+options(dict({'':'不启用'},**f.VISIBLE_TAB_MODES),selected[i-1] if i<=len(selected) else '')+'</select></label>'
        html+='<button>保存顶部场景</button></form><h2>配置场景内容</h2>'
        for mode in f.MODES:
            if mode=='leisure':continue
            count=len([t for t in data['tasks'] if t['mode']==mode]);details=(' · '+str(count)+'项安排') if mode in ('family','study','elders','door') else ''
            if mode=='study': details+=' · '+str(len(data.get('courses',[])))+'节每周课程'
            html+='<a class="card" href="manage?scene='+mode+'"><b>'+escape(f.scene_label(data,mode))+'</b><span class="muted"> · '+('已启用' if mode in selected else '未启用')+details+'</span><p>'+descriptions[mode]+'</p><span>配置内容 →</span></a>'
        return html+'</html>'
    mode=scene;settings=data.get('scene_content',{}).get(mode,{})
    html=head+'<a href="manage">← 全部场景</a><h1>'+escape(f.scene_label(data,mode))+'场景</h1><p>'+descriptions[mode]+'</p>'
    if mode=='invest': html+='<p><a href="ashare-settings">设置 A 股自选行情 →</a> · <a href="ashare-positions">录入 A 股持仓 →</a> · <a href="hkstock-positions">录入港股持仓 →</a></p>'
    if mode in selected: html+='<a class="preview" href="./?mode='+mode+'">打开屏幕预览 →</a>'
    else: html+='<p class="muted">尚未启用，可先配置内容，再到全部场景启用。</p>'
    html+=setup_guide(root,data,today,mode)
    html+='<h2 id="display">这一屏放什么</h2>'+form_start(csrf,'scene_content',mode,f.hidden('mode',mode)+f.hidden('modules_present','1'))
    html+='<label>顶部名称（最多4字）<input name="label" maxlength="4" value="'+escape(f.scene_label(data,mode),quote=True)+'"></label><fieldset><legend>显示模块</legend>'
    for key,label in f.MODULES[mode].items():
        html+='<label class="module-option"><input type="checkbox" name="module_'+key+'" value="1"'+(' checked' if key in f.modules_for(data,mode) else '')+'>'+label+'<small>'+MODULE_HELP[key]+'</small></label>'
    html+='</fieldset><p class="muted">关闭模块只隐藏显示，保留已有数据。日期始终显示，至少保留一个模块。</p>'
    if mode not in ('work','invest'):
        note=settings.get('note','' if mode=='leisure' else f.SCENE_HINTS[mode][1])
        html+='<label>'+('固定短句（留空则每日轮换）' if mode=='leisure' else '固定提示')+'<textarea name="note" maxlength="80">'+escape(note)+'</textarea></label>'
    html+='<button>保存显示内容</button></form>'
    if mode in ('family','study','elders','door'):
        html+='<h2 id="plans">添加'+('学习任务' if mode=='study' else '安排')+'</h2>'+form_start(csrf,'add',mode)+plan_fields(today,mode)+'<button>保存计划</button></form><h2>已有安排</h2>'
        tasks=[t for t in data['tasks'] if t['mode']==mode]
        for t in tasks:
            html+='<details><summary>'+escape(t['title'])+' · '+f.repeat_label(t)+'</summary>'+form_start(csrf,'edit',mode,f.hidden('id',t['id']))+plan_fields(today,mode,t)+'<button>保存修改</button></form>'+form_start(csrf,'delete',mode,f.hidden('id',t['id']))+'<button>删除这条计划</button></form></details>'
        if not tasks:html+='<p class="muted">还没有安排。设置每周计划后，会在对应日期自动出现。</p>'
    if mode=='study':
        html+='<h2 id="courses">每周课表</h2><p>录入每周固定课程，可设学期起止日期。当天课表和明日用品会自动切换。</p>'+form_start(csrf,'course_add',mode)
        html+='<label>课程<input name="title" maxlength="30" required></label><div class="two"><label>星期<select name="weekday">'+options({str(n):'周'+v for n,v in enumerate('一二三四五六日')},'0')+'</select></label><label>上课时间<input name="time" type="time" required></label></div><div class="two"><label>开始日期<input name="start" type="date" value="'+today.isoformat()+'" required></label><label>结束日期（可选）<input name="end" type="date"></label></div><label>要带的用品（可选）<input name="materials" maxlength="80"></label><button>添加课程</button></form>'
        for c in sorted(data.get('courses',[]),key=lambda c:(c['weekday'],c['time'])):
            html+='<div class="course"><b>周'+'一二三四五六日'[c['weekday']]+' '+escape(c['time']+' '+c['title'])+'</b><p>'+escape(c.get('materials') or '未设置用品')+'</p>'+form_start(csrf,'course_delete',mode,f.hidden('id',c['id']))+'<button>删除课程</button></form></div>'
    if mode in ('family','study','elders'):
        html+='<h2 id="message">家庭留言</h2><p class="muted">在启用了留言模块的场景共享显示。</p>'+form_start(csrf,'message',mode)+'<textarea name="message" maxlength="120">'+escape(data.get('message',''))+'</textarea><button>保存留言</button></form>'
    if mode=='leisure':
        html+='<h2 id="photos">上传照片</h2><p>PNG/JPEG，每张最多4MB。按天自动换一张，屏幕上也可手动切换。</p><input id="photo" type="file" accept="image/png,image/jpeg"><button type="button" onclick="uploadPhoto()">上传照片</button><p id="photo-status"></p><script>function uploadPhoto(){var f=document.getElementById("photo").files[0],s=document.getElementById("photo-status");if(!f){s.textContent="请选择照片";return;}if(f.size>4194304){s.textContent="照片请小于4MB";return;}s.textContent="正在上传";fetch("family/photo",{method:"POST",headers:{"X-Form-Token":'+json.dumps(csrf)+'},body:f}).then(function(r){if(!r.ok)return r.text().then(function(t){throw new Error(t)});s.textContent="上传成功";}).catch(function(e){s.textContent=e.message;});}</script>'
    if mode=='work': html+='<h2>当前数据来源</h2><p>项目和运营内容来自已接入的项目晨报；天气城市可在<a href="location">天气设置</a>中选择。外部业务系统需单独接入；这里不会用示例内容冒充真实数据。</p>'
    return html+'</html>'
