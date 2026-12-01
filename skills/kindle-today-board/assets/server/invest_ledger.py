"""Local, long-only investment book. Quotes never mutate this journal."""
import json
import os
import re
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo

NAME = 'invest-ledger.sqlite3'
D = Decimal
KINDS = {'buy':'买入 / 补仓','sell':'卖出 / 减仓','deposit':'转入资金','withdraw':'转出资金','dividend':'税后分红','bonus':'送转股','set_position':'校对当前持仓','set_cash':'校对现金余额','position_lot':'补录持仓批次'}

def market_key(market):
    if market not in ('a','hk'): raise ValueError('市场无效')
    return market

@contextmanager
def account_guard(root):
    """Serialize migration with old snapshot writers across local processes."""
    Path(root).mkdir(parents=True,exist_ok=True)
    path=Path(root)/'.invest-account.lock'
    fd=os.open(path,os.O_CREAT|os.O_RDWR,0o600);os.close(fd)
    lock=sqlite3.connect(str(path),timeout=10)
    try:
        lock.execute('BEGIN IMMEDIATE')
        yield
    finally:
        lock.rollback();lock.close()

@contextmanager
def database(root):
    path=Path(root)/NAME
    path.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(path,os.O_CREAT|os.O_RDWR,0o600);os.close(fd);os.chmod(path,0o600)
    db=sqlite3.connect(str(path),timeout=10)
    db.row_factory=sqlite3.Row
    try:
        db.execute('CREATE TABLE IF NOT EXISTS accounts (market TEXT PRIMARY KEY, base TEXT NOT NULL, at TEXT NOT NULL, revision INTEGER NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS journal (id INTEGER PRIMARY KEY, market TEXT NOT NULL, request TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(market,request))')
        db.execute('CREATE TABLE IF NOT EXISTS cash_flags (market TEXT PRIMARY KEY, confirmed INTEGER NOT NULL)')
        db.commit()
        yield db
    finally: db.close()

def number(value, label, places=2, positive=False):
    try: value=D(str(value))
    except InvalidOperation: raise ValueError(label+'无效') from None
    if not value.is_finite() or value<0 or value>D('1000000000000') or (positive and value==0):
        raise ValueError(label+'超出范围')
    if value != value.quantize(D(1).scaleb(-places)): raise ValueError(label+'小数位过多')
    return value

def quantity(value):
    value=number(value,'股数',0,True)
    if value>D('100000000'): raise ValueError('股数超出范围')
    return int(value)

def symbol(market,code):
    code=str(code).strip()
    if not re.fullmatch(r'\d{6}' if market=='a' else r'\d{5}\.HK',code): raise ValueError('股票代码与市场不符')
    return code

def timestamp(value):
    try: parsed=datetime.strptime(str(value),'%Y-%m-%dT%H:%M')
    except ValueError: raise ValueError('请选择有效日期和时间') from None
    if parsed>datetime.now(ZoneInfo('Asia/Shanghai')).replace(tzinfo=None): raise ValueError('不能记录未来交易')
    return parsed.strftime('%Y-%m-%dT%H:%M')

def cents(value): return value.quantize(D('.01'),rounding=ROUND_HALF_UP)
def text_money(value): return format(cents(value),'.2f')

def backup(root):
    """Consistent SQLite backup, never copy a live database file."""
    fd,path=tempfile.mkstemp(prefix='.invest-ledger-backup-',dir=Path(root));os.close(fd)
    try:
        # A separate reader sees the committed pre-write state even while the
        # writer holds a reserved lock. Backing up the writer would deadlock.
        source=sqlite3.connect(str(Path(root)/NAME))
        try:
            with sqlite3.connect(path) as target:source.backup(target)
        finally:source.close()
        os.replace(path,Path(root)/'invest-ledger.previous.sqlite3')
    finally:
        if os.path.exists(path):os.unlink(path)

def initialize(root,market,account,at):
    market_key(market);at=timestamp(at)
    base={'cash':str(number(account['cash'],'现金')),'holdings':{}}
    for code,item in account['holdings'].items():
        q=quantity(item['shares']);price=number(item['cost'],'每股成本',8)
        base['holdings'][symbol(market,code)]={'shares':q,'basis':str(q*price)}
    with database(root) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM accounts WHERE market=?',(market,)).fetchone():
            raise ValueError('已经建账，不能重复覆盖起始资产')
        backup(root)
        try: db.execute('INSERT INTO accounts VALUES (?,?,?,0)',(market,json.dumps(base),at))
        except sqlite3.IntegrityError: raise ValueError('已经建账，不能重复覆盖起始资产') from None

