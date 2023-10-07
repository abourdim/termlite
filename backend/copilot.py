"""
TermLite v4 — AI Terminal Copilot
Intercepts #? in terminal, analyzes context, suggests commands.
Works with any OpenAI-compatible endpoint.
"""
import os
import json
import time
import logging
import re
from dataclasses import dataclass, field
from backend.store import JsonStore, AppendLog

logger = logging.getLogger("termlite.copilot")
_history = AppendLog("copilot_history", max_lines=10000)
_config = JsonStore("copilot_config")

# Built-in patterns when no LLM endpoint configured
BUILTIN_PATTERNS = {
    r"no space left|disk full|100%": "Disk space issue. Try: `du -sh /* | sort -rh | head -20` to find large dirs, `df -h` for overview, `journalctl --vacuum-size=100M` to trim logs.",
    r"permission denied": "Permission error. Try: `sudo !!` to re-run with sudo, or check ownership with `ls -la`.",
    r"connection refused|connection timed out": "Connection issue. Check: `ss -tlnp` for listening ports, `ping {host}` for reachability, `iptables -L -n` for firewall rules.",
    r"command not found": "Missing command. Try: `which {cmd}`, `apt search {cmd}`, or `type {cmd}` to locate it.",
    r"out of memory|oom|killed": "OOM detected. Check: `free -h`, `top -o %MEM`, `dmesg | grep -i oom` for kernel kills.",
    r"segfault|core dump|segmentation": "Crash detected. Try: `dmesg | tail -20`, `coredumpctl list`, check logs in `/var/log/`.",
    r"failed to start|systemctl|service": "Service issue. Try: `systemctl status {service}`, `journalctl -u {service} -n 50`.",
    r"ssl|certificate|tls": "TLS/cert issue. Try: `openssl s_client -connect {host}:443`, `certbot renew --dry-run`.",
    r"load average|high cpu|cpu.*100": "High CPU. Try: `top -bn1 | head -20`, `ps aux --sort=-%cpu | head`, `mpstat -P ALL 1 3`.",
    r"swap|memory pressure": "Memory pressure. Try: `free -h`, `swapon -s`, `vmstat 1 5`.",
}


@dataclass
class CopilotContext:
    last_commands: list[str] = field(default_factory=list)
    last_output: str = ""
    cwd: str = ""
    host: str = ""
    user: str = ""
    os_info: str = ""


def analyze_local(question: str, context: CopilotContext) -> str:
    """Pattern-match analysis without external LLM."""
    combined = f"{question} {context.last_output} {' '.join(context.last_commands)}"
    combined_lower = combined.lower()

    suggestions = []
    for pattern, advice in BUILTIN_PATTERNS.items():
        if re.search(pattern, combined_lower):
            suggestions.append(advice)

    if not suggestions:
        # Generic help based on last command
        if context.last_commands:
            last = context.last_commands[-1].strip()
            cmd = last.split()[0] if last else ""
            suggestions.append(f"For help with `{cmd}`: try `{cmd} --help`, `man {cmd}`, or `tldr {cmd}`.")
        else:
            suggestions.append("No context available. Try running a command first, then ask with `#? your question`.")

    return "\n".join(suggestions)


async def analyze_llm(question: str, context: CopilotContext, endpoint: str, api_key: str, model: str = "gpt-3.5-turbo") -> str:
    """Send context to LLM endpoint for analysis."""
    import httpx

    system_prompt = """You are a terminal copilot embedded in a remote access tool. 
The user is working in an SSH session and asking for help.
Give concise, actionable terminal commands. No markdown headers.
Format commands in backticks. Be brief — max 3-4 lines."""

    user_msg = f"""Host: {context.host} | User: {context.user} | CWD: {context.cwd}
Recent commands: {json.dumps(context.last_commands[-10:])}
Last output (truncated): {context.last_output[:500]}
Question: {question}"""

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                endpoint,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": model, "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_msg}
                ], "max_tokens": 300, "temperature": 0.3}
            )
            r.raise_for_status()
            data = r.json()
            return data["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(f"LLM request failed: {e}")
        return f"LLM unavailable ({e}). Local analysis:\n{analyze_local(question, context)}"


async def get_suggestion(question: str, context: CopilotContext) -> dict:
    """Get copilot suggestion — uses LLM if configured, else local patterns."""
    # Check for configured endpoint
    config = _config.all()
    endpoint = ""
    api_key = ""
    model = "gpt-3.5-turbo"
    for c in config:
        if c.get("key") == "endpoint":
            endpoint = c.get("value", "")
        if c.get("key") == "api_key":
            api_key = c.get("value", "")
        if c.get("key") == "model":
            model = c.get("value", model)

    if endpoint and api_key:
        suggestion = await analyze_llm(question, context, endpoint, api_key, model)
        source = "llm"
    else:
        suggestion = analyze_local(question, context)
        source = "local"

    entry = {
        "question": question, "suggestion": suggestion, "source": source,
        "host": context.host, "ts": time.time()
    }
    _history.append(entry)

    return {"suggestion": suggestion, "source": source}


def get_history(n: int = 20) -> list[dict]:
    return _history.read(n)
