"""出席ツールの実行入口。"""

# アプリのモジュールを読み込む前に、更新との排他制御を開始する。
if __name__ == "__main__":
    from pathlib import Path
    from src.updater import run_application
    raise SystemExit(run_application(Path(__file__).resolve().parent, use_runtime=True))

import argparse
import sys
import time
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from src.cli_output import (
    SCHEDULE_ACTIONS, SCHEDULE_EDIT_ACTIONS, SCHEDULE_READ_ACTIONS, CommandInputError,
    JsonArgumentParser, attendance_payload, command_payload, public_user,
    report_error, safe_text, wants_json, write_json,
)
from src.config import ConfigurationError, load_config
from src.credentials import CredentialError, get_credentials
from src.log_history import log_user_key
from src.logging_utils import setup_logging
from src.verification import AttendanceError
from src.room import RoomError, ask_room, parse_room
from src.scheduler import (
    ScheduleError,
    agent_installed,
    claim_scheduled_run,
    due_scheduled_course,
    install_agent,
    load_schedule,
    remove_agent,
    format_schedule_diagnostics,
    schedule_diagnostics,
)
from src.users import select_user
from src.updater import UpdateError, ensure_user_workspace, resolve_data_dir
from src.version import VERSION


def _resolve_base(*, initialize: bool = True) -> Path:
    code_dir = Path(__file__).resolve().parent
    data_dir = resolve_data_dir(code_dir)
    if initialize and data_dir != code_dir:
        ensure_user_workspace(data_dir, code_dir)
    return data_dir


def _handle_interrupt(exc: BaseException, logger=None, started: float | None = None, *, log_suffix="") -> int:
    """Ctrl+C / Ctrl+D による中断を安全な終了コードとメッセージへ変換する。"""
    is_ctrl_c = isinstance(exc, KeyboardInterrupt)
    if logger is not None and started is not None:
        logger.info("中断 種別=%s 所要時間=%.1f秒%s", type(exc).__name__, time.monotonic() - started, log_suffix)
    print("処理を中断しました。" if is_ctrl_c else "入力を中断しました。", file=sys.stderr)
    return 130 if is_ctrl_c else 1

# 当日の実行枠を消費するのは出席完了を確認できた結果（出席登録成功・出席済み）のみ。
# 履修登録なし・受付対象なし・確認のみ等の未完了結果では確定せず、修正後の同一枠内再試行を許す。
_CONSUMING_RESULTS = frozenset({
    "出席登録成功",
    "出席済み",
})

_ATTENDANCE_STATUSES = {
    "出席登録成功": "registered",
    "出席済み": "already",
    "出席受付対象なし（受付時間外の可能性・出席操作なし）": "not_open",
    "履修登録なし（出席操作なし）": "not_enrolled",
    "履修登録なし・出席済み表示（仮登録の可能性、要確認）": "needs_review",
    "履修登録なし（登録後に警告を検出・要確認）": "needs_review",
    "未出席（確認のみ）": "checked",
}


def _schedule_status(base, payload):
    try:
        schedule = load_schedule(base / "schedule.json")
        schedule_error = None
    except (ScheduleError, TypeError, ValueError) as exc:
        if payload is None and not isinstance(exc, ScheduleError):
            raise
        schedule = None
        schedule_error = str(exc) if payload is None else "予定設定を確認してください。"
    diagnostics = schedule_diagnostics(
        base, schedule, installed=agent_installed(base), schedule_error=schedule_error,
    )
    if payload is not None:
        from src.schedule_commands import public_diagnostics
        payload["diagnostics"] = public_diagnostics(diagnostics)
    else:
        for line in format_schedule_diagnostics(diagnostics):
            print(line)


