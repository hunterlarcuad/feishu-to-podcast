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

### 1. 飞书 MCP 已配置

确保 `mcp__feishu-mcp` 服务已配置并可用。

### 2. NotebookLM 已认证

首次使用需要认证:
```bash
source ~/.claude/skills/anything-to-notebooklm/.venv/bin/activate
notebooklm login
notebooklm list  # 验证认证成功
```

### 3. 飞书自建应用权限

设置文档公开分享需要飞书自建应用的 App ID 和 App Secret，并开通 `drive:permission` 权限。凭证配置在环境变量 `FEISHU_APP_ID` 和 `FEISHU_APP_SECRET` 中。

## 路径定义

```
# 默认文件夹 Token（需要替换为你自己的）
key_folder = YOUR_FEISHU_FOLDER_TOKEN

# 输出目录（不存在则创建）
path_output = /data/notebooklm/{yyyy-mm-dd}

# 文件名（不带连字符）
file_name = 大模型动态{yyyymmdd}

# 各文件完整路径
file_md     = {path_output}/{file_name}.md       # Markdown 文档
file_audio  = {path_output}/{file_name}.m4a      # 音频文件
file_video  = {path_output}/{file_name}.mp4      # 视频文件
file_log    = {path_output}/{file_name}.log      # 处理日志
file_status = {path_output}/{file_name}.status   # 状态文件
file_pid    = {path_output}/{file_name}.pid      # 进程ID文件
```

---

## 一、获取最新飞书文档

### 1.1 获取文件夹文件列表

使用 feishu-mcp 工具获取文件列表:

```
mcp__feishu-mcp__get_feishu_folder_files(folderToken="YOUR_FEISHU_FOLDER_TOKEN")
```

返回按修改时间排序的文件列表，取最新的一篇文档。

**关键信息提取**:
- 文档标题: `大模型动态yyyy-mm-dd` 格式
- 文档链接: `url_doc`
- 文档ID: `document_id`

### 1.2 解析日期

```
标题格式: 大模型动态2026-03-08
解析得到: yyyy=2026, mm=03, dd=08
file_name = 大模型动态20260308
```

### 1.3 生成主标题和副标题

```
主标题(Title): 大模型动态yyyy-mm-dd
副标题(Subtitle): 基于文档内容，提取不超过20个字的概要
```

**示例**:
```
主标题: 大模型动态2026-03-08
副标题: Kimi收入暴增，Gemini攻克物理难题
```

### 1.4 分块读取文档内容

**重要**: 飞书文档可能很长，必须使用分块读取策略，避免上下文溢出。

```python
# 1. 获取文档结构（不读取内容）
blocks = mcp__feishu-mcp__get_feishu_document_blocks(documentId="xxx")

# 2. 分批读取文本内容
content_parts = []
for block in blocks:
    if block['block_type'] in [2, 3]:  # text, heading
        # 读取单个块的内容
        content_parts.append(block_content)

# 3. 合并内容
full_content = "\n\n".join(content_parts)
```

### 1.5 保存为 Markdown

将文档内容保存到:
```
{file_md} = /data/notebooklm/2026-03-08/大模型动态20260308.md
```

---

## 二、生成语音播客

使用 `anything-to-notebooklm` SKILL 生成音视频播客。

### 2.1 激活虚拟环境

```bash
source ~/.claude/skills/anything-to-notebooklm/.venv/bin/activate
```

### 2.2 创建笔记本并添加源

```bash
# 创建笔记本
notebooklm create "大模型动态{日期}"
# 返回 notebook_id

# 添加源文件
notebooklm source add {file_md} --wait
```

### 2.3 提交音频生成任务（异步）

```bash
# 日期字符串格式: 2026年3月8号
date_str="{yyyy}年{m}月{d}号"

notebooklm generate audio \
    "注意：
1、不要提昨天、今天这种相对时间，是{date_str}这一天的新闻
2、不要提新闻的来源
3、生成的音频时长不要超过10分钟" \
    --language zh_Hans \
    --length short \
    --json \
    --no-wait
# 返回 audio_id
```

### 2.4 提交视频生成任务（异步）

```bash
notebooklm generate video \
    "注意：
1、不要提昨天、今天这种相对时间，是{date_str}这一天的新闻
2、不要提新闻的来源
3、视频第一帧，由背景图、主标题、副标题组成，主标题:{Title}，副标题:{Subtitle}
4、生成的视频时长不要超过10分钟" \
    --language zh_Hans \
    --style classic \
    --json \
    --no-wait
# 返回 video_id
```

