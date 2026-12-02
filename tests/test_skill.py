import json,subprocess,sys,tempfile,unittest
from pathlib import Path
R=Path(__file__).resolve().parents[1]
S=R/'skills/kindle-today-board'
class SkillTests(unittest.TestCase):
 def test_clean_install_is_private_and_existing_workspace_is_preserved(self):
  with tempfile.TemporaryDirectory() as d:
   dest=Path(d)/'board'
   result=subprocess.run([sys.executable,str(S/'scripts/bootstrap.py'),'--destination',str(dest)],capture_output=True,text=True)
   self.assertEqual(result.returncode,0,result.stderr)
   self.assertTrue((dest/'app/board.py').is_file())
   key=(dest/'data/.access-code').read_text()
   self.assertGreaterEqual(len(key),32)
   self.assertEqual((dest/'data/.access-code').stat().st_mode&0o777,0o600)
   self.assertEqual(json.loads((dest/'data/projects.json').read_text())['projects'],[])
   second=subprocess.run([sys.executable,str(S/'scripts/bootstrap.py'),'--destination',str(dest)],capture_output=True,text=True)
   self.assertNotEqual(second.returncode,0)
   self.assertEqual((dest/'data/.access-code').read_text(),key)
 def test_license_is_shipped_into_the_initialized_workspace(self):
  with tempfile.TemporaryDirectory() as d:
   dest=Path(d)/'board'
   result=subprocess.run([sys.executable,str(S/'scripts/bootstrap.py'),'--destination',str(dest)],capture_output=True,text=True)
   self.assertEqual(result.returncode,0,result.stderr)
   self.assertTrue((S/'LICENSE.txt').is_file())
   self.assertEqual((dest/'LICENSE.txt').read_bytes(),(S/'LICENSE.txt').read_bytes())
   self.assertEqual((dest/'app/LICENSE.txt').read_bytes(),(S/'LICENSE.txt').read_bytes())
 def test_invalid_news_does_not_overwrite_existing_data(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);data=root/'data';data.mkdir();(data/'board.json').write_text('{}')
   (data/'editorial.json').write_text('original')
   bundle={'editorial':{'date':'2026-12-02','updated_at':'2026-12-02 09:00','focus_title':'今日重点','priority':'写方案','priority_reason':'有明确截止时间','priority_evidence':'用户提供的任务','topics':[],'news':[{'title':'消息','summary':'摘要','url':'https://example.com/story','date':'2099-01-01','source':'来源'}]},'projects':{'updated_at':'2026-12-02 09:00','projects':[]}}
   path=root/'input.json';path.write_text(json.dumps(bundle))
   result=subprocess.run([sys.executable,str(S/'scripts/write_brief.py'),'--data-dir',str(data),'--input',str(path)],capture_output=True,text=True)
   self.assertNotEqual(result.returncode,0)
   self.assertEqual((data/'editorial.json').read_text(),'original')
 def test_runtime_imports_without_optional_quote_dependencies(self):
  app=S/'assets/server'
  code='import sys;sys.path.insert(0,sys.argv[1]);import board,invest_customer_ui,clock_calendar;print("ok")'
  result=subprocess.run([sys.executable,'-c',code,str(app)],capture_output=True,text=True)
  self.assertEqual(result.returncode,0,result.stderr)
 def test_public_device_template_has_no_developer_server(self):
  page=(S/'assets/server/device/index.html').read_text()
  self.assertIn('http://192.168.0.2:8765/not-configured/',page)
if __name__=='__main__':unittest.main()
