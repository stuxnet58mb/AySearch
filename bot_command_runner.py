import os
import time
import json
import subprocess
from pathlib import Path
from typing import Optional

import requests

ROOT_DIR = Path(__file__).resolve().parent
ENV_FILE = ROOT_DIR / ".env"
LOG_FILE = ROOT_DIR / "data" / "bot_runner.log"
BOT_COMMAND_OPEN_TERMINAL = os.getenv("BOT_COMMAND_OPEN_TERMINAL", "false").lower() in {"1", "true", "yes"}


def resolve_env_file() -> Path:
    candidates = [ROOT_DIR / ".env", ROOT_DIR / "dist" / ".env"]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return ROOT_DIR / ".env"


def load_env_into_process_env() -> dict:
    env = os.environ.copy()
    env_file = resolve_env_file()
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            name, value = stripped.split("=", 1)
            env[name.strip()] = value.strip()
            os.environ[name.strip()] = value.strip()
    return env


load_env_into_process_env()

TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "")
TG_TARGET_CHAT = os.getenv("TG_TARGET_CHAT", "")
BOT_COMMAND = os.getenv("BOT_COMMAND", "/run")
BOT_COMMAND_CHAT = os.getenv("BOT_COMMAND_CHAT", TG_TARGET_CHAT)
BOT_ADMIN_IDS = [
    int(x.strip()) for x in os.getenv("BOT_ADMIN_IDS", "").split(",") if x.strip().isdigit()
]
POLL_TIMEOUT = int(os.getenv("BOT_POLL_TIMEOUT", "30"))
SCRIPT_FILE = ROOT_DIR / "stream_and_send.py"
BLACKLIST_COMMAND = os.getenv("BOT_BLACKLIST_COMMAND", "/blacklist")
BLACKLIST_SHORT_COMMAND = os.getenv("BOT_BLACKLIST_SHORT_COMMAND", "/bl")
WHITELIST_COMMAND = os.getenv("BOT_WHITELIST_COMMAND", "/whitelist")

process: Optional[subprocess.Popen] = None


def log_line(message: str) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    LOG_FILE.open("a", encoding="utf-8").write(f"[{timestamp}] {message}\n")


def load_env_into_process_env() -> dict:
    env = os.environ.copy()
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            name, value = stripped.split("=", 1)
            env[name.strip()] = value.strip()
    return env


def resolve_python() -> str:
    venv_python = ROOT_DIR / ".venv" / "Scripts" / "python.exe"
    if venv_python.exists():
        return str(venv_python)
    return "python"


def api_url(method: str) -> str:
    return f"https://api.telegram.org/bot{TG_BOT_TOKEN}/{method}"


def send_message(chat_id: int, text: str) -> None:
    try:
        requests.post(api_url("sendMessage"), data={"chat_id": chat_id, "text": text}, timeout=15)
    except Exception:
        pass


def is_command_message(msg: dict) -> bool:
    text = (msg.get("text") or "").strip()
    if not text:
        return False
    command = text.split()[0].lower()
    return command in {BOT_COMMAND.lower(), BLACKLIST_COMMAND.lower(), BLACKLIST_SHORT_COMMAND.lower(), WHITELIST_COMMAND.lower()}


def parse_target_from_command(msg: dict) -> Optional[str]:
    text = (msg.get("text") or "").strip()
    parts = text.split()
    if len(parts) < 2:
        return None
    target = parts[1].strip()
    if target.lower().startswith("https://t.me/") or target.lower().startswith("http://t.me/"):
        target = target.split("/", 3)[-1]
    if target.lower().startswith("https://telegram.me/") or target.lower().startswith("http://telegram.me/"):
        target = target.split("/", 3)[-1]
    if target and not target.startswith("@"): 
        if not target.lstrip("-").isdigit():
            target = f"@{target}"
    return target


def read_env_lines(env_file: Path) -> list[str]:
    if not env_file.exists():
        return []
    return env_file.read_text(encoding="utf-8").splitlines()


def write_env_lines(env_file: Path, lines: list[str]) -> None:
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def update_env_list_key(env_file: Path, key: str, target: str, remove: bool = False) -> None:
    lines = read_env_lines(env_file)
    found = False
    updated_lines = []
    for line in lines:
        if not line.strip() or line.strip().startswith("#") or "=" not in line:
            updated_lines.append(line)
            continue
        name, value = line.split("=", 1)
        if name.strip() != key:
            updated_lines.append(line)
            continue
        found = True
        items = [x.strip() for x in value.split(",") if x.strip()]
        if remove:
            items = [x for x in items if x.lower() != target.lower()]
        else:
            if not any(x.lower() == target.lower() for x in items):
                items.append(target)
        updated_lines.append(f"{key}={','.join(items)}")
    if not found:
        updated_lines.append(f"{key}={'' if remove else target}")
    write_env_lines(env_file, updated_lines)


