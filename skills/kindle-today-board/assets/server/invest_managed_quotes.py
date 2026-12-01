"""Opt-in shared market data. No account balances, positions, or customer keys here."""
import hashlib,json,math,os,re,secrets,sqlite3,tempfile,time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from contextlib import contextmanager

CLOCK_ZONE=ZoneInfo('Asia/Shanghai')
clock=time.time
FOLDER='managed-quotes'
DB='market.sqlite3'
PERIOD_A={'5':'5m','15':'15m','30':'30m','60':'60m','d':'1d','w':'1w','m':'1M'}
PERIOD_HK={'day':'1d','week':'1w','month':'1M','year':'1Y'}

class Unavailable(ValueError):pass

def _market(market):
 if market not in ('a','hk'):raise ValueError('市场无效')
 return market

def symbol(market,code):
 _market(market);code=str(code).strip()
 if market=='hk':
  if not re.fullmatch(r'[0-9]{5}\.HK',code):raise ValueError('港股代码无效')
  return code
 if not re.fullmatch(r'[0-9]{6}',code):raise ValueError('A股代码无效')
 if code[0] in '03' or code.startswith(('15','16')):return code+'.SZ'
 if code[0] in '65':return code+'.SH'
 if code[0] in '489':return code+'.BJ'
 raise ValueError('当前不支持该证券类型')

def _read(path):
 try:
  value=json.loads(Path(path).read_text())
  return value if isinstance(value,dict) else {}
 except (OSError,ValueError):return {}

def _write(path,data):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);path.parent.chmod(0o700)
 fd,temp=tempfile.mkstemp(prefix='.managed-',dir=path.parent)
 try:
  with os.fdopen(fd,'w') as f:
   f.write(data if isinstance(data,str) else json.dumps(data,ensure_ascii=False));f.flush();os.fsync(f.fileno())
  os.chmod(temp,0o600);os.replace(temp,path)
 finally:
  if os.path.exists(temp):os.unlink(temp)

@contextmanager
def database(store):
 folder=Path(store)/FOLDER;folder.mkdir(parents=True,exist_ok=True);folder.chmod(0o700)
 path=folder/DB;fd=os.open(path,os.O_CREAT|os.O_RDWR,0o600);os.close(fd)
 con=sqlite3.connect(path,timeout=10);con.row_factory=sqlite3.Row
 try:
  con.executescript('''CREATE TABLE IF NOT EXISTS grants(device TEXT,market TEXT,expires REAL,daily INTEGER,mode TEXT,PRIMARY KEY(device,market));
CREATE TABLE IF NOT EXISTS cache(namespace TEXT,kind TEXT,market TEXT,code TEXT,period TEXT,data TEXT,at REAL,PRIMARY KEY(namespace,kind,market,code,period));
CREATE TABLE IF NOT EXISTS attempts(namespace TEXT,kind TEXT,market TEXT,code TEXT,period TEXT,until REAL,token TEXT,PRIMARY KEY(namespace,kind,market,code,period));
CREATE TABLE IF NOT EXISTS usage(at REAL,device TEXT);
CREATE INDEX IF NOT EXISTS usage_time ON usage(at);
CREATE INDEX IF NOT EXISTS usage_device ON usage(device,at);''')
  yield con
 finally:con.close()

def _policy(store):return _read(Path(store)/FOLDER/'service.json')

def _positive(value,label):
 if isinstance(value,bool):raise ValueError(label+'无效')
 try:n=int(value)
 except (ValueError,TypeError):raise ValueError(label+'无效') from None
 if str(n)!=str(value) or not 0<n<=10000000:raise ValueError(label+'需为正整数')
 return n

