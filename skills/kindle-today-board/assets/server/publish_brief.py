"""Validate a brief, publish it atomically per file, then verify the running feed."""
import argparse
import json
import shutil
import os
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DEFAULT_RUNTIME = Path.home() / 'Library/Application Support/KindleBoard'

def validate(editorial, projects):
    datetime.strptime(editorial['date'], '%Y-%m-%d')
    for key in ('focus_title', 'priority', 'priority_reason', 'priority_evidence', 'updated_at'):
        if not isinstance(editorial.get(key), str) or not editorial[key].strip():
            raise ValueError('缺少有效字段：' + key)
    for key in ('topics', 'news'):
        if not isinstance(editorial.get(key), list): raise ValueError(key + ' 必须为列表')
    if not isinstance(projects.get('projects'), list): raise ValueError('项目必须为列表')
    return editorial, projects

def publish(source=ROOT, runtime=DEFAULT_RUNTIME):
    names = ('editorial.json', 'projects.json')
    payloads = [(source/name).read_bytes() for name in names]
    data = validate(*(json.loads(raw) for raw in payloads))
    runtime.mkdir(parents=True, exist_ok=True)
    for name, raw in zip(names, payloads):
        dest = runtime/name
        if dest.exists(): shutil.copy2(dest, runtime/(name+'.previous'))
        temporary = runtime/(name+'.new')
        temporary.write_bytes(raw)
        temporary.replace(dest)
        if dest.read_bytes() != raw: raise IOError('发布回读不一致：'+name)
    return data[0]['date']

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime', type=Path, default=DEFAULT_RUNTIME)
    parser.add_argument('--verify-url', help='看板完整地址（包括访问码），用于实际HTTP回读')
    args = parser.parse_args()
    edition = publish(runtime=args.runtime)
    print('文件已同步，简报日期：'+edition)
    if args.verify_url:
        with urlopen(args.verify_url.rstrip('/')+'/feed-status.json', timeout=10) as r:
            status=json.load(r)
        if status['editorial_date'] != edition: raise RuntimeError('服务仍返回旧简报')
        print('HTTP回读通过：'+status['state'])
