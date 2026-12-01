"""Explicitly fictional investment preview; no quotes or broker connection."""
from decimal import Decimal as D
import math
import re
from html import escape
from pathlib import Path
import os

STOCKS = [
    dict(id='demo-a', name='示例科技', code='DEMO-A', price='26.40', previous='26.00', cost='25.00', shares=500),
    dict(id='demo-b', name='示例消费', code='DEMO-B', price='18.60', previous='19.00', cost='20.00', shares=300),
    dict(id='demo-c', name='示例能源', code='DEMO-C', price='12.80', previous='12.50', cost='12.00', shares=600),
    dict(id='demo-d', name='示例制造', code='DEMO-D', price='35.20', previous='35.80', cost='36.00', shares=200),
]
CASH = D('10000')
def metrics():
    value=sum((D(s['price'])*s['shares'] for s in STOCKS),D(0))
    cost=sum((D(s['cost'])*s['shares'] for s in STOCKS),D(0))
    change=sum(((D(s['price'])-D(s['previous']))*s['shares'] for s in STOCKS),D(0))
    return dict(value=value,cost=cost,pnl=value-cost,change=change,total=value+CASH)
def money(v): return f'{v:,.2f}'
def signed(v): return f'{v:+,.2f}'
def link(item,label):return '<a href="?mode=invest&amp;item='+item+'">'+label+' →</a>'
PERIODS={'line':'分时','1m':'1分','5m':'5分','15m':'15分','30m':'30分','60m':'60分','day':'日K','week':'周K','month':'月K','year':'年K'}

def series(stock,minute=False):
    count=240 if minute else 3024
    last=D(stock['price']);previous=D(stock['previous'])
    rows=[]
    for i in range(count):
        # Fixed fictional history, independent of the current clock.
        close=(last*(D('1')+D(str(0.035*math.sin(i*.7)+0.055*math.sin(i*.051)-0.00004*(count-1-i))))).quantize(D('.01'))
        if i==count-2 and not minute:close=previous
        if i==count-1:close=last
        opening=rows[-1][3] if rows else (previous if minute else close-D('.15'))
        rows.append((opening,max(opening,close)+D('.18'),min(opening,close)-D('.16'),close))
    return rows

def candles(stock,period='day'):
    period=period if period in PERIODS else 'day'
    minute=period.endswith('m') or period=='line'
    rows=series(stock,minute)
    size={'line':1,'1m':1,'5m':5,'15m':15,'30m':30,'60m':60,'day':1,'week':5,'month':21,'year':252}[period]
    bars=[]
    for i in range(0,len(rows),size):
        group=rows[i:i+size]
        bars.append((group[0][0],max(r[1] for r in group),min(r[2] for r in group),group[-1][3]))
    return bars if period=='line' else bars[-12:]

def chart(stock,period='day'):
    period=period if period in PERIODS else 'day'
    rows=candles(stock,period);cost=D(stock['cost'])
    low=min(r[2] for r in rows);high=max(r[1] for r in rows)
    if stock['shares']:low=min(low,cost);high=max(high,cost)
    low-=D('.20');high+=D('.20')
    def y(v):return 150-float((v-low)/(high-low))*128
    svg='<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="'+PERIODS[period]+'走势图" viewBox="0 0 520 190" class="price-chart" preserveAspectRatio="xMidYMid meet" style="display:block;width:100%;height:270px">'
    for v in [high,(high+low)/2,low]:
        yy=y(v);svg+=f'<line x1="48" y1="{yy:.1f}" x2="478" y2="{yy:.1f}" stroke="#aaa"/><text x="0" y="{yy+4:.1f}" font-size="12">{v:.2f}</text>'
    step=400/max(1,len(rows)-1)
    if period=='line':
        points=' '.join(f'{64+i*step:.1f},{y(row[3]):.1f}' for i,row in enumerate(rows))
        svg+='<polyline points="'+points+'" fill="none" stroke="black" stroke-width="2"/>'
    else:
        for i,(o,h,l,c) in enumerate(rows):
            x=64+i*step;top=min(y(o),y(c));height=max(2,abs(y(o)-y(c)))
            svg+=f'<line x1="{x:.1f}" y1="{y(h):.1f}" x2="{x:.1f}" y2="{y(l):.1f}" stroke="black"/><rect x="{x-8:.1f}" y="{top:.1f}" width="16" height="{height:.1f}" fill="{"white" if c>=o else "black"}" stroke="black"/>'
    if stock['shares']:
        yy=y(cost);svg+=f'<line x1="48" y1="{yy:.1f}" x2="478" y2="{yy:.1f}" stroke="black" stroke-dasharray="5 4"/><text x="350" y="{max(12,yy-5):.1f}" font-size="12">成本 {cost:.2f}</text>'
    left,right=('09:30','15:00') if period=='line' else (str(len(rows))+'期前','本期')
    return svg+'<text x="48" y="180" font-size="12">'+left+'</text><text x="427" y="180" font-size="12">'+right+'</text></svg>'

