"""Customer-facing adapters: no API credentials, no local admin links."""
from html import escape
from datetime import datetime
from zoneinfo import ZoneInfo
import ashare,hkstock,ledger_ui,invest_ledger as ledger
from positions_ui import STYLE
from ledger_mobile import CSS,SCRIPT
import re
import json,time,threading

DEVICE_CONTROLS_CSS='''<style>.customer-exit{vertical-align:middle;margin-left:12px;border:1px solid #777;background:#fff;font:12px sans-serif;padding:4px 7px;line-height:normal}.customer-scan{display:inline-block;margin-left:12px;padding:3px 6px;border:1px solid #777;font:13px sans-serif;vertical-align:middle;color:#111;text-decoration:none}.customer-empty-qr{display:table;width:100%;padding:8px 0}.customer-empty-qr img{display:table-cell;width:176px;height:176px;vertical-align:middle}.customer-empty-qr span{display:table-cell;padding-left:16px;vertical-align:middle;font:16px/1.6 sans-serif;color:#333}</style>'''

COMPACT_LIST_CSS='''<style id="customer-compact-list">
/* A short list keeps natural row height instead of consuming the viewport. */
.board-content[data-customer-invest] .live-watch .holding-table td{padding-top:7px!important;padding-bottom:7px!important;vertical-align:middle;line-height:1.2}
.board-content[data-customer-invest] .live-watch .holding-table td:first-child>b{display:block;font-size:17px;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.board-content[data-customer-invest] .live-watch .holding-table small{font-size:14px;line-height:1.2;margin-top:2px;white-space:nowrap}
.board-content[data-customer-invest] .live-watch .holding-table col:nth-child(1){width:29%}
.board-content[data-customer-invest] .live-watch .holding-table col:nth-child(2){width:16%}
.board-content[data-customer-invest] .live-watch .holding-table col:nth-child(3){width:20%}
.board-content[data-customer-invest] .live-watch .holding-table col:nth-child(4){width:23%}
.board-content[data-customer-invest] .live-watch .holding-table col:nth-child(5){width:12%}
.board-content[data-customer-invest] .live-watch .holding-table td:last-child a{padding:5px 6px;white-space:nowrap}
</style>'''

def device_controls(fragment,pair_link):
 exit_button='<button type="button" class="customer-exit" onclick="window.parent.postMessage(\'kindle-invest-exit\',\'*\')">退出</button>'
 title='<h3 class="module-title">我的资产'
 if title in fragment:fragment=fragment.replace(title,title+exit_button,1)
 else:fragment=re.sub(r'(<h2[^>]*>.*?)(</h2>)',lambda m:m[1]+exit_button+m[2],fragment,count=1,flags=re.S)
 link='<a class="customer-scan" href="'+escape(pair_link,quote=True)+'">扫码管理</a>'
 pattern=r'(<section class="invest-holdings live-watch"><h3>我的自选.*?只)'
 fragment=re.sub(pattern,lambda m:m[1]+link,fragment,count=1,flags=re.S)
 watch=re.search(r'(<section class="invest-holdings live-watch">.*?<tbody>)(.*?)(</tbody></table>)',fragment,re.S)
 if watch and not watch[2].strip():
  empty='<tr><td colspan="5"><div class="customer-empty-qr"><img src="pair.png" alt="手机扫码录入股票"/><span>扫码添加股票<br>填写持仓与资金<br>保存后自动显示</span></div></td></tr>'
  fragment=fragment[:watch.start(2)]+empty+fragment[watch.end(2):]
 return fragment+DEVICE_CONTROLS_CSS

def ensure(root):
 for name,content in [(ashare.CONFIG_NAME,{'licence':'','codes':[]}),(hkstock.SETTINGS_NAME,{'symbols':[]})]:
  path=root/name
  if not path.exists():
   import os,json
   fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
   with os.fdopen(fd,'w') as file:json.dump(content,file)

def clean(html,market):
 html=html.replace('<a class="settings-link" href="invest-settings?market='+market+'">行情设置</a>','')
 html=html.replace('href="./?mode=invest&amp;item=hk"','href="screen?item=hk"').replace('href="./?mode=invest"','href="screen"')
 html=html.replace('返回投资看板','预览 Kindle 投资屏').replace('href="ashare-settings"','href="watchlist?market=a"')
 html=html.replace('当前为本地管理预览；客户登录、扫码绑定和云端账户隔离尚未接入。','这里的数据仅用于当前 Kindle。请保管好手机，不要转发录入页面或二维码。')
 return html

_NAME_LOCK=threading.Lock()
_NAME_ATTEMPTS={}

