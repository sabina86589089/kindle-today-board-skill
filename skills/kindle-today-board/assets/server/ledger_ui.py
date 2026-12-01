"""Owner-only mobile account journal. Hosted login/binding is a separate layer."""
from datetime import datetime
from html import escape
from uuid import uuid4
from zoneinfo import ZoneInfo
from pathlib import Path
import re
import json
import ashare
import hkstock
import invest_ledger as ledger
from positions_ui import STYLE

CSS='''
.balance{font-size:32px;font-weight:600;font-variant-numeric:tabular-nums;margin:6px 0 16px}.summary-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;font-size:12px;color:#57675f}.summary-grid strong{display:block;font-size:19px;color:#203932}.actions{display:flex;gap:12px;margin:24px 0}.actions a{flex:1;background:#225342;color:white;padding:12px;text-align:center;border-radius:12px;text-decoration:none}.journal-entry{border-bottom:1px solid #d6ded7;padding:16px 0}.journal-entry:last-child{border:0}.entry-top{display:flex;justify-content:space-between;gap:8px}.journal-entry p{font-size:13px;margin:4px 0;color:#57675f}.journal-entry form{margin-top:8px}.journal-entry button{background:none;border:0;padding:4px 0;color:#486457;text-decoration:underline}.badge{font-size:12px;color:#64766b}.voided{opacity:.65}.secondary{display:block;text-align:center;margin-top:14px;font-size:14px}.money-note{font-size:12px;color:#64766b;margin-top:10px}summary{cursor:pointer;font-weight:600}details.panel{margin-top:20px}details.panel[open]>summary{margin-bottom:20px}#trade,#funds{scroll-margin-top:20px}.record-nav{display:flex;justify-content:space-between;gap:16px;margin:20px 0;font-size:14px}
'''

def esc(value):return escape(str(value),quote=True)
def hidden(name,value):return '<input type="hidden" name="'+esc(name)+'" value="'+esc(value)+'">'
def module(market):return hkstock if market=='hk' else ashare
def symbols(root,market):return hkstock.watchlist(root) if market=='hk' else ashare.read(root)['codes']
def now():return datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%dT%H:%M')

def cached_prices(root,market):
    import invest_managed_quotes
    shared=invest_managed_quotes.client_for(root,market)
    if shared is not None:
        # Never mix retained personal-provider prices into managed valuations.
        rows=shared.cached_quotes(symbols(root,market))
        return {row['code']:str(row['price']) for row in rows if row.get('price') and ledger.D(str(row['price'])).is_finite() and ledger.D(str(row['price']))>0}
    path=Path(root)/(hkstock.CACHE_NAME if market=='hk' else ashare.CACHE_NAME)
    try:data=json.loads(path.read_text())
    except (OSError,ValueError):return {}
    rows=data.get('rows',[]) if market=='hk' and isinstance(data,dict) else list(data.values()) if isinstance(data,dict) else []
    result={}
    for row in rows:
        try:
            price=ledger.D(str(row['price']))
            if price.is_finite() and price>0:result[row['code']]=str(price)
        except (KeyError,TypeError,ValueError,ArithmeticError):pass
    return result

def cumulative_pnl(root,market):
    state=ledger.state(root,market)
    if state is None:return None
    quotes=cached_prices(root,market);unrealized=ledger.D(0)
    for code,holding in state['holdings'].items():
        if code not in quotes:return None
        unrealized+=ledger.cents(ledger.D(quotes[code])*holding['shares'])-ledger.D(holding['basis'])
    return ledger.text_money(ledger.D(state['realized'])+ledger.D(state['dividends'])+unrealized)

def fee_note(market):
    if market=='hk':return '0表示不计手续费及税费，请按成交单总费用填写。普通港股股票印花税买卖双方各0.1%，另有佣金等；部分品种豁免。'
    return '0表示不计手续费及税费，请按成交单总费用填写。普通A股股票卖出印花税通常0.05%，另有佣金、过户费等；基金等按品种规则。'

