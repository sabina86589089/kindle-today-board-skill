"""Small device-local scene selector, compatible with Kindle HTML forms."""
from html import escape
CHOICES={'work':'工作','family':'家庭','study':'学习','invest':'投资','elders':'长辈','door':'出门','clock':'时钟'}
HINTS={'work':'重点事项、项目与运营','family':'家庭安排与留言','study':'学习计划与课程','invest':'资产、持仓与走势','elders':'大字提醒、明日安排与家人留言','door':'天气、出行安排与必带检查','clock':'时间、天气、月历与未来两天预报'}
def selection(form):
    selected=[]
    for key in CHOICES:
        if form.get('show_'+key)=='1':
            value=form.get('order_'+key,'')
            if value not in tuple(str(i) for i in range(1,len(CHOICES)+1)):raise ValueError('顺序请选择1到'+str(len(CHOICES)))
            selected.append((int(value),key))
    if len(selected)>5:raise ValueError('顶部最多显示5个场景，请先取消一个再添加')
    if not selected:raise ValueError('至少显示一个场景')
    if len(set(n for n,k in selected))!=len(selected):raise ValueError('已勾选场景的顺序不能重复')
    return [k for n,k in sorted(selected)]
def page(current,csrf,error='',form=None,device=True):
    rows=''
    unused=[n for n in range(1,len(CHOICES)+1) if n>len([k for k in current if k in CHOICES])]
    chosen=[k for k in current if k in CHOICES]
    for key,label in CHOICES.items():
        order=chosen.index(key)+1 if key in chosen else unused.pop(0)
        enabled=key in chosen
        if form is not None:enabled=form.get('show_'+key)=='1';order=form.get('order_'+key,str(order))
        rows+='<div class="row"><label><input type="checkbox" name="show_'+key+'" value="1"'+(' checked' if enabled else '')+'>'+label+'<small>'+HINTS[key]+'</small></label><select aria-label="'+label+'顺序" name="order_'+key+'">'+''.join('<option value="'+str(n)+'"'+(' selected' if str(order)==str(n) else '')+'>'+str(n)+'</option>' for n in range(1,len(CHOICES)+1))+'</select>'+('<a class="module-link" href="scene-modules?mode='+key+'">内容</a>' if key not in ('wallpaper','clock') else '')+'</div>'
    return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>屏幕设置</title><style>*{box-sizing:border-box}body{margin:0 auto;padding:12px 24px;max-width:600px;font:17px/1.4 sans-serif;color:#111;background:white}h1{font-size:24px;margin:0 0 8px}p{font-size:14px}.row{border-bottom:1px solid #aaa;padding:5px 0;overflow:hidden}.row label{display:inline-block;padding:2px 0}.row small{display:block;font-size:11px;color:#555;margin-left:34px}.row select{margin-top:2px}.row .module-link{float:right;font-size:13px;padding:6px;margin:3px 8px 0 0}input{width:22px;height:22px;vertical-align:middle;margin-right:12px}select{float:right;font-size:18px;padding:6px 14px}nav{text-align:right;margin-top:12px}button,a{display:inline-block;border:1px solid #555;color:#111;background:white;font-size:16px;padding:9px 14px;text-decoration:none;margin-left:8px}.error{border:1px solid #111;padding:8px}</style><h1>顶部显示哪些标签</h1><p>顶部最多显示5个标签；勾选后由右侧数字决定顺序。'+('只影响这台屏幕。' if device else '修改空间默认标签；单独配置的设备不受影响。')+'</p>'+('<p class="error">'+escape(error)+'</p>' if error else '')+'<form method="post" action="screen-settings"><input type="hidden" name="csrf" value="'+escape(csrf,quote=True)+'">'+rows+'<nav><a href="./">取消</a><button type="submit">保存并返回</button></nav></form><script>var boxes=document.querySelectorAll("input[type=checkbox]");function limit(){var count=0,i;for(i=0;i<boxes.length;i++)if(boxes[i].checked)count++;for(i=0;i<boxes.length;i++)boxes[i].disabled=count>=5&&!boxes[i].checked}for(var i=0;i<boxes.length;i++)boxes[i].onchange=limit;limit();</script></html>'