def cached_names(root,market):
    path=root/(hkstock.CACHE_NAME if market=='hk' else ashare.CACHE_NAME)
    try:data=json.loads(path.read_text())
    except (OSError,ValueError):data={}
    rows=data.get('rows',[]) if market=='hk' and isinstance(data,dict) else list(data.values()) if isinstance(data,dict) else []
    names=ashare.cached_stock_names(root) if market=='a' else {}
    names.update({row['code']:str(row['name'])[:40] for row in rows if isinstance(row,dict) and row.get('code') and row.get('name') and row['name']!=row['code']})
    try:metadata=json.loads((root/'stock-names.json').read_text())
    except (OSError,ValueError):metadata={}
    for key,item in metadata.items():
        if key.startswith(market+':') and isinstance(item,dict) and item.get('name'):names.setdefault(key.split(':',1)[1],str(item['name'])[:40])
    if market=='a':names.update(ashare.cached_stock_names(root))
    return names

def stock_identity(root,market,value):
    code=stock_code(market,value);names=cached_names(root,market)
    if names.get(code) and names[code]!=code:return dict(code=code,name=names[code],found=True)
    key=(str(root.resolve()),market,code);stamp=time.time()
    with _NAME_LOCK:
        recent=[v for k,v in _NAME_ATTEMPTS.items() if k[0]==key[0] and stamp-v<60]
        if stamp-_NAME_ATTEMPTS.get(key,0)<60 or len(recent)>=12:return dict(code=code,name='',found=False)
        if len(_NAME_ATTEMPTS)>512:_NAME_ATTEMPTS.clear()
        _NAME_ATTEMPTS[key]=stamp
    name=''
    try:
        import invest_managed_quotes
        shared=invest_managed_quotes.client_for(root,market)
        if shared is not None:
            identity=shared.identity(code);name=identity.get('name','')
        elif market=='a':
            licence=ashare.read(root)['licence']
            if licence:
                name=(ashare.fund_names(root,licence) if ashare.is_fund(code) else ashare.stock_names(root,licence)).get(code,'')
            else:name=ashare.KNOWN_NAMES.get(code,'')
        elif (root/hkstock.KEY_NAME).exists():
            with hkstock._client(root) as client:rows=client.quotes.get(symbols=[code])
            for raw in rows:
                row=hkstock._quote(raw,[code])
                if row['code']==code:name=row['name'];break
        else:name=hkstock.FALLBACK_NAMES.get(code,'')
    except Exception:pass
    if not name or name==code:return dict(code=code,name='',found=False)
    with _NAME_LOCK:
        try:metadata=json.loads((root/'stock-names.json').read_text())
        except (OSError,ValueError):metadata={}
        metadata[market+':'+code]={'name':str(name)[:40],'at':stamp}
        if len(metadata)>64:metadata=dict(sorted(metadata.items(),key=lambda item:item[1].get('at',0))[-64:])
        hkstock._private_save(root,'stock-names.json',metadata)
    return dict(code=code,name=str(name)[:40],found=True)

DISPLAY_CSS="""
.display-header{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:20px}.display-header h1{font-size:25px;margin:0}.display-header a{font-size:13px;white-space:nowrap}.stock-list-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:24px 0 12px}.stock-list-head h2{margin:0;font-size:19px}.add-stock{border:0;border-radius:10px;background:#225342;color:#fff;padding:10px 15px;font-size:14px}.stock-card{padding:16px 0;border-bottom:1px solid #d6ded7}.stock-card-top{display:flex;justify-content:space-between;align-items:center;gap:12px}.stock-name{font-size:17px;font-weight:600}.stock-code{font-size:12px;color:#64766b;margin-top:2px}.stock-edit{border:0;background:#e6eee7;color:#225342;padding:8px 12px;border-radius:8px;font-size:13px}.stock-values{display:flex;gap:28px;margin-top:12px;font-size:12px;color:#64766b}.stock-values strong{display:block;color:#203932;font-size:17px;margin-top:4px}.cash-row{display:flex;align-items:center;justify-content:space-between;gap:12px}.cash-caption{font-size:13px;color:#64766b}.cash-value{font-size:25px;font-weight:600;margin-top:5px;font-variant-numeric:tabular-nums}.empty-stocks{text-align:center;padding:30px 12px;background:#fff;border:1px dashed #c9d5cc;border-radius:14px;color:#64766b;font-size:14px}.empty-stocks p{margin:0 0 16px}.visible-tools{border-top:1px solid #d6ded7;margin-top:24px;padding-top:18px}.visible-tools h2{font-size:14px;color:#64766b;margin:0 0 10px}.tool-buttons{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.tool-buttons button{border:1px solid #d6ded7;background:#fff;color:#486457;padding:11px 4px;border-radius:9px;font-size:13px}.sync-caption{font-size:12px;color:#64766b;margin:14px 0 0}.stock-form-actions{display:flex;gap:10px;align-items:center}.stock-form-actions .primary{flex:1}.stock-remove{border:0;background:none;color:#805349;font-size:13px;padding:12px}.sheet .hint{font-size:12px}.lot-preview{background:#eaf0e9;border-radius:10px;padding:12px;color:#225342;font-size:14px;font-weight:600}.display-main{padding-top:22px}.display-main .tabs{margin-bottom:22px}
"""

