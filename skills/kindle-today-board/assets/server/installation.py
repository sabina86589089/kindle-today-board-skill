"""Guided package builder for the single device/firmware combination tested here."""
import hashlib,io,ipaddress,json,re,zipfile
from html import escape
from urllib.parse import urlsplit
import devices
VERSION='kindle-native-20261113.1'
def check(form):
    if form.get('model')!='KT2-C6' or form.get('firmware','').strip()!='5.12.2.2':raise ValueError('这组型号和固件尚未验证，不能生成安装包。请勿为安装本产品盲目升级或降级。')
    if form.get('jailbreak')!='yes' or form.get('launcher')!='yes':raise ValueError('需要先具备越狱环境及可从书库运行 .sh 文件的启动器。本向导不执行越狱。')
def origin(value):
    value=value.strip().rstrip('/');p=urlsplit(value)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.path or p.query or p.fragment:raise ValueError('请填写服务地址，例如 http://192.168.1.9:8765，不带路径或访问码')
    try:
        address=ipaddress.ip_address(p.hostname)
        if address.is_loopback or address.is_unspecified:raise ValueError('Kindle不能使用本机回环地址，请填写局域网地址')
        local=address.is_private
    except ValueError as error:
        if p.hostname in ('localhost','127.0.0.1','::1','0.0.0.0') or '回环' in str(error):raise ValueError('请使用 Kindle 能访问的服务地址')
        local=p.hostname.endswith('.local')
    if p.scheme=='http' and not local:raise ValueError('HTTP仅用于受信任局域网；公网服务需要HTTPS及兼容性验证')
    if not re.fullmatch(r'[A-Za-z0-9.:[\]-]+',p.netloc):raise ValueError('服务地址格式无效')
    try:p.port
    except ValueError:raise ValueError('端口无效')
    return value

def build(code_root,server_url,token):
    server_url=origin(server_url)
    if not re.fullmatch(r'[A-Za-z0-9_-]{12,128}',token):raise ValueError('设备凭据无效')
    base=server_url+'/'+token+'/'
    source=code_root/('installer-assets' if (code_root/'installer-assets').is_dir() else 'device')
    names=['install-board.sh','launch.sh','awake-guard.sh','awake.js','statusbar.js','update-ui.sh']
    files={name:(source/name).read_bytes() for name in names}
    html=(source/'index.html').read_text()
    html=re.sub(r"var base='[^']*';",'var base='+json.dumps(base)+';',html,count=1)
    html=html.replace("health.gif?t=","health.gif?client="+VERSION+"&t=")
    files['index.html']=html.encode()
    xml=(source/'config.xml').read_text()
    xml=re.sub(r'<access origin="[^"]*"', '<access origin="'+escape(server_url,quote=True)+'"',xml,count=1)
    files['config.xml']=xml.encode()
    files['offline.html']='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{font:24px/1.6 sans-serif;padding:35px 25px}h1{font-size:32px}</style><h1>今日看板</h1><p>正在等待连接内容服务。</p><p>请确认 Kindle 已连接 Wi-Fi，且服务主机正在运行。</p><p>连接恢复后会自动进入看板，无需重新安装。</p></html>'''.encode()
    manifest=''.join(hashlib.md5(raw).hexdigest()+'  '+name+'\n' for name,raw in sorted(files.items()))
    files['checksums.md5']=manifest.encode()
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('LICENSE.txt',(code_root/'LICENSE.txt').read_bytes())
        for name,raw in files.items():z.writestr('kindleboard/'+name,raw)
        z.writestr('documents/安装今日看板.sh', '#!/bin/sh\nsh /mnt/us/kindleboard/install-board.sh || exit 1\nsh /mnt/us/kindleboard/launch.sh\n')
        z.writestr('安装说明.txt', '今日看板安装包 '+VERSION+'\n仅支持已验证的 KT2/C6 + 5.12.2.2，并且已能从书库运行 .sh 文件。\n此包已绑定当前个人空间，包含设备凭据，请勿公开分享。\n\n1. 解压，将 kindleboard 文件夹放到 Kindle 根目录，将 documents 内的安装今日看板.sh 放入 Kindle 的 documents 文件夹。不要多套一层目录。\n2. 安全弹出 Kindle 并拔线；在书库打开“安装今日看板”。\n3. 安装成功后自动进入看板，以后打开“今日看板”。\n4. 手机管理页查看设备是否连接；连接记录只证明客户端访问了服务，不代替屏幕目视验收。\n5. 如果入口不显示，先确认 .sh 启动器前置条件，不要反复点击下载。\n6. 如果失败，重新USB连接读取 kindleboard/setup.log。末尾应有 APP_REGISTERED 和 SETUP_EXIT=0。只有文件复制完成不代表安装成功。\n7. 若重新生成了另一台设备的包，可在管理页撤销之前不用的设备。\n\n服务地址：'+server_url+'\n设备端不需要 Codex 或树莓派；服务仍需常在线。\n现有设备已有同名 kindleboard 目录时先备份，不要无差别覆盖。\n')
    return output.getvalue()

