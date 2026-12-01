"""Device-associated investment spaces. Serial identifies; possession authorizes."""
import hashlib,hmac,json,os,re,secrets,sqlite3,time
from contextlib import contextmanager
from pathlib import Path

PREFIX='/kindle-invest/'
PAIR_TTL=300
SESSION_TTL=30*86400

def digest(value):return hashlib.sha256(str(value).encode()).hexdigest()
def secret(root):
 root=Path(root);root.mkdir(parents=True,exist_ok=True);root.chmod(0o700)
 path=root/'device-secret'
 try:
  fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
 except FileExistsError:return path.read_bytes()
 with os.fdopen(fd,'wb') as f:f.write(secrets.token_bytes(32));f.flush();os.fsync(f.fileno())
 return path.read_bytes()

@contextmanager
def db(root):
 secret(root);path=Path(root)/'registry.sqlite3'
 fd=os.open(path,os.O_CREAT|os.O_RDWR,0o600);os.close(fd)
 connection=sqlite3.connect(str(path),timeout=10);connection.row_factory=sqlite3.Row
 try:
  connection.executescript('''CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, serial_tag TEXT UNIQUE NOT NULL, model TEXT NOT NULL, reader_hash TEXT UNIQUE NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS pairs(token_hash TEXT PRIMARY KEY, device TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, device TEXT NOT NULL, expires REAL NOT NULL, csrf TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS order_recovery(token_hash TEXT PRIMARY KEY,device TEXT NOT NULL,session_hash TEXT NOT NULL,created REAL NOT NULL,expires REAL NOT NULL,used INTEGER NOT NULL DEFAULT 0);''')
  connection.commit();yield connection
 finally:connection.close()

def account_root(root,identifier):
 if not re.fullmatch(r'[0-9a-f]{24}',str(identifier)):raise ValueError('设备编号无效')
 result=Path(root)/'accounts'/identifier;result.mkdir(parents=True,exist_ok=True);result.chmod(0o700)
 return result

def issue(root,serial,model):
 serial=''.join(str(serial).split()).upper()
 if not re.fullmatch(r'[A-Z0-9]{16}',serial):raise ValueError('设备序列号应为16位字母数字')
 if model not in ('KT2','PW2'):raise ValueError('本轮仅准备KT2和PW2')
 if model=='KT2' and serial[2:4] not in ('C6','DD'):raise ValueError('序列号与KT2不匹配')
 if model=='PW2' and serial[2:4] not in ('D4','5A','D5','D6','D7','D8','F2','17','60','F4','F9','62','61','5F'):raise ValueError('序列号与PW2不匹配')
 key=secret(root);tag=hmac.new(key,('serial|'+serial).encode(),hashlib.sha256).hexdigest()
 with db(root) as con,con:
  con.execute('BEGIN IMMEDIATE')
  row=con.execute('SELECT * FROM devices WHERE serial_tag=?',(tag,)).fetchone()
  identifier=row['id'] if row else secrets.token_hex(12)
  if row and (row['revoked'] or row['model']!=model):raise ValueError('设备已停用或型号不符，请由服务方核对')
  reader=hmac.new(key,('read|'+identifier).encode(),hashlib.sha256).hexdigest()
  if not row:con.execute('INSERT INTO devices(id,serial_tag,model,reader_hash) VALUES (?,?,?,?)',(identifier,tag,model,digest(reader)))
 account_root(root,identifier)
 return dict(id=identifier,reader=reader,model=model,serial_sha256=digest(serial))

def authorize_reader(root,token):
 with db(root) as con:
  row=con.execute('SELECT id,model FROM devices WHERE reader_hash=? AND revoked=0',(digest(token),)).fetchone()
  return dict(row) if row else None

def start_pair(root,reader,now=None):
 now=time.time() if now is None else now
 with db(root) as con,con:
  con.execute('BEGIN IMMEDIATE')
  device=con.execute('SELECT id FROM devices WHERE reader_hash=? AND revoked=0',(digest(reader),)).fetchone()
  if not device:raise ValueError('设备不可用')
  con.execute('DELETE FROM pairs WHERE created<?',(now-600,))
  if con.execute('SELECT count(*) FROM pairs WHERE device=? AND created>?',(device['id'],now-60)).fetchone()[0]>=5:raise ValueError('二维码刷新过于频繁，请稍后再试')
  token=secrets.token_urlsafe(32)
  con.execute('INSERT INTO pairs VALUES (?,?,?,?,0)',(digest(token),device['id'],now,now+PAIR_TTL))
  return token