def cost_text(value):
 value=ledger.D(str(value)).quantize(ledger.D('.0001'),rounding=ledger.ROUND_HALF_UP)
 whole,decimals=format(value,'f').split('.')
 return whole+'.'+decimals.rstrip('0').ljust(2,'0')

def apply(root,market,form):
 action=form.get('action')
 if action not in ('display_stock','display_cash','display_remove','display_lot'):return ledger_ui.apply(root,market,form)
 ensure(root)
 with ledger.account_guard(root):
  state=ledger.state(root,market)
  if action=='display_cash':
   cash=ledger_ui.cash_number(form.get('cash',''))
   if state is None:
    account=(hkstock if market=='hk' else ashare).positions(root)
    if ledger_ui.snapshot_id(account)!=form.get('snapshot'):raise ValueError('股票信息已变化，请重新打开现金设置')
    ledger.initialize(root,market,dict(account,cash=str(cash)),ledger_ui.now())
   elif not state['events']:ledger.revise_opening(root,market,form.get('revision',''),form.get('request',''),cash=str(cash))
   else:ledger.record(root,market,dict(kind='set_cash',amount=str(cash),at=ledger_ui.now()),form.get('request',''),form.get('revision',''))
   return '现金余额已保存。',None
  code=stock_code(market,form.get('code',''))
  quantity=ledger.number('0' if action=='display_remove' else form.get('shares',''),'当前股数',0)
  if quantity>ledger.D('100000000'):raise ValueError('股数超出范围')
  is_lot=action=='display_lot'
  cost=ledger.number('0' if action=='display_remove' else form.get('price' if is_lot else 'cost',''),'每股买入价' if is_lot else '平均成本',4,is_lot and quantity>0)
  fee=ledger.number(form.get('fee') or '0','本批费用') if is_lot else ledger.D(0)
  if is_lot and not quantity and fee:raise ValueError('只关注行情时不填写费用')
  old=(state or {}).get('holdings',{}).get(code)
  keep_cost=bool(action=='display_stock' and old and quantity and form.get('cost_edited')!='yes' and cost==ledger.D(old['cost']).quantize(ledger.D('.0001'),rounding=ledger.ROUND_HALF_UP))
  if action=='display_stock' and quantity and cost==0 and not keep_cost:raise ValueError('平均成本需大于零')
  codes=ledger_ui.symbols(root,market)
  if action!='display_remove' and code not in codes and len(codes)>=8:raise ValueError('看板最多显示8只股票，请先移除不需要的股票')
  if is_lot:
   if quantity:
    module=hkstock if market=='hk' else ashare
    ledger.add_position_lot(root,market,dict(code=code,shares=str(int(quantity)),price=str(cost),fee=str(fee)),form.get('request',''),form.get('revision',''),initial_account=module.positions(root) if state is None else None)
   elif state is not None and str(state['revision'])!=str(form.get('revision','')):raise ValueError('账户已更新，请刷新后再保存')
  elif state is None:
   module=hkstock if market=='hk' else ashare
   if code not in codes and action!='display_remove':watch(root,market,','.join(codes+[code]))
   if quantity:module._save_position(root,code,str(int(quantity)),str(cost))
   elif code in module.positions(root)['holdings']:module._save_position(root,code,action='delete')
  elif not state['events']:
   ledger.revise_opening(root,market,form.get('revision',''),form.get('request',''),code=code,shares=str(quantity),cost=str(cost),delete=quantity==0,keep_cost=keep_cost)
  else:ledger.record(root,market,dict(kind='set_position',code=code,shares=str(quantity),cost=str(cost),keep_cost='yes' if keep_cost else 'no',at=ledger_ui.now()),form.get('request',''),form.get('revision',''))
  # Held codes are derived from the committed book. This JSON stores the
  # remaining quote-only choices, and is safe to retry after a failed write.
  codes=[c for c in codes if c!=code] if action=='display_remove' else list(dict.fromkeys(codes+[code]))
  if market=='hk':hkstock._private_save(root,hkstock.SETTINGS_NAME,{'symbols':codes})
  else:
   settings=ashare.read(root)
   hkstock._private_save(root,ashare.CONFIG_NAME,{'licence':settings['licence'],'codes':codes})
 return ('已移除，Kindle 将同步更新。' if action=='display_remove' else '股票信息已保存，Kindle 将同步更新。'),None

