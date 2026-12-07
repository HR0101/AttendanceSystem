"""外部サービスを使わず、機械可読 CLI と予定・ログの境界を確認する。"""

import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from datetime import date, datetime
from pathlib import Path
from unittest.mock import Mock, patch

import main
from src import scheduler, updater
from src.credentials import CredentialError
from src.verification import AttendanceError
from src.version import VERSION


_ROOT = Path(__file__).resolve().parents[1]
_CONFIG = {
    "login_url": "https://example.test/attendance/login",
    "top_url": "https://example.test/attendance/top",
    "browser": {"headless": True, "timeout_ms": 15000},
    "users": [{"username": "架空の学生", "student_id": "FAKE001"}, {"username": "別の学生", "student_id": "FAKE002"}],
    "default_user": "架空の学生",
}
_COURSE = {
    "weekday": "mon", "start_time": "14:00", "room": "642", "course_name": "架空の演習",
    "register_time": "14:05", "register_until": "14:15",
}
_SCHEDULE = {
    "active_from": "2026-12-01", "active_until": "2027-02-01",
    "courses": [_COURSE, dict(_COURSE, enabled=False, room="731", course_name="無効な授業")],
}


class FixedDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 7)


class MachineCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.config = self.base / "config.json"
        self.config.write_text(json.dumps(_CONFIG), encoding="utf-8")
        self.schedule = self.base / "schedule.json"
        scheduler.save_schedule(self.schedule, _SCHEDULE)
        resolver = patch.object(main, "_resolve_base", return_value=self.base)
        resolver.start()
        self.addCleanup(resolver.stop)

    def invoke(self, *args):
        output, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(stderr):
            code = main.main(list(args))
        return code, output.getvalue(), stderr.getvalue()

    def invoke_json(self, *args, code=0):
        actual, stdout, stderr = self.invoke(*args, "--json")
        self.assertEqual(actual, code, (stdout, stderr))
        self.assertEqual(len(stdout.splitlines()), 1, stdout)
        self.assertTrue(stdout.endswith("\n"))
        self.assertNotIn("\\u", stdout)
        data = json.loads(stdout)
        self.assertEqual(data["ok"], code == 0)
        self.assertEqual(data["version"], VERSION)
        return data, stderr

    def test_attendance_results_and_default_user(self):
        results = {
            "出席登録成功": "registered",
            "出席済み": "already",
            "出席受付対象なし（受付時間外の可能性・出席操作なし）": "not_open",
            "履修登録なし（出席操作なし）": "not_enrolled",
            "履修登録なし・出席済み表示（仮登録の可能性、要確認）": "needs_review",
            "履修登録なし（登録後に警告を検出・要確認）": "needs_review",
            "未出席（確認のみ）": "checked",
        }
        for result, status in results.items():
            with self.subTest(status=status), patch("main.setup_logging", return_value=Mock()), \
                    patch("src.credentials.keychain_backend", return_value=Mock(get_password=Mock(return_value="fake-secret"))), \
                    patch("src.browser.open_page", return_value=nullcontext(Mock())), \
                    patch("src.attendance.run_attendance", return_value=result) as attend, \
                    patch("builtins.input", side_effect=AssertionError), patch("getpass.getpass", side_effect=AssertionError):
                args = ("--check", "７３０１") if status == "checked" else ("７３０１",)
                data, stderr = self.invoke_json(*args)
                self.assertEqual(data["status"], status)
                self.assertEqual(data["result"], result)
                self.assertEqual(data["command"], "check" if status == "checked" else "register")
                self.assertEqual(data["room"], "731")
                self.assertEqual(data["student_id_masked"], "FAKE****")
                self.assertEqual(data["user"], "架空の学生")
                self.assertNotIn("error", data)
                self.assertIn(result, stderr)
                self.assertNotIn("FAKE001", stderr)
                self.assertEqual(attend.call_args.args[2:6], ("FAKE001", "fake-secret", "731", "7301"))
                self.assertEqual(bool(attend.call_args.args[1].get("dry_run")), status == "checked")

    def test_missing_password_and_errors_do_not_leak(self):
        with patch("main.setup_logging", return_value=Mock()) as setup, \
                patch("src.credentials.keychain_backend", return_value=Mock(get_password=Mock(return_value=None))), \
                patch("getpass.getpass", side_effect=AssertionError), patch("src.browser.open_page") as browser:
            data, stderr = self.invoke_json("--check", "642", code=1)
            self.assertEqual(data["error"]["type"], "CredentialError")
            self.assertIn("Keychain", stderr)
            browser.assert_not_called()
        for exc, code in (
            (AttendanceError("secret FAKE001 <html> https://example.test/private"), 1),
            (CredentialError("secret FAKE001"), 1),
            (RuntimeError("secret FAKE001"), 1),
            (KeyboardInterrupt(), 130),
            (EOFError(), 1),
        ):
            with self.subTest(exc=type(exc)), patch("main.setup_logging", return_value=setup.return_value), \
                    patch("main.get_credentials", side_effect=exc):
                data, stderr = self.invoke_json("642", code=code)
                self.assertEqual(data["status"], "error")
                self.assertEqual(data["error"]["type"], type(exc).__name__)
                self.assertNotIn("secret", str(data) + stderr + str(setup.return_value.mock_calls))
                self.assertNotIn("FAKE001", str(data) + stderr + str(setup.return_value.mock_calls))

    def test_json_for_invalid_arguments_and_legacy_usernames(self):
        with patch("main.load_config") as config:
            for args in ((), ("642", "--ui"), ("642", "--demo"), ("642", "--scheduled"),
                         ("642", "--user", "FAKE002"), ("642", "--bogus=https://example.test")):
                data, stderr = self.invoke_json(*args, code=1)
                self.assertEqual(data["error"]["type"], "CommandInputError")
                self.assertNotIn("example.test", str(data) + stderr)
            config.assert_not_called()
        with patch("main.setup_logging", return_value=Mock()), \
                patch("main.load_config", return_value={"student_id": "FAKE001"}), \
                patch("main.get_credentials", side_effect=CredentialError("missing password")):
            data, stderr = self.invoke_json("642", code=1)
        self.assertEqual(data["user"], "FAKE****")
        self.assertNotIn("FAKE001", stderr)

    def test_schedule_status_keeps_text_and_masks_json(self):
        with patch("src.scheduler.agent_path", return_value=self.base / "agent.plist"), \
                patch("src.scheduler.has_stored_password", return_value=True) as check, \
                patch("src.scheduler._today", return_value=FixedDate.today()):
            existing = scheduler.format_schedule_diagnostics(scheduler.schedule_diagnostics(
                self.base, scheduler.load_schedule(self.schedule), installed=False,
            ))
            self.assertEqual(self.invoke("schedule", "status"), (0, "\n".join(existing) + "\n", ""))
            data, stderr = self.invoke_json("schedule", "status")
        diag = data["diagnostics"]
        self.assertEqual(diag["today"], "2026-12-07")
        self.assertEqual(diag["agent"]["state"], "uninstalled")
        self.assertTrue(diag["keychain_ok"])
        self.assertEqual(diag["user"], "架空の学生")
        self.assertEqual(diag["student_id_masked"], "FAKE****")
        self.assertNotIn("FAKE001", str(data))
        self.assertEqual(stderr, "")
        check.assert_called_with("FAKE001")

    def test_list_today_next_use_file_order_and_scheduler_time(self):
        schedule = scheduler.load_schedule(self.schedule)
        with patch("src.schedule_commands.date", FixedDate), \
                patch("src.schedule_commands.next_scheduled_run", wraps=lambda schedule: scheduler.next_scheduled_run(
                    schedule, datetime(2026, 12, 7, 10, 0),
                )) as upcoming:
            data, _ = self.invoke_json("schedule", "list")
            self.assertEqual([c["number"] for c in data["courses"]], [1, 2])
            self.assertEqual(data["courses"][0]["registration_range"], ["14:05", "14:15"])
            self.assertIsNone(data["courses"][0]["registration_time"])
            self.assertFalse(data["courses"][1]["enabled"])
            self.assertIn("休講日 なし", self.invoke("schedule", "list")[1])
            today, _ = self.invoke_json("schedule", "today")
            expected = scheduler.registration_time(schedule["courses"][0], FixedDate.today())
            self.assertEqual(today["courses"][0]["registration_time"], expected)
            result, _ = self.invoke_json("schedule", "next")
            upcoming.assert_called_once()
            self.assertEqual(result["next"]["course"]["number"], 1)
            self.assertIn(f"2026-12-07T{expected}", result["next"]["run_at"])
            with patch("src.schedule_commands.agent_installed", return_value=False):
                self.invoke_json("schedule", "skip", "12/7")
            self.assertEqual(self.invoke_json("schedule", "today")[0]["status"], "blackout")
            scheduler.save_schedule(self.schedule, dict(_SCHEDULE, active_from="2026-12-08"))
            self.assertEqual(self.invoke_json("schedule", "today")[0]["status"], "out_of_period")

    def test_skip_dates_and_course_changes_resync_only_when_needed(self):
        with patch("src.schedule_commands.agent_installed", return_value=True), \
                patch("src.schedule_commands.install_agent") as install, \
                patch("src.schedule_commands.remove_agent") as remove:
            skipped, _ = self.invoke_json("schedule", "skip", "1/4")
            self.assertEqual(skipped["date"], "2027-01-04")
            self.assertEqual(skipped["agent_sync"], "updated")
            self.assertIn(date(2027, 1, 4), install.call_args.args[1]["blackout_dates"])
            before = self.schedule.stat().st_ino
            code, stdout, stderr = self.invoke("schedule", "skip", "--json", "2027-01-04")
            self.assertEqual(code, 0, stderr)
            self.assertFalse(json.loads(stdout)["changed"])
            self.assertEqual(before, self.schedule.stat().st_ino)
            install.assert_called_once()
            self.assertTrue(self.invoke_json("schedule", "unskip", "1-4")[0]["changed"])
            self.assertFalse(self.invoke_json("schedule", "unskip", "1/4")[0]["changed"])
            for args in (("skip", "2/30"), ("skip", "2027-04-01"), ("skip", "20270104"), ("enable", "0"), ("disable", "3")):
                before = self.schedule.read_bytes()
                self.assertEqual(self.invoke_json("schedule", *args, code=1)[0]["error"]["type"], "CommandInputError")
                self.assertEqual(before, self.schedule.read_bytes())
            self.assertEqual(self.invoke_json("schedule", "disable", "1")[0]["agent_sync"], "stopped")
            self.assertEqual(remove.call_count, 1)
            self.assertTrue(self.invoke_json("schedule", "enable", "2")[0]["enabled"])
            self.assertEqual(install.call_count, 3)
            self.assertFalse(scheduler.load_schedule(self.schedule)["courses"][0]["enabled"])

    def test_schedule_invalid_enable_and_saved_but_sync_failed(self):
        with patch("src.schedule_commands.agent_installed", return_value=True), \
                patch("src.schedule_commands.install_agent", side_effect=OSError("private-detail")) as install:
            before = self.schedule.read_bytes()
            error, _ = self.invoke_json("schedule", "enable", "2", code=1)
            self.assertEqual(error["error"]["type"], "ScheduleError")
            self.assertEqual(self.schedule.read_bytes(), before)
            install.assert_not_called()
            data, stderr = self.invoke_json("schedule", "skip", "12/7", code=1)
            self.assertEqual(data["agent_sync"], "failed")
            self.assertTrue(data["changed"])
            self.assertIn(date(2026, 12, 7), scheduler.load_schedule(self.schedule)["blackout_dates"])
            self.assertNotIn("private-detail", stderr)

    def test_schedule_yearless_date_must_be_unambiguous(self):
        scheduler.save_schedule(self.schedule, dict(_SCHEDULE, active_from="2026-01-01", active_until="2028-12-07"))
        with patch("src.schedule_commands.agent_installed", return_value=False):
            data, stderr = self.invoke_json("schedule", "skip", "12-7", code=1)
            self.assertEqual(data["error"]["type"], "CommandInputError")
            self.assertIn("複数", stderr)
            leap, _ = self.invoke_json("schedule", "skip", "2/29")
        self.assertEqual(leap["date"], "2028-02-29")

    def test_log_filters_users_groups_failures_and_masks_student_ids(self):
        logs = self.base / "logs"
        logs.mkdir()
        (logs / "attendance-2026-12-06.log").write_text(
            "2026-12-06 08:30:00,000 INFO 起動 version=0.3.4\n"
            "2026-12-06 08:30:02,000 INFO 結果=出席済み 所要時間=2.0秒\n", encoding="utf-8",
        )
        (logs / "attendance-2026-12-07.log").write_text(
            '2026-12-07 08:01:00,000 INFO 起動 version=0.3.4 user="別の学生"\n'
            "2026-12-07 08:01:01,000 INFO 結果=別ユーザーだけの結果\n"
            "2026-12-07 08:02:00,000 INFO 起動 version=0.3.4 user=架空の学生\n"
            "2026-12-07 08:02:01,000 ERROR 失敗 user=別の学生 種別=RuntimeError 理由=別ユーザーの理由\n"
            "2026-12-07 08:02:02,000 ERROR 失敗 種別=AttendanceError 理由=学籍番号 FAKE001 / 99X0000 の照合失敗\n"
            "2026-12-07 08:02:03,000 INFO 異常終了 所要時間=3.0秒\n"
            "2026-12-07 08:03:00,000 INFO 起動 version=0.3.4\n", encoding="utf-8",
        )
        data, _ = self.invoke_json("log")
        entries = data["entries"]
        self.assertEqual(data["limit"], 10)
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]["error"]["type"], "IncompleteRun")
        self.assertEqual(entries[1]["duration_seconds"], 3.0)
        self.assertEqual(entries[1]["error"]["type"], "AttendanceError")
        self.assertEqual(entries[1]["error"]["message"], "学籍番号 FAKE**** / 99X0**** の照合失敗")
        self.assertEqual(entries[2]["result"], "出席済み")
        self.assertEqual(self.invoke_json("log", "--limit", "1")[0]["entries"], entries[:1])
        self.assertEqual(self.invoke_json("log", "--limit", "101", code=1)[0]["error"]["type"], "CommandInputError")
        self.assertNotIn("別ユーザー", str(data))

    def test_log_handles_interleaving_and_ignores_alternate_user_runs(self):
        def credentials(config, path, *, interactive, username):
            user = main.select_user(config, username)
            config["_active_username"] = user["username"]
            return user["student_id"], "fake-password"

        def clean_logger():
            logger = logging.getLogger("attendance_tool")
            for handler in logger.handlers:
                handler.close()
            logger.handlers.clear()

        self.addCleanup(clean_logger)
        with patch("main.get_credentials", side_effect=credentials), \
                patch("src.browser.open_page", return_value=nullcontext(Mock())), \
                patch("src.attendance.run_attendance", side_effect=["出席済み", "出席登録成功"]):
            self.assertEqual(self.invoke("642", "--user", "別の学生")[0], 0)
            self.invoke_json("642")
        logfile = next((self.base / "logs").glob("attendance-*.log"))
        starts, users, final = [], [], []
        for line in logfile.read_text(encoding="utf-8").splitlines():
            if "起動 version=" in line:
                starts.append(line)
            elif "実行ユーザーを特定" in line:
                users.append(line)
            elif "結果=" in line:
                final.append(line)
        logfile.write_text("\n".join(starts + users + final[::-1]) + "\n", encoding="utf-8")
        entries = self.invoke_json("log")[0]["entries"]
        self.assertEqual([entry["result"] for entry in entries], ["出席登録成功"])

    def test_log_missing_directory_and_symlink(self):
        self.assertEqual(self.invoke_json("log")[0]["entries"], [])
        (self.base / "logs").symlink_to(self.base, target_is_directory=True)
        data, _ = self.invoke_json("log", code=1)
        self.assertIn(data["error"]["type"], {"NotADirectoryError", "OSError"})

    def test_startup_failure_has_single_safe_json(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(updater, "resolve_data_dir", side_effect=OSError("https://example.test/private")), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(updater.run_application(self.base, ["--check", "642", "--json"]), 1)
        self.assertEqual(len(stdout.getvalue().splitlines()), 1)
        self.assertEqual(json.loads(stdout.getvalue())["command"], "check")
        self.assertNotIn("example.test", stderr.getvalue())

    def test_real_launcher_log_with_devnull_and_utf8_output(self):
        # 本番の作業フォルダからは起動せず、アプリのコードだけを一時環境へコピーする。
        code_dir = self.base / "app"
        code_dir.mkdir()
        shutil.copytree(_ROOT / "src", code_dir / "src", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("att", "main.py", "requirements.txt"):
            shutil.copy2(_ROOT / name, code_dir / name)
        launcher_python = code_dir / ".venv" / "bin" / "python"
        launcher_python.parent.mkdir(parents=True)
        launcher_python.symlink_to(sys.executable)
        logs = self.base / "logs"
        logs.mkdir()
        (logs / "attendance-2026-12-07.log").write_text(
            "2026-12-07 14:05:00,000 INFO 起動 version=0.3.4\n"
            "2026-12-07 14:05:01,000 INFO 結果=出席済み 所要時間=1.0秒\n", encoding="utf-8",
        )
        env = {**os.environ, "ATTENDANCE_HOME": str(self.base), "ATTENDANCE_NO_UPDATE": "1",
               "ATTENDANCE_MANAGED_BY": "", "NO_COLOR": "1", "PYTHONIOENCODING": "ascii"}
        process = subprocess.run(
            [str(code_dir / "att"), "log", "--json"], cwd=code_dir,
            stdin=subprocess.DEVNULL, env=env, capture_output=True, check=False, timeout=15,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, b"")
        self.assertEqual(len(process.stdout.splitlines()), 1)
        self.assertEqual(json.loads(process.stdout)["entries"][0]["result"], "出席済み")
        self.assertIn("出席済み".encode(), process.stdout)


if __name__ == "__main__":
    unittest.main()
