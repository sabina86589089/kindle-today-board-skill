# Kindle 今日看板 Skill

> **个人自用；禁止未经授权转售及付费对外交付。** 商业使用须书面授权，详见 [LICENSE.txt](LICENSE.txt)。

让闲置 Kindle 成为桌面上的个人看板：今日重点、项目进度、日程、时钟月历，以及按需整理的行业资讯。

这是可供 AI 助手使用的 Skill，附带独立 Python 看板和设备包生成器。Skill 在电脑端运行，Kindle 显示网页；不需要把模型装进 Kindle。

## 能做什么

- 整理用户提供的任务、项目和资料，生成可阅读的工作看板。
- 显示时间、天气与带农历的月历，支持日历横竖版。
- 显示经过核对的行业新闻列表和详情；新闻需要真实输入或另行配置的数据来源。
- 可选投资页面，复用持仓、现金与资产计算组件；行情需配置用户自己的接口凭据。
- 在顶部切换场景，为符合条件的七代 KT2 生成专属设备安装包。

下面是使用空白演示数据渲染的浏览器预览，并非 Kindle 实拍：

![带农历的月历预览](docs/images/calendar-browser-preview.png)

![投资空态预览](docs/images/investment-browser-preview.png)

## 使用 Skill

把 `skills/kindle-today-board/` 安装到所用 AI 助手支持的 Skill 目录。例如 Codex 的用户目录是 `~/.codex/skills/`；不同工具的安装方式以其自身说明为准。

然后对助手说：

> 用 kindle-today-board 帮我搭建自己的今日看板，先在浏览器预览。我想展示今日重点、月历和行业资讯。

或者：

> 把我提供的这些任务与资料整理进看板，保留原始来源和日期。没有确认的进展不要写成完成。

## 不通过 AI 助手也可试运行

```sh
python3 skills/kindle-today-board/scripts/bootstrap.py --destination ./workspace
python3 workspace/run.py
```

首次创建的是空白空间，控制台会显示本机地址。默认不对局域网开放；需要 Kindle 访问时按 [部署说明](skills/kindle-today-board/references/setup.md) 配置。工作目录存放自己的数据与访问码，不要提交到 GitHub。

## Kindle 安装范围与状态

当前只有 **KT2 / C6 + 5.12.2.2** 的准备路线，需要已具备越狱和 SH 启动环境。尚未完成本仓库版本的完整真机验收，其他机型不承诺支持。请先用浏览器验证，再按 [设备安装说明](skills/kindle-today-board/references/device.md) 生成专属包。

安装包里含设备凭据。仓库中只有不含个人信息的模板，不提供通用下载后即用的私人包。普通 USB 复制完成后仍需在 Kindle 书库执行安装。

## 服务和费用边界

- 基础服务需要一台常在线的 Python 主机。默认是个人空间，不是多用户云平台。
- Skill 不包含作者的定时新闻服务，也不会自动读取他人的聊天。每天更新需要另行设置调度器、真实来源与可用模型额度。
- 天气、行情和 AI 调用遵守各自提供方的规则；可能涉及主机、接口与模型费用。未配置行情时显示待配置，不连接券商账户。
- 没有支付、托管账户或 Kindle 在线升级功能。不要把现有测试等同于全机型交付。

## 测试

```sh
python3 -m unittest discover -s tests
```

独立初始化、拒绝覆盖已有空间、私密访问码权限、模块加载、设备模板脱敏与非法简报拒绝均有检查。设备上实际显示、旧 WebKit 行为和安装退出仍须单独验收。

[Skill 指令](skills/kindle-today-board/SKILL.md) · [内容格式](skills/kindle-today-board/references/content.md) · [项目介绍文章](docs/公众号文章.md)

本项目源码公开，采用[个人自用许可与禁止转售声明](LICENSE.txt)，不是无限制开源。允许本人部署、自用、学习和修改；未经书面授权，禁止打包转售、收费分发、付费代部署和对外付费托管。个人自用包括整理本人的工作信息。第三方内容按原许可执行。

此限制是版权与使用许可约束，不是防破解技术锁。源码公开后，无法保证他人不能复制或移除本地检查。