def page(root,market,csrf,message='',preview=None,form=None):
 ensure(root);form=dict(form or {})
 original=clean(ledger_ui.page(root,market,csrf,message,preview,form),market)
 state=ledger.state(root,market);account=(hkstock if market=='hk' else ashare).positions(root)
 currency='港元' if market=='hk' else '人民币';mark='HK$' if market=='hk' else '¥'
 cash_ready=bool(state and state.get('cash_confirmed',True))
 codes=list(dict.fromkeys(ledger_ui.symbols(root,market)+list(account['holdings'])))
 esc=ledger_ui.esc;hidden=ledger_ui.hidden
 def post(action,body):
  return '<form method="post" action="invest-account?market='+market+'">'+hidden('csrf',csrf)+hidden('market',market)+hidden('action',action)+hidden('request',form.get('request') if form.get('action')==action else ledger_ui.uuid4().hex)+hidden('revision',(state or {}).get('revision',0))+body+'</form>'
 def button(sheet,label,extra=''):
  return '<button type="button" data-sheet="'+sheet+'" '+extra+'>'+label+'</button>'
 def dialog(ident,title,body):
  return '<dialog class="sheet" id="'+ident+'"><div class="sheet-head"><h2>'+title+'</h2><button type="button" class="sheet-close" data-close-sheet aria-label="关闭'+title+'">×</button></div><div class="sheet-body">'+body+'</div></dialog>'
 initial= {'display_stock':'stock-editor','display_cash':'cash-editor','display_remove':'remove-stock','display_lot':'stock-editor'}.get(form.get('action'),'') if message else ''
 status='<p class="status" role="status">'+esc(message)+'</p>' if message else ''
 head=original.split('</head>')[0]+'<style>'+DISPLAY_CSS+'</style></head>'
 result=head+'<body data-initial-tab="'+('records' if form.get('view')=='records' or form.get('action')=='void' else 'account')+'" data-initial-sheet="'+initial+'"><main class="display-main"><header class="display-header"><h1>投资屏</h1><a class="back" href="screen'+('?item=hk' if market=='hk' else '')+'">预览 Kindle →</a></header><nav class="tabs"><a href="invest-account?market=a"'+(' aria-current="page"' if market=='a' else '')+'>A 股 · 人民币</a><a href="invest-account?market=hk"'+(' aria-current="page"' if market=='hk' else '')+'>港股 · 港元</a></nav><section id="account-pane" role="tabpanel" aria-labelledby="account-tab">'
 if not initial:result+=status
 import invest_quote_ui
 result+=invest_quote_ui.first_setup(root,market)
 result+='<div class="stock-list-head"><h2>我的股票 <span class="count">'+str(len(codes))+' 只</span></h2>'+button('stock-editor','＋ 添加股票','class="add-stock" data-stock-add')+'</div>'
 if not codes:result+='<div class="empty-stocks"><p>添加股票后，就会出现在 Kindle 上。</p>'+button('stock-editor','添加第一只股票','class="add-stock" data-stock-add')+'</div>'
 names=cached_names(root,market)
 for code in codes:
  holding=account['holdings'].get(code);name=names.get(code,hkstock.FALLBACK_NAMES.get(code,code) if market=='hk' else code)
  extra='class="stock-edit" data-stock-code="'+esc(code)+'" data-stock-shares="'+str(holding['shares'] if holding else 0)+'" data-stock-cost="'+esc(format(ledger.D((state or {}).get('holdings',{}).get(code,{}).get('cost',str(holding['cost']))).quantize(ledger.D('.0001'),rounding=ledger.ROUND_HALF_UP),'f') if holding else 0)+'"'
  result+='<article class="stock-card" data-identity-code="'+esc(code)+'"'+(' data-name-pending' if name==code else '')+'><div class="stock-card-top"><div><div class="stock-name">'+esc(name if name!=code else '名称待识别')+'</div><div class="stock-code stock-ticker">'+esc(code)+'</div>'+'</div>'+button('stock-editor','编辑',extra)+'</div>'
  result+=('<div class="stock-values"><span>当前持股<strong>'+str(holding['shares'])+' 股</strong></span><span>平均成本 · '+currency+'<strong>'+cost_text((state or {}).get('holdings',{}).get(code,{}).get('cost',holding['cost']))+'</strong></span></div>' if holding else '<div class="stock-code">仅关注行情</div>')+'</article>'
 result+='<section class="panel" style="margin-top:24px"><div class="cash-row"><div><div class="cash-caption">账户剩余现金 · '+currency+'</div><div class="cash-value">'+(mark+ashare.money(account['cash']) if cash_ready else '未填写')+'</div></div>'+button('cash-editor','修改' if cash_ready else '填写现金','class="stock-edit"')+'</div></section><p class="sync-caption">保存后自动同步到 Kindle，股票现价由行情服务更新。</p>'
 pnl=ledger_ui.cumulative_pnl(root,market)
 result+='<p class="hint" data-cumulative-pnl>累计盈亏：'+(esc(ashare.money(pnl))+' '+currency if pnl is not None else '待持仓报价齐全后显示')+'<br>当前持仓盈亏＋开始记录后的卖出盈亏＋分红；持仓盈亏可能含记录前期间，不等同于建账后的净收益。</p>'
 if market=='hk':result+='<p class="hint">港股通的分红、费用若以人民币结算，请按实际结算汇率折成港元填写；本页不自动换汇。</p>'
 import invest_quote_ui
 result+='<style>'+invest_quote_ui.EXTRA+'</style>'+invest_quote_ui.summary(root,market)
 if cash_ready:
  result+='<section class="visible-tools"><h2>记录新交易</h2><div class="tool-buttons">'+button('trade','买入','data-trade-kind="buy"')+button('trade','卖出','data-trade-kind="sell"')+button('funds','转入 / 转出')+button('dividend','分红')+button('bonus','送转股')+'</div></section>'
 result+='</section>'
 if state:
  records=re.search(r'(<section id="records-pane".*?</section>)(<nav class="account-tabs".*?</nav>)',original,re.S)
  if records:result+=records[1]+records[2].replace('看板数据','我的股票')
 else:result+='<section id="records-pane" role="tabpanel" hidden></section>'
 result+='</main>'
 is_edit=initial=='stock-editor' and form.get('action')=='display_stock'
 stock_action='display_stock' if is_edit else 'display_lot'
 price_name='cost' if is_edit else 'price'
 stockbody=hidden('cost_edited',form.get('cost_edited','no'))+'<p id="stock-name-status" class="hint" role="status">输入代码后显示名称。</p>'
 fields=[('股票代码','code','','type="text" inputmode="numeric" placeholder="'+('例如 00700' if market=='hk' else '例如 002371')+'"',''),('当前持股数量 · 股' if is_edit else '本批持股数量 · 股','shares','0','type="number" min="0" max="100000000" step="1" inputmode="numeric"','data-shares-title'),('持仓平均成本 · '+currency if is_edit else '每股买入价 · '+currency,price_name,'0','type="number" min="0" step="0.0001" inputmode="decimal" data-position-price','data-price-title')]
 for title,name,value,extra,title_mark in fields:
  stockbody+='<label><span '+title_mark+'>'+title+'</span><input name="'+name+'" value="'+esc(form.get(name,value) if initial=='stock-editor' else value)+'" '+extra+' required></label>'
 stockbody+='<label data-lot-fee'+(' hidden' if is_edit else '')+'>本批费用 · '+currency+'<input name="fee" type="number" min="0" step="0.01" inputmode="decimal" value="'+esc(form.get('fee','0'))+'"></label>'
 stockbody+='<p class="hint" data-cost-basis-note>新增批次：填不含费用的每股成交价，下面的费用另计一次。编辑当前持仓：填已含买入费用的持仓成本，不要抄抵扣历史卖出收益或分红的摊薄成本；负数请先按成交单核对。</p><p class="hint">'+esc(ledger_ui.fee_note(market))+'</p>'
 stockbody+='<p class="hint">'+('港股每手股数随股票不同，碎股也可能正常，请按实际持仓填写。' if market=='hk' else 'A股常见100股整手，不同板块、零股和当前持仓可不同，不据此拒绝录入。')+'</p>'
 stockbody+='<p id="position-lot-preview" class="lot-preview" role="status" hidden></p><p class="hint" data-position-hint>'+('按券商修改当前总持仓。' if is_edit else '同一代码自动合并，不扣现金；只看行情填 0 股。')+'</p><div class="stock-form-actions"><button class="primary">'+('保存修改' if is_edit else '保存股票')+'</button><button type="button" class="stock-remove" data-remove-current'+('' if is_edit else ' hidden')+'>移除股票</button></div>'
 result+=dialog('stock-editor','编辑当前持仓' if is_edit else '添加股票',(status if initial=='stock-editor' else '')+post(stock_action,stockbody))
 lot_holdings={c:{'shares':item['shares'],'basis':str(ledger.D(str((state or {}).get('holdings',{}).get(c,{}).get('cost',item['cost'])))*item['shares'])} for c,item in account['holdings'].items()}
 result+='<script type="application/json" id="position-lot-holdings">'+json.dumps(lot_holdings).replace('<','\\u003c')+'</script>'
 try:cash=format(ledger_ui.cash_number(form.get('cash',account['cash'])),',.2f')
 except ValueError:cash=form.get('cash','')
 cashbody=hidden('snapshot',ledger_ui.snapshot_id(account))+'<label>当前现金余额 · '+currency+'<span class="money-entry"><span class="money-mark">'+mark+'</span><input name="cash" type="text" inputmode="decimal" data-money value="'+esc(cash)+'" required><span class="money-unit">元</span></span></label><p class="hint">填写券商账户现在剩余的现金，不是总资产。</p><button class="primary">保存现金</button>'
 result+=dialog('cash-editor','现金余额',(status if initial=='cash-editor' else '')+post('display_cash',cashbody))
 result+=dialog('remove-stock','移除股票',(status if initial=='remove-stock' else '')+post('display_remove',hidden('code',form.get('code',''))+'<p>从 Kindle 清单移除这只股票及其手动持仓记录，不代表实际卖出。</p><button class="primary">确认移除</button>'))
 if state:
  result+=''.join(re.findall(r'<dialog class="sheet".*?</dialog>',original,re.S))
  # Financial preview/error remains in its original modal; the display editor
  # is the default account view, not the transaction form.
  if not initial:
   previous=re.search(r'data-initial-sheet="([^"]*)"',original)
   if previous:result=result.replace('data-initial-sheet=""','data-initial-sheet="'+previous[1]+'"',1)
 return result+ledger_ui.entry_support(root,market)+SCRIPT+DISPLAY_SCRIPT+'</body></html>'