def revise_opening(root,market,revision,request,cash=None,code=None,shares=None,cost=None,delete=False,keep_cost=False):
    """Correct an opening snapshot before its first transaction, retaining audit history."""
    market_key(market)
    if not request or len(request)>128:raise ValueError('请求编号无效')
    change={}
    if cash is not None:change['cash']=str(number(cash,'现金'))
    if code is not None:
        change.update(code=symbol(market,code),delete=bool(delete))
        if not delete:
            change['shares']=quantity(shares)
            if keep_cost:change['keep_cost']=True
            else:change['cost']=str(number(cost,'每股成本',8,True))
    if not change:raise ValueError('没有要修改的内容')
    payload=json.dumps(change,sort_keys=True)
    with database(root) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS opening_changes (market TEXT, request TEXT, payload TEXT, previous_base TEXT, previous_revision INTEGER, changed_at TEXT, UNIQUE(market,request))')
        db.commit();db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT payload FROM opening_changes WHERE market=? AND request=?',(market,request)).fetchone()
        if previous:
            if previous['payload']!=payload:raise ValueError('请求编号已使用，请刷新后重试')
            return _state(db,market)
        row=db.execute('SELECT * FROM accounts WHERE market=?',(market,)).fetchone()
        if row is None:raise ValueError('请先确认当前账户')
        if str(row['revision'])!=str(revision):raise ValueError('账户已更新，请刷新后重试')
        if db.execute('SELECT 1 FROM journal WHERE market=?',(market,)).fetchone():raise ValueError('已开始记录交易，不能再修改起始持仓')
        data=json.loads(row['base'])
        if cash is not None:data['cash']=change['cash']
        if code is not None:
            if delete:data['holdings'].pop(code,None)
            else:
                if keep_cost:
                    previous=data['holdings'].get(code)
                    if not previous:raise ValueError('当前没有该股票持仓')
                    basis=previous['basis'] if previous['shares']==change['shares'] else str(D(previous['basis'])*D(change['shares'])/D(previous['shares']))
                else:basis=str(D(change['cost'])*change['shares'])
                data['holdings'][code]={'shares':change['shares'],'basis':basis}
        backup(root)
        db.execute('INSERT INTO opening_changes VALUES (?,?,?,?,?,?)',(market,request,payload,row['base'],row['revision'],datetime.now(ZoneInfo('Asia/Shanghai')).isoformat()))
        db.execute('UPDATE accounts SET base=?, revision=revision+1 WHERE market=?',(json.dumps(data),market))
        return _state(db,market)

def _state(db,market):
    account=db.execute('SELECT * FROM accounts WHERE market=?',(market,)).fetchone()
    if account is None: return None
    base=json.loads(account['base']);events=[];voided=set()
    for row in db.execute('SELECT * FROM journal WHERE market=? ORDER BY id',(market,)):
        e=json.loads(row['payload']);e['id']=row['id'];events.append(e)
        if e['kind']=='void': voided.add(e['target'])
    cash=D(base['cash']);holdings={c:{'shares':p['shares'],'basis':D(p['basis'])} for c,p in base['holdings'].items()}
    realized=D(0);dividends=D(0);flows=D(0)
    for e in sorted((e for e in events if e['kind']!='void' and e['id'] not in voided),key=lambda e:(e['at'],e['id'])):
        kind=e['kind'];code=e.get('code');amount=D(e.get('amount','0'))
        if kind=='position_lot':
            p=holdings.setdefault(code,{'shares':0,'basis':D(0)})
            p['shares']+=e['shares'];p['basis']+=cents(D(e['price'])*e['shares'])+D(e['fee'])
            if p['shares']>100000000:raise ValueError('合并后的股数超出范围')
        elif kind=='set_position':
            if e.get('keep_cost'):
                previous=holdings.get(code)
                if not previous or not previous['shares']:raise ValueError('当前没有该股票持仓')
                basis=previous['basis'] if previous['shares']==e['shares'] else previous['basis']*D(e['shares'])/D(previous['shares'])
            else:basis=D(e['cost'])*e['shares']
            holdings[code]={'shares':e['shares'],'basis':basis}
        elif kind=='set_cash':cash=D(e['amount'])
        elif kind in ('buy','sell','bonus'):
            q=e['shares'];p=holdings.setdefault(code,{'shares':0,'basis':D(0)})
            if kind=='bonus':
                if p['shares']==0: raise ValueError('送转股前必须有该股票持仓')
                p['shares']+=q
            elif kind=='buy':
                spent=cents(D(e['price'])*q)+D(e['fee']);cash-=spent;p['shares']+=q;p['basis']+=spent
            else:
                if q>p['shares']: raise ValueError('卖出股数超过当时持股数量，请核对交易顺序')
                released=p['basis'] if q==p['shares'] else p['basis']*D(q)/D(p['shares'])
                proceeds=cents(D(e['price'])*q)-D(e['fee'])
                cash+=proceeds;realized+=proceeds-released;p['basis']-=released;p['shares']-=q
        elif kind=='deposit': cash+=amount;flows+=amount
        elif kind=='withdraw': cash-=amount;flows-=amount
        elif kind=='dividend': cash+=amount;dividends+=amount
        if cash<0: raise ValueError('交易后的现金不足；请先核对现金或补录转入资金')
    holdings={c:{'shares':p['shares'],'basis':text_money(p['basis']),'cost':str(p['basis']/p['shares'])} for c,p in holdings.items() if p['shares']}
    for e in events:e['voided']=e['id'] in voided
    flag=db.execute('SELECT confirmed FROM cash_flags WHERE market=?',(market,)).fetchone()
    confirmed=(bool(flag['confirmed']) if flag else True) or any(e['kind']=='set_cash' and not e['voided'] for e in events)
    return dict(cash_confirmed=confirmed,cash=text_money(cash),holdings=holdings,realized=text_money(realized),dividends=text_money(dividends),net_flows=text_money(flows),revision=account['revision'],at=account['at'],events=events)

