---
name: feishu-to-podcast
description: 将飞书文档自动转换为播客。从指定飞书文件夹获取最新文档，调用 NotebookLM 生成音频和视频播客，下载到指定目录，并设置文档公开分享。触发场景：用户说"把最新的飞书文档转成播客"、"生成今天的播客"、"飞书文档生成播客"、"从飞书获取最新文档做播客"等。
user-invocable: true
---

# 飞书文档 → 播客自动生成器

从飞书文件夹获取最新文档，自动生成音频和视频播客，并设置文档公开分享。

## 触发方式

- `/feishu-to-podcast`
- `/feishu-to-podcast [飞书文件夹链接/Token]`
- "把最新的飞书文档转成播客"
- "生成今天的播客"
- "从飞书获取最新文档做播客"

## 前置条件

1. **飞书 MCP** - `mcp__feishu-mcp` 服务已配置
2. **NotebookLM 认证** - 首次使用需运行 `notebooklm login`
3. **飞书应用权限** - 需要 `drive:permission` 权限，凭证配置在环境变量

---

## 参数定义

| 变量名 | 说明 | 默认值 |
|--------|------|--------|
| `key_folder` | 飞书文件夹ID | 需要配置你自己的 |
| `path_output` | 输出目录 | `/data/notebooklm/{yyyy-mm-dd}` |
| `file_name` | 文件名前缀 | `大模型动态{yyyymmdd}` |
| `file_md` | Markdown文件 | `{path_output}/{file_name}.md` |
| `file_audio` | 音频文件 | `{path_output}/{file_name}.m4a` |
| `file_video` | 视频文件 | `{path_output}/{file_name}.mp4` |
| `file_log` | 日志文件 | `{path_output}/{file_name}.log` |
| `file_status` | 状态文件 | `{path_output}/{file_name}.status` |

---

## 步骤一：获取飞书文档

### 1.1 获取最新文档

```
mcp__feishu-mcp__get_feishu_folder_files(folderToken="{key_folder}")
```

返回文件列表，取最新一篇。提取：
- `title` - 文档标题（格式：大模型动态yyyy-mm-dd）
- `url_doc` - 文档链接
- `document_id` - 文档ID

### 1.2 解析日期

从标题解析：`大模型动态2026-03-08` → `yyyy=2026, mm=03, dd=08`

### 1.3 生成标题

```
主标题(Title): 大模型动态yyyy-mm-dd
副标题(Subtitle): 从文档内容提取，不超过20字
```

### 1.4 解析并保存

**关键**：飞书返回的是双重嵌套 JSON，内容会保存到临时文件。

```bash
# 使用专用脚本解析飞书文档 JSON
python3 ~/.claude/skills/feishu-to-podcast/scripts/parse_feishu_doc.py \
    <临时文件路径> \
    {file_md}

# 输出包含 title, subtitle, line_count 等信息
```

脚本自动处理：
- 解析双重嵌套 JSON 结构
- 提取文本并转换为 Markdown
- 移除正文中的 URL
- 提取副标题

---

## 步骤二：生成播客

### 2.1 创建笔记本

```bash
source ~/.claude/skills/anything-to-notebooklm/.venv/bin/activate

# 创建笔记本
notebooklm create "{Title}" --json
# 返回 notebook_id

# 添加源文件
notebooklm source add {file_md} -n {notebook_id} --json
```

### 2.2 提交音频任务

**先提交音频，再提交视频。不要重复提交！**

```bash
date_str="{yyyy}年{m}月{d}号"  # 例：2026年3月8号

notebooklm generate audio \
    "注意：
1、不要提昨天、今天这种相对时间，是{date_str}这一天的新闻
2、不要提新闻的来源
3、生成的音频时长不要超过10分钟" \
    --language zh_Hans \
    --length short \
    -n {notebook_id} \
    --json \
    --no-wait
# 返回 audio_id
```

### 2.3 提交视频任务

```bash
notebooklm generate video \
    "注意：
1、不要提昨天、今天这种相对时间，是{date_str}这一天的新闻
2、不要提新闻的来源
3、视频第一帧，由背景图、主标题、副标题组成，主标题:{Title}，副标题:{Subtitle}
4、生成的视频时长不要超过10分钟" \
    --language zh_Hans \
    --style classic \
    -n {notebook_id} \
    --json \
    --no-wait
# 返回 video_id
```