DISPLAY_SCRIPT=r'''<script>
(()=>{
const editor=document.querySelector('#stock-editor'),remove=document.querySelector('#remove-stock');
const market=new URL(document.querySelector('.tabs [aria-current=page]').href).searchParams.get('market');
let lookupVersion=0,timer;
const holdings=JSON.parse(document.querySelector('#position-lot-holdings').textContent),currency=market==='hk'?'港元':'人民币';
function lotPreview(){
 const preview=editor.querySelector('#position-lot-preview'),form=editor.querySelector('form');
 if(form.elements.action.value!=='display_lot'){preview.hidden=true;return;}
 let code=form.elements.code.value.trim().toUpperCase();if(market==='hk')code=code.replace(/\.HK$/,'').padStart(5,'0')+'.HK';
 const shares=Number(form.elements.shares.value),price=Number(editor.querySelector('[data-position-price]').value),fee=Number(form.elements.fee.value||0);
 if(!validCode(form.elements.code.value.trim())||!Number.isInteger(shares)||shares<=0||!Number.isFinite(price)||price<=0||!Number.isFinite(fee)||fee<0){preview.hidden=true;return;}
 const old=holdings[code]||{shares:0,basis:'0'},total=old.shares+shares,basis=Number(old.basis)+Math.round((shares*price+Number.EPSILON)*100)/100+fee;
 preview.textContent='合并后 '+total.toLocaleString('zh-CN')+' 股 · 平均成本 '+(basis/total).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:4})+' '+currency;
 preview.hidden=false;
}
editor.querySelectorAll('input').forEach(input=>input.addEventListener('input',lotPreview));
editor.querySelector('[data-position-price]').addEventListener('input',()=>{if(editor.querySelector('[name=action]').value==='display_stock')editor.querySelector('[name=cost_edited]').value='yes';});
lotPreview();
function validCode(code){return market==='hk'?/^[0-9]{1,5}(?:\.HK)?$/i.test(code):/^[0-9]{6}$/.test(code);}
async function identify(code){
 const url=new URL('stock-name',location.href);url.searchParams.set('market',market);url.searchParams.set('code',code);
 const response=await fetch(url,{cache:'no-store'});if(!response.ok)throw Error('lookup');return response.json();
}
async function lookupEditor(){
 const version=++lookupVersion,code=editor.querySelector('[name=code]').value.trim(),status=editor.querySelector('#stock-name-status');
 if(!validCode(code)){status.textContent='输入完整代码后显示名称。';return;}
 status.textContent='正在识别名称…';
 try{const result=await identify(code);if(version!==lookupVersion)return;status.textContent=result.found?result.name+' · '+result.code:'暂未识别名称，请核对代码；已填数据不会丢失。';}
 catch(error){if(version===lookupVersion)status.textContent='名称暂时无法查询，请稍后重试。';}
}
editor.querySelector('[name=code]').addEventListener('input',()=>{clearTimeout(timer);lookupVersion++;editor.querySelector('#stock-name-status').textContent=validCode(editor.querySelector('[name=code]').value.trim())?'正在识别名称…':'输入完整代码后显示名称。';timer=setTimeout(lookupEditor,450);});
document.querySelectorAll('[data-name-pending]').forEach(async row=>{
 try{const result=await identify(row.dataset.identityCode);if(result.found){row.querySelector('.stock-name').textContent=result.name;let label=row.querySelector('.stock-ticker');if(!label){label=document.createElement('div');label.className='stock-code stock-ticker';row.querySelector('.stock-name').after(label);}label.textContent=result.code;}}
 catch(error){}
});
if(editor.querySelector('[name=code]').value)lookupEditor();
document.querySelectorAll('form').forEach(form=>form.addEventListener('submit',()=>{
 const button=form.querySelector('button.primary');if(button){button.disabled=true;button.textContent='正在保存…';}
}));
document.addEventListener('click',event=>{
 const add=event.target.closest('[data-stock-add]'),edit=event.target.closest('[data-stock-code]');
 if(add||edit){
  editor.querySelector('h2').textContent=edit?'编辑当前持仓':'添加股票';
  editor.querySelector('[name=action]').value=edit?'display_stock':'display_lot';
  editor.querySelector('[data-position-price]').name=edit?'cost':'price';
  editor.querySelector('[data-shares-title]').textContent=edit?'当前持股数量 · 股':'本批持股数量 · 股';
  editor.querySelector('[data-price-title]').textContent=(edit?'持仓平均成本 · ':'每股买入价 · ')+currency;
  editor.querySelector('[data-lot-fee]').hidden=!!edit;
  editor.querySelector('[name=fee]').value='0';
  editor.querySelector('[name=cost_edited]').value='no';
  editor.querySelector('[data-position-hint]').textContent=edit?'按券商修改当前总持仓。':'同一代码自动合并，不扣现金；只看行情填 0 股。';
  editor.querySelector('button.primary').textContent=edit?'保存修改':'保存股票';
  editor.querySelector('[name=code]').value=edit?edit.dataset.stockCode:'';
  editor.querySelector('[name=code]').readOnly=!!edit;
  editor.querySelector('[name=shares]').value=edit?edit.dataset.stockShares:'0';
  editor.querySelector('[data-position-price]').value=edit?edit.dataset.stockCost:'0';
  editor.querySelector('[data-remove-current]').hidden=!edit;
  editor.querySelector('[name=request]').value=crypto.randomUUID().replace(/-/g,'');
  lookupEditor();lotPreview();
 }
 if(event.target.closest('[data-remove-current]')){
  remove.querySelector('[name=code]').value=editor.querySelector('[name=code]').value;
  remove.querySelector('[name=request]').value=crypto.randomUUID().replace(/-/g,'');
  editor.close();remove.showModal();
 }
});
})();
</script>'''

