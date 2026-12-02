import queue
import threading

import pythoncom


class SolidWorksWorker:
    """
    Runs every SolidWorks COM call on a single dedicated background thread,
    so the Tk window never freezes and the COM objects are always created
    and used from the same OS thread (required by SolidWorks' automation
    interface).

    Usage: result_queue = worker.submit(fn, *args, **kwargs)
    fn runs on the worker thread and its return value (or exception) is
    put on result_queue as ("ok", value) or ("error", exception).
    """

    def __init__(self):
        self._jobs = queue.Queue()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        pythoncom.CoInitialize()
        try:
            while True:
                job = self._jobs.get()
                if job is None:
                    break

                fn, args, kwargs, result_queue = job
                try:
                    result = fn(*args, **kwargs)
                    result_queue.put(("ok", result))
                except Exception as e:
                    result_queue.put(("error", e))
        finally:
            pythoncom.CoUninitialize()

    def submit(self, fn, *args, **kwargs):
        result_queue = queue.Queue()
        self._jobs.put((fn, args, kwargs, result_queue))
        return result_queue

    def shutdown(self):
        self._jobs.put(None)
