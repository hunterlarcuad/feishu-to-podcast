# Feishu to Podcast

将飞书文档自动转换为播客的 Claude Code Skill。

## 功能

- 从飞书文件夹获取最新文档
- 调用 NotebookLM 生成音频和视频播客
- 自动下载音视频文件到指定目录
- 设置文档公开分享权限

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

设置文档公开分享需要飞书自建应用的 App ID 和 App Secret，并开通 `drive:permission` 权限。凭证配置在环境变量中：
- `FEISHU_APP_ID`
- `FEISHU_APP_SECRET`

## 安装

将 SKILL.md 和 scripts 目录复制到 `~/.claude/skills/feishu-to-podcast/` 目录：

```bash
mkdir -p ~/.claude/skills/feishu-to-podcast/scripts
cp SKILL.md ~/.claude/skills/feishu-to-podcast/
cp scripts/poll_podcast.py ~/.claude/skills/feishu-to-podcast/scripts/
```

## 使用方法

在 Claude Code 中：

```
/feishu-to-podcast
```

或使用自然语言：

- "把最新的飞书文档转成播客"
- "生成今天的播客"
- "从飞书获取最新文档做播客"

## 配置

默认配置在 SKILL.md 中定义，可以根据需要修改：

| 参数 | 说明 | 默认值 |
|------|------|--------|
| folderToken | 飞书文件夹 Token | 需要配置 |
| path_output | 输出目录 | /data/notebooklm/{yyyy-mm-dd} |
| poll_interval | 轮询间隔(秒) | 10 |
| timeout | 生成超时(秒) | 3600 (1小时) |
| download_timeout | 下载超时(秒) | 3600 (60分钟) |
| max_retries | 下载重试次数 | 5 |

## 依赖

- [anything-to-notebooklm](https://github.com/yourname/anything-to-notebooklm) - NotebookLM CLI 工具
- [feishu-mcp](https://github.com/yourname/feishu-mcp) - 飞书 MCP 服务

## License

MIT
