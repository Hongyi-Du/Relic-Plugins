import unittest

from hard_faults import summarise


def fault(pid, tid, file, wait):
    return {"unix_ms": 0, "pid": pid, "tid": tid, "wait_ms": wait, "bytes": 4096, "offset": 0, "file": file}


class Summary(unittest.TestCase):
    def test_only_the_ui_threads_waits_count_and_files_are_ranked_by_wait(self):
        reports = {"workflows": {"window_probes": [{"window_found": False}, {"ui_thread_id": 7}]},
                   "idle": {"window_probes": [{"ui_thread_id": 9}]}, "history": {"window_probes": []}}
        phases = summarise([
            fault(1, 7, "C:\\Windows\\Fonts\\msyh.ttc", 60.0), fault(1, 7, "C:\\Windows\\Fonts\\MSYH.TTC", 40.0),
            fault(1, 7, "D:\\a\\Relic.dll", 5.0), fault(1, 8, "C:\\Windows\\Fonts\\msyhbd.ttc", 900.0),
            fault(2, 7, "C:\\other.dll", 700.0)], reports)
        # another thread, and another process that got the same thread id later, are left out
        self.assertEqual((phases["workflows"]["faults"], phases["workflows"]["wait_ms"], phases["workflows"]["longest_ms"]), (3, 105.0, 60.0))
        self.assertEqual([(f["file"], f["faults"]) for f in phases["workflows"]["files"]], [("msyh.ttc", 2), ("relic.dll", 1)])
        self.assertEqual(phases["idle"]["faults"], 0)
        self.assertNotIn("history", phases)  # never showed a window


if __name__ == "__main__":
    unittest.main()
