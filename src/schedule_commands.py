"""CLI からの授業予定の参照と更新。"""

import re
from datetime import date
from pathlib import Path

from .cli_output import CommandInputError, public_user, safe_text
from .scheduler import (
    START_DELAY_MINUTES, WEEKDAYS, WEEKDAY_LABELS, ScheduleError, agent_installed,
    calendar_intervals, install_agent, load_schedule, next_scheduled_run, registration_time, remove_agent,
    save_schedule, schedule_lock, sync_saved_schedule, update_schedule, validate_schedule,
)


class ScheduleSyncError(ScheduleError):
    """予定の保存は成功したが自動実行への反映に失敗した場合。"""


def _day_in_period(value: str, active_from: date, active_until: date) -> date:
    """省略された年は授業期間内から一意に選ぶ。"""
    short = re.fullmatch(r"([0-9]{1,2})[/-]([0-9]{1,2})", value)
    try:
        if short:
            month, day = map(int, short.groups())
            date(2000, month, day)  # うるう日を含めて月日の形式を確認する。
        elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            parsed = date.fromisoformat(value)
            if active_from <= parsed <= active_until:
                return parsed
        else:
            raise ValueError
    except ValueError:
        raise CommandInputError("有効な日付を YYYY-MM-DD、M/D、または M-D で指定してください。") from None
    if short:
        found = None
        for year in range(active_from.year, active_until.year + 1):
            try:
                candidate = date(year, month, day)
            except ValueError:
                continue
            if active_from <= candidate <= active_until:
                if found is not None:
                    raise CommandInputError("授業期間内に同じ月日が複数あります。YYYY-MM-DD で指定してください。")
                found = candidate
        if found is not None:
            return found
    raise CommandInputError("授業期間内の日付を指定してください。")


def _course_fields(number: int, course: dict, on_date: date | None = None) -> dict:
    timing = registration_time(course, on_date)
    until = course["register_until"]
    if until and on_date is None:
        description = f"{timing}～{until}"
    elif not course["register_time"]:
        next_day = "翌日 " if timing < course["start_time"] else ""
        description = f"{next_day}{timing}（授業開始{START_DELAY_MINUTES}分後）"
    else:
        description = timing
    return {
        "number": number,
        "weekday": course["weekday"],
        "start_time": course["start_time"],
        "room": course["room"],
        "course_name": safe_text(course["course_name"]),
        "enabled": course["enabled"],
        "registration_time": None if until and on_date is None else timing,
        "registration_range": [course["register_time"], until] if until else None,
        "registration_description": description,
    }


def _course_line(course: dict) -> str:
    weekday = WEEKDAY_LABELS[WEEKDAYS[course["weekday"]]]
    state = "有効" if course["enabled"] else "無効"
    return (
        f'{course["number"]}. {weekday} {course["start_time"]} 教室 {course["room"]} '
        f'{course["course_name"]}（{state}） 登録 {course["registration_description"]}'
    )


def read_schedule_command(path: Path, action: str, payload: dict) -> list[str]:
    schedule = load_schedule(path)
    if action == "next":
        upcoming = next_scheduled_run(schedule)
        if upcoming is None:
            payload["next"] = None
            return ["今後の自動実行予定はありません。"]
        run_at, course = upcoming
        number = schedule["courses"].index(course) + 1
        fields = _course_fields(number, course, run_at.date())
        payload["next"] = {"run_at": run_at.astimezone().isoformat(timespec="minutes"), "course": fields}
        return [f'次回 {run_at:%Y-%m-%d %H:%M}　{fields["course_name"]}（教室 {fields["room"]}）']

    start, end = schedule["active_from"], schedule["active_until"]
    blackout = schedule["blackout_dates"]
    courses = enumerate(schedule["courses"], 1)
    if action == "list":
        rows = [_course_fields(number, course) for number, course in courses]
        dates = sorted(day.isoformat() for day in blackout)
        payload.update(active_from=start.isoformat(), active_until=end.isoformat(), blackout_dates=dates, courses=rows)
        return [f"授業期間 {start}～{end}", "休講日 " + ("、".join(dates) or "なし"),
                *([_course_line(course) for course in rows] or ["授業の登録はありません。"])]

    today = date.today()
    payload.update(date=today.isoformat(), status="scheduled", courses=[])
    if not start <= today <= end:
        payload["status"] = "out_of_period"
        return [f"{today} は授業期間外です。"]
    if today in blackout:
        payload["status"] = "blackout"
        return [f"{today} は休講日です。"]
    rows = [_course_fields(number, course, today) for number, course in courses
            if WEEKDAYS[course["weekday"]] == today.weekday()]
    payload.update(courses=rows, status="scheduled" if rows else "no_courses")
    return [f"{today} の授業", *([_course_line(course) for course in rows] or ["今日の授業はありません。"])]