def entry_warnings(root,market,form):
    warnings=[]
    try:
        shares=int(str(form.get('shares','0')));price=ledger.D(str(form.get('price','0')))
        fee=ledger.D(str(form.get('fee','0')))
    except (ValueError,ArithmeticError):return warnings
    if fee==0:warnings.append('费用填0会按无手续费和税费计算，请核对成交单。')
    if market=='a' and shares>0 and shares%100:warnings.append('股数不是常见100股整手；科创板等及零股规则可能不同，请按实际成交核对，仍可记录。')
    code=str(form.get('code','')).strip()
    if market=='hk':
        try:code=hkstock.normalize_symbol(code)
        except ValueError:code=''
    reference=cached_prices(root,market).get(code)
    if reference and price.is_finite() and price>0 and abs(price/ledger.D(reference)-1)>ledger.D('.3'):
        warnings.append('成交价与最近报价相差超过30%；历史成交或除权可能正常，请核对，仍可记录。')
    return warnings

def entry_support(root,market):
    prices=json.dumps(cached_prices(root,market)).replace('<','\\u003c')
    return '<script type="application/json" id="entry-reference-prices">'+prices+'</script>'+'''<script>
(()=>{
const prices=JSON.parse(document.getElementById('entry-reference-prices').textContent),market=MARKET;
document.querySelectorAll('form').forEach(form=>{
 if(!form.querySelector('[name=price]')||!form.querySelector('[name=shares]'))return;
 const hint=document.createElement('p');hint.className='hint';hint.setAttribute('role','status');hint.dataset.entryAdvice='';form.append(hint);
 function update(){
  const field=name=>form.querySelector('[name='+name+']')?.value||'',notes=[];
  let code=field('code').trim().toUpperCase();
  if(market==='hk'){code=code.replace(/\.HK$/,'');if(/^\d{1,5}$/.test(code))code=code.padStart(5,'0')+'.HK';}
  const shares=Number(field('shares')),price=Number(field('price')),reference=Number(prices[code]);
  if(Number(field('fee'))===0)notes.push('费用填0按无手续费和税费计算，请核对成交单。');
  if(market==='a'&&shares>0&&shares%100)notes.push('不是常见100股整手；不同板块和零股规则可能不同，请核对，仍可记录。');
  if(reference>0&&price>0&&Math.abs(price/reference-1)>.3)notes.push('成交价与最近报价相差超过30%，请核对，仍可记录。');
  hint.textContent=notes.join(' ');
 }
 form.addEventListener('input',update);form.addEventListener('change',update);update();
});
})();
</script>'''.replace('MARKET',json.dumps(market))

def cash_number(value):
    text=str(value).strip().translate(str.maketrans('０１２３４５６７８９，．','0123456789,.'))
    if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?',text):
        raise ValueError('现金金额请填写数字，最多两位小数')
    return ledger.number(text.replace(',',''),'现金')

def apply(root,market,form):
    ledger.market_key(market);action=form.get('action')
    if action in ('initialize','revise_opening'):
        if form.get('confirmed')!='yes':raise ValueError('请先核对并确认当前持仓和现金')
        with ledger.account_guard(root):
            account=module(market).positions(root)
            # Legacy writers take the same lock until migration has committed.
            if form.get('snapshot')!=snapshot_id(account):raise ValueError('持仓已变化，请重新核对建账信息')
            account['cash']=str(cash_number(form.get('cash','')))
            if action=='initialize':ledger.initialize(root,market,account,form.get('at') or now())
            else:ledger.revise_opening(root,market,form.get('revision',''),form.get('request',''),cash=account['cash'])
        return '起始数据已保存。以后有买卖，再来更新即可。',None
    if action in ('preview','record'):
        form=dict(form)
        if market=='hk' and form.get('code'):form['code']=hkstock.normalize_symbol(form['code'])
        normalized=ledger.normalize(market,form)
        current=ledger.state(root,market) or {}
        available=set(symbols(root,market))|set(current.get('holdings',{}))
        if normalized.get('kind')=='buy' and normalized['code'] not in available and len(available)>=8:
            raise ValueError('看板最多显示8只股票，请先移除不再需要的自选')
        state=ledger.record(root,market,form,form.get('request',''),form.get('revision',''),preview=action=='preview')
        return ('请核对本次记录，确认后才会保存。' if action=='preview' else '已保存，持仓与现金已同步更新。'),(state if action=='preview' else None)
    if action=='void':
        if form.get('confirmed')!='yes':raise ValueError('请确认撤销记录')
        ledger.void(root,market,form.get('target'),form.get('request',''),form.get('revision',''))
        return '已撤销并重算。原记录仍保留，可重新录入正确内容。',None
    raise ValueError('操作无效')