def configure(store,credential_file,authorization,minute_limit,day_limit):
 """Trusted operator attestation; does not itself establish vendor permission."""
 store=Path(store).resolve();source=Path(credential_file).resolve()
 if store/'accounts' in source.parents:raise ValueError('请使用独立服务账号，不能复用客户密钥文件')
 if not isinstance(authorization,dict) or authorization.get('approved') is not True:raise ValueError('缺少公共展示授权确认')
 if not isinstance(authorization.get('reference'),str) or not authorization['reference'].strip() or len(authorization['reference'])>200:raise ValueError('缺少授权依据编号')
 try:expires=float(authorization.get('expires',0))
 except (ValueError,TypeError):raise ValueError('授权有效期无效') from None
 if not math.isfinite(expires) or expires<=clock():raise ValueError('授权已过期')
 markets=authorization.get('markets',[]);features=authorization.get('features',[])
 if not isinstance(markets,list) or not markets or any(x not in ('a','hk') for x in markets):raise ValueError('授权市场无效')
 if not isinstance(features,list) or 'quotes' not in features or any(x not in ('quotes','history','metadata') for x in features):raise ValueError('授权数据种类无效')
 cap=_positive(authorization.get('max_devices'),'客户设备数')
 minute=_positive(minute_limit,'分钟限额');day=_positive(day_limit,'24小时限额')
 key=source.read_text().strip()
 if not re.fullmatch(r'tk_[A-Za-z0-9_-]{7,253}',key):raise ValueError('服务Key格式无效')
 # Serialize policy changes with seat grants and upstream quota reservations.
 with database(store) as con,con:
  con.execute('BEGIN IMMEDIATE')
  active=con.execute('SELECT count(DISTINCT device) FROM grants WHERE expires>?',(clock(),)).fetchone()[0]
  if active>cap:raise ValueError('新授权设备数少于当前已开通设备，请先调整开通名单')
  _write(store/FOLDER/'service.json',{'enabled':True,'key':key,'authorization':dict(authorization,max_devices=cap,expires=expires),'minute':minute,'day':day})

def disable(store):
 data=_policy(store)
 if data:data['enabled']=False;_write(Path(store)/FOLDER/'service.json',data)

def _ready(policy,market):
 try:
  auth=policy.get('authorization',{})
  return bool(policy.get('enabled') is True and isinstance(policy.get('key'),str) and re.fullmatch(r'tk_[A-Za-z0-9_-]{7,253}',policy['key']) and auth.get('approved') is True and isinstance(auth.get('reference'),str) and auth['reference'].strip() and math.isfinite(float(auth['expires'])) and float(auth['expires'])>clock() and market in auth.get('markets',[]) and 'quotes' in auth.get('features',[]) and _positive(policy.get('minute'),'分钟限额') and _positive(policy.get('day'),'24小时限额'))
 except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return False

def _grant(store,device,market):
 if not (Path(store)/FOLDER/DB).is_file():return None
 with database(store) as con:
  row=con.execute('SELECT * FROM grants WHERE device=? AND market=?',(device,_market(market))).fetchone()
  return dict(row) if row else None

def grant(store,device,market,expires,daily):
 import invest_devices
 _market(market);policy=_policy(store)
 if not _ready(policy,market):raise ValueError('公共行情尚未具备开通条件')
 with invest_devices.db(store) as con:
  if not con.execute('SELECT 1 FROM devices WHERE id=? AND revoked=0',(device,)).fetchone():raise ValueError('设备未登记或已停用')
 expires=float(expires)
 if not math.isfinite(expires) or expires<=clock() or expires>policy['authorization']['expires']:raise ValueError('开通期限超出授权范围')
 daily=_positive(daily,'设备24小时限额')
 if daily>policy['day']:raise ValueError('设备额度超出公共服务上限')
 with database(store) as con,con:
  con.execute('BEGIN IMMEDIATE')
  policy=_policy(store)
  if not _ready(policy,market) or expires>policy['authorization']['expires'] or daily>policy['day']:raise ValueError('服务配置已更新，请重新核对开通条件')
  active={r[0] for r in con.execute('SELECT DISTINCT device FROM grants WHERE expires>?',(clock(),))}
  if device not in active and len(active)>=policy['authorization']['max_devices']:raise ValueError('开通设备数达到授权上限')
  con.execute('INSERT OR REPLACE INTO grants VALUES (?,?,?,?,?)',(device,market,expires,daily,'managed'))

def revoke(store,device,market):
 with database(store) as con,con:con.execute('UPDATE grants SET expires=0 WHERE device=? AND market=?',(device,_market(market)))

def _scope(root):
 root=Path(root).resolve()
 return (root.parent.parent,root.name) if root.parent.name=='accounts' and re.fullmatch(r'[0-9a-f]{24}',root.name) else (None,None)

def status(root,market):
 store,device=_scope(root)
 if store is None:return {'managed':False}
 row=_grant(store,device,market)
 if not row:return {'managed':False}
 reason=''
 registry=Path(store)/'registry.sqlite3'
 alive=False
 if registry.is_file():
  with sqlite3.connect(registry) as con:alive=bool(con.execute('SELECT 1 FROM devices WHERE id=? AND revoked=0',(device,)).fetchone())
 if not alive:reason='设备已停用或未登记'
 elif row['expires']<=clock():reason='公共行情已到期，请联系服务方续期'
 elif not _ready(_policy(store),market):reason='公共行情暂未开通或授权已到期'
 return {'managed':row['mode']=='managed','eligible':not reason,'reason':reason,'expires':row['expires']}