def state(root,market):
    market_key(market)
    if not (Path(root)/NAME).exists(): return None
    with database(root) as db:
        db.execute('BEGIN')
        return _state(db,market)

def projection(root,market):
    s=state(root,market)
    if s is None: return None
    return {'ledger':True,'cash_confirmed':s['cash_confirmed'],'cash':float(s['cash']),'holdings':{c:{'shares':p['shares'],'cost':float(p['cost']),'basis':float(p['basis']),'demo':False,'cost_date':''} for c,p in s['holdings'].items()}}

def normalize(market,data):
    market_key(market);kind=data.get('kind')
    if kind not in KINDS: raise ValueError('请选择交易类型')
    e=dict(kind=kind,at=timestamp(data.get('at','')))
    if kind in ('buy','sell','dividend','bonus','set_position','position_lot'):e['code']=symbol(market,data.get('code',''))
    if kind=='set_position':
        q=number(data.get('shares',''),'股数',0)
        if q>D('100000000'):raise ValueError('股数超出范围')
        e['shares']=int(q)
        if data.get('keep_cost')=='yes':e['keep_cost']=True
        else:e['cost']=str(number(data.get('cost',''),'平均成本',8,q>0))
    if kind=='set_cash':e['amount']=str(number(data.get('amount',''),'现金余额'))
    if kind in ('buy','sell','bonus','position_lot'):e['shares']=quantity(data.get('shares',''))
    if kind in ('buy','sell','position_lot'):
        e['price']=str(number(data.get('price',''),'成交价',4,True))
        e['fee']=str(number(data.get('fee',''),'手续费及税费'))
        if kind=='sell' and cents(D(e['price'])*e['shares'])<D(e['fee']):raise ValueError('费用不能超过卖出收入')
    if kind in ('deposit','withdraw','dividend'):e['amount']=str(number(data.get('amount',''),'实际金额',2,True))
    return e

def _change(root,market,payload,request,revision,preview=False,initial_account=None):
    market_key(market)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',str(request)):raise ValueError('提交编号无效，请刷新页面')
    encoded=json.dumps(payload,sort_keys=True)
    with database(root) as db:
        try:
            db.execute('BEGIN IMMEDIATE')
            current=_state(db,market)
            if current is None and initial_account is not None and payload['kind']=='position_lot':
                base={'cash':str(number(initial_account['cash'],'现金')),'holdings':{}}
                for code,item in initial_account['holdings'].items():
                    q=quantity(item['shares']);price=number(item['cost'],'每股成本',8)
                    base['holdings'][symbol(market,code)]={'shares':q,'basis':str(q*price)}
                db.execute('INSERT INTO accounts VALUES (?,?,?,0)',(market,json.dumps(base),payload['at']))
                db.execute('INSERT INTO cash_flags VALUES (?,0)',(market,))
                current=_state(db,market)
            if current is None:raise ValueError('请先完成首次建账')
            old=db.execute('SELECT payload FROM journal WHERE market=? AND request=?',(market,request)).fetchone()
            if old:
                previous=json.loads(old['payload'])
                same=old['payload']==encoded
                if payload['kind']=='position_lot':
                    same={k:v for k,v in previous.items() if k!='at'}=={k:v for k,v in payload.items() if k!='at'}
                if not same:raise ValueError('同一提交编号不能用于不同交易')
                return current
            if str(revision)!=str(current['revision']):raise ValueError('账户已更新，请刷新后重新核对再提交')
            if payload['kind']=='void':
                targets=[e for e in current['events'] if e['id']==payload['target'] and e['kind']!='void' and not e['voided']]
                if not targets:raise ValueError('记录不存在或已经撤销')
            elif payload['at']<current['at']:raise ValueError('不能记录建账时间之前的交易')
            if not current['cash_confirmed'] and payload['kind'] not in ('position_lot','set_position','set_cash','void'):
                raise ValueError('请先填写当前现金余额，再记录新交易')
            db.execute('INSERT INTO journal(market,request,payload) VALUES (?,?,?)',(market,request,encoded))
            db.execute('UPDATE accounts SET revision=revision+1 WHERE market=?',(market,))
            result=_state(db,market)
            if not preview:
                backup(root)
                db.commit()
            return result
        finally:db.rollback()

def current_time():
    return datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%dT%H:%M')

def add_position_lot(root,market,data,request,revision,initial_account=None):
    payload=normalize(market,dict(data,kind='position_lot',at=current_time()))
    return _change(root,market,payload,request,revision,initial_account=initial_account)

def record(root,market,data,request,revision,preview=False):
    return _change(root,market,normalize(market,data),request,revision,preview)

def void(root,market,target,request,revision):
    try:target=int(target)
    except (ValueError,TypeError):raise ValueError('记录编号无效') from None
    return _change(root,market,dict(kind='void',target=target),request,revision)
