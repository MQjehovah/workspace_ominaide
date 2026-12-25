"""Ready-to-use automation templates.

Templates are plain data so the web UI can preview them and the API can create
a routine with the user's bot in one call.
"""

ROUTINE_TEMPLATES: list[dict] = [
    {
        "key": "memory_sleep",
        "name": "记忆空闲整理",
        "description": "每 30 分钟检查一次；用户空闲时整理长期记忆、刷新核心记忆块，并生成主动提案。",
        "trigger_type": "cron",
        "cron_expr": "*/30 * * * *",
        "spec": {
            "version": 1,
            "name": "记忆空闲整理",
            "description": "空闲时整理记忆块、长期记忆与主动提案",
            "enabled": True,
            "trigger": {"type": "schedule", "cron": "*/30 * * * *"},
            "match": "all",
            "conditions": [],
            "actions": [
                {
                    "type": "memory_sleep",
                    "params": {
                        "only_when_idle": True,
                        "idle_minutes": 15,
                        "min_interval_minutes": 120,
                    },
                }
            ],
        },
    },
    {
        "key": "daily_memory",
        "name": "每日记忆整理",
        "description": "每天凌晨回顾聊天、邮件、钉钉和活动，形成长期记忆；高置信度自动通过。",
        "trigger_type": "cron",
        "cron_expr": "0 2 * * *",
        "prompt": (
            "你是记忆整理助手，按步骤执行：\n"
            "1. 调用 `list_recent_chats`，参数 hours=24、limit=100，读取全部会话。\n"
            "2. 调用 `list_activities`，参数 days=1、limit=100，读取当天事件"
            "（邮件、钉钉、文件、笔记、日程、待办）。\n"
            "3. 事件只带标题和预览；需要邮件正文时，用事件详情里的 message_id 调用 `mail_read`，"
            "最多读取 20 封，不要把所有邮件都读完。\n"
            "4. 只提取稳定的、跨会话仍然成立的信息：事实、偏好、承诺/截止、重要关系、项目、"
            "未闭环、决定、日期、教训、重复主题。不要提取一次性操作、闲聊或模型猜测。"
            "每条 content 必须自含，不要用代词，最多 8 条。\n"
            "5. kind 只能是 fact/preference/commitment/relationship/project/open_loop/decision/date/lesson/recurring_topic。\n"
            "6. 每条尽量给出 data 对象：person、project、topic、due_at（ISO 时间）、state（open/resolved）、"
            "quote（对话原文，最多 200 字）、session_id、message_ids。不知道的字段不要编。\n"
            "7. 为每条给出 confidence（0-100）：用户明确陈述或承诺给 85-100，推测或弱信号给 50-84。\n"
            "8. 最后调用 `propose_memory` 提交，source_type 用 activity。\n"
            "工具名必须精确，不要拼接或臆造工具名。"
            "这是后台整理任务，不要发通知，不要修改任何原始数据。"
        ),
    },
    {
        "key": "morning_brief",
        "name": "晨间简报",
        "description": "每天汇总天气、日程、待办、通知和未读资讯，生成口语化晨报。",
        "trigger_type": "cron",
        "cron_expr": "30 7 * * *",
        "prompt": (
            "生成今天的晨间简报。先获取天气、今日日程、未完成待办、未读通知和新订阅文章，"
            "再用 3-6 句中文口语化播报：问候、天气/穿衣建议、今日日程、最重要的 1-2 个待办，"
            "最后提醒今天最先要做的事。不要 Markdown，不要编造数据。"
            "完成后调用 send_notification，把简报作为通知发给我。"
        ),
    },
    {
        "key": "event_scan",
        "name": "重要事件扫描",
        "description": "每 15 分钟检查新邮件/日程/待办，只在确实紧急时提醒。",
        "trigger_type": "cron",
        "cron_expr": "*/15 * * * *",
        "prompt": (
            "检查最近 15 分钟内的新邮件、日程、待办和通知。"
            "只有当事项确实紧急、需要我立刻处理时，调用 send_notification 发一条简短提醒；"
            "历史事件、普通操作和常规订阅不要提醒。没有紧急事项时不要调用任何工具。"
        ),
    },
    {
        "key": "profile_refresh",
        "name": "画像更新",
        "description": "每天根据最近 24 小时的活动与会话更新 AI 对我的理解。",
        "trigger_type": "cron",
        "cron_expr": "0 3 * * *",
        "prompt": (
            "回顾我最近 24 小时的邮件、日程、待办、笔记和对话，"
            "更新你对我工作习惯、关注领域和近期项目的理解。"
            "只记录有证据支撑的内容，不要编造。"
        ),
    },
    {
        "key": "daily_review",
        "name": "每日回顾",
        "description": "每天结束前复盘当天的活动与会话，提炼完成事项和明日建议。",
        "trigger_type": "cron",
        "cron_expr": "0 22 * * *",
        "spec": {
            "version": 1,
            "name": "每日回顾",
            "enabled": True,
            "trigger": {"type": "schedule", "cron": "0 22 * * *"},
            "match": "all",
            "conditions": [],
            "actions": [
                {
                    "type": "skill",
                    "params": {"skill_key": "daily-review", "input": {}},
                }
            ],
        },
    },
    {
        "key": "weekly_review",
        "name": "每周复盘",
        "description": "每周五汇总本周成果、未完成事项和下周重点。",
        "trigger_type": "cron",
        "cron_expr": "0 18 * * 5",
        "spec": {
            "version": 1,
            "name": "每周复盘",
            "enabled": True,
            "trigger": {"type": "schedule", "cron": "0 18 * * 5"},
            "match": "all",
            "conditions": [],
            "actions": [
                {
                    "type": "skill",
                    "params": {"skill_key": "weekly-review", "input": {}},
                }
            ],
        },
    },
    {
        "key": "sources_digest",
        "name": "资讯摘要",
        "description": "每天阅读未读订阅，挑出值得关注的几条并说明原因。",
        "trigger_type": "cron",
        "cron_expr": "0 8 * * *",
        "prompt": (
            "汇总最近 24 小时的未读资讯：先给一句总览，再挑 2-4 条最重要的说明为什么值得看。"
            "不要 Markdown 列表，不要编造。完成后调用 send_notification 发给我。"
        ),
    },
    {
        "key": "run_summary",
        "name": "运行摘要",
        "description": "每次 Bot 运行结束后，把结论和未完成事项写入长期记忆。",
        "trigger_type": "event",
        "event_type": "bot.run.finished",
        "prompt": (
            "下面是一次刚结束的 Bot 运行，包含输入和输出。"
            "请把结论、用户偏好、未完成事项和关键事实压缩成一条不超过 200 字的长期记忆，"
            "并调用 save_memory 工具保存。不要编造，不要复述过程。"
            "这是后台整理任务，不要调用 send_notification。"
        ),
    },
    {
        "key": "mail_triage",
        "name": "重要邮件处理",
        "description": "收到邮件时分析摘要、重要度和后续动作，只有重要时才提醒。",
        "trigger_type": "event",
        "event_type": "mail.received",
        "prompt": (
            "下面是一封刚收到的邮件，主题、发件人和正文在事件详情里。请判断："
            "1) 用 2-3 句中文概括要点；"
            "2) 重要度（高/中/低）；"
            "3) 是否需要我后续动作（回复/建待办/安排日程/忽略）。"
            "只有重要度高、或确实需要我处理时，调用 send_notification 工具发一条提醒，"
            "标题用「📬 邮件：主题」，正文包含摘要和建议动作。"
            "不重要且没有可记忆内容时不要调用任何工具，直接结束。"
            "不要修改邮件本身，不要编造。"
        ),
    },
    {
        "key": "file_summary",
        "name": "文件自动摘要",
        "description": "上传文件后读取正文，生成摘要、关键词和建议归档位置。",
        "trigger_type": "event",
        "event_type": "file.uploaded",
        "prompt": (
            "刚刚上传了一个新文件。读取它的正文，生成 2-3 句摘要、3-5 个关键词，"
            "并建议一个合适的文件夹或标签。然后调用 send_notification 把摘要发给我。"
            "用中文，不要编造文件内容。"
        ),
    },
    {
        "key": "meeting_prep",
        "name": "会议准备",
        "description": "工作日早上为今天的第一个会议准备相关文件与要点。",
        "trigger_type": "cron",
        "cron_expr": "30 8 * * 1-5",
        "prompt": (
            "查看今天的第一个会议，找出与会议主题相关的笔记、文件和邮件，"
            "整理 3-5 条会前要点和可能需要确认的问题。用中文，"
            "完成后调用 send_notification 发给我。"
        ),
    },
    {
        "key": "evening_cleanup",
        "name": "晚间收尾",
        "description": "每天傍晚整理未读通知、临期待办和明天的日程。",
        "trigger_type": "cron",
        "cron_expr": "30 18 * * *",
        "prompt": (
            "帮我做今天收尾：列出仍未读的重要通知、明天到期或已逾期的待办、明天的日程，"
            "并建议今晚先处理哪一件。用中文，简洁。完成后调用 send_notification 发给我。"
        ),
    },
]


def list_templates() -> list[dict]:
    return [dict(t) for t in ROUTINE_TEMPLATES]


def get_template(key: str) -> dict | None:
    for t in ROUTINE_TEMPLATES:
        if t["key"] == key:
            return dict(t)
    return None
