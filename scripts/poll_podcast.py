#!/usr/bin/env python3
"""
NotebookLM 播客生成后台监控脚本

用法:
    python poll_podcast.py \
        --notebook-id <notebook_id> \
        --audio-id <audio_artifact_id> \
        --video-id <video_artifact_id> \
        --output-dir /data/notebooklm/2026-03-08 \
        --audio-name 大模型动态20260308.m4a \
        --video-name 大模型动态20260308.mp4 \
        --status-file /data/notebooklm/2026-03-08/大模型动态20260308.status \
        --log-file /data/notebooklm/2026-03-08/大模型动态20260308.log \
        --poll-interval 10 \
        --timeout 3600 \
        --download-timeout 3600 \
        --max-retries 5 \
        --dingtalk-webhook <钉钉机器人webhook地址>  # 可选

功能:
    1. 并行轮询音频和视频生成状态
    2. 各自完成后立即下载
    3. 下载失败自动重试（最多5次)
    4. 更新状态文件供主进程查询
    5. 输出日志到指定文件
    6. 完成后发送钉钉通知（可选）
"""

import argparse
import json
import os
import subprocess
import sys
import time
import threading
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

# 尝试导入 yaml，如果没有则使用简单的配置解析
try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False

# 配置文件路径（与脚本同级目录）
CONFIG_FILE = Path(__file__).parent.parent / "config.yaml"


def load_config() -> dict:
    """加载配置文件"""
    if not HAS_YAML:
        return {}

    if not CONFIG_FILE.exists():
        return {}

    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}

# 添加虚拟环境到 PATH，确保 notebooklm 命令可用
VENV_PATH = Path.home() / ".claude" / "skills" / "anything-to-notebooklm" / ".venv" / "bin"
if VENV_PATH.exists():
    os.environ["PATH"] = str(VENV_PATH) + ":" + os.environ.get("PATH", "")

# 状态文件写入锁
_status_lock = threading.Lock()


