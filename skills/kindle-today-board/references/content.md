# 内容格式

输入为 `{"editorial": {...}, "projects": {...}}`。下面是结构示例，示例任务不是事实或新闻：

```json
{
  "editorial": {
    "date": "2026-12-02",
    "updated_at": "2026-12-02 08:00",
    "focus_title": "完成今天的首要任务",
    "priority": "把已确认的任务整理成可执行步骤",
    "priority_reason": "用户明确了截止时间",
    "priority_evidence": "以用户本次提供的任务为准",
    "topics": [],
    "news": [],
    "daily_quote": "先做好眼前的一步。"
  },
  "projects": {"updated_at": "2026-12-02 08:00", "projects": []}
}
```

实际使用时填本次整理的日期和证据，不能把示例日期当成最新内容。新闻条目字段：`title / summary / url / date / source`；`detail` 可放段落正文。date 是消息原始发布日期，url 是可验证原文。最多十条，无可信新闻时可以为空。选题字段：`platform / title / angle`，可补 action、status。项目字段：`name / progress / next`，可补 blocker、state、evidence_at；未验收的工作不能写已完成。

脚本会先校验整份输入，再逐文件原子替换，并保留上一版文件。两个文件的替换不是跨文件事务，不要同时运行多个写入任务。更新后重新打开看板，检查日期、条数与旧内容提示。

需要自动更新时，由用户授权配置定时任务，再指定真实资料来源；不要把内容服务的轮询频率当成模型生成频率。此仓库不带现成的新闻账号、订阅凭据或作者的生产任务。
