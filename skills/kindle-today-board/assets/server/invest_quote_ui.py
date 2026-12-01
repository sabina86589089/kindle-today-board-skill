"""Device-owner quote setup. The reader never has access to these forms."""
from html import escape
from datetime import datetime
from zoneinfo import ZoneInfo
import math
import invest_settings as settings
import invest_ledger as ledger
import invest_managed_quotes as managed
from positions_ui import STYLE
from ledger_mobile import CSS

MARKETS={'a':('A 股 / ETF','麦蕊','Licence','https://www.mairui.club/gratis'),
         'hk':('港股','TickFlow','API Key','https://tickflow.org/dashboard/keys/')}
EXTRA='''
.quote-nav{display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:13px;margin-bottom:22px}.quote-intro{font-size:14px;color:#64766b;margin:12px 0 22px}.quote-status{background:#eaf0e9;color:#225342;border-radius:10px;padding:12px 14px;font-size:14px;margin-bottom:18px}.quote-status small{display:block;font-size:12px;margin-top:4px}.quote-tools{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:12px}.quote-tools button{padding:12px 4px;border:1px solid #c9d5cc;background:#fff;border-radius:10px;color:#486457;font-size:14px}.quote-tools form button{width:100%}.quote-tools button:disabled{opacity:.5}.quote-note{font-size:12px;color:#64766b;margin:16px 0}.quote-link{display:flex;justify-content:space-between;align-items:center;gap:12px;border-top:1px solid #d6ded7;padding-top:14px;margin-top:18px}.quote-link span{font-size:12px;color:#64766b}.quote-link a{font-size:13px;color:#486457;white-space:nowrap}.credential-label{font-size:14px}.quote-provider{font-size:13px;color:#64766b;margin:0 0 12px}h1{font-size:25px}.quote-delete{margin:0}.quote-delete .confirmation{margin:18px 0}input[type=password]{font-family:system-ui,sans-serif}.quote-help{font-size:12px;color:#64766b;margin-top:20px;border-top:1px solid #d6ded7;padding-top:16px}
'''

def message(result):
    if result=='using_own':return '已切换为自己的接口，原密钥和持仓保留。'
    if result=='using_managed':return '已切换为公共行情，无需填写密钥。'
    if result=='saved':return '密钥已保存，点击「检查连接」确认是否可用。'
    if result=='removed':return '密钥已移除，股票、现金和上次报价已保留。'
    if result.startswith('checked_'):return settings.status_text({'state':result[8:]})
    return ''

def summary(root,market):
    shared=managed.status(root,market)
    if shared.get('managed'):
        label='已开通' if shared.get('eligible') else '暂不可用'
        return '<div class="quote-link"><span>公共行情 · '+label+'</span><a href="quote-settings?market='+market+'">服务状态 →</a></div>'
    state=settings.connection_status(root,market)
    label={'not_configured':'未接入','ok':'检查通过','checking':'检查中','failed':'连接未通过'}.get(state.get('state'),'已配置')
    return '<div class="quote-link"><span>'+('港股' if market=='hk' else 'A 股 / ETF')+'行情 · '+label+'</span><a href="quote-settings?market='+market+'">行情连接 →</a></div>'

def needs_setup(root,market):
    return not managed.status(root,market).get('managed') and settings.connection_status(root,market).get('state')=='not_configured'

def first_setup(root,market):
    if not needs_setup(root,market):return ''
    return '<section class="panel" data-quote-onboarding><h2>先连接行情</h2><p>申请自己的 '+('TickFlow API Key' if market=='hk' else '麦蕊 Licence')+'，在手机里保存，再添加股票并检查连接。</p><p class="hint">未连接前可保存持仓和现金，Kindle 暂不显示新价格。接口权限和额度由你自己的套餐决定。</p><a class="settings-link" href="quote-settings?market='+market+'">配置'+('港股' if market=='hk' else 'A股 / ETF')+'行情 →</a></section>'

def apply(root,market,form):
    if market not in MARKETS:raise ValueError('请选择有效市场')
    action=form.get('action','')
    if action not in ('save_'+market,'check_'+market,'clear_'+market,'own_'+market,'managed_'+market):raise ValueError('请选择当前市场的操作')
    kind=action.split('_',1)[0]
    if kind in ('own','managed'):
        managed.set_mode(root,market,kind)
        return 'using_own' if kind=='own' else 'using_managed'
    if managed.status(root,market).get('managed'):raise ValueError('当前使用公共行情；如需管理自己的密钥，请先切换来源')
    if kind=='check':return 'checked_'+settings.check_connection(root,market,cache_quote=True)['state']
    with ledger.account_guard(root):
        if kind=='save':
            if not form.get('credential','').strip() and not settings._credential(root,market):raise ValueError('请先粘贴你的行情密钥')
            settings.save_credentials(root,market,form.get('credential',''))
            return 'saved'
        if form.get('confirmed')!='yes':raise ValueError('请确认移除行情密钥')
        settings.clear_credentials(root,market)
        return 'removed'