def stock_code(market,value):
 if market=='hk':return hkstock.normalize_symbol(value)
 code=str(value).strip()
 if not ashare.CODE.fullmatch(code):raise ValueError('A股代码应为6位数字')
 return code

def watch(root,market,text):
 if market=='hk':return hkstock.save_watchlist(root,text)
 return ashare.save(root,'',text)

def save_initial(root,market,form):
 state=ledger.state(root,market)
 if state is not None and state['events']:raise ValueError('已经开始记录买卖，请用买入卖出更新持仓')
 module=hkstock if market=='hk' else ashare
 code=stock_code(market,form.get('code',''))
 if form.get('action')!='delete':
  # Validate before changing the watchlist.
  ledger.quantity(form.get('shares',''));ledger.number(form.get('cost',''),'每股成本',4,True)
  symbols=ledger_ui.symbols(root,market)
  if code not in symbols and len(symbols)>=8:raise ValueError('看板最多显示8只股票')
  if code not in symbols and state is None:watch(root,market,','.join(symbols+[code]))
 if state is not None:
  return ledger.revise_opening(root,market,form.get('revision',''),form.get('request',''),code=code,shares=form.get('shares',''),cost=form.get('cost',''),delete=form.get('action')=='delete')
 module.save_position(root,code,form.get('shares',''),form.get('cost',''),action=form.get('action','save'))