def set_mode(root,market,mode):
 if mode not in ('own','managed'):raise ValueError('行情来源无效')
 store,device=_scope(root)
 if store is None:raise ValueError('设备来源无效')
 row=_grant(store,device,market)
 if mode=='managed' and (not row or not status(root,market).get('eligible')):raise ValueError('该设备未开通公共行情或服务已到期')
 if row:
  with database(store) as con,con:con.execute('UPDATE grants SET mode=? WHERE device=? AND market=?',(mode,device,market))

def client_for(root,market):
 state=status(root,market)
 return Client(root,market) if state.get('managed') else None

def market_open(market):
 import ashare,hkstock
 return ashare.market_window() if market=='a' else hkstock.market_window()

class Provider:
 def __init__(self,key):self.key=key
 @contextmanager
 def client(self):
  import hkstock,sys
  vendor=str(Path(__file__).resolve().parent/'vendor')
  if vendor not in sys.path:sys.path.insert(0,vendor)
  from tickflow import TickFlow
  with TickFlow(api_key=self.key,timeout=8,max_retries=0,default_headers={'Accept-Encoding':'gzip'}) as client:yield client
 def quotes(self,symbols):
  with self.client() as client:return client.quotes.get(symbols=symbols)
 def instruments(self,symbols):
  with self.client() as client:return client.instruments.get(symbols)
 def history(self,symbol,period):
  with self.client() as client:return client.klines.get(symbol,period=period,count=36)

def provider(policy):return Provider(policy['key'])

def _number(value,positive=False):
 value=float(value)
 if not math.isfinite(value) or value<0 or (positive and value==0):raise ValueError('行情数值无效')
 return value

def _quote(raw,market,code,now):
 expected=symbol(market,code)
 if raw.get('symbol')!=expected or raw.get('region')!=('HK' if market=='hk' else 'CN'):raise ValueError('行情代码或市场不符')
 stamp=float(raw['timestamp'])/1000
 if not math.isfinite(stamp) or not 0<stamp<=now+300:raise ValueError('行情时间无效')
 price=_number(raw['last_price'],True);previous=_number(raw['prev_close'],True)
 opening=_number(raw.get('open',price));high=_number(raw.get('high',price));low=_number(raw.get('low',price))
 if high<low:raise ValueError('行情高低价无效')
 name=str((raw.get('ext') or {}).get('name') or code)[:40]
 return dict(code=code,name=name,price=price,previous=previous,open=opening,high=high,low=low,volume=_number(raw.get('volume',0)),amount=_number(raw.get('amount',0)),time=datetime.fromtimestamp(stamp,CLOCK_ZONE).strftime('%Y-%m-%d %H:%M'))

def _bars(raw,period,now):
 keys=['timestamp','open','high','low','close']
 if not isinstance(raw,dict) or any(not isinstance(raw.get(k),list) for k in keys) or len({len(raw[k]) for k in keys})!=1:raise ValueError('K线格式无效')
 bars=[]
 for i in range(max(0,len(raw['timestamp'])-36),len(raw['timestamp'])):
  stamp=float(raw['timestamp'][i])/1000
  if not math.isfinite(stamp) or not 0<stamp<=now+300:raise ValueError('K线时间无效')
  o,h,l,c=(_number(raw[k][i],True) for k in keys[1:])
  if not l<=min(o,c)<=max(o,c)<=h:raise ValueError('K线高低价无效')
  bars.append(dict(t=datetime.fromtimestamp(stamp,CLOCK_ZONE).strftime('%Y-%m-%d %H:%M' if period.endswith('m') else '%Y-%m-%d'),o=o,h=h,l=l,c=c))
 if not bars:raise ValueError('暂无K线')
 bars.sort(key=lambda item:item['t'])
 if len({bar['t'] for bar in bars})!=len(bars):raise ValueError('K线时间重复')
 return bars

