"""Initialize a new user's data without copying the developer's personal files."""
import argparse
import json
from pathlib import Path

def initialize(root):
    root.mkdir(parents=True,exist_ok=True)
    defaults={
      'board.json':{'title':'今日看板','timezone':'Asia/Shanghai','refresh_seconds':60,'mood_seconds':300,'weather':{'city':'','latitude':None,'longitude':None},'days':{},'moods':[]},
      'family.json':{'scenes':['work','family','study','clock'],'tasks':[],'courses':[],'message':''},
      'projects.json':{'updated_at':'','projects':[]}}
    created=[]
    for name,data in defaults.items():
        try:
            with (root/name).open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2)
            created.append(name)
        except FileExistsError:pass
    (root/'moods').mkdir(exist_ok=True)
    return created

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--data-dir',required=True,type=Path)
    args=parser.parse_args()
    print('已初始化：'+(', '.join(initialize(args.data_dir)) or '保留所有已有配置'))