def claim(root,pair,now=None):
 now=time.time() if now is None else now
 with db(root) as con,con:
  con.execute('BEGIN IMMEDIATE')
  row=con.execute('SELECT p.device FROM pairs p JOIN devices d ON p.device=d.id WHERE token_hash=? AND expires>? AND used=0 AND revoked=0',(digest(pair),now)).fetchone()
  if not row:raise ValueError('二维码已过期或已使用，请在Kindle上重新打开扫码')
  con.execute('UPDATE pairs SET used=1 WHERE token_hash=?',(digest(pair),))
  con.execute('DELETE FROM sessions WHERE expires<?',(now,))
  token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32)
  con.execute('INSERT INTO sessions VALUES (?,?,?,?)',(digest(token),row['device'],now+SESSION_TTL,csrf))
  return dict(id=row['device'],token=token,csrf=csrf)

def authorize_session(root,identifier,token,now=None):
 now=time.time() if now is None else now
 with db(root) as con:
  row=con.execute('SELECT d.id,d.model,s.csrf FROM sessions s JOIN devices d ON s.device=d.id WHERE s.token_hash=? AND d.id=? AND s.expires>? AND revoked=0',(digest(token),identifier,now)).fetchone()
  return dict(row) if row else None

def revoke(root,identifier):
 with db(root) as con,con:con.execute('UPDATE devices SET revoked=1 WHERE id=?',(identifier,))

def start_order_recovery(root,identifier,session,csrf,now=None):
 now=time.time() if now is None else now
 with db(root) as con,con:
  con.execute('BEGIN IMMEDIATE')
  phone=con.execute('SELECT s.csrf FROM sessions s JOIN devices d ON d.id=s.device WHERE s.token_hash=? AND s.device=? AND s.expires>? AND d.revoked=0',(digest(session),identifier,now)).fetchone()
  if not phone or not secrets.compare_digest(str(csrf),phone['csrf']):raise PermissionError('请在Kindle上重新扫码后找回订单')
  con.execute('DELETE FROM order_recovery WHERE created<?',(now-600,))
  if con.execute('SELECT COUNT(*) FROM order_recovery WHERE device=? AND created>?',(identifier,now-60)).fetchone()[0]>=5:raise ValueError('操作频繁，请稍后再试')
  ticket=secrets.token_urlsafe(32)
  con.execute('INSERT INTO order_recovery VALUES (?,?,?,?,?,0)',(digest(ticket),identifier,digest(session),now,now+120))
  return ticket

def consume_order_recovery(root,ticket,now=None):
 now=time.time() if now is None else now
 with db(root) as con,con:
  con.execute('BEGIN IMMEDIATE')
  row=con.execute('''SELECT r.device FROM order_recovery r JOIN devices d ON d.id=r.device
JOIN sessions s ON s.token_hash=r.session_hash AND s.device=r.device
WHERE r.token_hash=? AND r.expires>? AND r.used=0 AND d.revoked=0 AND s.expires>?''',(digest(ticket),now,now)).fetchone()
  if not row:raise PermissionError('找回链接已失效，请在Kindle上重新扫码')
  con.execute('UPDATE order_recovery SET used=1 WHERE token_hash=?',(digest(ticket),))
  return row['device']

if __name__=='__main__':
 import argparse
 ap=argparse.ArgumentParser();ap.add_argument('--root',type=Path,required=True);ap.add_argument('--serial',required=True);ap.add_argument('--model',required=True);ap.add_argument('--output',type=Path,required=True)
 args=ap.parse_args();issued=issue(args.root,args.serial,args.model)
 fd=os.open(args.output,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
 with os.fdopen(fd,'w') as f:json.dump(issued,f)
 print('专属设备凭据已保存到指定私有文件；不会输出到终端。')
