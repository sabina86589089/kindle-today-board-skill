"""Check blank defaults and credential separation without calling a provider."""
import subprocess,sys,unittest
from pathlib import Path
R=Path(__file__).resolve().parents[1]
S=R/'skills/kindle-today-board'

class OwnCredentialsTests(unittest.TestCase):
 def test_blank_and_two_independent_users_never_borrow_credentials(self):
  code=r'''
import os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
import invest_settings as settings,ashare,hkstock,invest_managed_quotes as managed
os.environ['OPENAI_API_KEY']='synthetic-test-only-not-a-real-key'
with tempfile.TemporaryDirectory() as folder:
 a=Path(folder)/'user-a';b=Path(folder)/'user-b';a.mkdir();b.mkdir()
 for root in (a,b):
  assert settings._credential(root,'a')==''
  assert settings._credential(root,'hk')==''
  assert managed.client_for(root,'a') is None
  assert managed.client_for(root,'hk') is None
  with patch.object(ashare,'urlopen',side_effect=AssertionError('unconfigured upstream request')):
   rows,warning=ashare.snapshot(root)
   assert rows==[] and warning
 settings.save_credentials(a,'a','SYNTHETIC-USER-A-ONLY')
 settings.save_credentials(a,'hk','tk_SYNTHETIC_USER_A_ONLY')
 assert settings._credential(b,'a')=='' and settings._credential(b,'hk')==''
 settings.save_credentials(b,'a','SYNTHETIC-USER-B-ONLY')
 settings.save_credentials(b,'hk','tk_SYNTHETIC_USER_B_ONLY')
 assert settings._credential(a,'a')=='SYNTHETIC-USER-A-ONLY'
 assert settings._credential(b,'a')=='SYNTHETIC-USER-B-ONLY'
 assert settings._credential(a,'hk')=='tk_SYNTHETIC_USER_A_ONLY'
 assert settings._credential(b,'hk')=='tk_SYNTHETIC_USER_B_ONLY'
 settings.clear_credentials(b,'a');settings.clear_credentials(b,'hk')
 assert settings._credential(b,'a')=='' and settings._credential(b,'hk')==''
 assert settings._credential(a,'a')=='SYNTHETIC-USER-A-ONLY'
 assert settings._credential(a,'hk')=='tk_SYNTHETIC_USER_A_ONLY'
'''
  result=subprocess.run([sys.executable,'-c',code,str(S/'assets/server')],capture_output=True,text=True)
  self.assertEqual(result.returncode,0,result.stderr)

 def test_distribution_contains_no_runtime_credential_files(self):
  forbidden={'ashare.json','tickflow-key.txt','stock-names.json','remote-feed.json','service.json','registry.sqlite3','market.sqlite3','.access-code'}
  files=[p for p in S.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
  self.assertFalse([str(p.relative_to(S)) for p in files if p.name in forbidden or p.name=='.env' or p.suffix in ('.pem','.key')])
