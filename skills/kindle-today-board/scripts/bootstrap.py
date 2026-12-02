#!/usr/bin/env python3
"""Create an isolated, empty personal board; never replace an existing workspace."""
import argparse,json,os,secrets,shutil,subprocess,sys
from pathlib import Path

def bootstrap(destination):
    destination=Path(destination).expanduser().resolve()
    if destination.exists():
        raise ValueError('目标已存在；请选择新目录，避免覆盖已有数据。')
    source=Path(__file__).resolve().parents[1]/'assets/server'
    destination.mkdir(parents=True,mode=0o700)
    shutil.copytree(source,destination/'app')
    shutil.copy2(Path(__file__).resolve().parents[1]/'LICENSE.txt',destination/'LICENSE.txt')
    data=destination/'data';data.mkdir(mode=0o700)
    subprocess.run([sys.executable,str(destination/'app/init_data.py'),'--data-dir',str(data)],check=True,capture_output=True)
    path=data/'family.json';family=json.loads(path.read_text());family['scenes']=['work','clock','invest'];path.write_text(json.dumps(family,ensure_ascii=False,indent=2)+'\n')
    fd=os.open(str(data/'.access-code'),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w') as f:f.write(secrets.token_urlsafe(32)+'\n')
    (destination/'run.py').write_text('''import argparse,os,sys
from pathlib import Path
root=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=8765);args=parser.parse_args()
env=dict(os.environ,KINDLE_BOARD_DATA_DIR=str(root/'data'),KINDLE_BOARD_ACCESS_CODE=(root/'data/.access-code').read_text().strip())
os.execve(sys.executable,[sys.executable,str(root/'app/board.py'),'--host',args.host,'--port',str(args.port)],env)
''')
    print('已创建独立空白看板：'+str(destination))
    print('启动：'+sys.executable+' '+str(destination/'run.py'))
    return destination

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--destination',required=True,type=Path);args=parser.parse_args()
    try:bootstrap(args.destination)
    except ValueError as error:parser.exit(2,str(error)+'\n')
