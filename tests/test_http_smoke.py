from pathlib import Path
import unittest,tempfile,subprocess,sys,os,json,time,socket,io,zipfile,re
from urllib.request import urlopen,Request
from urllib.parse import urlencode
from datetime import datetime
repo=Path(__file__).resolve().parents[1];skill=repo/'skills/kindle-today-board'
class HTTPTests(unittest.TestCase):
 def test_clean_service_and_device_zip(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'workspace'
   subprocess.run([sys.executable,str(skill/'scripts/bootstrap.py'),'--destination',str(root)],check=True,capture_output=True)
   day=datetime.now().strftime('%Y-%m-%d');stamp=day+' 08:00'
   payload={'editorial':{'date':day,'updated_at':stamp,'focus_title':'整理今天的任务','priority':'先完成今天最重要的一件事','priority_reason':'来自本次演示输入','priority_evidence':'公开演示数据，不是真实用户资料','topics':[],'news':[]},'projects':{'updated_at':stamp,'projects':[]}}
   f=Path(d)/'brief.json';f.write_text(json.dumps(payload,ensure_ascii=False))
   subprocess.run([sys.executable,str(skill/'scripts/write_brief.py'),'--data-dir',str(root/'data'),'--input',str(f)],check=True,capture_output=True)
   with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
   code=(root/'data/.access-code').read_text().strip();base='http://127.0.0.1:'+str(port)+'/'+code+'/'
   process=subprocess.Popen([sys.executable,str(root/'run.py'),'--port',str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
   try:
    for n in range(30):
     try:
      with urlopen(base,timeout=2) as response:html=response.read().decode()
      break
     except OSError:
      if process.poll() is not None:raise RuntimeError(process.stderr.read().decode())
      time.sleep(.1)
    assert '整理今天的任务' in html
    for query,expected in [('?mode=clock','lunar-day'),('?mode=invest','customer-compact-list'),('feed-status.json',day)]:
     with urlopen(base+query,timeout=5) as response:assert expected in response.read().decode()
    with urlopen(base+'install',timeout=5) as response:page=response.read().decode()
    csrf=re.search('name="csrf" value="([^"]+)"',page)[1]
    form=dict(csrf=csrf,model='KT2-C6',firmware='5.12.2.2',jailbreak='yes',launcher='yes',name='公开测试设备',server_url='http://192.168.0.2:8765')
    with urlopen(Request(base+'install/action',data=urlencode(form).encode()),timeout=5) as response:raw=response.read()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
     assert archive.testzip() is None
     assert 'documents/安装今日看板.sh' in archive.namelist()
     assert archive.read('LICENSE.txt') == (skill/'LICENSE.txt').read_bytes()
     assert 'not-configured' not in archive.read('kindleboard/index.html').decode()
    print('PASS: empty workspace -> researched-brief input -> HTTP home, clock, investment, date -> per-device installation ZIP. No developer data, no real-device writes.')
   finally:
    process.terminate();process.wait(timeout=5);process.stderr.close()