### 2.4 启动后台轮询
```bash
nohup python3 ~/.claude/skills/feishu-to-podcast/scripts/poll_podcast.py \
    --notebook-id {notebook_id} \
    --audio-id {audio_id} \
    --video-id {video_id} \
    --output-dir {path_output} \
    --audio-name {file_name}.m4a \
    --video-name {file_name}.mp4 \
    --status-file {file_status} \
    --log-file {file_log} \
    --pid-file {file_pid} \
    --poll-interval 60 \
    --timeout 3600 \
    --download-timeout 3600 \
    --max-retries 5 \
    > /dev/null 2>&1 &
```

**钉钉通知（可选）**：
- 在 `config.yaml` 中配置 `dingtalk.webhook` 启用任务完成通知
- 配置格式：
  ```yaml
  dingtalk:
    webhook: "https://oapi.dingtalk.com/robot/send?access_token=YOUR_TOKEN"
  ```
- 如果未配置 webhook，则不发送通知

---

## 步骤三：下载文件

轮询脚本自动处理，文件保存到：
- 音频：`{file_audio}`
- 视频：`{file_video}`

失败自动重试，最多5次。

---

## 步骤四：设置文档权限

```bash
source ~/.zshrc && python3 ~/.claude/skills/feishu-set-share/scripts/feishu_set_share.py \
    --document-url "{url_doc}" \
    --app-id "$FEISHU_APP_ID" \
    --app-secret "$FEISHU_APP_SECRET"
```

---

## 状态查询

```bash
# 查看状态
cat {file_status}

# 查看日志
cat {file_log}

# 查看进程
ps -p $(cat {file_pid})
```

---

## NotebookLM 管理

### 列出所有笔记本

```bash
source ~/.claude/skills/anything-to-notebooklm/.venv/bin/activate
notebooklm list --json
```

### 删除笔记本

```bash
source ~/.claude/skills/anything-to-notebooklm/.venv/bin/activate

# 删除指定笔记本（-y 跳过确认）
notebooklm delete -n {notebook_id} -y

# 支持部分 ID 匹配
notebooklm delete -n abc123 -y  # 匹配 abc123...
```

**注意**：删除命令格式为 `notebooklm delete -n <id> -y`，不是 `notebooklm delete <id>`

---

## 输出示例

```
✅ 播客生成任务已提交!

📄 文档: 大模型动态2026-03-08
🔗 链接: https://my.feishu.cn/docx/xxx
📝 副标题: Kimi收入暴增，Gemini攻克物理难题

📁 输出目录: /data/notebooklm/2026-03-08/
🎵 音频: 大模型动态20260308.m4a (生成中...)
🎬 视频: 大模型动态20260308.mp4 (生成中...)

💡 查看状态: cat /data/notebooklm/2026-03-08/大模型动态20260308.status

预计耗时: 音频 5-10分钟, 视频 10-20分钟
```

---

## 注意事项

1. **双重嵌套JSON** - 飞书文档返回格式特殊，需正确解析
2. **移除URL** - 保存Markdown前移除正文中的链接
3. **不重复提交** - 音视频任务各提交一次即可
4. **日期表述** - 播客中用具体日期，不说"昨天今天"
5. **轮询间隔** - 60秒，避免频繁请求
6. **虚拟环境** - `poll_podcast.py` 需在开头设置虚拟环境 PATH，否则后台进程找不到 `notebooklm` 命令

---
**版本**: v5.0.5
**更新说明**:
- v5.0.5: 新增 NotebookLM 管理命令（列出、删除笔记本），明确 delete 命令参数格式
- v5.0.4: 钉钉 webhook 改为从 `config.yaml` 配置文件读取，未配置则不发通知
- v5.0.3: 新增钉钉通知功能（可选）；添加 `--dingtalk-webhook` 参数
- v5.0.2: 新增 `parse_feishu_doc.py` 脚本固化飞书文档解析流程
- v5.0.1: 修复 `poll_podcast.py` 后台进程找不到 notebooklm 的问题；修复 `wait_for_artifact` 调用缺少参数问题
- v5.0.0: 简化文档结构；增加移除URL步骤；轮询间隔改为60秒；强调不重复提交任务
- v4.1.0: 明确四个步骤；增加分块读取策略
