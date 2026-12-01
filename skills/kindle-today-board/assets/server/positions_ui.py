"""Holdings forms using the weather-location page's visual language."""
from html import escape
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

STYLE = '''
*{box-sizing:border-box}body{margin:0;background:#f6f5ef;color:#203932;font:16px/1.55 system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
main{width:min(100%,560px);margin:auto;padding:clamp(30px,6vh,64px) 24px 32px}
header{border-top:3px solid #244c40;padding-top:16px}header small{font:600 14px Georgia,serif;letter-spacing:.06em}
h1{font:600 34px/1.25 Georgia,"Songti SC",serif;margin:12px 0 14px}p{margin:0 0 16px}
a{color:inherit;text-underline-offset:4px}.back{display:inline-block;font-size:14px;margin-bottom:20px;color:#486457}
.page-nav{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin-bottom:20px}.page-nav .back{margin-bottom:0}.settings-link{font-size:14px;color:#486457;white-space:nowrap}
.intro,.hint,footer{color:#57675f;font-size:13px;line-height:1.7}.intro{margin-bottom:22px}
.tabs{display:flex;border-bottom:1px solid #ccd5cc;margin-bottom:28px;gap:24px}.tabs a{padding:10px 2px;text-decoration:none;color:#64766b}.tabs a[aria-current=page]{color:#225342;border-bottom:3px solid #225342;font-weight:600}
section{margin-top:28px}h2{font-size:19px;line-height:1.4;margin:0 0 16px;font-weight:650}.section-title{display:flex;align-items:center;justify-content:space-between;gap:12px}.count{font-size:13px;color:#64766b;font-weight:400}
form{margin:0}label{display:block;margin:0 0 16px;font-weight:600;font-size:14px}
input,select,textarea,button{font:inherit}input,select,textarea{display:block;width:100%;min-width:0;margin-top:8px;border:1px solid #acb9b1;border-radius:12px;background:#fff;color:#203932;padding:12px;min-height:48px;font-weight:400}
textarea{resize:vertical;line-height:1.65}input:focus,select:focus,textarea:focus{outline:2px solid #225342;outline-offset:2px}
button{cursor:pointer}.primary{background:#225342;color:#fff;border:0;border-radius:12px;min-height:48px;width:100%;padding:12px 16px;font-weight:600}
button:focus-visible,a:focus-visible{outline:2px solid #225342;outline-offset:3px}.primary:disabled{opacity:.5;cursor:default}
.hint{margin:-4px 0 16px}.panel{background:#fff;border:1px solid #d6ded7;border-radius:16px;padding:20px}.fields{display:grid;grid-template-columns:1fr 1fr;gap:16px}.fields label{min-width:0}
.holdings{list-style:none;padding:0;margin:0 0 20px}.holding{padding:16px 0;border-bottom:1px solid #d6ded7}.holding:first-child{padding-top:0}.holding-top{display:flex;align-items:center;justify-content:space-between;gap:12px}.security{font-size:16px;font-weight:600;overflow-wrap:anywhere}.security small{display:block;font-size:12px;font-weight:400;color:#64766b}.remove{background:none;border:0;color:#64766b;padding:8px;font-size:13px;text-decoration:underline;text-underline-offset:3px}
.metrics{display:flex;gap:28px;margin-top:10px;font-size:13px;color:#64766b}.metrics strong{display:block;font-size:17px;color:#203932;font-weight:600;font-variant-numeric:tabular-nums}
.empty{font-size:14px;color:#64766b;margin:0 0 20px}.status{border-left:3px solid #225342;background:#eaf0e9;padding:12px 14px;border-radius:0 8px 8px 0;margin:0 0 24px;overflow-wrap:anywhere}
footer{margin-top:28px;border-top:1px solid #d6ded7;padding-top:16px}footer p{margin-bottom:10px}.stock-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:14px;font-weight:600;margin-bottom:8px}.stock-heading a,summary .manage{font-size:13px;color:#486457;text-decoration:underline;text-underline-offset:3px;font-weight:400}summary.stock-heading{cursor:pointer;list-style:none}summary.stock-heading::-webkit-details-marker{display:none}details[open] summary{margin-bottom:16px}details .watch-editor{border-bottom:1px solid #d6ded7;padding-bottom:20px;margin-bottom:20px}select[name=code]{margin-top:0}.sub-link{font-size:13px;color:#486457;display:inline-block;margin-top:14px}
.calculator{margin-top:20px;border-top:1px solid #d6ded7;padding-top:16px}.calculator summary{cursor:pointer;color:#486457;font-size:14px}.calculator[open] summary{margin-bottom:20px}.confirmation{display:flex;align-items:flex-start;gap:8px;font-weight:400;font-size:13px;color:#57675f}.confirmation input{width:18px;min-height:18px;flex:0 0 18px;margin:2px 0 0;accent-color:#225342}
@media(max-width:360px){main{padding-left:18px;padding-right:18px}.panel{padding:16px}.fields{grid-template-columns:1fr;gap:0}h1{font-size:30px}}
'''