def log(msg: str, log_file: Path | None = None, quiet: bool = False):
    """输出日志到文件和/或控制台"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {msg}"

    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    if not quiet:
        print(line, flush=True)


def run_cmd(cmd: list, capture: bool = True, timeout: int = 60) -> tuple[dict | str, bool]:
    """执行命令并返回结果"""
    try:
        result = subprocess.run(
            cmd,
            capture_output=capture,
            text=True,
            timeout=timeout,
        )
        if capture and result.returncode == 0:
            try:
                return json.loads(result.stdout), True
            except json.JSONDecodeError:
                return result.stdout.strip(), True
        return {"error": result.stderr, "stdout": result.stdout, "stderr": result.stderr}, False
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}, False
    except Exception as e:
        return {"error": str(e)}, False


def get_artifact_status(
    notebook_id: str,
    artifact_id: str,
) -> str | None:
    """获取 artifact 当前状态"""
    cmd = [
        "notebooklm", "artifact", "list",
        "-n", notebook_id,
        "--json",
    ]
    result, ok = run_cmd(cmd, timeout=30)
    if ok and isinstance(result, dict):
        for artifact in result.get("artifacts", []):
            if artifact.get("id") == artifact_id:
                return artifact.get("status")
    return None


def wait_for_artifact(
    notebook_id: str,
    artifact_id: str,
    artifact_type: str,
    status_file: Path,
    timeout: int = 300,
    poll_interval: int = 60,
    log_file: Path | None = None,
    quiet: bool = False,
) -> tuple[bool, dict]:
    """等待 artifact 生成完成（带状态更新）"""
    log(f"等待 artifact {artifact_id[:8]}... 完成 (超时: {timeout}s)", log_file, quiet)

    start_time = time.time()
    last_status = None

    while time.time() - start_time < timeout:
        # 获取当前状态
        current_status = get_artifact_status(notebook_id, artifact_id)

        # 状态变化时记录日志
        if current_status != last_status:
            log(f"{artifact_type} 状态: {last_status or 'pending'} -> {current_status}", log_file, quiet)
            last_status = current_status

        # 更新状态文件
        if current_status:
            _update_status(status_file, artifact_type, {
                "type": artifact_type,
                "status": current_status,
                "artifact_id": artifact_id,
            })

        # 检查是否完成
        if current_status == "completed":
            return True, {"status": "completed"}
        elif current_status == "failed":
            return False, {"status": "failed", "error": "生成失败"}

        # 等待下次轮询
        time.sleep(poll_interval)

    return False, {"error": "timeout", "status": "timeout"}


def send_dingtalk_notification(webhook_url: str, title: str, content: str) -> tuple[bool, str]:
    """发送钉钉通知"""
    if not webhook_url:
        return False, "未配置钉钉 Webhook"

    message = {
        "msgtype": "markdown",
        "markdown": {
            "title": title,
            "text": content
        }
    }

    try:
        data = json.dumps(message).encode('utf-8')
        req = urllib.request.Request(
            webhook_url,
            data=data,
            headers={'Content-Type': 'application/json'},
            method='POST'
        )
        with urllib.request.urlopen(req) as response:
            result_str = response.read().decode('utf-8')
            result = json.loads(result_str)
            if result.get('errcode', 0) == 0:
                return True, "钉钉通知发送成功"
            else:
                return False, f"钉钉返回错误: {result}"
    except Exception as e:
        return False, f"发送钉钉通知异常: {e}"


def download_artifact(
    artifact_type: str,
    notebook_id: str,
    output_path: Path,
    artifact_id: str | None = None,
    download_timeout: int = 3600,
    log_file: Path | None = None,
    quiet: bool = False,
) -> tuple[bool, str]:
    """下载 artifact 文件"""
    cmd = [
        "notebooklm", "download", artifact_type,
        "--latest",
        "-n", notebook_id,
        str(output_path),
        "--force",
    ]

    if artifact_id:
        cmd.extend(["-a", artifact_id])

    log(f"下载 {artifact_type} 到 {output_path}...", log_file, quiet)
    _, ok = run_cmd(cmd, timeout=download_timeout)

    if ok:
        if output_path.exists():
            return True, str(output_path)
        else:
            return False, "下载命令成功但文件不存在"
    return False, "下载命令执行失败"


def process_artifact(
    artifact_type: str,
    notebook_id: str,
    artifact_id: str,
    output_path: Path,
    status_file: Path,
    log_file: Path | None,
    poll_interval: int = 10,
    timeout: int = 3600,
    download_timeout: int = 3600,
    max_retries: int = 5,
    quiet: bool = False,
) -> dict:
    """处理单个 artifact：等待完成 + 下载"""
    result = {
        "type": artifact_type,
        "status": "pending",
        "artifact_id": artifact_id,
        "started_at": datetime.now().isoformat(),
    }
    _update_status(status_file, artifact_type, result)

    log(f"开始处理 {artifact_type}: {artifact_id[:8]}...", log_file, quiet)

    # 1. 等待生成完成（使用 artifact wait 命令，带超时）
    wait_success, wait_result = wait_for_artifact(
        notebook_id,
        artifact_id,
        artifact_type,
        status_file,
        timeout=timeout,
        poll_interval=poll_interval,
        log_file=log_file,
        quiet=quiet,
    )

    if not wait_success:
        result["status"] = "timeout" if "timeout" in str(wait_result) else "failed"
        result["error"] = str(wait_result)
        _update_status(status_file, artifact_type, result)
        log(f"{artifact_type} 等待失败: {wait_result}", log_file, quiet)
        return result

    log(f"{artifact_type} 生成完成，开始下载...", log_file, quiet)

    # 2. 创建输出目录
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 3. 下载文件（支持重试）
    for attempt in range(1, max_retries + 1):
        log(f"{artifact_type} 下载尝试 {attempt}/{max_retries}...", log_file, quiet)

        success, path_or_error = download_artifact(
            artifact_type,
            notebook_id,
            output_path,
            artifact_id,
            download_timeout,
            log_file,
            quiet,
        )

        if success:
            result["status"] = "completed"
            result["path"] = path_or_error
            result["completed_at"] = datetime.now().isoformat()
            _update_status(status_file, artifact_type, result)
            log(f"{artifact_type} 已保存: {output_path}", log_file, quiet)
            return result

        log(f"{artifact_type} 下载失败 (尝试 {attempt}/{max_retries}): {path_or_error}", log_file, quiet)

        if attempt < max_retries:
            time.sleep(5)  # 重试前等待5秒

    result["status"] = "download_failed"
    result["error"] = f"下载失败，已达到最大重试次数 ({max_retries})"
    _update_status(status_file, artifact_type, result)
    log(f"{artifact_type} 最终下载失败", log_file, quiet)
    return result


def _update_status(status_file: Path, artifact_type: str, data: dict):
    """更新状态文件（线程安全）"""
    with _status_lock:
        status = {}
        if status_file.exists():
            try:
                status = json.loads(status_file.read_text())
            except json.JSONDecodeError:
                status = {}
        # 添加最后更新时间
        data["updated_at"] = datetime.now().isoformat()
        status[artifact_type] = data
        status_file.parent.mkdir(parents=True, exist_ok=True)
        status_file.write_text(json.dumps(status, indent=2, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="NotebookLM 播客生成后台监控")
    parser.add_argument("--notebook-id", required=True, help="NotebookLM notebook ID")
    parser.add_argument("--audio-id", required=True, help="Audio artifact ID")
    parser.add_argument("--video-id", required=True, help="Video artifact ID")
    parser.add_argument("--output-dir", required=True, help="输出目录")
    parser.add_argument("--audio-name", default="audio.m4a", help="音频文件名")
    parser.add_argument("--video-name", default="video.mp4", help="视频文件名")
    parser.add_argument("--status-file", required=True, help="状态文件路径")
    parser.add_argument("--log-file", default=None, help="日志文件路径")
    parser.add_argument("--pid-file", default=None, help="进程ID文件路径")
    parser.add_argument("--poll-interval", type=int, default=60, help="轮询间隔(秒)，用于等待命令内部轮询")
    parser.add_argument("--timeout", type=int, default=3600, help="生成等待超时时间(秒)")
    parser.add_argument("--download-timeout", type=int, default=3600, help="下载超时(秒)")
    parser.add_argument("--max-retries", type=int, default=5, help="下载重试次数")
    parser.add_argument("--quiet", action="store_true", help="静默模式")
    args = parser.parse_args()
    output_dir = Path(args.output_dir)
    status_file = Path(args.status_file)
    log_file = Path(args.log_file) if args.log_file else None

    # 从配置文件读取钉钉 webhook
    config = load_config()
    dingtalk_webhook = config.get("dingtalk", {}).get("webhook", "")
    if not dingtalk_webhook:
        log("未配置钉钉 webhook，将不发送通知", log_file, args.quiet)

    # 创建输出目录
    output_dir.mkdir(parents=True, exist_ok=True)

    # 写入 PID 文件
    if args.pid_file:
        pid_file = Path(args.pid_file)
        pid_file.parent.mkdir(parents=True, exist_ok=True)
        pid_file.write_text(str(os.getpid()))

    # 初始化状态文件
    _update_status(status_file, "meta", {
        "notebook_id": args.notebook_id,
        "started_at": datetime.now().isoformat(),
        "poll_interval": args.poll_interval,
        "timeout": args.timeout,
        "download_timeout": args.download_timeout,
        "max_retries": args.max_retries,
    })

    log("=" * 50, log_file, args.quiet)
    log("开始监控播客生成", log_file, args.quiet)
    log(f"Notebook ID: {args.notebook_id}", log_file, args.quiet)
    log(f"Audio ID: {args.audio_id[:16]}...", log_file, args.quiet)
    log(f"Video ID: {args.video_id[:16]}...", log_file, args.quiet)
    log(f"输出目录: {output_dir}", log_file, args.quiet)
    log(f"生成超时: {args.timeout}秒", log_file, args.quiet)
    log(f"下载超时: {args.download_timeout}秒", log_file, args.quiet)
    log(f"最大重试: {args.max_retries}次", log_file, args.quiet)
    log("=" * 50, log_file, args.quiet)

    # 并行处理音视频
    results = {}
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {
            executor.submit(
                process_artifact,
                "audio",
                args.notebook_id,
                args.audio_id,
                output_dir / args.audio_name,
                status_file,
                log_file,
                args.poll_interval,
                args.timeout,
                args.download_timeout,
                args.max_retries,
                args.quiet,
            ): "audio",
            executor.submit(
                process_artifact,
                "video",
                args.notebook_id,
                args.video_id,
                output_dir / args.video_name,
                status_file,
                log_file,
                args.poll_interval,
                args.timeout,
                args.download_timeout,
                args.max_retries,
                args.quiet,
            ): "video",
        }
        for future in as_completed(futures):
            artifact_type = futures[future]
            try:
                result = future.result()
                results[artifact_type] = result
            except Exception as e:
                results[artifact_type] = {"status": "error", "error": str(e)}

    # 更新最终状态
    _update_status(status_file, "meta", {
        "notebook_id": args.notebook_id,
        "completed_at": datetime.now().isoformat(),
        "audio_status": results.get("audio", {}).get("status"),
        "video_status": results.get("video", {}).get("status"),
    })

    # 输出最终结果
    log("=" * 50, log_file, args.quiet)
    log("播客生成完成", log_file, args.quiet)
    for atype, res in results.items():
        status = res.get("status", "unknown")
        path = res.get("path", "")
        log(f"{atype}: {status}" + (f" -> {path}" if path else ""), log_file, args.quiet)
    log("=" * 50, log_file, args.quiet)

    # 发送钉钉通知
    if dingtalk_webhook:
        audio_status = results.get("audio", {}).get("status", "unknown")
        video_status = results.get("video", {}).get("status", "unknown")

        audio_path = results.get("audio", {}).get("path", "")
        video_path = results.get("video", {}).get("path", "")

        # 构建通知内容
        content_lines = [
            f"**音频**: {audio_status}" + (f" ({audio_path})" if audio_path else ""),
            f"**视频**: {video_status}" + (f" ({video_path})" if video_path else ""),
            f"**输出目录**: {output_dir}",
        ]

        if audio_status == "completed" and video_status == "completed":
            title = "✅ 播客生成成功"
            content_lines.insert(0, "所有文件已成功生成并下载!")
        else:
            title = "⚠️ 播客生成完成(部分失败)"
            content_lines.insert(0, "请检查日志文件了解详情")

        content = "\n\n".join(content_lines)

        success, msg = send_dingtalk_notification(
            dingtalk_webhook,
            title,
            content
        )
        if success:
            log("钉钉通知已发送", log_file, args.quiet)
        else:
            log(f"钉钉通知发送失败: {msg}", log_file, args.quiet)


if __name__ == "__main__":
    main()