### 2.5 异步轮询

音视频生成时间较长，使用后台脚本异步轮询:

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
    --poll-interval 10 \
    --timeout 3600 \
    --download-timeout 3600 \
    --max-retries 5 \
    > /dev/null 2>&1 &
```

**轮询参数**:
- 轮询间隔: 10秒
- 总超时: 1小时
- 下载超时: 60分钟
- 重试次数: 最多5次

---

## 三、下载音视频文件

### 3.1 下载目录

```
/data/notebooklm/{yyyy-mm-dd}/
```

### 3.2 文件命名

```
音频: 大模型动态20260308.m4a
视频: 大模型动态20260308.mp4
```

### 3.3 下载命令

```bash
# 下载音频
notebooklm download audio --latest -n {notebook_id} {file_audio} --force

# 下载视频
notebooklm download video --latest -n {notebook_id} {file_video} --force
```

### 3.4 重试机制

- 下载失败后自动重试
- 最多重试5次
- 每次重试间隔5秒

---

## 四、设置文档权限

调用 `feishu-set-share` skill 设置文档公开分享:

```bash
source ~/.zshrc && python3 ~/.claude/skills/feishu-set-share/scripts/feishu_set_share.py \
    --document-url "{url_doc}" \
    --app-id "$FEISHU_APP_ID" \
    --app-secret "$FEISHU_APP_SECRET"
```

---

## 状态查询

### 查看生成状态

```bash
cat {file_status}
```

**状态文件格式**:
```json
{
  "audio": {
    "status": "completed",
    "path": "/data/notebooklm/2026-03-08/大模型动态20260308.m4a",
    "completed_at": "2026-03-08T20:35:00"
  },
  "video": {
    "status": "completed",
    "path": "/data/notebooklm/2026-03-08/大模型动态20260308.mp4",
    "completed_at": "2026-03-08T20:40:00"
  },
  "meta": {
    "notebook_id": "xxx",
    "started_at": "2026-03-08T20:30:00"
  }
}
```

### 查看处理日志

```bash
cat {file_log}
```

### 查看进程状态

```bash
ps -p $(cat {file_pid})
```

---

## 完整示例

**用户输入**:
```
把最新的飞书文档转成播客
```

**输出**:
```
✅ 播客生成任务已提交!

📄 文档: 大模型动态2026-03-08
🔗 链接: https://my.feishu.cn/docx/xxx
📝 副标题: Kimi收入暴增，Gemini攻克物理难题

📁 输出目录: /data/notebooklm/2026-03-08/
📄 Markdown: 大模型动态20260308.md
🎵 音频: 大模型动态20260308.m4a (生成中...)
🎬 视频: 大模型动态20260308.mp4 (生成中...)
📝 日志: 大模型动态20260308.log
📊 状态: 大模型动态20260308.status

💡 查看状态: cat /data/notebooklm/2026-03-08/大模型动态20260308.status

预计耗时: 音频 5-10分钟, 视频 10-20分钟
```

---

## 参数说明

| 参数 | 说明 | 默认值 |
|------|------|--------|
| folderToken | 飞书文件夹 Token | 需要配置 |
| path_output | 输出目录 | /data/notebooklm/{yyyy-mm-dd} |
| poll_interval | 轮询间隔(秒) | 10 |
| timeout | 生成超时(秒) | 3600 (1小时) |
| download_timeout | 下载超时(秒) | 3600 (60分钟) |
| max_retries | 下载重试次数 | 5 |

---

## 注意事项

1. **分块读取**: 飞书文档可能很长，必须使用分块读取策略
2. **标题格式**: 必须为"大模型动态yyyy-mm-dd"
3. **日期表述**: 不要说"昨天、今天"，而是具体日期（从文档标题提取）
4. **不提来源**: 播客中不提及新闻来源
5. **视频第一帧**: 包含背景图、主标题、副标题
6. **播客时长**: 控制在10分钟以内
7. **后台处理**: 不阻塞主会话，避免上下文溢出
8. **并行下载**: 音视频独立处理，谁先完成谁先下载

---
**版本**: v4.1.0
**更新说明**:
- v4.1.0: 按照用户需求重新整理文档结构，明确四个步骤
- v4.0.0: 增加分块读取策略说明；完善视频提示词；统一命令格式
- v3.0.0: 重构工作流程；状态文件改为独立文件；轮询间隔10秒
