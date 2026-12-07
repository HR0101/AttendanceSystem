"""出席ログを既定ユーザーの実行単位で読み取る。"""

import argparse
import hashlib
import json
import os
import re
import stat
from datetime import datetime
from pathlib import Path

from .cli_output import (
    CommandInputError, JsonArgumentParser, json_payload, report_error, safe_text, wants_json, write_json,
)
from .config import ConfigurationError, load_config
from .updater import UpdateError
from .users import select_user


DEFAULT_LOG_LIMIT = 10
MAX_LOG_LIMIT = 100
_LOG_NAME = re.compile(r"attendance-[0-9]{4}-[0-9]{2}-[0-9]{2}\.log")
_LOG_LINE = re.compile(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) [A-Z]+ (.*)")
_RUN_ID = re.compile(r" run_id=([a-f0-9]{32})$")
_USER_KEY = re.compile(r" user_key=([a-f0-9]{64}|unknown)$")
_USER = re.compile(
    r'(?:^| )user=("(?:[^"\\]|\\.)*"|.+?)(?= (?:[\w-]+=|起動 version=|失敗|異常終了|中断)|$)'
)
_DURATION = re.compile(r"(?:^| )所要時間=([0-9]+(?:\.[0-9]+)?)秒$")
_ERROR = re.compile(r"^(失敗|中断)(?: 種別=([A-Za-z_][A-Za-z_0-9]*))?(?: 理由=(.+))?$")
_INCOMPLETE = {"type": "IncompleteRun", "message": "終了ログがありません。"}


def log_user_key(user: dict) -> str:
    """学籍番号や旧形式のユーザー名をログに残さずに実行を識別する。"""
    identity = json.dumps([user["username"], user["student_id"]], ensure_ascii=False)
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _split_message(message: str, user: dict | None) -> tuple[str, str | None, bool | None]:
    """実行IDと、記録された利用者が既定ユーザーかどうかを取り出す。"""
    run = _RUN_ID.search(message)
    if run:
        message = message[:run.start()]
    owner = _USER_KEY.search(message)
    if owner:
        return message[:owner.start()], run[1] if run else None, bool(user and owner[1] == log_user_key(user))
    named = _USER.search(message)
    if named:
        name = named[1]
        if name.startswith('"'):
            try:
                name = json.loads(name)
            except json.JSONDecodeError:
                name = None
        message = (message[:named.start()] + message[named.end():]).strip()
        return message, run[1] if run else None, bool(user and name == user["username"])
    return message, run[1] if run else None, None


def _record_outcome(entry: dict, message: str, timestamp: str, student_id: str) -> bool:
    """結果または失敗を取り込み、終了行なら真を返す。"""
    duration = _DURATION.search(message)
    if duration:
        message = message[:duration.start()].rstrip()
    if message.startswith("結果="):
        entry.update(result=safe_text(message.removeprefix("結果="), student_id), error=None)
    elif error := _ERROR.fullmatch(message):
        kind = error[2] or ("Interrupted" if error[1] == "中断" else "ExecutionFailed")
        reason = error[3] or ("処理を中断しました。" if error[1] == "中断" else None)
        entry["error"] = {"type": kind, "message": safe_text(reason, student_id) if reason else None}
    elif message == "依存パッケージ不足":
        entry["error"] = {"type": "ModuleNotFoundError", "message": "依存パッケージがありません。"}
    elif message == "異常終了":
        if entry["error"] == _INCOMPLETE:
            entry["error"] = {"type": "ExecutionFailed", "message": "異常終了しました。"}
    else:
        return False
    if duration:
        entry["duration_seconds"] = float(duration[1])
    elif entry["duration_seconds"] is None:
        try:
            elapsed = datetime.fromisoformat(timestamp.replace(",", ".")) - datetime.fromisoformat(entry["started_at"])
            entry["duration_seconds"] = max(0.0, elapsed.total_seconds())
        except ValueError:
            pass
    return message.startswith(("結果=", "中断")) or message == "異常終了"