def snapshot_id(account):
    import hashlib,json
    return hashlib.sha256(json.dumps(account,sort_keys=True).encode()).hexdigest()

def page(root,market,csrf,message='',preview=None,form=None):
    from ledger_mobile import CSS as MOBILE_CSS, SCRIPT
    ledger.market_key(market);form=dict(form or {});s=ledger.state(root,market)
    if market=='hk' and form.get('code'):
        try:form['code']=hkstock.normalize_symbol(form['code'])
        except ValueError:pass
    opening_edit=s is not None and not s['events'] and form.get('view')=='setup'
    currency='港元' if market=='hk' else '人民币';mark='HK$' if market=='hk' else '¥'
    position_route='hkstock-positions' if market=='hk' else 'ashare-positions'
    endpoint='invest-account?market='+market
    sheets=[]
    initial='confirm' if preview is not None else {'buy':'trade','sell':'trade','deposit':'funds','withdraw':'funds','dividend':'dividend','bonus':'bonus'}.get(form.get('kind'),'')
    initial_tab='records' if form.get('view')=='records' or form.get('action')=='void' else 'account'
    if message and form.get('action')=='void':
        active=any(str(e['id'])==str(form.get('target')) and e['kind']!='void' and not e['voided'] for e in (s or {}).get('events',[]))
        initial='void-'+str(form.get('target','')) if active else ''
    def post(action,body,request=None,revision=None):
        return '<form method="post" action="'+endpoint+'">'+hidden('csrf',csrf)+hidden('action',action)+hidden('market',market)+hidden('request',request or uuid4().hex)+hidden('revision',s['revision'] if revision is None and s else revision or 0)+body+'</form>'
    def field(title,name,typ='number',value='',extra=''):
        if name=='cash':
            value=form.get(name,value)
            try:value=format(cash_number(value),',.2f')
            except ValueError:pass
            return '<label>'+title+'<span class="money-entry"><span class="money-mark">'+mark+'</span><input name="cash" type="text" inputmode="decimal" data-money value="'+esc(value)+'" autocomplete="off" maxlength="20" required><span class="money-unit">元</span></span></label>'
        return '<label>'+title+'<input name="'+name+'" type="'+typ+'" value="'+esc(form.get(name,value))+'" '+extra+' required></label>'
    def at():return field('成交时间 · 北京时间','at','datetime-local',now(),'data-current-time')
    def select_kind(options):
        return '<label>变动类型<select name="kind">'+''.join('<option value="'+k+'"'+(' selected' if form.get('kind')==k else '')+'>'+v+'</option>' for k,v in options)+'</select></label>'
    stock_field_count=0
    def codes(include_watch=True):
        nonlocal stock_field_count
        stock_field_count+=1
        list_id="known-stocks-"+str(stock_field_count)
        available=list(dict.fromkeys((symbols(root,market) if include_watch else [])+list(s['holdings'])))
        options=''.join('<option value="'+esc(c)+'" label="'+esc(hkstock.FALLBACK_NAMES.get(c,c) if market=='hk' else c)+'"></option>' for c in available)
        example='00700' if market=='hk' else '002371'
        return '<label>股票代码<input name="code" type="text" inputmode="numeric" list="'+list_id+'" value="'+esc(form.get('code',''))+'" placeholder="例如：'+example+'" autocomplete="off" required></label><datalist id="'+list_id+'">'+options+'</datalist><p class="hint">输入股票代码，或选择已有股票。代码可在券商持仓或成交记录中查看。</p>'
    def action_button(sheet,label,kind=''):
        return '<button type="button" data-sheet="'+sheet+'"'+(' data-trade-kind="'+kind+'"' if kind else '')+'>'+label+'</button>'
    def sheet(ident,title,body):
        status='<p class="status" role="status">'+esc(message)+'</p>' if message and initial==ident else ''
        sheets.append('<dialog class="sheet" id="'+esc(ident)+'" aria-labelledby="'+esc(ident)+'-title"><div class="sheet-head"><h2 id="'+esc(ident)+'-title">'+title+'</h2><button class="sheet-close" type="button" data-close-sheet aria-label="关闭'+title+'">×</button></div><div class="sheet-body">'+status+body+'</div></dialog>')
    result='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Kindle 投资屏设置</title><style>'+STYLE+CSS+MOBILE_CSS+'</style></head><body data-initial-tab="'+initial_tab+'" data-initial-sheet="'+esc(initial)+'"><main>'
    result+='<nav class="page-nav"><a class="back" href="./?mode=invest'+('&amp;item=hk' if market=='hk' else '')+'">← 返回投资看板</a><a class="settings-link" href="invest-settings?market='+market+'">行情设置</a></nav><header><small>Kindle 投资看板</small><h1>设置投资屏</h1></header><nav class="tabs" aria-label="选择市场"><a href="invest-account?market=a"'+(' aria-current="page"' if market=='a' else '')+'>A 股 · 人民币</a><a href="invest-account?market=hk"'+(' aria-current="page"' if market=='hk' else '')+'>港股 · 港元</a></nav>'
    if message and not initial:result+='<p class="status" role="status">'+esc(message)+'</p>'
    if s is None or opening_edit:
        account=module(market).positions(root)
        rows=''.join('<li class="holding"><div class="security">'+esc(c)+'</div><div class="metrics"><span>当前持股<strong>'+str(p['shares'])+' 股</strong></span><span>持仓平均成本 · '+currency+'<strong>'+ashare.money(p['cost'])+'</strong></span></div></li>' for c,p in account['holdings'].items())
        result+='<section class="panel"><h2>以当前账户为起点</h2><p class="hint">不用补录以前的买卖。按券商当前账户填写，之后再记录新的交易。</p><h3 class="setup-step">1. 当前持仓</h3>'
        result+=('<ul class="holdings">'+rows+'</ul>' if rows else '<p class="hint">有股票请先添加；没有持仓可直接填写现金。</p>')
        result+='<a class="back" href="'+position_route+'">'+('修改当前持仓' if rows else '添加当前持仓')+' →</a>'
        result+=post('revise_opening' if opening_edit else 'initialize',hidden('view','setup')+hidden('snapshot',snapshot_id(account))+hidden('at','')+field('2. 当前现金余额 · '+currency,'cash',value=account['cash'])+'<p class="hint">只填账户里现在剩余的现金，不要填总资产，也不要填当初投入的本金。</p><p class="hint">总资产＝股票当前市值＋现金余额；股票市值由系统按最新可用行情计算。</p><label class="confirmation"><input type="checkbox" name="confirmed" value="yes" required>我已核对当前持仓和现金余额</label><button class="primary">确认当前账户</button>')+'<p class="money-note">从本次确认开始记录，之前的已实现盈亏不追溯。</p></section>'

    else:
        result+='<section id="account-pane" role="tabpanel" aria-labelledby="account-tab">'
        result+='<div class="panel"><span class="hint">账户里的现金 · '+currency+'</span><div class="balance">'+mark+ashare.money(float(s['cash']))+'</div><div class="summary-grid"><span>开始记录后卖出盈亏<strong>'+esc(s['realized'])+'</strong></span><span>开始记录后收到分红<strong>'+esc(s['dividends'])+'</strong></span></div></div><div class="mobile-actions">'+action_button('trade','买入','buy')+action_button('trade','卖出','sell')+'</div>'
        result+='<details class="simple-more"><summary>更多操作</summary><div class="more-actions">'+action_button('funds','转入 / 转出现金')+action_button('dividend','收到分红')+action_button('bonus','送转股')+(action_button('watchlist','管理自选') if market=='hk' else '<a class="settings-link" href="ashare-settings">管理自选</a>')+'</div></details>'
        rows=''.join('<li class="holding"><div class="security">'+esc(hkstock.FALLBACK_NAMES.get(c,c) if market=='hk' else c)+'</div><div class="metrics"><span>持股<strong>'+str(p['shares'])+' 股</strong></span><span>平均成本 · '+currency+'<strong>'+ashare.money(float(p['cost']))+'</strong></span><span>剩余成本<strong>'+ashare.money(float(p['basis']))+'</strong></span></div></li>' for c,p in s['holdings'].items())
        result+=('<p><a class="back" href="invest-account?market='+market+'&amp;view=setup">补录当前持仓 / 核对现金 →</a></p>' if not s['events'] else '')
        result+='<section><h2>当前持仓 <span class="count">'+str(len(s['holdings']))+' 只</span></h2>'+('<ul class="holdings">'+rows+'</ul>' if rows else '<p class="empty">暂无持仓。已有股票请先补录当前持仓；新发生的交易使用买入。</p>')+'</section>'
        result+='<details class="account-help"><summary>计算口径与使用说明</summary><p>采用移动加权平均成本，买入费用计入成本，卖出费用扣减收入。已实现盈亏不含分红；持仓市值与浮动盈亏在 Kindle 看板查看。</p><p>交易由你记录，不读取券商账户。漏记买卖会影响结果；断网时保留账本，估值以最近报价为准。</p><p>记账起点：'+esc(s['at'].replace('T',' '))+'。人民币与港元分别计算。</p><p>当前为本地管理预览；客户登录、扫码绑定和云端账户隔离尚未接入。</p></details></section>'
        trade=hidden('kind','sell' if form.get('kind')=='sell' else 'buy')+codes()+at()+'<div class="fields">'+field('买卖多少股','shares',extra='min="1" step="1" inputmode="numeric"')+field('每股成交价 · '+currency,'price',extra='min="0.0001" step="0.0001" inputmode="decimal"')+'</div>'+field('这笔手续费和税费 · '+currency,'fee',value='0',extra='min="0" step="0.01" inputmode="decimal"')+'<p class="hint">按实际成交填写；不同成交价分笔记录，清仓填写全部持股数量。</p><button class="primary">核对交易结果</button>'
        trade+='<p class="hint">'+esc(fee_note(market))+'</p><p class="hint">'+('港股每手股数随股票不同，碎股请按成交单填写。' if market=='hk' else 'A股常见100股整手，不同板块及零股规则不同；这里只记录真实成交。')+'</p>'
        sheet('trade','卖出' if form.get('kind')=='sell' else '买入',post('preview',trade))
        funds=select_kind([('deposit','转入资金'),('withdraw','转出资金')])+at()+field('实际金额 · '+currency,'amount',extra='min="0.01" step="0.01" inputmode="decimal"')+'<p class="hint">资金转入转出不算股票收益。</p><button class="primary">核对资金变动</button>'
        sheet('funds','资金变动',post('preview',funds))
        sheet('dividend','记录分红',post('preview',hidden('kind','dividend')+codes()+at()+field('税后分红到账 · '+currency,'amount',extra='min="0.01" step="0.01" inputmode="decimal"')+'<p class="hint">填写实际税后到账金额。</p><button class="primary">核对分红</button>'))
        sheet('bonus','送转股',post('preview',hidden('kind','bonus')+codes(False)+at()+field('新增股数','shares',extra='min="1" step="1" inputmode="numeric"')+'<p class="hint">新增股数不增加总成本。配股、合股等复杂公司行动暂需单独核对。</p><button class="primary">核对送转股</button>'))
        if market=='hk':
            sheet('watchlist','管理港股自选','<form method="post" action="hkstock-positions">'+hidden('csrf',csrf)+hidden('action','watchlist')+'<label>股票代码<textarea name="symbols" rows="3">'+esc(', '.join(symbols(root,market)))+'</textarea></label><p class="hint">最多8只；仍持仓的股票不能移出，历史记录会保留。</p><button class="primary">保存自选</button></form>')
        result+='<section id="records-pane" role="tabpanel" aria-labelledby="records-tab" hidden><h2>交易与资金记录</h2><p class="hint">填错可撤销原记录，再重新录入。</p>'
        entries=sorted((e for e in s['events'] if e['kind']!='void'),key=lambda e:(e['at'],e['id']),reverse=True)
        if not entries:result+='<div class="records-empty">暂无记录。每次买卖与资金变动都会保存在这里。</div>'
        for e in entries:
            result+='<div class="journal-entry'+(' voided' if e['voided'] else '')+'"><div class="entry-top"><strong>'+esc(ledger.KINDS[e['kind']])+'</strong><span class="badge">'+('已撤销' if e['voided'] else '已记账')+'</span></div><p>'+esc(e['at'].replace('T',' '))+' '+esc(e.get('code',''))+'</p><p>'+esc((str(e['shares'])+' 股' if 'shares' in e else e.get('amount','')+' '+currency)+(' × '+e['price']+'；费用 '+e['fee'] if 'price' in e else ''))+'</p>'
            if e.get('kind')=='set_position':result+='<p>'+('校对股数，保留原平均成本' if e.get('keep_cost') else '校对后平均成本 '+esc(e['cost'])+' '+currency)+'；现金不变</p>'
            if not e['voided']:
                ident='void-'+str(e['id'])
                result+='<button class="edit-record" type="button" data-sheet="'+ident+'">更正这笔记录</button>'
                sheet(ident,'撤销这笔记录','<p>'+esc(ledger.KINDS[e['kind']])+' · '+esc(e['at'].replace('T',' '))+'</p><p class="hint">撤销后重算所有后续记录。若造成超卖或现金不足，本次撤销会被拒绝；原记录仍保留。</p>'+post('void',hidden('target',e['id'])+'<label class="confirmation"><input type="checkbox" name="confirmed" value="yes" required>确认撤销并重算</label><button class="primary">撤销这笔记录</button>'))
            result+='</div>'
        result+='</section><nav class="account-tabs" role="tablist" aria-label="账户页面"><button id="account-tab" type="button" role="tab" aria-controls="account-pane" aria-selected="true" data-tab="account">看板数据</button><button id="records-tab" type="button" role="tab" aria-controls="records-pane" aria-selected="false" tabindex="-1" data-tab="records">交易记录</button></nav>'
        if preview is not None:
            kind=form.get('kind');e=ledger.normalize(market,form)
            content='<p>'+esc(e['at'].replace('T',' '))+'</p>'
            content+=''.join('<p class="hint">'+esc(note)+'</p>' for note in entry_warnings(root,market,form))
            if e.get('code'):content+='<p>'+esc(e['code'])+'</p>'
            if 'shares' in e:content+='<p>'+str(e['shares'])+' 股'+(' × '+esc(e['price'])+' '+currency+'；费用 '+esc(e['fee']) if 'price' in e else '')+'</p>'
            if 'amount' in e:content+='<p>实际金额 '+esc(e['amount'])+' '+currency+'</p>'
            content+='<hr><p class="hint">保存后现金账面余额</p><div class="balance">'+mark+ashare.money(float(preview['cash']))+'</div>'
            if e.get('code'):
                holding=preview['holdings'].get(e['code'],{'shares':0,'cost':'0'})
                content+='<p>该股票剩余 '+str(holding['shares'])+' 股 · 平均成本 '+ashare.money(float(holding['cost']))+'</p>'
            content+='<p class="hint">建账后累计已实现盈亏：'+esc(preview['realized'])+' '+currency+'</p>'
            fields=''.join(hidden(k,v) for k,v in form.items() if k in ('kind','at','code','shares','price','fee','amount'))
            content+=post('record',fields+'<button class="primary">确认保存这笔记录</button>',form['request'],form['revision'])+'<button class="secondary" type="button" data-close-sheet>取消，返回账户</button>'
            sheet('confirm','确认'+esc(ledger.KINDS[kind]),content)
    return result+'</main>'+''.join(sheets)+SCRIPT+'<noscript><p class="status">请启用浏览器 JavaScript，才能使用页面切换与录入弹层。</p></noscript></body></html>'