def managed_page(root,market,csrf,notice,state):
    esc=lambda value:escape(str(value),quote=True)
    title='港股' if market=='hk' else 'A 股 / ETF'
    until=datetime.fromtimestamp(state['expires'],ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d') if state['expires'] else '未开通'
    body='<p class="quote-status">'+('公共行情已开通' if state.get('eligible') else esc(state.get('reason','服务暂不可用')))+'</p><p>市场：'+title+'</p><p>有效期至 '+until+'</p><p class="quote-note">行情由云端服务提供，无需填写密钥。接口暂不可用时保留上次报价，不影响你的持仓与现金。</p>'
    form='<form method="post" action="quote-settings?market='+market+'"><input type="hidden" name="csrf" value="'+esc(csrf)+'"><input type="hidden" name="market" value="'+market+'"><input type="hidden" name="action" value="own_'+market+'"><button class="primary">使用自己的接口</button></form>'
    return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>公共行情服务</title><style>'+STYLE+CSS+EXTRA+'</style></head><body><main><nav class="quote-nav"><a href="invest-account?market='+market+'">← 返回我的股票</a></nav><header><h1>公共行情服务</h1></header><nav class="tabs"><a href="quote-settings?market=a"'+(' aria-current="page"' if market=='a' else '')+'>A 股 / ETF</a><a href="quote-settings?market=hk"'+(' aria-current="page"' if market=='hk' else '')+'>港股</a></nav>'+('<p class="status">'+esc(notice)+'</p>' if notice else '')+'<section class="panel">'+body+form+'</section></main></body></html>'

def page(root,market,csrf,notice='',remove_error=False):
    market='hk' if market=='hk' else 'a'
    title,provider,key_label,url=MARKETS[market]
    shared=managed.status(root,market)
    if shared.get('managed'):return managed_page(root,market,csrf,notice,shared)
    configured=bool(settings._credential(root,market))
    status=settings.connection_status(root,market)
    if notice==settings.status_text(status):notice=''
    def esc(value):return escape(str(value),quote=True)
    def form(action,content):
        hidden='<input type="hidden" name="csrf" value="'+esc(csrf)+'"><input type="hidden" name="market" value="'+market+'"><input type="hidden" name="action" value="'+action+'_'+market+'">'
        return '<form method="post" action="quote-settings?market='+market+'">'+hidden+content+'</form>'
    html='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>投资屏行情连接</title><style>'+STYLE+CSS+EXTRA+'</style></head><body><main><nav class="quote-nav"><a href="invest-account?market='+market+'">← 返回我的股票</a><a href="'+url+'" target="_blank" rel="noopener noreferrer">获取 '+key_label+' ↗</a></nav><header><h1>行情连接</h1></header><p class="quote-intro">使用你自己的接口账号，为这台 Kindle 提供行情。</p><nav class="tabs"><a href="quote-settings?market=a"'+(' aria-current="page"' if market=='a' else '')+'>A 股 / ETF</a><a href="quote-settings?market=hk"'+(' aria-current="page"' if market=='hk' else '')+'>港股</a></nav>'
    if notice:html+='<p class="status" role="status">'+esc(notice)+'</p>'
    html+='<section class="panel"><p class="quote-provider">'+title+' · '+provider+'</p><div class="quote-status">'+esc(settings.status_text(status))
    stamp=status.get('checked_at')
    if isinstance(stamp,(int,float)) and math.isfinite(stamp) and stamp>0:
        try:html+='<small>上次检查 '+datetime.fromtimestamp(stamp,ZoneInfo('Asia/Shanghai')).strftime('%m-%d %H:%M')+'</small>'
        except (ValueError,OverflowError,OSError):pass
    if shared.get('eligible'):html+=form('managed','<button class="primary">恢复公共行情</button>')
    html+='</div>'+form('save','<label class="credential-label">'+provider+' '+key_label+'<input type="password" name="credential" autocomplete="new-password" maxlength="256" placeholder="'+('已保存；留空保留，粘贴新密钥即可更换' if configured else '粘贴你的 '+key_label)+'"'+('' if configured else ' required')+'></label><button class="primary">保存密钥</button>')
    html+='<div class="quote-tools">'+form('check','<button type="submit">检查连接</button>')+'<button type="button" data-remove'+('' if configured else ' disabled')+'>移除密钥</button></div><p class="quote-note">先添加一只股票，再检查连接。每个市场每分钟最多检查一次。</p></section><p class="quote-help">这里仅接入行情，不读取券商账户。调用额度与行情权限由你的接口套餐决定。密钥保存在托管服务器私有文件中，当前未做静态加密；页面不回显，运行时用于请求行情。你可移除密钥，持仓与现金保留。</p></main>'
    confirmation='<p>移除后停止请求新行情，已有持仓、现金和缓存保留。</p><label class="confirmation"><input type="checkbox" name="confirmed" value="yes" required>确认移除 '+provider+' 密钥</label><button class="primary">确认移除</button>'
    html+='<dialog class="sheet" id="quote-remove"><div class="sheet-head"><h2>移除行情密钥</h2><button class="sheet-close" type="button" data-close aria-label="取消移除">×</button></div><div class="sheet-body">'+form('clear',confirmation)+'</div></dialog>'
    return html+'''<script>
(()=>{
 const dialog=document.querySelector('#quote-remove');
 function close(){if(dialog.open)dialog.close();if(location.hash==='#remove-key')history.back();}
 document.querySelector('[data-remove]').addEventListener('click',()=>{history.pushState({quoteRemove:true},'','#remove-key');dialog.showModal();});
 document.querySelector('[data-close]').addEventListener('click',close);
 dialog.addEventListener('cancel',event=>{event.preventDefault();close();});
 dialog.addEventListener('click',event=>{const r=dialog.getBoundingClientRect();if(event.target===dialog&&(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom))close();});
 window.addEventListener('popstate',()=>{if(location.hash!=='#remove-key'&&dialog.open)dialog.close();});
 document.querySelectorAll('form').forEach(form=>form.addEventListener('submit',()=>{const button=form.querySelector('button[type=submit],button.primary');if(button){button.disabled=true;button.textContent='正在处理…';}}));
 window.addEventListener('pageshow',()=>document.querySelectorAll('form button').forEach(button=>button.disabled=false));
})();
</script></body></html>'''