def holding_cost(holdings):
    return sum((Decimal(str(item['shares'])) * Decimal(str(item['cost']))
                for item in holdings.values()), Decimal('0'))


def estimate_cash(capital, holdings):
    try:
        amount = Decimal(str(capital))
    except InvalidOperation:
        raise ValueError('请输入有效的投入本金') from None
    if not amount.is_finite() or not 0 <= amount <= Decimal('1000000000000'):
        raise ValueError('投入本金须为0至一万亿元之间的金额')
    if amount != amount.quantize(Decimal('0.01')):
        raise ValueError('投入本金最多保留两位小数')
    remaining = amount - holding_cost(holdings)
    if remaining < 0:
        raise ValueError('投入本金低于持仓成本，请核对本金，或直接填写券商现金余额')
    return remaining.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def page(*, market, action, csrf, holdings, symbols, cash, money, names=None,
         message='', watchlist=None, cash_estimate=None):
    names = names or {}
    hk = market == 'hk'
    title = '港股' if hk else 'A 股'
    currency = '港元' if hk else '人民币'
    action = escape(action, quote=True)
    token = '<input type="hidden" name="csrf" value="' + escape(csrf, quote=True) + '">'

    def form(kind, content):
        return '<form method="post" action="' + action + '">' + token + '<input type="hidden" name="action" value="' + kind + '">' + content + '</form>'

    cards = []
    for code, item in holdings.items():
        name = escape(names.get(code, code)) + ('（演示）' if item.get('demo') else '')
        subtitle = '<small>' + escape(code) + '</small>' if code in names else ''
        cost_note = '<small>（' + escape(str(item['cost_date'])) + '收盘）</small>' if item.get('demo') and item.get('cost_date') else ''
        remove = form('delete', '<input type="hidden" name="code" value="' + escape(code, quote=True) + '"><button class="remove" aria-label="删除 ' + escape(code, quote=True) + ' 的持仓">删除</button>')
        cards.append('<li class="holding"><div class="holding-top"><div class="security">' + name + subtitle + '</div>' + remove + '</div><div class="metrics"><span>持仓股数<strong>' + str(item['shares']) + ' 股</strong></span><span>每股成本 · ' + currency + '<strong>' + money(item['cost']) + '</strong>' + cost_note + '</span></div></li>')
    options = ''.join('<option value="' + escape(code, quote=True) + '">' + escape((names[code] + ' · ' if code in names else '') + code) + '</option>' for code in symbols)
    result = '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>录入' + title + '持仓</title><style>' + STYLE + '</style></head><body><main>'
    result += '<nav class="page-nav"><a class="back" href="./?mode=invest' + ('&amp;item=hk' if hk else '') + '">← 返回投资看板</a><a class="settings-link" href="invest-settings?market=' + ('hk' if hk else 'a') + '">行情设置</a></nav><header><small>Kindle 投资看板</small><h1>管理你的持仓</h1></header><p class="intro">填写股数、每股成本和现金，查看持仓市值与盈亏。</p>'
    result += '<nav class="tabs" aria-label="选择市场"><a href="ashare-positions"' + (' aria-current="page"' if not hk else '') + '>A 股 · 人民币</a><a href="hkstock-positions"' + (' aria-current="page"' if hk else '') + '>港股 · 港元</a></nav>'
    if message:
        result += '<p class="status" role="status">' + escape(message) + '</p>'
    result += '<div class="panel"><h2>以后有补仓或卖出？</h2><p class="hint">先核对下方现有持仓与现金，再完成首次建账。之后每笔买卖都会自动更新股数、成本和现金。</p><a class="sub-link" href="invest-account?market=' + ('hk' if hk else 'a') + '">核对资产，开始交易记账 →</a></div>'
    result += '<section><h2 class="section-title">我的持仓<span class="count">' + str(len(holdings)) + ' 只</span></h2>'
    result += '<ul class="holdings">' + ''.join(cards) + '</ul>' if cards else '<p class="empty">还没有持仓，从下方添加第一只股票。</p>'
    disabled = '' if symbols else ' disabled'
    content = '<label><select aria-label="选择股票" name="code" required' + disabled + '>' + options + '</select></label><div class="fields"><label>持仓股数<input name="shares" type="number" min="1" step="1" placeholder="例如：100" required inputmode="numeric"></label><label>每股成本 · ' + currency + '<input name="cost" type="number" min="0.0001" step="0.0001" placeholder="例如：50.50" required inputmode="decimal"></label></div><p class="hint">已有持仓再次保存，会更新该股票的股数和成本。</p><button class="primary"' + disabled + '>保存持仓</button>'
    if watchlist is not None:
        editor = form('watchlist', '<label>股票代码<textarea name="symbols" rows="3" placeholder="例如：00700, 00981.HK">' + escape(', '.join(watchlist)) + '</textarea></label><p class="hint">最多 8 只，用逗号或换行分隔。有持仓的股票需先删除持仓，才能移出自选。</p><button class="primary">保存自选</button>')
        heading = '<details><summary class="stock-heading"><span>选择股票</span><span class="manage">管理自选</span></summary><div class="watch-editor">' + editor + '</div></details>'
    else:
        heading = '<div class="stock-heading"><span>选择股票</span><a href="ashare-settings">管理自选</a></div>'
    result += '<div class="panel">' + heading + form('save', content) + '</div></section>'
    cash_hint = '<p class="hint">按券商账户的可用余额填写；修改持仓不会自动增减现金。</p>'
    if cash_estimate is not None:
        cash_hint = '<p class="status" role="status">现金已估算，尚未保存。请核对下方金额，再点「保存现金」。</p>' + cash_hint
    cash_value = cash if cash_estimate is None else cash_estimate
    cash_form = form('cash', cash_hint + '<label>现金余额 · ' + currency + '<input name="cash" type="number" min="0" step="0.01" value="' + money(cash_value).replace(',', '') + '" required inputmode="decimal"></label><button class="primary">保存现金</button>')
    calculator = form('estimate', '<p class="hint">仅适用于尚无卖出、分红、转出或手续费的简单账户。按投入本金减去已保存持仓的成本计算，不使用股票现价。</p><label>投入本金 · ' + currency + '<input name="capital" type="number" min="0" max="1000000000000" step="0.01" required inputmode="decimal" placeholder="填写投入这个市场的本金"></label><p class="hint">已保存持仓成本：<strong>' + money(holding_cost(holdings)) + '</strong> ' + currency + '</p><label class="confirmation"><input type="checkbox" name="confirmed" value="yes" required>我确认符合上述情况，估算后会核对余额</label><button class="primary">估算现金</button>')
    result += '<section><h2>可用现金</h2><div class="panel">' + cash_form + '<details class="calculator"><summary>按投入本金估算现金</summary>' + calculator + '</details></div></section>'
    result += '<footer><p>持仓与现金由你填写，不连接券商账户。市值与盈亏按最近报价估算，不含交易费用与分红，请以券商账单为准。</p><p>A 股按人民币、港股按港元分别计算，不做汇率折算。缺少报价时，资产总额与盈亏暂不计算。</p></footer></main></body></html>'
    return result