def period_tabs(stock,period):
    return '<nav class="period-tabs">'+''.join('<a class="'+('selected' if key==period else '')+'" href="?mode=invest&amp;item='+stock['id']+':'+key+'"'+(' aria-current="page"' if key==period else '')+'>'+label+'</a>' for key,label in PERIODS.items())+'</nav>'

def observations():
    holdings=[s for s in STOCKS if s['shares']>0]
    m=metrics()
    if not holdings:
        return [('持仓情况','暂无持仓','当前仅有现金，没有持仓盈亏。')]
    largest=max(holdings,key=lambda s:D(s['price'])*s['shares'])
    weight=D(largest['price'])*largest['shares']/m['total']*100 if m['total'] else D(0)
    result=[('最大持仓',largest['name']+' · '+f'{weight:.1f}'+'%', '按当前市值排序，占总资产（含现金）的比例；不是风险评级。')]
    worst=min(holdings,key=lambda s:(D(s['price'])-D(s['cost']))*s['shares'])
    loss=(D(worst['price'])-D(worst['cost']))*worst['shares']
    if loss<0:
        result.append(('最大浮亏',worst['name']+' · '+signed(loss)+'元','按持仓浮亏金额排序，不是按跌幅排序；不代表卖出建议。'))
    else:
        result.append(('持仓盈亏','暂无浮亏持仓','当前各持仓现价均不低于成本，未计费用、分红和已实现收益。'))
    return result

def analysis():
    return ''.join('<p><b>'+escape(label)+'</b>：'+escape(value)+'</p><p class="muted">'+escape(detail)+'</p>' for label,value,detail in observations())+'<p><b>计算依据</b>：仅来自此页持仓、成本与样本价格；尚未连接行情、公告或证券账户。</p><p class="muted">这些是数据观察，不预测涨跌，也不生成买卖指令。</p>'