def page(server_url,csrf):
    return devices.STYLE+'''<a href="manage">← 场景设置</a><h1>给另一台 Kindle 安装</h1><p>先核对设备，再生成专属安装包。此向导不会更换 Kindle 原系统。</p><form method="post" action="install/action">'''+devices.field('csrf',csrf)+'''<section><h2>1. 核对设备信息</h2><p>在 Kindle 的设置 → 设备选项 → 设备信息中查看。</p><label>型号<select name="model"><option value="">请选择</option><option value="KT2-C6">Kindle 第七代基础款 · KT2 / C6</option><option value="other">其他型号 / 不确定</option></select></label><label>固件版本<input name="firmware" placeholder="例如：5.12.2.2" required></label><p class="muted">当前仅这组设备有实机基础。其他组合不会生成安装包。新的打包流程仍需第二台设备验收。</p></section><section><h2>2. 确认运行环境</h2><label><input style="display:inline;width:auto" type="checkbox" name="jailbreak" value="yes"> 已完成越狱</label><label><input style="display:inline;width:auto" type="checkbox" name="launcher" value="yes"> 已安装并验证书库 .sh 启动器</label><p class="muted">如果不清楚这两项，请先停止安装。本向导不会让你反复尝试不匹配的包。</p></section><section><h2>3. 绑定并生成安装包</h2><label>给新设备起个名字<input name="name" maxlength="24" placeholder="例如：孩子书桌" required></label><label>Kindle 可访问的服务地址<input name="server_url" value="'''+escape(server_url,quote=True)+'''" required></label><p class="muted">本地使用请填写 Mac 的局域网 IP 和端口，不带管理访问码。设备与服务需要网络互通。</p><button>核对并下载专属安装包</button><p>安装包包含设备访问凭据，请只交给这台设备的使用者。</p></section></form><section><h2>4. 复制、启动、检查</h2><p><a href="installer/mac.zip">下载 Mac 安装助手（macOS 12及以上）</a></p><p>解压并打开助手，选择专属设备ZIP和 Kindle 磁盘。助手会先备份再复制，并回读校验；也可按下方步骤手工复制。</p><p class="muted">当前是本地测试版，尚未完成苹果开发者签名和公证。Windows 暂用手动复制流程。</p><ol><li>解压安装包，按包内说明复制两个文件夹中的内容。</li><li>安全弹出并拔线，在 Kindle 书库打开“安装今日看板”。</li><li>成功后自动打开看板，再到设备管理查看连接记录。</li></ol><p><a href="install/check">读取日志，检查安装结果 →</a></p><a href="devices">查看设备连接情况 →</a><p class="muted">下载成功与复制成功，都不等于设备已安装成功。</p></section><section><h2>5. 设置客户自己的内容</h2><p>安装成功后，在手机或电脑的管理端选择<a href="location">天气城市</a>、<a href="manage">顶部场景和内容模块</a>。没有接入的数据会显示待配置状态，不会自动变成客户的真实日程或项目。</p></section></html>'''

