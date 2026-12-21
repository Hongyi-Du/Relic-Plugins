"""Harness tests run in CI; never start a native application or provider."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, mock_open, patch

HERE = Path(__file__).resolve().parent


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


fixture = module("performance_fixture_tests", "fixture.py")
driver = module("performance_driver_tests", "run.py")


class DiagnosticStackSampling(unittest.TestCase):
    def sampler(self, output, *, diagnostic=True, client="windows", ci="true", platform="win32"):
        with patch.dict(os.environ, {"GITHUB_ACTIONS": ci, "RELIC_DOTNET_STACK": "dotnet-stack.exe",
                                     "RELIC_NATIVE_STACK": "Relic.NativeStack.exe"}), \
             patch.object(driver.sys, "platform", platform):
            return driver.DiagnosticStacks(client, diagnostic, output, 123)

    def test_normal_nonwindows_and_nonci_never_start_sampler(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(driver.subprocess, "Popen") as start:
            for options in ({"diagnostic": False}, {"client": "macos"}, {"ci": "false"}, {"platform": "linux"}):
                with self.subTest(options=options):
                    sampler = self.sampler(folder, **options)
                    sampler.trigger("UI failed")
                    sampler.tick()
                    sampler.close()
                    self.assertFalse(sampler.summary()["enabled"])
            start.assert_not_called()
            self.assertFalse((Path(folder) / "stacks").exists())

    def test_diagnostic_has_one_inflight_sampler_and_cleans_it_up(self):
        child = Mock(pid=456)
        child.poll.return_value = None
        child.wait.return_value = -1
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(driver.subprocess, "Popen", return_value=child) as start, \
             patch.object(driver.time, "monotonic", return_value=100), \
             patch.object(driver, "creation_flags", return_value=0x08000000):
            sampler = self.sampler(folder)
            sampler.tick()
            start.assert_not_called()
            sampler.trigger("UI failed")
            streams = list(sampler.files)
            for _ in range(5):
                sampler.trigger("another failed probe")
                sampler.tick()
            start.assert_called_once()
            self.assertEqual(start.call_args.args[0], ["Relic.NativeStack.exe", "--pid", "123"])
            self.assertEqual(start.call_args.kwargs["creationflags"], 0x08000000)
            self.assertEqual(start.call_args.kwargs["stdin"], driver.subprocess.DEVNULL)
            self.assertEqual(start.call_args.kwargs["env"]["RELIC_PERF_DIAGNOSTIC"], "true")
            child.wait.assert_not_called()
            sampler.close()
            child.kill.assert_called_once()
            child.wait.assert_called_once_with(timeout=1)
            self.assertTrue(all(stream.closed for stream in streams))
            self.assertIsNone(sampler.process)
            self.assertEqual(sampler.summary()["reports"][0]["stop_reason"], "measurement cleanup")
            self.assertTrue((Path(folder) / "stacks/sampling.json").exists())

    def test_report_deadline_kills_without_blocking_or_starting_another(self):
        child = Mock(pid=456)
        child.poll.return_value = None
        child.wait.return_value = -1
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(driver.subprocess, "Popen", return_value=child) as start, \
             patch.object(driver.time, "monotonic", return_value=100) as clock:
            sampler = self.sampler(folder)
            sampler.trigger("UI failed")
            clock.return_value = 105
            sampler.tick()
            clock.return_value = 115
            sampler.tick()
            child.kill.assert_called_once()
            child.wait.assert_not_called()
            start.assert_called_once()
            self.assertEqual(sampler.summary()["reports"][0]["stop_reason"], "per-report time limit")
            sampler.close()

    def test_report_count_and_total_capture_window_are_bounded(self):
        children = [Mock(pid=450 + index) for index in range(3)]
        for child in children:
            child.poll.return_value = 0
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(driver.subprocess, "Popen", side_effect=children) as start, \
             patch.object(driver.time, "monotonic", return_value=100) as clock:
            sampler = self.sampler(folder)
            sampler.trigger("UI failed")
            for second in range(101, 130):
                clock.return_value = second
                sampler.tick()
            sampler.close()
            self.assertEqual(start.call_count, 3)
            self.assertEqual(len(sampler.summary()["reports"]), 3)
            self.assertTrue(all(row["returncode"] == 0 for row in sampler.summary()["reports"]))
            self.assertEqual([row["capture_kind"] for row in sampler.reports], ["native", "native", "managed"])
            self.assertEqual(start.call_args_list[-1].args[0], ["dotnet-stack.exe", "report", "-p", "123"])
            self.assertTrue(sampler.reports[0]["stdout"].startswith("native-stack-"))
            self.assertTrue(sampler.reports[-1]["stdout"].startswith("managed-stack-"))

    def test_total_sampling_deadline_prevents_later_reports(self):
        child = Mock(pid=456)
        child.poll.return_value = 0
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(driver.subprocess, "Popen", return_value=child) as start, \
             patch.object(driver.time, "monotonic", return_value=100) as clock:
            sampler = self.sampler(folder)
            sampler.trigger("UI failed")
            clock.return_value = 115
            sampler.tick()
            clock.return_value = 120
            sampler.tick()
            sampler.close()
            start.assert_called_once()

    def test_pending_trigger_uses_observed_worker_timestamp(self):
        self.assertEqual(driver.pending_probe_ms({"unix_ms": 1250, "pending_since_unix_ms": 1000}), 250)
        self.assertEqual(driver.pending_probe_ms({"unix_ms": 1249, "pending_since_unix_ms": 1000}), 249)
        self.assertEqual(driver.pending_probe_ms({"unix_ms": 1250, "pending_since_unix_ms": 0}), 0)

    def test_diagnostic_dialog_samples_at_100_without_changing_acceptance_limit(self):
        child = Mock(pid=456)
        child.poll.return_value = 0
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(driver.subprocess, "Popen", return_value=child) as start:
            sampler = self.sampler(folder)
            sampler.observe_pending({"unix_ms": 1099, "pending_since_unix_ms": 1000, "action": "dialog: settings"})
            start.assert_not_called()
            sampler.observe_pending({"unix_ms": 1100, "pending_since_unix_ms": 1000, "action": "dialog: settings"})
            start.assert_called_once()
            self.assertEqual(sampler.summary()["trigger_details"], {
                "source": "pending_ui_probe", "action": "dialog: settings", "observed_pending_ms": 100,
                "sampling_threshold_ms": 100, "acceptance_ui_limit_ms": 250, "early_modal_sample": True,
                "early_presentation_sample": True})
            self.assertEqual(driver.UI_LIMIT_MS, 250)
            self.assertFalse(driver.observation_policy(True)["acceptance_eligible"])
            sampler.close()

    def test_diagnostic_other_actions_keep_250ms_sampling_threshold(self):
        with tempfile.TemporaryDirectory() as folder:
            for action in ("group: synthetic", "monkey dialog: settings", "pane: workspace"):
                with self.subTest(action=action):
                    sampler = self.sampler(folder)
                    with patch.object(sampler, "trigger") as trigger:
                        sampler.observe_pending({"unix_ms": 1100, "pending_since_unix_ms": 1000, "action": action})
                        sampler.observe_pending({"unix_ms": 1249, "pending_since_unix_ms": 1000, "action": action})
                        trigger.assert_not_called()
                        sampler.observe_pending({"unix_ms": 1250, "pending_since_unix_ms": 1000, "action": action})
                    trigger.assert_called_once()
                    self.assertEqual(trigger.call_args.args[1]["sampling_threshold_ms"], 250)
                    self.assertFalse(trigger.call_args.args[1]["early_modal_sample"])

    def test_diagnostic_startup_and_overview_capture_pending_work_before_it_ends(self):
        with tempfile.TemporaryDirectory() as folder:
            for action in ("initial organization load", "pane: overview"):
                with self.subTest(action=action):
                    sampler = self.sampler(folder)
                    with patch.object(sampler, "trigger") as trigger:
                        sampler.observe_pending({"unix_ms": 1099, "pending_since_unix_ms": 1000, "action": action})
                        trigger.assert_not_called()
                        sampler.observe_pending({"unix_ms": 1100, "pending_since_unix_ms": 1000, "action": action})
                    trigger.assert_called_once()
                    details = trigger.call_args.args[1]
                    self.assertEqual(details["sampling_threshold_ms"], 100)
                    self.assertEqual(details["acceptance_ui_limit_ms"], 250)
                    self.assertTrue(details["early_presentation_sample"])
                    self.assertFalse(details["early_modal_sample"])
                    self.assertFalse(driver.observation_policy(True)["acceptance_eligible"])

    def test_normal_nonci_and_nonwindows_never_sample_early_dialogs(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(driver.subprocess, "Popen") as start:
            for options in ({"diagnostic": False}, {"ci": "false"}, {"client": "macos"}, {"platform": "linux"}):
                with self.subTest(options=options):
                    sampler = self.sampler(folder, **options)
                    for action in ("dialog: settings", "initial organization load", "pane: overview"):
                        sampler.observe_pending({"unix_ms": 1100, "pending_since_unix_ms": 1000, "action": action})
                    self.assertIsNone(sampler.summary()["trigger_details"])
                    sampler.close()
            start.assert_not_called()


class SnapshotReads(unittest.TestCase):
    def test_windows_reader_shares_read_write_and_delete(self):
        kernel = Mock()
        kernel.CreateFileW.return_value = 123
        crt = SimpleNamespace(open_osfhandle=Mock(return_value=456))
        with patch.object(driver.ctypes, "WinDLL", return_value=kernel, create=True), \
             patch.dict("sys.modules", {"msvcrt": crt}):
            self.assertEqual(driver.windows_snapshot_fd("heartbeat.json", os.O_RDONLY), 456)
        kernel.CreateFileW.assert_called_once_with("heartbeat.json", 0x80000000, 0x7, None, 3, 0x80, None)
        crt.open_osfhandle.assert_called_once_with(123, os.O_RDONLY)
        kernel.CloseHandle.assert_not_called()

    def test_conversion_failure_closes_only_untransferred_handle(self):
        kernel = Mock()
        kernel.CreateFileW.return_value = 123
        crt = SimpleNamespace(open_osfhandle=Mock(side_effect=OSError("invalid descriptor")))
        with patch.object(driver.ctypes, "WinDLL", return_value=kernel, create=True), \
             patch.dict("sys.modules", {"msvcrt": crt}):
            with self.assertRaises(OSError):
                driver.windows_snapshot_fd("heartbeat.json", os.O_RDONLY)
        kernel.CloseHandle.assert_called_once_with(123)

    def test_json_reader_uses_shared_opener_on_windows(self):
        mocked = mock_open(read_data='{"sequence":7}')
        with patch.object(driver, "os", SimpleNamespace(name="nt")), patch("builtins.open", mocked):
            self.assertEqual(driver.read_json("heartbeat.json"), {"sequence": 7})
        mocked.assert_called_once_with("heartbeat.json", encoding="utf-8-sig", opener=driver.windows_snapshot_fd)
        mocked.return_value.__exit__.assert_called_once()

    def test_windows_transient_snapshot_permission_error_retries(self):
        mocked = mock_open(read_data='{"sequence":8}')
        mocked.side_effect = [PermissionError("snapshot replacement in progress"), mocked.return_value]
        with patch.object(driver, "os", SimpleNamespace(name="nt")), patch("builtins.open", mocked), \
             patch.object(driver.time, "sleep") as sleep:
            self.assertEqual(driver.read_json("heartbeat.json"), {"sequence": 8})
        self.assertEqual(mocked.call_count, 2)
        sleep.assert_called_once_with(.002)

    def test_windows_persistent_snapshot_permission_error_still_fails(self):
        with patch.object(driver, "os", SimpleNamespace(name="nt")), \
             patch("builtins.open", side_effect=PermissionError("persistent denial")) as opened, \
             patch.object(driver.time, "sleep") as sleep:
            with self.assertRaises(PermissionError):
                driver.read_json("heartbeat.json")
        self.assertEqual(opened.call_count, 10)
        self.assertEqual(sleep.call_count, 9)
        self.assertTrue(all(call.args == (.002,) for call in sleep.call_args_list))

    def test_nonwindows_permission_errors_are_not_retried(self):
        with patch.object(driver, "os", SimpleNamespace(name="posix")), \
             patch("builtins.open", side_effect=PermissionError("persistent denial")) as opened, \
             patch.object(driver.time, "sleep") as sleep:
            with self.assertRaises(PermissionError):
                driver.read_json("heartbeat.json")
        opened.assert_called_once()
        sleep.assert_not_called()


class SyntheticStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.directory.name)
        cls.environment = patch.dict(os.environ, {
            "RELIC_HOME": str(cls.folder / "relic"), "RELIC_LANG": "zh-CN",
            "CLAUDE_CONFIG_DIR": str(cls.folder / "claude"), "CODEX_HOME": str(cls.folder / "codex")})
        cls.environment.start()
        cls.store, cls.data = fixture.seed(cls.folder)

    @classmethod
    def tearDownClass(cls):
        cls.environment.stop()
        cls.directory.cleanup()

    def test_realistic_counts_and_synthetic_boundary(self):
        counts = self.data["counts"]
        self.assertEqual(counts["organizations"], 13)
        self.assertEqual(counts["members"], 90)
        self.assertEqual(counts["messages"], 12310)
        self.assertEqual(counts["tasks"], 420)
        self.assertGreaterEqual(counts["events"], 590)
        self.assertGreater(counts["max_body_chars"], 4000)
        self.assertGreater(counts["long_markdown_messages"], 500)
        self.assertTrue(Path(self.store.path).is_relative_to(self.folder))

    def test_real_chat_paging_reaches_every_historical_group_message(self):
        from app import views
        org = self.data["orgs"][0]
        cursor = None
        ids = set()
        pages = 0
        while True:
            page = views.chat(self.store, org["id"], limit=1000, before=cursor, lang="zh-CN")
            messages = [item for item in page["items"] if isinstance(item["id"], int)]
            self.assertLessEqual(len(messages), 1000)
            self.assertTrue(messages)
            new_ids = {item["id"] for item in messages}
            self.assertFalse(ids.intersection(new_ids))
            ids.update(new_ids)
            pages += 1
            if not page["more"]:
                break
            cursor = min(new_ids)
            self.assertLess(pages, 10)
        self.assertEqual(len(ids), 5500)
        self.assertEqual(pages, 6)
        self.assertEqual(min(ids), org["first_group_message_id"])

    def test_every_private_chat_and_huge_metadata_use_real_views(self):
        from app import views
        for org in self.data["orgs"]:
            for member in org["members"]:
                result = views.chat(self.store, org["id"], kind="private", member=member, limit=1000, lang="zh-CN")
                self.assertEqual(len(result["items"]), 24, (org["id"], member))
                self.assertFalse(result["more"])
        largest = self.store.get(self.data["orgs"][0]["id"])
        self.assertEqual(len(largest["members"]), 42)
        self.assertEqual(len(largest["tasks"]), 180)
        self.assertEqual(len(largest["protocols"]), 12)


class CompleteFixture(unittest.TestCase):
    def test_expected_chat_tails_count_everything_that_was_seeded(self):
        # From 2026-12-13 the research project was written after the tails were measured, so every run of all phases
        # failed open-every-chat and switch-chats on its organization's group chat, which the App drew correctly.
        from app import views
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with patch.dict(os.environ, {
                    "RELIC_HOME": str(folder / "relic"), "RELIC_LANG": "zh-CN",
                    "CLAUDE_CONFIG_DIR": str(folder / "claude"), "CODEX_HOME": str(folder / "codex")}):
                store, data = fixture.seed_all(folder)
                stale = []
                for org in data["orgs"]:
                    for member in (None, *org["members"]):
                        items = views.chat(store, org["id"], kind="private" if member else "group", member=member,
                                           limit=1000, lang="zh-CN")["items"]
                        shown = (items[-1]["id"], items[-1]["type"]) if items else (None, None)
                        expected = ((org["latest_private_item_ids"][member], org["latest_private_item_kinds"][member])
                                    if member else (org["latest_group_item_id"], org["latest_group_item_kind"]))
                        if expected != shown:
                            stale.append((org["id"], member, expected, shown))
        self.assertEqual(stale, [])


class IdleThreadObservation(unittest.TestCase):
    def snapshot(self, second, counters, describe_thread=None):
        native = Mock()
        native.threads.return_value = [SimpleNamespace(id=tid, user_time=user, system_time=system)
                                      for tid, user, system in counters]
        process = {"elapsed_seconds": second, "action": "idle-measure", "cpu_seconds": 100 + second * .03,
                   "rss_bytes": 100 * 1048576, "threads": len(counters)}
        original = dict(process)
        observed = driver.sample_idle_threads(native, "windows", "idle", process, 1, describe_thread)
        self.assertEqual(process, original)
        native.threads.assert_called_once_with()
        return observed, process

    def test_no_thread_query_outside_windows_idle(self):
        native = Mock()
        describe = Mock()
        for client, phase in (("macos", "idle"), ("windows", "history"), ("windows", None)):
            self.assertIsNone(driver.sample_idle_threads(native, client, phase, {}, describe_thread=describe))
        native.threads.assert_not_called()
        describe.assert_not_called()

    def test_thread_names_reach_ranking_without_changing_cpu(self):
        describe = Mock(return_value={"thread_description": ".NET Tiered Compilation Worker",
                                      "thread_description_status": "available"})
        observed = [self.snapshot(second, [(1, second * .01, 0)], describe)[0] for second in (0, 10)]
        report = driver.idle_thread_report(observed, 1)
        self.assertEqual(report["ranking"][0]["thread_description"], ".NET Tiered Compilation Worker")
        self.assertEqual(report["ranking"][0]["thread_description_status"], "available")
        self.assertAlmostEqual(report["observed_thread_cpu_seconds"], .1)

    def test_failed_name_lookup_keeps_successful_cpu_snapshot(self):
        describe = Mock(side_effect=OSError("synthetic lookup failure"))
        observed, _ = self.snapshot(1, [(1, .25, .125)], describe)
        self.assertNotIn("error", observed)
        self.assertEqual(observed["threads"][0]["cpu_seconds"], .375)
        self.assertEqual(observed["threads"][0]["thread_description_status"], "unavailable")
        self.assertIn("synthetic lookup failure", observed["threads"][0]["thread_description_error"])

    def name_probe(self):
        probe = object.__new__(driver.WindowsProbe)
        probe.pid, probe.thread_descriptions = 123, {}
        probe.kernel = Mock()
        probe.kernel.OpenThread.return_value = 77
        probe.kernel.GetProcessIdOfThread.return_value = 123
        return probe

    def test_thread_description_is_read_only_cached_and_released(self):
        for name in (".NET Tiered Compilation Worker", ""):
            with self.subTest(name=name):
                probe = self.name_probe()
                buffer = driver.ctypes.create_unicode_buffer(name)
                def read(handle, pointer):
                    pointer._obj.value = driver.ctypes.addressof(buffer)
                    return 0
                probe.kernel.GetThreadDescription.side_effect = read
                result = probe.describe_thread(321)
                self.assertEqual(result["thread_description"], name)
                self.assertEqual(result["thread_description_status"], "available" if name else "unnamed")
                self.assertEqual(probe.describe_thread(321), result)
                probe.kernel.OpenThread.assert_called_once_with(0x0800, False, 321)
                probe.kernel.GetThreadDescription.assert_called_once()
                probe.kernel.LocalFree.assert_called_once()
                self.assertEqual(probe.kernel.LocalFree.call_args.args[0].value, driver.ctypes.addressof(buffer))
                probe.kernel.CloseHandle.assert_called_once_with(77)

    def test_open_thread_failure_is_cached_without_querying_or_closing_invalid_handle(self):
        probe = self.name_probe()
        probe.kernel.OpenThread.return_value = 0
        with patch.object(driver.ctypes, "get_last_error", return_value=5, create=True):
            result = probe.describe_thread(321)
            self.assertEqual(probe.describe_thread(321), result)
        self.assertEqual(result["thread_description_status"], "unavailable")
        self.assertIn("winerror 5", result["thread_description_error"])
        probe.kernel.OpenThread.assert_called_once()
        probe.kernel.GetThreadDescription.assert_not_called()
        probe.kernel.LocalFree.assert_not_called()
        probe.kernel.CloseHandle.assert_not_called()

    def test_reused_thread_owned_by_another_process_is_not_read(self):
        probe = self.name_probe()
        probe.kernel.GetProcessIdOfThread.return_value = 456
        result = probe.describe_thread(321)
        self.assertIn("owner 456", result["thread_description_error"])
        self.assertEqual(probe.describe_thread(321), result)
        probe.kernel.OpenThread.assert_called_once()
        probe.kernel.GetThreadDescription.assert_not_called()
        probe.kernel.LocalFree.assert_not_called()
        probe.kernel.CloseHandle.assert_called_once_with(77)

    def test_failed_hresult_releases_resources_and_is_cached(self):
        probe = self.name_probe()
        buffer = driver.ctypes.create_unicode_buffer("unusable")
        def read(handle, pointer):
            pointer._obj.value = driver.ctypes.addressof(buffer)
            return -2147467259  # E_FAIL (0x80004005), as signed HRESULT on Windows.
        probe.kernel.GetThreadDescription.side_effect = read
        result = probe.describe_thread(321)
        self.assertIsNone(result["thread_description"])
        self.assertIn("0x80004005", result["thread_description_error"])
        self.assertEqual(probe.describe_thread(321), result)
        probe.kernel.GetThreadDescription.assert_called_once()
        probe.kernel.LocalFree.assert_called_once()
        probe.kernel.CloseHandle.assert_called_once_with(77)

    def test_ranks_external_deltas_and_keeps_the_original_whole_process_gate(self):
        observed, process = zip(*(self.snapshot(second, [(1, second * .01, 0), (2, 0, second * .02)])
                                  for second in range(12)))
        original_gate = driver.phase_resources("idle", process)
        report = driver.idle_thread_report(observed, 1)
        self.assertEqual(report["window_seconds"], 10)
        self.assertEqual([row["thread_id"] for row in report["ranking"]], [2, 1])
        self.assertAlmostEqual(report["ranking"][0]["observed_cpu_seconds"], .2)
        self.assertAlmostEqual(report["ranking"][1]["observed_cpu_seconds"], .1)
        self.assertTrue(report["ranking"][1]["is_ui_thread"])
        self.assertAlmostEqual(report["observed_thread_cpu_seconds"], .3)
        self.assertEqual(driver.phase_resources("idle", process), original_gate)
        self.assertAlmostEqual(original_gate["idle_one_core_percent"], 3)
        self.assertTrue(original_gate["errors"])
        self.assertTrue(report["cpu_time_not_subtracted"])

    def test_new_exited_and_reset_threads_are_not_fabricated_as_complete_cpu(self):
        observed = [self.snapshot(0, [(1, 5, 0), (2, 1, 0)])[0],
                    self.snapshot(1, [(1, 5.1, 0), (3, 4, 0)])[0],
                    self.snapshot(10, [(1, .1, 0), (3, 4.2, 0)])[0]]
        report = driver.idle_thread_report(observed, 1)
        self.assertEqual(report["intervals"][0]["appeared_thread_ids"], [3])
        self.assertEqual(report["intervals"][0]["disappeared_thread_ids"], [2])
        self.assertEqual(report["intervals"][1]["counter_reset_thread_ids"], [1])
        self.assertAlmostEqual(report["observed_thread_cpu_seconds"], .3)

    def test_failed_thread_snapshot_is_retained_as_unavailable_not_zero_work(self):
        native = Mock()
        native.threads.side_effect = PermissionError("synthetic access failure")
        failed = driver.sample_idle_threads(native, "windows", "idle",
                                             {"elapsed_seconds": 1, "action": "idle-measure"}, 1)
        self.assertNotIn("threads", failed)
        self.assertIn("PermissionError", failed["error"])
        observations = [self.snapshot(0, [(1, 0, 0)])[0], failed, self.snapshot(10, [(1, 1, 0)])[0]]
        report = driver.idle_thread_report(observations, 1)
        self.assertTrue(report["errors"])
        self.assertTrue(all("error" in row for row in report["intervals"]))
        self.assertEqual(report["ranking"], [])

    def test_visible_owned_window_identifies_its_actual_thread_without_launch(self):
        probe = object.__new__(driver.WindowsProbe)
        probe.pid, probe.handle, probe.thread_id = 123, 0, 0
        probe.user = Mock()
        probe.callback_type = lambda callback: callback
        def owner(handle, pid):
            pid._obj.value = 123
            return 321
        probe.user.GetWindowThreadProcessId.side_effect = owner
        probe.user.EnumWindows.side_effect = lambda callback, parameter: callback(777, parameter)
        probe.user.IsWindowVisible.return_value = True
        probe.user.IsHungAppWindow.return_value = False
        probe.user.SendMessageTimeoutW.return_value = 1
        with patch.object(driver.time, "monotonic", side_effect=[1, 1.001]):
            row = probe.sample()
        self.assertEqual(row["ui_thread_id"], 321)
        self.assertEqual(probe.thread_id, 321)
        self.assertEqual(row["hwnd"], 777)


class ActionLines(unittest.TestCase):
    def test_actions_of_a_stopped_phase_are_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            driver.keep_actions(output, "monkey")  # nothing written yet
            self.assertEqual(list(output.iterdir()), [])
            (output / "performance-actions.jsonl").write_text(
                '{"id": "monkey-0", "passed": true}\n{"id": "monkey-1", "passed": false, "error": "点不到"}\n{"id": "monk', encoding="utf-8")
            driver.keep_actions(output, "monkey")
            kept = json.loads((output / "performance-actions.json").read_text(encoding="utf-8"))
        self.assertEqual([a["id"] for a in kept["actions"]], ["monkey-0", "monkey-1"])
        self.assertEqual((kept["phase"], kept["errors"]), ("monkey", ["点不到"]))


class WatchdogPolicy(unittest.TestCase):
    def sample(self, second, rss=100 * 1048576, threads=30):
        return {"elapsed_seconds": second, "rss_bytes": rss, "threads": threads,
                "cpu_seconds": second / 20, "phase": "monkey"}

    def test_diagnostic_observation_is_explicit_and_not_acceptance(self):
        self.assertEqual(driver.observation_policy(), {
            "diagnostic": False, "acceptance_eligible": True, "failure_observation_seconds": 2})
        self.assertEqual(driver.observation_policy(True), {
            "diagnostic": True, "acceptance_eligible": False, "failure_observation_seconds": 30})
        self.assertEqual(driver.UI_LIMIT_MS, 250)

    def test_stable_cache_and_thread_pool_pass(self):
        rows = [self.sample(second, (100 + second % 9) * 1048576, 30 + second % 3) for second in range(181)]
        result = driver.resource_summary(rows)
        self.assertFalse(result["errors"])
        self.assertEqual(len(result["steady_windows"]), 3)

    def test_sustained_memory_and_thread_growth_fail(self):
        rows = [self.sample(second, (100 + second * 2) * 1048576, 30 + second // 5) for second in range(181)]
        errors = driver.resource_summary(rows)["errors"]
        self.assertTrue(any("RSS keeps climbing" in error for error in errors))
        self.assertTrue(any("thread count keeps climbing" in error for error in errors))

    def test_memory_that_is_given_back_is_not_growth(self):
        # the largest chat's whole history, loaded late in the second window and given back late in the third
        rows = [self.sample(second, (300 + (150 if 100 <= second < 140 else 0) + (50 if second >= 140 else 0)) * 1048576)
                for second in range(181)]
        result = driver.resource_summary(rows)
        self.assertEqual([w["rss_bytes"] // 1048576 for w in result["steady_windows"]], [300, 450, 450])
        self.assertFalse(result["errors"])

    def test_absolute_limits_fail_before_steady_state(self):
        result = driver.resource_summary([self.sample(0, driver.RSS_LIMIT + 1, driver.THREAD_LIMIT + 1)])
        self.assertEqual(len(result["errors"]), 2)

    def test_short_monkey_or_fake_history_cannot_satisfy_coverage(self):
        manifest = {"seconds": 180, "seed": 1729, "plan": [{"id": "history", "kind": "scroll-history", "org": "synthetic", "first_message_id": 1}]}
        receipt = {"actions": [{"id": "history", "passed": True, "history_complete": True, "oldest_message_id": 4501},
                               {"id": "monkey-0", "pointer_target": "sidebar", "click_events": 1},
                               {"id": "monkey-1", "pointer_target": "files", "click_events": 1}],
                   "random_seconds": 2, "random_actions": 2, "seed": 1729}
        errors = driver.coverage_errors(receipt, manifest)
        self.assertEqual(len(errors), 2)

    def test_model_only_monkey_receipts_fail_real_click_coverage(self):
        manifest = {"seconds": 180, "seed": 1729, "plan": []}
        receipt = {"actions": [{"id": "monkey-0", "kind": "group", "passed": True},
                               {"id": "monkey-1", "kind": "pane", "passed": True}],
                   "random_seconds": 180, "random_actions": 2, "seed": 1729}
        errors = driver.coverage_errors(receipt, manifest)
        self.assertEqual(sum("no observed native pointer click" in error for error in errors), 2)
        self.assertTrue(any("two distinct native targets" in error for error in errors))

    def test_observed_clicks_on_two_native_targets_pass_coverage(self):
        manifest = {"seconds": 180, "seed": 1729, "plan": []}
        receipt = {"actions": [{"id": "monkey-0", "pointer_target": "sidebar", "click_events": 1},
                               {"id": "monkey-1", "pointer_target": "files", "click_events": 2}],
                   "random_seconds": 180, "random_actions": 2, "seed": 1729}
        self.assertEqual(driver.coverage_errors(receipt, manifest), [])

    def test_every_monkey_action_requires_observed_click_and_target(self):
        for fields in ({"pointer_target": "", "click_events": 1},
                       {"pointer_target": "files", "click_events": 0},
                       {"pointer_target": "files", "click_events": True}):
            with self.subTest(fields=fields):
                receipt = {"actions": [{"id": "monkey-0", "pointer_target": "sidebar", "click_events": 1},
                                       {"id": "monkey-1", "pointer_target": "files", "click_events": 1},
                                       {"id": "monkey-2", **fields}], "random_actions": 3}
                self.assertTrue(any("monkey-2" in error for error in driver.monkey_click_errors(receipt)))

    def test_repeated_target_and_unbacked_monkey_count_fail(self):
        receipt = {"actions": [{"id": f"monkey-{index}", "pointer_target": "sidebar", "click_events": 1}
                               for index in range(2)], "random_actions": 3}
        errors = driver.monkey_click_errors(receipt)
        self.assertTrue(any("count does not match" in error for error in errors))
        self.assertTrue(any("two distinct native targets" in error for error in errors))

    def test_duplicate_monkey_receipt_cannot_count_twice(self):
        receipt = {"actions": [{"id": "monkey-0", "pointer_target": "sidebar", "click_events": 1},
                               {"id": "monkey-0", "pointer_target": "files", "click_events": 1}],
                   "random_actions": 2}
        self.assertTrue(any("reused" in error for error in driver.monkey_click_errors(receipt)))

    def test_action_plan_exercises_every_org_member_and_large_history(self):
        orgs = [{"id": f"org{index}", "members": ["one", "two"], "group_messages": 5500 if index == 0 else 50,
                 "first_group_message_id": index * 6000 + 1} for index in range(13)]
        plan = driver.action_plan({"orgs": orgs, "research": {"org": "org0", "results": 240}})
        self.assertEqual(len({row["id"] for row in plan}), len(plan))
        self.assertEqual(sum(row["kind"] == "private" for row in plan), 26)
        self.assertEqual(sum(row["kind"] == "scroll-history" for row in plan), 1)
        self.assertEqual({row["name"] for row in plan if row["kind"] == "menu"}, {"file", "edit", "view", "help"})
        self.assertEqual([row.get("orgs") for row in plan if row.get("name") == "chart"], [13])
        self.assertEqual([row.get("results") for row in plan if row.get("name") == "research"], [100])
        # Each opens another organization than the one before it, so a panel left behind shows.
        self.assertEqual([(row["org"], row["member"]) for row in plan if row["kind"] == "quick-member"],
                         [("org1", "one"), ("org2", "one"), ("org0", "one")])
        self.assertEqual([row["org"] for row in plan if row["kind"] == "group"][-1], "org0")

    def test_the_chart_has_to_draw_a_card_for_every_organization(self):
        manifest = {"seconds": 180, "seed": 1729, "plan": [{"id": "chart", "kind": "dialog", "name": "chart", "orgs": 13}]}

        def errors(cards):
            receipt = {"actions": [{"id": "chart", "passed": True, "chart_cards": cards},
                                   {"id": "monkey-0", "pointer_target": "sidebar", "click_events": 1},
                                   {"id": "monkey-1", "pointer_target": "files", "click_events": 1}],
                       "random_seconds": 180, "random_actions": 2, "seed": 1729}
            return driver.coverage_errors(receipt, manifest)

        self.assertEqual(errors(13), [])
        self.assertTrue(any("did not draw its cards" in error for error in errors(12)))

    def test_the_research_workbench_has_to_draw_its_results(self):
        manifest = {"seconds": 180, "seed": 1729, "phase": "workflows",
                    "plan": [{"id": "research", "kind": "dialog", "name": "research", "results": 100}]}

        def errors(items):
            receipt = {"actions": [{"id": "research", "passed": True, "research_items": items}], "seed": 1729}
            return [error for error in driver.coverage_errors(receipt, manifest) if "workbench" in error]

        self.assertEqual(errors(118), [])
        self.assertTrue(errors(1))


if __name__ == "__main__":
    unittest.main()
