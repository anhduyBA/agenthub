"""Keep the Python worker and descendants in a Windows job, even under a venv launcher."""

import ctypes
import runpy
import sys
from ctypes import wintypes

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
kernel.CreateJobObjectW.restype = wintypes.HANDLE
kernel.OpenJobObjectW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
kernel.OpenJobObjectW.restype = wintypes.HANDLE
kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
kernel.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
kernel.CloseHandle.argtypes = (wintypes.HANDLE,)


def open_job(name):
    handle = kernel.CreateJobObjectW(None, name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def terminate(handle):
    try:
        if not kernel.TerminateJobObject(handle, 1):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(handle)


if __name__ == "__main__":
    _, job, *argv = sys.argv
    # Never recreate a job that the host already cancelled during startup.
    handle = kernel.OpenJobObjectW(1, False, job)  # JOB_OBJECT_ASSIGN_PROCESS
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    # -1 is the Windows pseudo-handle for this process.
    if not kernel.AssignProcessToJobObject(handle, -1):
        raise ctypes.WinError(ctypes.get_last_error())
    kernel.CloseHandle(handle)
    sys.argv = argv
    runpy.run_path(argv[0], run_name="__main__")
