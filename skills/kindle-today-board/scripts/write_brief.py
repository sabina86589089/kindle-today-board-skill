#!/usr/bin/env python3
"""Validate a researched brief and write it only to the selected personal workspace."""
import argparse,json,os,shutil,sys,tempfile
from datetime import date,datetime
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'assets/server'))
import feeds

def write(data_dir,payload):
    data_dir=Path(data_dir).expanduser().resolve()
    if not (data_dir/'board.json').is_file():raise ValueError('请选择已经初始化的 data 目录。')
    today=date.today().isoformat()
    bundle=feeds.validate(payload,today)
    news=bundle['editorial']['news']
    if len(news)>10:raise ValueError('每天最多十条；请先筛选。')
    urls=set()
    for item in news:
        published=date.fromisoformat(item['date'])
        if published>date.fromisoformat(today):raise ValueError('新闻日期不能是未来日期。')
        url=urlsplit(item['url'])
        if url.scheme not in ('https','http') or not url.hostname or url.username or url.password:raise ValueError('请提供无凭据的新闻原文链接。')
        if item['url'] in urls:raise ValueError('新闻原文链接重复。')
        urls.add(item['url'])
    # Validate everything before touching files; each replacement is atomic.
    for name,key in [('projects.json','projects'),('editorial.json','editorial')]:
        target=data_dir/name
        if target.exists():shutil.copy2(target,target.with_suffix('.json.previous'))
        fd,temp=tempfile.mkstemp(prefix='brief-',dir=data_dir)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(bundle[key],f,ensure_ascii=False,indent=2);f.write('\n')
            os.replace(temp,target)
        finally:
            if os.path.exists(temp):os.unlink(temp)
    print('已更新：'+bundle['editorial']['date']+'，新闻 '+str(len(news))+' 条。')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--data-dir',type=Path,required=True);parser.add_argument('--input',type=Path,required=True);args=parser.parse_args()
    try:write(args.data_dir,json.loads(args.input.read_text(encoding='utf-8')))
    except (ValueError,KeyError,TypeError) as error:parser.exit(2,'未更新：'+str(error)+'\n')