class Client:
 def __init__(self,root,market):self.root=Path(root);self.store,self.device=_scope(root);self.market=_market(market)
 def _context(self):
  state=status(self.root,self.market)
  if not state.get('managed') or not state.get('eligible'):raise Unavailable(state.get('reason') or '公共行情未开通')
  policy=_policy(self.store)
  namespace=hashlib.sha256(('tickflow|'+policy['authorization']['reference']).encode()).hexdigest()
  return policy,namespace
 def _reserve(self,con,policy,namespace,kind,codes,period,ttl):
  now=clock();claims=[];note=''
  with sqlite3.connect(Path(self.store)/'registry.sqlite3') as registry:
   if not registry.execute('SELECT 1 FROM devices WHERE id=? AND revoked=0',(self.device,)).fetchone():return [],None,'设备已停用或未登记'
  row=con.execute('SELECT * FROM grants WHERE device=? AND market=?',(self.device,self.market)).fetchone()
  if not row or row['mode']!='managed' or row['expires']<=now:return [],None,'公共行情已到期或未开通'
  if _policy(self.store)!=policy:return [],None,'公共行情配置已更新，请稍后重试'
  for code in codes:
   row=con.execute('SELECT data,at FROM cache WHERE namespace=? AND kind=? AND market=? AND code=? AND period=?',(namespace,kind,self.market,code,period)).fetchone()
   if row and (now-row['at']<ttl or (kind in ('quote','history') and not market_open(self.market))):
    continue
   attempt=con.execute('SELECT until FROM attempts WHERE namespace=? AND kind=? AND market=? AND code=? AND period=?',(namespace,kind,self.market,code,period)).fetchone()
   if attempt and attempt['until']>now:note='公共行情正在更新或稍后重试';continue
   claims.append(code)
  if not claims:return [],None,note
  grant_row=con.execute('SELECT * FROM grants WHERE device=? AND market=?',(self.device,self.market)).fetchone()
  count_min=con.execute('SELECT count(*) FROM usage WHERE at>?',(now-60,)).fetchone()[0]
  count_day=con.execute('SELECT count(*) FROM usage WHERE at>?',(now-86400,)).fetchone()[0]
  count_device=con.execute('SELECT count(*) FROM usage WHERE device=? AND at>?',(self.device,now-86400)).fetchone()[0]
  if count_min>=policy['minute'] or count_day>=policy['day'] or count_device>=grant_row['daily']:return [],None,'公共行情额度已达上限，显示上次报价'
  token=secrets.token_hex(12)
  con.execute('INSERT INTO usage VALUES (?,?)',(now,self.device))
  for code in claims:con.execute('INSERT OR REPLACE INTO attempts VALUES (?,?,?,?,?,?,?)',(namespace,kind,self.market,code,period,now+30,token))
  con.execute('DELETE FROM usage WHERE at<?',(now-7*86400,))
  return claims,token,note
 def _fetch(self,kind,codes,period='',ttl=300):
  try:policy,namespace=self._context()
  except Unavailable as error:return {},str(error)
  note=''
  for offset in range(0,len(codes),5):
   batch=codes[offset:offset+5]
   with database(self.store) as con,con:
    con.execute('BEGIN IMMEDIATE')
    claims,token,why=self._reserve(con,policy,namespace,kind,batch,period,ttl)
    if why:note=why
   if not claims:continue
   data={}
   try:
    upstream=provider(policy)
    if kind=='quote':
     raw=upstream.quotes([symbol(self.market,c) for c in claims])
     if not isinstance(raw,list):raise ValueError('行情格式无效')
     for entry in raw:
      for code in claims:
       if entry.get('symbol')==symbol(self.market,code):data[code]=_quote(entry,self.market,code,clock())
    elif kind=='name':
     raw=upstream.instruments([symbol(self.market,c) for c in claims])
     for entry in raw:
      for code in claims:
       if entry.get('symbol')==symbol(self.market,code) and entry.get('region')==('HK' if self.market=='hk' else 'CN') and isinstance(entry.get('name'),str) and entry['name'].strip():data[code]={'code':code,'name':entry['name'].strip()[:40]}
    else:data[claims[0]]=_bars(upstream.history(symbol(self.market,claims[0]),period),period,clock())
   except Exception:note='公共行情暂不可用，显示上次报价'
   with database(self.store) as con,con:
    con.execute('BEGIN IMMEDIATE')
    for code in claims:
     attempt=con.execute('SELECT token FROM attempts WHERE namespace=? AND kind=? AND market=? AND code=? AND period=?',(namespace,kind,self.market,code,period)).fetchone()
     if not attempt or attempt['token']!=token:continue
     con.execute('UPDATE attempts SET until=? WHERE namespace=? AND kind=? AND market=? AND code=? AND period=?',(clock()+(0 if code in data else 60),namespace,kind,self.market,code,period))
     if code in data:con.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?,?,?,?,?)',(namespace,kind,self.market,code,period,json.dumps(data[code],ensure_ascii=False),clock()))
   if not data:note=note or '公共行情暂无有效报价'
  try:
   current,version=self._context()
   if version!=namespace or current!=policy:return {},'公共行情配置已更新，请稍后重试'
  except Unavailable as error:return {},str(error)
  rows={}
  with database(self.store) as con:
   for code in codes:
    row=con.execute('SELECT data FROM cache WHERE namespace=? AND kind=? AND market=? AND code=? AND period=?',(namespace,kind,self.market,code,period)).fetchone()
    if row:rows[code]=json.loads(row['data'])
  return rows,note
 def snapshot(self,codes):
  codes=list(dict.fromkeys(codes))
  if len(codes)>8:raise ValueError('最多8只证券')
  for code in codes:symbol(self.market,code)
  data,note=self._fetch('quote',codes)
  policy=_policy(self.store)
  missing=[c for c in codes if c in data and data[c].get('name')==c]
  if missing and 'metadata' in policy.get('authorization',{}).get('features',[]):
   names,warning=self._fetch('name',missing,ttl=86400)
   for code,item in names.items():data[code]=dict(data[code],name=item['name'])
   if warning:note=warning
  return [data[c] for c in codes if c in data],note or '公共行情 · 最近报价'
 def cached_quotes(self,codes):
  """Read active-source quote cache only, without spending provider quota."""
  try:_,namespace=self._context()
  except Unavailable:return []
  result=[]
  with database(self.store) as con:
   for code in codes:
    symbol(self.market,code)
    row=con.execute('SELECT data FROM cache WHERE namespace=? AND kind=? AND market=? AND code=? AND period=?',(namespace,'quote',self.market,code,'')).fetchone()
    if row:result.append(json.loads(row['data']))
  return result
 def identity(self,code):
  symbol(self.market,code)
  try:policy,namespace=self._context()
  except Unavailable:return {'code':code,'name':'','found':False}
  with database(self.store) as con:
   row=con.execute('SELECT data FROM cache WHERE namespace=? AND kind=? AND market=? AND code=? AND period=?',(namespace,'quote',self.market,code,'')).fetchone()
  if row:
   quote=json.loads(row['data'])
   if quote.get('name') and quote['name']!=code:return {'code':code,'name':quote['name'],'found':True}
  if 'metadata' in policy['authorization']['features']:
   names,_=self._fetch('name',[code],ttl=86400);name=names.get(code,{}).get('name','')
  else:
   rows,_=self.snapshot([code]);name=rows[0].get('name','') if rows else ''
  return {'code':code,'name':name if name!=code else '','found':bool(name and name!=code)}
 def history(self,code,period):
  symbol(self.market,code)
  periods=PERIOD_HK if self.market=='hk' else PERIOD_A
  if period not in periods:return [],'不支持该K线周期'
  try:policy,_=self._context()
  except Unavailable as error:return [],str(error)
  if 'history' not in policy['authorization']['features']:return [],'当前公共服务不含K线权限'
  data,note=self._fetch('history',[code],periods[period],1800)
  return data.get(code,[]),note or '公共行情 K线'

def diagnostics(store):
 policy=_policy(store);result={'configured':bool(policy),'enabled':bool(policy.get('enabled')),'minute_limit':policy.get('minute',0),'day_limit':policy.get('day',0),'cache_entries':0,'calls_last_minute':0,'calls_last_24h':0,'active_devices':0,'ready_markets':[m for m in ['a','hk'] if _ready(policy,m)]}
 if not (Path(store)/FOLDER/DB).exists():return result
 now=clock()
 with database(store) as con:
  result.update(cache_entries=con.execute('SELECT count(*) FROM cache').fetchone()[0],calls_last_minute=con.execute('SELECT count(*) FROM usage WHERE at>?',(now-60,)).fetchone()[0],calls_last_24h=con.execute('SELECT count(*) FROM usage WHERE at>?',(now-86400,)).fetchone()[0],active_devices=con.execute('SELECT count(DISTINCT device) FROM grants WHERE expires>?',(now,)).fetchone()[0])
 return result
