"""CI subprocess fixture: real stdio server, explicit waiter lifecycle observations."""
import contextlib
import faulthandler
import importlib.util
import sys
import threading
import time
from pathlib import Path


def main():
    script = Path(sys.argv[1])
    sys.path.insert(0, str(script.parent))
    spec = importlib.util.spec_from_file_location("fixture_server", script)
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    faulthandler.dump_traceback_later(4, repeat=True)

    class ObservedWaiter(server.Waiter):
        @contextlib.contextmanager
        def code(self):
            with super().code() as active:
                yield active
            if not getattr(self, "announced", False):
                self.announced = True
                server.send({"method": "fixture/wait_ready", "params": {"requestId": self.rid}})

        def run(self):
            try:
                super().run()
            finally:
                server.send({"method": "fixture/wait_finished", "params": {"requestId": self.rid}})

    if "slow-ack" in sys.argv[2:]:  # the messages are out, and the machine is slow to mark them read
        write = server.send

        def send(message, stop=None):
            written = write(message, stop)
            if "result" in message and isinstance(threading.current_thread(), server.Waiter):
                time.sleep(0.5)
            return written

        server.send = send
    server.Waiter = ObservedWaiter
    try:
        server.main()
    finally:
        faulthandler.cancel_dump_traceback_later()


if __name__ == "__main__":
    main()