def simple_head(title,market):
 return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+title+'</title><style>'+STYLE+CSS+'</style></head><body><main><a class="back" href="invest-account?market='+market+'">← 返回设置</a><header><small>Kindle 投资屏</small><h1>'+title+'</h1></header>'

def positions(root,market,csrf,message=''):
 ensure(root);module=hkstock if market=='hk' else ashare;account=module.positions(root)
 html=simple_head('当前持仓',market)
 if message:html+='<p class="status" role="status">'+escape(message)+'</p>'
 state=ledger.state(root,market)
 if state is not None and state['events']:return html+'<a href="invest-account?market='+market+'">已开始记账，返回记录买卖 →</a></main></body></html>'
 for code,item in account['holdings'].items():
  html+='<section class="panel"><b>'+escape(code)+'</b><p>'+str(item['shares'])+' 股 · 每股成本 '+ashare.money(item['cost'])+'</p><form method="post">'+ledger_ui.hidden('csrf',csrf)+ledger_ui.hidden('market',market)+ledger_ui.hidden('revision',(state or {}).get('revision',0))+ledger_ui.hidden('request',ledger_ui.uuid4().hex)+ledger_ui.hidden('action','delete')+ledger_ui.hidden('code',code)+'<button class="remove">删除这只股票</button></form></section>'
 currency='港元' if market=='hk' else '人民币'
 html+='<section class="panel"><h2>添加 / 修改当前持仓</h2><form method="post">'+ledger_ui.hidden('csrf',csrf)+ledger_ui.hidden('market',market)+ledger_ui.hidden('revision',(state or {}).get('revision',0))+ledger_ui.hidden('request',ledger_ui.uuid4().hex)+ledger_ui.hidden('action','save')
 for title,name,typ,extra in [('股票代码','code','text','placeholder="例如：00700"' if market=='hk' else 'placeholder="例如：002371"'),('现在有多少股','shares','number','min="1" step="1"'),('持仓平均成本价 · '+currency,'cost','number','min="0.0001" step="0.0001"')]:
  html+='<label>'+title+'<input name="'+name+'" type="'+typ+'" '+extra+' required></label>'
 html+='<p class="hint">填写当前持股数量和持仓平均成本价，无需补录过去的买卖。系统按行情现价计算持仓市值；成本只用于计算持仓盈亏。</p><button class="primary">保存这只股票</button></form></section><p style="margin-top:24px"><a href="invest-account?market='+market+'">股票填好了，返回确认现金 →</a></p></main></body></html>'
 if state is not None:html=html.replace('invest-account?market='+market+'"','invest-account?market='+market+'&amp;view=setup"')
 return html