def _run_schedule_command(args, payload):
    from src.schedule_commands import edit_schedule_command, read_schedule_command

    base = _resolve_base()
    if args.action == "status":
        _schedule_status(base, payload)
    elif args.action in (*SCHEDULE_READ_ACTIONS, *SCHEDULE_EDIT_ACTIONS):
        fields = {} if payload is None else payload
        lines = (read_schedule_command(base / "schedule.json", args.action, fields)
                 if args.action in SCHEDULE_READ_ACTIONS else edit_schedule_command(base, args.action, args.value, fields))
        if payload is None:
            print("\n".join(lines))
    elif args.action == "remove":
        print("自動実行を解除しました。" if remove_agent(base) else "自動実行は登録されていません。")
    else:
        schedule = load_schedule(base / "schedule.json")
        config = load_config(base / "config.json")
        if not config["browser"]["headless"]:
            raise ScheduleError("自動実行には browser.headless を true にしてください。")
        if select_user(config) is None:
            raise ScheduleError("自動実行の前に手動でログインし、学生番号を保存してください。")
        path = install_agent(base, schedule)
        print(f"自動実行を登録しました: {path}")


def schedule_command(argv: list[str]) -> int:
    from src.schedule_commands import ScheduleSyncError

    machine = wants_json(argv)
    parser_class = JsonArgumentParser if machine else argparse.ArgumentParser
    parser = parser_class(prog="att schedule", description="自動出席の予定を管理します。", allow_abbrev=False)
    parser.add_argument("action", choices=SCHEDULE_ACTIONS)
    parser.add_argument("value", nargs="?", metavar="DATE/N", help="休講日の日付、または授業の番号。")
    parser.add_argument("--json", action="store_true", help="予定と診断結果を JSON で出力します。")
    payload = command_payload(["schedule", *argv]) if machine else None
    code = 0
    try:
        args = parser.parse_intermixed_args(argv)
        if args.action in SCHEDULE_EDIT_ACTIONS and args.value is None:
            raise CommandInputError("日付または授業の番号を指定してください。")
        if args.action not in SCHEDULE_EDIT_ACTIONS and args.value is not None:
            parser.error("この操作に日付や番号は指定できません。")
        if machine and args.action in ("install", "remove"):
            raise CommandInputError("--json は install または remove と同時に指定できません。")
        _run_schedule_command(args, payload)
    except (EOFError, KeyboardInterrupt) as exc:
        if payload is None:
            return _handle_interrupt(exc)
        code = report_error(payload, exc, "処理を中断しました。")
    except (CommandInputError, ScheduleSyncError) as exc:
        if payload is None:
            print(str(exc), file=sys.stderr)
            return 1
        code = report_error(payload, exc, str(exc))
    except (ScheduleError, ConfigurationError, UpdateError, OSError, TypeError, ValueError, OverflowError) as exc:
        if payload is None and args.action in ("status", "install", "remove"):
            if isinstance(exc, (TypeError, ValueError, OverflowError)):
                raise
            print(f"自動実行を設定できません: {exc}", file=sys.stderr)
            return 1
        message = "予定を処理できません。schedule.json とファイルのアクセス権を確認してください。"
        if isinstance(exc, ScheduleError) and str(exc).startswith(("同じ曜日・開始時刻", "受付時間が重なります")):
            message = "有効な授業の時刻が重なっています。att schedule list で予定を確認してください。"
        if payload is None:
            print(message, file=sys.stderr)
            return 1
        code = report_error(payload, exc, message)
    if payload is not None:
        write_json(payload)
    return code