def _render(modules,item,page=1):
    head=''
    back='<nav><a class="button" href="?mode=invest">返回投资</a></nav>'
    m=metrics()
    if item=='analysis':
        return head+'<article><h2>投资观察</h2>'+analysis()+'</article>'+back
    if item=='source':
        return head+'<article><h2>数据说明</h2><p>当前没有连接行情接口或证券账户。所有名称、价格和持仓都是演示样本，页面刷新不会产生新行情。分钟线由同一交易日样本聚合，周/月/年分别按5/21/252个样本交易日聚合展示，非真实日历行情。</p><p>后续可接行情服务；持仓数量和成本可手动填写。届时显示行情时间、延迟情况与同步状态。</p><p>日涨跌按当前样本价与昨收差额乘持仓计算；持仓浮盈亏＝现市值−持仓成本；当日价格盈亏＝（现价−昨收）×当前数量，不含当日交易、费用、分红及已实现收益。</p></article>'+back
    if item=='portfolio':
        return head+'<article><h2>资产明细</h2><p>股票市值 ¥'+money(m['value'])+'</p><p>现金 ¥'+money(CASH)+'</p><p>资产合计 ¥'+money(m['total'])+'</p><p>持仓成本 ¥'+money(m['cost'])+'</p><p>持仓盈亏 ¥'+signed(m['pnl'])+'</p><p>日涨跌 ¥'+signed(m['change'])+'</p><p class="muted">不含费用、分红及当日交易；不是实际账户收益。</p></article>'+back
    if item in ('holdings','watch'):
        rows=[s for s in STOCKS if s['shares']] if item=='holdings' else STOCKS
        return head+'<h2 style="margin-top:16px">'+('我的持仓' if item=='holdings' else '自选股')+'</h2>'+''.join('<section class="summary"><h3>'+s['name']+'</h3><p>¥'+s['price']+'　'+signed((D(s['price'])/D(s['previous'])-1)*100)+'%</p><p>'+link(s['id'],'K线与盈亏')+'</p></section>' for s in rows)+back
    stock_id,_,period=item.partition(':')
    period=period if period in PERIODS else 'day'
    stock=next((s for s in STOCKS if s['id']==stock_id),None)
    if stock:
        s=stock;profit=(D(s['price'])-D(s['cost']))*s['shares']
        pct=(D(s['price'])/D(s['cost'])-1)*100 if s['shares'] else D(0)
        value=D(s['price'])*s['shares']
        def cell(label,value):
            return '<td><small>'+label+'</small><b>'+value+'</b></td>'
        stats=('<table class="position-stats"><tbody><tr>'+cell('持仓盈亏',signed(profit)+' 元')+cell('持仓收益率',signed(pct)+'%')+'</tr><tr>'+cell('持仓数量',str(s['shares'])+' 股')+cell('成本价','¥'+s['cost'])+'</tr><tr>'+cell('持仓市值','¥'+money(value))+cell('占总资产',f"{value/m['total']*100:.1f}"+'%')+'</tr></tbody></table>') if s['shares'] else '<p>仅自选观察，未持有</p>'
        style='<style>.period-tabs{margin:10px 0 0;font-size:0}.period-tabs a{display:inline-block;width:20%;font-size:14px;text-align:center;padding:7px 0;border:1px solid #aaa;color:#111;text-decoration:none}.period-tabs .selected{background:#111;color:#fff;font-weight:bold}.position-stats{width:100%;table-layout:fixed;border-collapse:collapse;margin-top:6px}.position-stats td{width:50%;padding:5px 12px;border-bottom:1px solid #aaa;vertical-align:top}.position-stats td:first-child{padding-left:0;border-right:1px solid #aaa}.position-stats td:last-child{padding-left:20px}.position-stats small{display:block;font-size:12px;color:#444;margin-bottom:2px}.position-stats b{display:block;font-size:21px;line-height:1.2}.stock-back{text-align:right;margin-top:5px}@media(max-height:700px){svg[role="img"]{height:210px!important}.position-stats td{padding-top:5px;padding-bottom:5px}.position-stats b{font-size:20px}.position-stats small{margin-bottom:2px}}@media(max-width:480px){.position-stats b{font-size:20px}}@media(max-width:480px) and (max-height:700px){svg[role="img"]{height:180px!important}}</style>'
        return (head+style+'<section style="padding-top:12px"><h2>'+s['name']+'</h2>'
          +'<p>现价 ¥'+s['price']+'　日涨跌 '+signed((D(s['price'])/D(s['previous'])-1)*100)+'%</p>'
          +period_tabs(s,period)+chart(s,period)
          +'<p class="muted">'+('分时价格折线 · 虚线：成本' if period=='line' else PERIODS[period]+' · 空心涨/实心跌（相对开盘）· 虚线：成本')+'</p>'
          +stats+'</section><div class="stock-back"><a class="button" href="?mode=invest">返回持仓</a></div>')
    def card(title,body,target,label):
        return '<section class="module-box"><h3 class="module-title">'+title+'</h3><div class="module-body">'+body+'</div><div class="module-actions">'+link(target,label)+'</div></section>'
    cards=[]
    if 'portfolio' in modules:
        cards.append(card('我的资产','<small class="asset-label">总资产（元）</small><div class="asset-total">'+money(m['total'])+'</div><p class="asset-composition">股票 '+money(m['value'])+' · 现金 '+money(CASH)+'</p><div class="asset-line"><span>持仓浮盈亏</span><b>'+signed(m['pnl'])+'</b></div><div class="asset-line"><span>当日价格盈亏</span><b>'+signed(m['change'])+'</b></div>','portfolio','资产明细'))
    if 'source' in modules:
        body=''.join('<div class="observation-line"><small>'+escape(label)+'</small><b>'+escape(value)+'</b></div>' for label,value,detail in observations())
        cards.append(card('投资观察',body,'analysis','计算依据'))
    style='<style>.invest-top{width:100%;table-layout:fixed;border-collapse:collapse;margin-top:10px}.invest-top td{border:1px solid #777;vertical-align:top;padding:0}.invest-top .module-box{position:relative;padding:10px 12px 46px;min-height:220px}.invest-top .module-title{font-size:15px;border-bottom:1px solid #aaa;padding-bottom:7px;margin-bottom:10px}.invest-top .focus-link{font-size:25px}.invest-top .module-actions{position:absolute;bottom:9px;right:12px;text-align:right}.invest-top .module-actions a,.holding-table a,.holding-pages a{display:inline-block;border:1px solid #555;padding:6px 8px;color:#111;text-decoration:none;font-size:14px}.invest-holdings{margin-top:14px;position:relative;padding-bottom:44px}.invest-holdings h3{font-size:17px;margin-bottom:8px}.holding-table{border-collapse:collapse;width:100%;table-layout:fixed}.holding-table th{font-size:12px;font-weight:normal;text-align:right;border-bottom:1px solid #555;padding:7px 3px}.holding-table td{text-align:right;border-bottom:1px solid #aaa;padding:12px 3px;font-size:16px}.holding-table th:first-child,.holding-table td:first-child{text-align:left}.holding-table .holding-value{font-size:14px;white-space:nowrap}.holding-table small{display:block;font-size:12px;color:#444;margin-top:3px}.holding-pages{position:absolute;bottom:0;left:0;right:0;text-align:right;margin-top:0;font-size:13px}.disabled-page{display:inline-block;border:1px solid #aaa;color:#777;padding:6px 8px;font-size:14px;margin-left:8px}.holding-empty{height:64px}.holding-pages a{margin-left:8px}@media(max-height:700px){.invest-top .module-box{min-height:200px}.invest-top .focus-link{font-size:22px}.holding-table td{padding:7px 3px}.holding-empty{height:54px}.invest-holdings{margin-top:10px}}@media(max-width:480px){.holding-table td{font-size:14px;padding:4px 3px}.holding-empty{height:48px}.holding-table a{font-size:12px;padding:6px 4px}.holding-table .holding-value{font-size:12px}.invest-top .module-box{padding-left:9px;padding-right:9px}.invest-top p{font-size:14px}.invest-top .focus-link{font-size:22px}}</style>'
    style+='<style>.asset-label{font-size:12px;color:#444}.asset-total{font-size:27px;font-weight:bold;line-height:1.2;margin:4px 0}.invest-top .asset-composition{font-size:11px;line-height:1.4;margin-bottom:9px}.asset-line{font-size:14px;line-height:1.5;overflow:hidden}.asset-line span{float:left}.asset-line b{float:right;font-size:16px}.observation-line{margin-bottom:12px}.observation-line small{display:block;font-size:12px;color:#444;margin-bottom:4px}.observation-line b{display:block;font-size:16px;line-height:1.4}@media(max-width:480px){.asset-total{font-size:24px}.asset-line{font-size:12px}.asset-line b{font-size:14px}.observation-line b{font-size:14px}.invest-top .asset-composition{font-size:10px}}@media(max-height:700px){.invest-top .module-box{min-height:220px}}</style>'
    top=('<table class="invest-top"><tbody><tr>'+''.join('<td>'+c+'</td>' for c in cards)+'</tr></tbody></table>') if cards else ''
    listing=''
    if 'holdings' in modules:
        holdings=[s for s in STOCKS if s['shares']]
        per_page=4;pages=max(1,(len(holdings)+per_page-1)//per_page);page=max(1,min(page,pages))
        listing='<section class="invest-holdings"><h3>我的持仓 · '+str(len(holdings))+'只</h3><table class="holding-table"><colgroup><col width="23%"><col width="17%"><col width="21%"><col width="24%"><col width="15%"></colgroup><thead><tr><th>股票 / 数量</th><th>现价 / 成本</th><th>持仓市值</th><th>持仓盈亏 / 收益率</th><th>操作</th></tr></thead><tbody>'
        for stock in holdings[(page-1)*per_page:page*per_page]:
            profit=(D(stock['price'])-D(stock['cost']))*stock['shares']
            rate=(D(stock['price'])/D(stock['cost'])-1)*100
            listing+='<tr><td><b>'+stock['name']+'</b><small>'+str(stock['shares'])+' 股</small></td><td>'+stock['price']+'<small>'+stock['cost']+'</small></td><td class="holding-value">'+money(D(stock['price'])*stock['shares'])+'</td><td>'+signed(profit)+'<small>'+signed(rate)+'%</small></td><td>'+link(stock['id'],'K线')+'</td></tr>'
        shown=len(holdings[(page-1)*per_page:page*per_page])
        for unused in range(per_page-shown):
            listing+='<tr class="holding-empty" aria-hidden="true"><td>&nbsp;<small>&nbsp;</small></td><td></td><td></td><td></td><td></td></tr>'
        listing+='</tbody></table>'

        listing+='<div class="holding-pages">第 '+str(page)+' / '+str(pages)+' 页'
        if page>1:listing+='<a href="?mode=invest&amp;page='+str(page-1)+'">上一页</a>'
        else:listing+='<span class="disabled-page">上一页</span>'
        if page<pages:listing+='<a href="?mode=invest&amp;page='+str(page+1)+'">下一页</a>'
        else:listing+='<span class="disabled-page">下一页</span>'
        listing+='</div></section>'
    return head+style+top+listing


def render(modules,item,page=1):
    import ashare
    root=Path(os.environ.get('KINDLE_BOARD_DATA_DIR',Path(__file__).resolve().parent))
    if (root / ashare.CONFIG_NAME).exists():
        return ashare.render(root,item,page)
    body=_render(modules,item,page)
    actions=''
    for pattern in [r'<div class="holding-pages">(.*?)</div>',r'<div class="stock-back">(.*?)</div>']:
        found=re.search(pattern,body,re.S)
        if found:
            actions=found.group(1);body=body[:found.start()]+body[found.end():];break
    css='<style>.invest-holdings{padding-bottom:0}.holding-table tbody tr:last-child td{border-bottom:0}.invest-bottom{display:table;width:100%;table-layout:fixed;border-top:1px solid #aaa;padding-top:8px;margin-top:10px}.invest-note{display:table-cell;width:46%;vertical-align:bottom;font-size:11px;color:#444;line-height:1.4}.invest-note a{color:#444}.invest-buttons{display:table-cell;width:54%;text-align:right;vertical-align:bottom;font-size:12px}.invest-buttons a,.invest-buttons .disabled-page{display:inline-block;padding:7px 8px;margin:0 0 0 6px;border:1px solid #555;font-size:14px;line-height:18px;color:#111;text-decoration:none;background:white}.invest-buttons .disabled-page{color:#777;border-color:#aaa}.invest-buttons .button{font-weight:normal}@media(max-width:480px){.invest-note{width:43%;font-size:10px}.invest-buttons{width:57%;font-size:11px}.invest-buttons a,.invest-buttons .disabled-page{font-size:12px;padding:7px 5px;margin-left:4px}}@media(min-width:700px) and (min-height:900px){.invest-top .module-title{font-size:19px}.invest-top .module-box{min-height:205px}.asset-label,.observation-line small{font-size:15px}.asset-total{font-size:34px}.invest-top .asset-composition{font-size:14px}.asset-line,.observation-line b{font-size:19px}.asset-line b{font-size:20px}.invest-holdings h3{font-size:21px}.holding-table th{font-size:15px}.holding-table td{font-size:19px;padding:10px 3px}.holding-table .holding-value{font-size:17px}.holding-table small{font-size:15px}.invest-top .module-actions a,.holding-table a{font-size:17px}.invest-note{font-size:13px}.invest-buttons a,.invest-buttons .disabled-page{font-size:16px}}</style>'
    return body+css+'<footer class="invest-bottom"><div class="invest-note">演示数据 · 未接入实时行情<br>金额单位：元 · '+link('source','数据说明')+'</div><div class="invest-buttons">'+actions+'</div></footer>'