def handle_list_command(msg: dict) -> None:
    env_file = resolve_env_file()
    text = (msg.get("text") or "").strip()
    command = text.split()[0].lower()
    target = parse_target_from_command(msg)
    if not target:
        chat_id = msg.get("chat", {}).get("id")
        if chat_id:
            send_message(chat_id, "Utilise: /blacklist @canal ou /whitelist @canal")
        return

    if command in {BLACKLIST_COMMAND.lower(), BLACKLIST_SHORT_COMMAND.lower()}:
        update_env_list_key(env_file, "BLACKLIST_CHATS", target, remove=False)
        update_env_list_key(env_file, "WHITELIST_CHATS", target, remove=True)
        log_line(f"blacklisted {target}")
        chat_id = msg.get("chat", {}).get("id")
        if chat_id:
            send_message(chat_id, f"G mit {target} en bl")
    elif command == WHITELIST_COMMAND.lower():
        update_env_list_key(env_file, "WHITELIST_CHATS", target, remove=False)
        update_env_list_key(env_file, "BLACKLIST_CHATS", target, remove=True)
        log_line(f"whitelisted {target}")
        chat_id = msg.get("chat", {}).get("id")
        if chat_id:
            send_message(chat_id, f"G mit {target} en wl")


def chat_matches(msg: dict) -> bool:
    chat = msg.get("chat", {})
    if not BOT_COMMAND_CHAT:
        return True
    target = BOT_COMMAND_CHAT.strip()
    if target.startswith("@"):  # compare by username
        username = (chat.get("username") or "").lower()
        return f"@{username}" == target.lower()
    return str(chat.get("id")) == target


def is_admin(msg: dict) -> bool:
    user = msg.get("from", {})
    user_id = user.get("id")
    if not user_id:
        return False
    if BOT_ADMIN_IDS:
        return user_id in BOT_ADMIN_IDS

    chat = msg.get("chat", {})
    chat_id = chat.get("id")
    if not chat_id:
        return False

    try:
        r = requests.get(api_url("getChatMember"), params={"chat_id": chat_id, "user_id": user_id}, timeout=15)
        data = r.json()
        status = data.get("result", {}).get("status")
        return status in {"administrator", "creator"}
    except Exception:
        return False


def delete_message(msg: dict) -> None:
    chat_id = msg.get("chat", {}).get("id")
    message_id = msg.get("message_id")
    if not chat_id or not message_id:
        return
    try:
        requests.post(api_url("deleteMessage"), data={"chat_id": chat_id, "message_id": message_id}, timeout=15)
    except Exception:
        pass


def start_stream() -> None:
    global process
    if process and process.poll() is None:
        log_line("/run ignored: process already running")
        return

    env = load_env_into_process_env()
    python_exec = resolve_python()
    env_file = resolve_env_file()
    ps_command = (
        f"Get-Content '{env_file}' | ForEach-Object {{ "
        f"if ($_ -match '^\\s*([^#=]+)=(.*)$') {{ "
        f"$name=$matches[1].Trim(); $value=$matches[2].Trim(); "
        f"Set-Item -Path \"env:$name\" -Value $value }} }}; "
        f"'{python_exec}' '{SCRIPT_FILE}'"
    )

    if BOT_COMMAND_OPEN_TERMINAL:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-Command", "Start-Process", "powershell", "-ArgumentList", f"-NoExit -Command {ps_command}"],
            cwd=str(ROOT_DIR),
            env=env,
        )
        log_line("/run accepted: opened terminal window")
    else:
        log_handle = LOG_FILE.open("a", encoding="utf-8")
        process = subprocess.Popen(
            ["powershell", "-NoProfile", "-Command", ps_command],
            cwd=str(ROOT_DIR),
            env=env,
            stdout=log_handle,
            stderr=log_handle,
        )
        log_line("/run accepted: script started")


def poll_updates():
    offset = 0
    while True:
        params = {"timeout": POLL_TIMEOUT, "offset": offset}
        try:
            r = requests.get(api_url("getUpdates"), params=params, timeout=POLL_TIMEOUT + 5)
            data = r.json()
        except Exception:
            time.sleep(3)
            continue

        for update in data.get("result", []):
            offset = update.get("update_id", 0) + 1
            msg = update.get("message") or update.get("channel_post")
            if not msg:
                continue
            if not is_command_message(msg):
                continue
            command = (msg.get("text") or "").split()[0].lower()
            if command == BOT_COMMAND.lower() and not chat_matches(msg):
                log_line("/run ignored: chat mismatch")
                continue
            if not is_admin(msg):
                delete_message(msg)
                log_line("/run ignored: not admin")
                continue

            if command == BOT_COMMAND.lower():
                delete_message(msg)
                log_line("/run received: starting script")
                start_stream()
            else:
                handle_list_command(msg)

        time.sleep(0.2)


def main():
    if not TG_BOT_TOKEN:
        raise SystemExit("Missing TG_BOT_TOKEN")
    if not BOT_COMMAND_CHAT:
        log_line("BOT_COMMAND_CHAT not set; accepting commands from any chat")
    if not SCRIPT_FILE.exists():
        raise SystemExit(f"Missing script: {SCRIPT_FILE}")

    log_line("Bot runner started")
    poll_updates()


if __name__ == "__main__":
    main()