def _execute_attendance(
    config: dict,
    base: Path,
    args,
    room: str,
    route: str,
    logger,
    expected_course: str | None = None,
    expected_start: str | None = None,
) -> str:
    student_id, password = get_credentials(
        config, base / "config.json", interactive=not (args.scheduled or args.json), username=args.user,
    )
    if not args.json:
        print(f"ユーザー: {config['_active_username']}（学生番号: {student_id}）")
    try:
        from src.browser import open_page
        from src.attendance import run_attendance
        logger.info("段階=ブラウザ起動")
        with open_page(config) as page:
            return run_attendance(page, config, student_id, password, room, route, logger, expected_course, expected_start)
    finally:
        del password


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "schedule":
        return schedule_command(argv[1:])
    if argv and argv[0] == "log":
        from src.log_history import log_command
        return log_command(_resolve_base, argv[1:])
    if argv and argv[0] == "user":
        from src.user_commands import user_command
        try:
            return user_command(_resolve_base(), argv[1:])
        except (UpdateError, OSError) as exc:
            print(f"ユーザー設定を開けません: {exc}", file=sys.stderr)
            return 1
    machine = wants_json(argv)
    if machine:
        payload = attendance_payload(argv)
        try:
            args = _attendance_arguments(argv, JsonArgumentParser)
            payload["command"] = "check" if args.check else "register"
            if args.ui or args.demo or args.scheduled or args.user is not None:
                raise CommandInputError("--json は既定ユーザー専用です。--ui・--demo・--scheduled・--user と同時に指定できません。")
            if args.room is None:
                raise CommandInputError("--json では教室番号を指定してください。")
            code = _run_attendance_command(_resolve_base(), args, payload)
        except (CommandInputError, UpdateError, OSError) as exc:
            message = str(exc) if isinstance(exc, CommandInputError) else "設定フォルダまたはログを準備できません。"
            code = report_error(payload, exc, message)
        except KeyboardInterrupt as exc:
            code = report_error(payload, exc, "処理を中断しました。")
        write_json(payload)
        return code

    args = _attendance_arguments(argv, argparse.ArgumentParser)
    try:
        base = _resolve_base(initialize=not args.demo)
    except (UpdateError, OSError) as exc:
        print(f"設定フォルダを準備できません: {exc}", file=sys.stderr)
        return 1
    if args.ui:
        from src.terminal_ui import launch_ui
        return launch_ui(base, args.room, args.demo, args.check, args.user)
    if not args.scheduled and sys.stdout.isatty():
        from src.terminal_layout import print_logo

        print_logo(sys.stdout)
    return _run_attendance_command(base, args)