def watchlist(root,market,csrf,message=''):
 html=simple_head('管理自选',market)
 if message:html+='<p class="status" role="status">'+escape(message)+'</p>'
 codes=','.join(ledger_ui.symbols(root,market))
 return html+'<section class="panel"><form method="post">'+ledger_ui.hidden('csrf',csrf)+ledger_ui.hidden('market',market)+'<label>想在Kindle上看的股票代码<textarea name="symbols" rows="4">'+escape(codes)+'</textarea></label><p class="hint">最多8只，用逗号分隔；仍持有的股票不能移出。</p><button class="primary">保存自选</button></form></section></main></body></html>'

def display(root,item='',page_number=1,pair_link='pair',manage=False):
 ensure(root)
 fragment=ashare.render(root,item,page_number)
 fragment=fragment.replace('免费 Licence','行情服务').replace('Mac 管理页','手机录入页')
 if not manage:fragment=device_controls(fragment,pair_link)
 import invest_quote_ui
 selected_market='hk' if item=='hk' or item.startswith(('hkstock:','portfolio:hk','source:hk')) else 'a'
 if invest_quote_ui.needs_setup(root,selected_market):
  fragment='<p style="font-size:16px;padding:8px 0;border-bottom:1px solid #999"><a href="'+escape(pair_link,quote=True)+'">请用手机扫码配置行情 →</a></p>'+fragment
 from pathlib import Path
 source=Path(__file__).resolve().parent
 style=(source/'invest_board_style.css').read_text()
 # The standalone app already has a native title. Do not add the board's
 # scene tabs here; its QR action lives in the existing local overflow menu.
 return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>投资</title><style>'+style+'</style></head><body><div class="board-content" data-customer-invest="true" data-refresh-seconds="60">'+fragment+COMPACT_LIST_CSS+'</div><script>'+ (source/'layout.js').read_text()+'</script><script>'+(source/'refresh.js').read_text()+'</script></body></html>'