def inspect_log(text):
    lines=text.splitlines()
    starts=[i for i,line in enumerate(lines) if line.strip()=='BEGIN_SETUP']
    if not starts:return {'state':'unknown','title':'没有识别到完整安装记录','next':'请选择 Kindle 根目录 kindleboard 文件夹中的 setup.log。不要选择 launch.log 或截图。'}
    attempt='\n'.join(lines[starts[-1]:])
    exits=re.findall(r'^SETUP_EXIT=(\d+)\s*$',attempt,re.M)
    if not exits:return {'state':'incomplete','title':'最近一次安装还没有结束记录','next':'不要把旧的成功记录当成本次成功。如果设备仍在安装，请等待；结束后重新连接 USB，再读取 setup.log。'}
    if exits[-1]=='0' and re.search(r'^APP_REGISTERED\s*$',attempt,re.M):
        return {'state':'installed','title':'安装脚本已成功完成','next':'安全弹出并拔线，打开“今日看板”。再确认屏幕内容正常、设备管理出现最近连接，并放置超过原锁屏时间检查持续显示。'}
    if exits[-1]=='0':return {'state':'unknown','title':'日志缺少应用注册确认','next':'虽然退出码为零，但缺少 APP_REGISTERED，暂不能认定已安装。请重新读取完整 setup.log，确认使用的是本产品安装入口。'}
    if 'FAILED' in attempt or 'No such file' in attempt:
        advice='安装文件缺失或校验失败。重新解压专属包，确认 kindleboard 在 Kindle 根目录，没有多套一层文件夹，再重新复制完整包。'
    elif 'Permission denied' in attempt or 'Read-only file system' in attempt:
        advice='检查第三方程序运行权限和书库 .sh 启动器；本向导不会自动获取 root。请勿通过反复下载尝试修复权限问题。'
    else:advice='安装脚本执行失败。先核对型号、固件、第三方运行环境和文件路径；保留 setup.log 以便定位，不要恢复出厂设置。'
    return {'state':'failed','title':'最近一次安装未成功','next':advice}

def report_page(csrf,result=None):
    html=devices.STYLE+'<a href="../install">← 安装向导</a><h1>检查 Kindle 安装结果</h1><p>USB 连接 Kindle，在根目录 kindleboard 文件夹中找到 setup.log。</p>'
    if result:html+='<section role="status"><h2>'+escape(result['title'])+'</h2><p>'+escape(result['next'])+'</p><p class="muted">只检查最近一次安装，文件复制完成或过去的成功记录不代表本次成功。</p></section>'
    html+='<section><h2>选择安装日志</h2><input id="logfile" type="file" accept=".log,.txt,text/plain"><p id="file-status" class="muted">也可把日志内容粘贴到下方。日志仅用于本次分析，不保存。</p><form method="post" action="check">'+devices.field('csrf',csrf)+'<label>日志内容<textarea id="logtext" name="log" maxlength="50000" required style="width:100%;height:180px;font:14px monospace"></textarea></label><button>检查最近一次安装</button></form></section>'
    html+='''<script>document.getElementById('logfile').onchange=function(){var file=this.files[0],status=document.getElementById('file-status');if(!file)return;if(file.size>1048576){status.textContent='日志超过1MB，请复制最近一次BEGIN_SETUP到SETUP_EXIT之间的内容。';return;}var reader=new FileReader();reader.onload=function(){var text=String(reader.result),start=text.lastIndexOf('BEGIN_SETUP');if(start>=0)text=text.slice(start);if(text.length>50000){status.textContent='单次日志过长，请保留原文件并联系维护者检查。';return;}document.getElementById('logtext').value=text;status.textContent='已读取日志，请点击检查。';};reader.onerror=function(){status.textContent='读取失败，请重新选择或粘贴日志。';};reader.readAsText(file);};</script></html>'''
    return html