def _attendance_arguments(argv, parser_class):
    parser = parser_class(prog="att", description="大学の出席画面を確認・登録します。")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.add_argument("room", nargs="?", help="教室番号（例: 642、731、7301）。省略時は入力します。")
    parser.add_argument("--check", action="store_true", help="登録せずに状態だけ確認します。")
    parser.add_argument("--ui", action="store_true", help="ターミナル内に出席確認画面を開きます。")
    parser.add_argument("--demo", action="store_true", help="接続せずに出席確認画面を試します。")
    parser.add_argument("--user", metavar="NAME", help="登録済みのユーザーネームを指定します。省略時は既定ユーザー。")
    parser.add_argument("--scheduled", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true", help="既定ユーザーの出席結果を対話入力なしで JSON 出力します。")
    parser.epilog = "更新内容: att update --notes ／ 更新: att update ／ 更新前の版に戻す: att update --rollback"
    args = parser.parse_args(argv)
    # --json は完全な綴りだけを受け付け、従来のオプションの略記は維持する。
    if args.json and not wants_json(argv):
        parser.error("--json は省略せずに指定してください。")
    if args.demo and not args.ui:
        parser.error("--demo は --ui と一緒に指定してください。")
    if args.scheduled and args.user:
        parser.error("自動実行は既定ユーザーを使います。att user use で変更してください。")
    if (args.demo or args.ui) and args.scheduled:
        parser.error("画面モードと自動実行は同時に指定できません。")
    return args


def _machine_attendance_error(exc: Exception) -> str:
    """例外の本文の代わりに、機械実行で案内できる対処を返す。"""
    if isinstance(exc, ConfigurationError):
        return "config.json を確認してください。"
    if isinstance(exc, CredentialError):
        return "既定ユーザーと Keychain の保存パスワードを確認してください。att user add または att user password で設定できます。"
    if isinstance(exc, RoomError):
        return "教室番号は3桁または7号館の4桁番号で指定してください。"
    if isinstance(exc, ModuleNotFoundError):
        return "依存パッケージがありません。README.md のセットアップを確認してください。"
    if isinstance(exc, TimeoutError) or type(exc).__name__ == "TimeoutError":
        return "画面操作がタイムアウトしました。ログの直前の段階を確認してください。"
    return "出席処理を停止しました。通信または画面状態を確認してください。"


def _run_attendance_command(base: Path, args, payload: dict | None = None) -> int:
    started = time.monotonic()
    logger = setup_logging(base)
    run_id = f" run_id={uuid4().hex}"
    log_suffix = f" user_key=unknown{run_id}" if args.user is not None else run_id
    logger.info("起動 version=%s%s", VERSION, run_id)
    try:
        config = load_config(base / "config.json")
        try:
            user = select_user(config, args.user)
        except ConfigurationError:
            user = None
        if user is not None:
            log_suffix = f" user_key={log_user_key(user)}{run_id}"
        if log_suffix != run_id:
            logger.info("実行ユーザーを特定%s", log_suffix)
        if payload is not None:
            payload.update(public_user(user))
        if args.check:
            config["dry_run"] = True
        dry_run = bool(config.get("dry_run", False))
        if args.scheduled:
            if args.room is not None:
                raise ScheduleError("自動実行では教室番号を直接指定できません。")
            schedule = load_schedule(base / "schedule.json")
            now = datetime.now().astimezone()
            claim_ctx = (
                nullcontext((due_scheduled_course(base, schedule, now, record=False), None))
                if dry_run
                else claim_scheduled_run(base, schedule, now)
            )
            with claim_ctx as (course, commit):
                if course is None:
                    result = "予定時間外（出席操作なし）"
                    logger.info("結果=%s%s", result, log_suffix)
                    print(f"結果: {result}")
                    return 0
                room, route = course["room"], course["route"]
                expected_course = course["course_name"]
                expected_start = course["start_time"]
                logger.info("自動実行対象 開始=%s 教室=%s", expected_start, room)
                result = _execute_attendance(config, base, args, room, route, logger, expected_course, expected_start)
                if commit is not None and not dry_run and result in _CONSUMING_RESULTS:
                    commit()
        else:
            room, route = parse_room(args.room) if args.room is not None else ask_room()
            if payload is not None:
                payload["room"] = room
                if user is not None:
                    print(f"ユーザー: {payload['user']}（学生番号: {payload['student_id_masked']}）", file=sys.stderr)
            result = _execute_attendance(config, base, args, room, route, logger)
        if payload is not None:
            status = _ATTENDANCE_STATUSES.get(result)
            if status is None:
                raise AttendanceError("想定外の出席結果です。")
            payload.update(result=result, status=status)
        logger.info("結果=%s 所要時間=%.1f秒%s", result, time.monotonic() - started, log_suffix)
        print(f"結果: {result}", file=sys.stderr if payload is not None else sys.stdout)
        return 0
    except (EOFError, KeyboardInterrupt) as exc:
        if payload is not None:
            payload.update(ok=False, error={
                "type": type(exc).__name__,
                "message": "処理を中断しました。" if isinstance(exc, KeyboardInterrupt) else "入力を中断しました。",
            })
        return _handle_interrupt(exc, logger, started, log_suffix=log_suffix)
    except Exception as exc:
        if payload is not None:
            message = _machine_attendance_error(exc)
            logger.error("失敗 種別=%s 理由=%s%s", type(exc).__name__, message, log_suffix)
            report_error(payload, exc, message)
        elif isinstance(exc, (ConfigurationError, CredentialError, AttendanceError, RoomError, ScheduleError)):
            logger.error("失敗 種別=%s 理由=%s%s", type(exc).__name__, safe_text(str(exc)), log_suffix)
            print(f"処理を停止しました: {exc}", file=sys.stderr)
        elif isinstance(exc, ModuleNotFoundError):
            logger.error("依存パッケージ不足%s", log_suffix)
            print(f"依存パッケージがありません: {exc.name}。README.md のセットアップを確認してください。", file=sys.stderr)
        elif type(exc).__name__ == "TimeoutError":
            logger.error("失敗 種別=%s%s", type(exc).__name__, log_suffix)
            print("画面操作がタイムアウトしました。logs の直前の『段階』を確認してください。", file=sys.stderr)
        else:
            # Playwright の例外にはURLや画面内容が含まれ得るため本文は記録しない。
            logger.error("失敗 種別=%s%s", type(exc).__name__, log_suffix)
            print("処理を停止しました。通信または画面状態を確認し、logs を参照してください。", file=sys.stderr)
    logger.info("異常終了 所要時間=%.1f秒%s", time.monotonic() - started, log_suffix)
    return 1