def _read_runs(lines, user: dict | None) -> list[dict]:
    entries = []
    pending = {}
    student_id = user["student_id"] if user else ""
    for line in lines:
        match = _LOG_LINE.fullmatch(line.rstrip("\r\n"))
        if not match:
            continue
        message, run_id, owner = _split_message(match[2], user)
        if message.startswith("起動 version="):
            try:
                started_at = datetime.fromisoformat(match[1].replace(",", ".")).isoformat(timespec="milliseconds")
            except ValueError:
                continue
            entry = {"started_at": started_at, "result": None, "error": _INCOMPLETE, "duration_seconds": None}
            state = [entry, owner]
            entries.append(state)
            pending[run_id] = state
        elif run_id in pending:
            state = pending[run_id]
            if owner is False:
                # 匿名の起動に別ユーザーの結果・失敗が対応する場合も、その実行を伏せる。
                if state[1] is None and (run_id or message.startswith(("結果=", "失敗", "中断", "異常終了"))):
                    state[1] = False
                continue
            if state[1] is False:
                continue
            if owner is True:
                state[1] = True
            if _record_outcome(state[0], message, match[1], student_id):
                del pending[run_id]
    return [entry for entry, owner in entries if owner is not False]


def read_log_history(base: Path, user: dict | None, limit: int) -> list[dict]:
    """日付の新しいファイルから最大 limit 件を読み、ログ自体は変更しない。"""
    try:
        directory = os.open(base / "logs", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return []
    entries = []
    try:
        names = sorted((name for name in os.listdir(directory) if _LOG_NAME.fullmatch(name)), reverse=True)
        for name in names:
            try:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            except FileNotFoundError:
                continue  # 他のプロセスによる保存期間切れの削除。
            with os.fdopen(fd, "r", encoding="utf-8", errors="replace") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise OSError("出席ログは通常のファイルにしてください。")
                runs = _read_runs(stream, user)
            entries.extend(sorted(reversed(runs), key=lambda entry: entry["started_at"], reverse=True)[:limit - len(entries)])
            if len(entries) == limit:
                break
    finally:
        os.close(directory)
    return entries


def _print_history(entries: list[dict]) -> None:
    if not entries:
        print("出席の実行ログはありません。")
    for entry in entries:
        at = entry["started_at"].replace("T", " ")
        error = entry["error"]
        result = entry["result"]
        if error:
            result = f'失敗（{error["type"]}）'
            if error["message"]:
                result += f' {error["message"]}'
        seconds = entry["duration_seconds"]
        duration = f"（{seconds:.1f}秒）" if seconds is not None else ""
        print(f"{at}　{result}{duration}")


def log_command(resolve_base, argv: list[str]) -> int:
    machine = wants_json(argv)
    parser_class = JsonArgumentParser if machine else argparse.ArgumentParser
    parser = parser_class(prog="att log", description="既定ユーザーの直近の出席結果を表示します。", allow_abbrev=False)
    parser.add_argument("--limit", type=int, default=DEFAULT_LOG_LIMIT, metavar="N",
                        help=f"表示件数（1～{MAX_LOG_LIMIT}、既定 {DEFAULT_LOG_LIMIT}）。")
    parser.add_argument("--json", action="store_true", help="実行結果を JSON で出力します。")
    payload = json_payload("log")
    code = 0
    try:
        args = parser.parse_args(argv)
        if not 1 <= args.limit <= MAX_LOG_LIMIT:
            raise CommandInputError(f"--limit は1～{MAX_LOG_LIMIT}の整数で指定してください。")
        base = resolve_base()
        try:
            user = select_user(load_config(base / "config.json"))
        except ConfigurationError as exc:
            if (base / "config.json").is_symlink() or not isinstance(exc.__cause__, FileNotFoundError):
                raise
            user = None
        entries = read_log_history(base, user, args.limit)
        payload.update(entries=entries, limit=args.limit)
        if not machine:
            _print_history(entries)
    except (CommandInputError, ConfigurationError, UpdateError, OSError, KeyboardInterrupt) as exc:
        if isinstance(exc, CommandInputError):
            message = str(exc)
        elif isinstance(exc, KeyboardInterrupt):
            message = "処理を中断しました。"
        else:
            message = "実行ログを読み込めません。logs と config.json のアクセス権や設定を確認してください。"
        code = report_error(payload, exc, message)
    if machine:
        write_json(payload)
    return code
