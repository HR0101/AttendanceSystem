"""CLI の機械可読出力と機密情報の伏せ字。"""

import argparse
import json
import re
import sys

_VISIBLE_ID_LENGTH = 4
_ID_LIKE = re.compile(
    r"\b(?:[0-9]{6,}|[A-Za-z]?[0-9]{2}[A-Za-z][0-9]{4}|[A-Z]{2,}[0-9]{3,}|[A-Za-z]+[0-9]{5,})\b",
    re.ASCII,
)
_LABELED_ID = re.compile(r"((?:学生番号|学籍番号|student_id)\s*[:=：]\s*)([A-Za-z0-9]+)(?![A-Za-z0-9*])")
_SENSITIVE_TEXT = re.compile(
    r"[a-z][a-z0-9+.-]*://|www\.|</?[a-z!]|(?:password|passwd|パスワード|cookie|token)\s*[:=：]",
    re.IGNORECASE,
)
SCHEDULE_READ_ACTIONS = ("list", "today", "next")
SCHEDULE_EDIT_ACTIONS = ("skip", "unskip", "enable", "disable")
SCHEDULE_ACTIONS = ("status", "install", "remove", *SCHEDULE_READ_ACTIONS, *SCHEDULE_EDIT_ACTIONS)


class CommandInputError(Exception):
    """入力をそのまま表示せずに案内できる引数エラー。"""


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise CommandInputError(f"引数を確認してください。{self.prog} --help で使い方を表示できます。")


def mask_student_id(student_id: str) -> str:
    return student_id[:_VISIBLE_ID_LENGTH] + "****"


def safe_text(value: str, student_id: str = "", *, mask_id_like: bool = True) -> str:
    """ログなどの自由記述に含まれる識別子や機密テキストを伏せる。"""
    if _SENSITIVE_TEXT.search(value):
        return "（機密情報を省略）"
    if student_id:
        pattern = rf"(?<![A-Za-z0-9]){re.escape(student_id)}(?![A-Za-z0-9*])"
        value = re.sub(pattern, lambda match: mask_student_id(match[0]), value)
    if mask_id_like:
        value = _LABELED_ID.sub(lambda match: match[1] + mask_student_id(match[2]), value)
        value = _ID_LIKE.sub(lambda match: mask_student_id(match[0]), value)
    return value


def public_user(user: dict | None) -> dict:
    if not user:
        return {"user": None, "student_id_masked": None}
    return {
        "user": safe_text(user["username"], user["student_id"]),
        "student_id_masked": mask_student_id(user["student_id"]),
    }


def json_payload(command: str, **fields) -> dict:
    from .version import VERSION

    return {"ok": True, "command": command, **fields, "version": VERSION}


def write_json(payload: dict) -> None:
    line = json.dumps(payload, ensure_ascii=False) + "\n"
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(line.encode("utf-8"))
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(line)


def report_error(payload: dict, exc: BaseException, message: str) -> int:
    payload.update(ok=False, error={"type": type(exc).__name__, "message": message})
    print(message, file=sys.stderr)
    return 130 if isinstance(exc, KeyboardInterrupt) else 1


def wants_json(argv: list[str]) -> bool:
    """引数区切りより前の --json だけをオプションと見なす。"""
    return "--json" in (argv[:argv.index("--")] if "--" in argv else argv)


def attendance_payload(argv: list[str]) -> dict:
    return json_payload(
        "check" if "--check" in argv else "register",
        room=None, result=None, status="error", **public_user(None),
    )


def command_payload(argv: list[str]) -> dict:
    """CLI が起動する前の失敗にも、同じコマンド名と版を付ける。"""
    if argv and argv[0] == "schedule":
        action = next((arg for arg in argv[1:] if arg in SCHEDULE_ACTIONS), None)
        return json_payload(f"schedule {action}" if action else "schedule")
    if argv and argv[0] == "log":
        return json_payload("log")
    return attendance_payload(argv)