def _edit_blackout(raw: dict, action: str, value: str, payload: dict) -> str:
    day = _day_in_period(value, date.fromisoformat(raw["active_from"]), date.fromisoformat(raw["active_until"]))
    value = day.isoformat()
    dates = set(raw["blackout_dates"])
    skip = action == "skip"
    changed = (value in dates) != skip
    if skip:
        dates.add(value)
        message = f"{value} を休講日に追加しました。" if changed else f"{value} は登録済みの休講日です。"
    else:
        dates.discard(value)
        message = f"{value} を休講日から削除しました。" if changed else f"{value} は休講日に登録されていません。"
    raw["blackout_dates"] = sorted(dates)
    payload.update(date=value, changed=changed)
    return message


def _edit_course(raw: dict, action: str, value: str, payload: dict) -> str:
    try:
        number = int(value) if re.fullmatch(r"[0-9]+", value) else 0
    except ValueError:
        number = 0
    if not 1 <= number <= len(raw["courses"]):
        raise CommandInputError("att schedule list に表示される授業の番号を指定してください。")
    course = raw["courses"][number - 1]
    enabled = action == "enable"
    changed = course["enabled"] != enabled
    course["enabled"] = enabled
    payload.update(number=number, enabled=enabled, changed=changed)
    state = "有効" if enabled else "無効"
    return f"{number} 番の授業を{state}にしました。" if changed else f"{number} 番の授業はすでに{state}です。"


def edit_schedule_command(base: Path, action: str, value: str, payload: dict) -> list[str]:
    path = base / "schedule.json"
    edit = _edit_blackout if action in ("skip", "unskip") else _edit_course
    message = ""
    change = {}

    def mutate(raw):
        nonlocal message
        message = edit(raw, action, value, change)
        return raw

    def save_if_changed(target, raw):
        return save_schedule(target, raw) if change["changed"] else validate_schedule(raw)

    with schedule_lock(path):
        schedule = update_schedule(path, mutate, writer=save_if_changed)
        payload.update(change, agent_sync="unchanged")
        if change["changed"]:
            try:
                if agent_installed(base):
                    payload["agent_sync"] = sync_saved_schedule(base, schedule, install=install_agent, remove=remove_agent)
                else:
                    payload["agent_sync"] = "inactive"
            except (ScheduleError, OSError) as exc:
                payload["agent_sync"] = "failed"
                repair = "install" if calendar_intervals(schedule["courses"]) else "remove"
                raise ScheduleSyncError(
                    f"予定は保存済みです。自動実行への反映に失敗しました。att schedule {repair} を実行してください。"
                ) from exc
    suffix = {
        "updated": "自動実行に反映しました。",
        "stopped": "有効な授業がなくなったため、自動実行を停止しました。",
    }.get(payload["agent_sync"])
    return [message, suffix] if suffix else [message]


def public_diagnostics(diagnostics: dict) -> dict:
    """診断値を JSON 形式にし、学籍番号と内部のエラー詳細を伏せる。"""
    diag = dict(diagnostics)
    user = diag["user"]
    diag.update(public_user(user))
    for key in ("today", "active_from", "active_until"):
        value = diag[key]
        diag[key] = value.isoformat() if isinstance(value, date) else value
    for key, message in {
        "schedule_error": "schedule.json を読み込めません。予定の設定を確認してください。",
        "config_error": "config.json を読み込めません。利用者設定を確認してください。",
        "user_error": "既定ユーザーを確認できません。att user list で確認してください。",
        "keychain_error": "Keychain を確認できません。保存パスワードとアクセス権を確認してください。",
    }.items():
        if diag[key]:
            diag[key] = message
    student_id = user["student_id"] if user else ""
    diag["agent"] = {
        key: safe_text(str(value), student_id) if isinstance(value, (str, Path)) else value
        for key, value in diag["agent"].items()
    }
    return diag
