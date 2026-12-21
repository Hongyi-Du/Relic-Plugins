import unittest

from trace_report import openings, ui_thread, waits, work


def fault(pid, tid, file, wait):
    return {"unix_ms": 0, "pid": pid, "tid": tid, "wait_ms": wait, "bytes": 4096, "offset": 0, "file": file, "stack": -1}


class Report(unittest.TestCase):
    def test_only_the_ui_threads_waits_count_and_files_are_ranked_by_wait(self):
        trace = {"faults": [
            fault(1, 7, "C:\\Windows\\Fonts\\msyh.ttc", 60.0), fault(1, 7, "C:\\Windows\\Fonts\\MSYH.TTC", 40.0),
            fault(1, 7, "D:\\a\\Relic.dll", 5.0), fault(1, 8, "C:\\Windows\\Fonts\\msyhbd.ttc", 900.0),
            fault(2, 7, "C:\\other.dll", 700.0)]}
        # another thread, and another process that got the same thread id later, are left out
        owner = ui_thread({"window_probes": [{"window_found": False}, {"ui_thread_id": 7}]}, trace)
        row = waits(trace, owner)
        self.assertEqual((owner, row["faults"], row["wait_ms"], row["longest_ms"]), ((1, 7), 3, 105.0, 60.0))
        self.assertEqual([(f["file"], f["faults"]) for f in row["files"]], [("msyh.ttc", 2), ("relic.dll", 1)])
        self.assertEqual(ui_thread({"window_probes": [{"ui_thread_id": 7}]}, dict(trace, ui_threads={"2": 7, "1": 9})), (2, 7))
        self.assertEqual(waits(trace, ui_thread({"window_probes": [{"ui_thread_id": 9}]}, trace))["faults"], 0)
        self.assertIsNone(ui_thread({"window_probes": []}, trace))  # never showed a window

    def test_work_counts_a_function_once_a_sample_and_only_inside_the_spans(self):
        frames = ["xaml!Layout", "xaml!Measure", "dwrite!GetBlackBox", "Relic!Draw"]
        nodes = [[-1, 0], [0, 1], [1, 1], [2, 2], [-1, 3]]  # Layout > Measure > Measure > GetBlackBox, and Draw
        trace = {"frames": frames, "nodes": nodes, "samples": [[10, 1, 3], [11, 1, 3], [12, 1, 4], [12, 2, 4], [99, 1, 3], [13, 1, -1]]}
        row = work(trace, 1, [(5, 12)])
        self.assertEqual((row["samples"], row["modules"]), (3, [("dwrite", 2), ("Relic", 1)]))
        self.assertEqual(dict(row["functions"]), {"xaml!Layout": 2, "xaml!Measure": 2, "dwrite!GetBlackBox": 2, "Relic!Draw": 1})

    def test_openings_are_every_click_slowest_first(self):
        actions = [{"id": "a", "navigation_clicks": [{"target": "org", "open_ms": 300, "input_unix_ms": 1000},
                                                     {"target": "chat", "open_ms": 900, "input_unix_ms": 2000}]}, {"id": "idle"}]
        self.assertEqual(openings(actions), [(900, "a chat", 2000, 2900), (300, "a org", 1000, 1300)])


if __name__ == "__main__":
    unittest.main()
