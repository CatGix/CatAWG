"""Win32 Job Object wrapper guaranteeing child process cleanup on GUI crash."""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from typing import Optional

logger = logging.getLogger("netgate.job_object")

JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JobObjectExtendedLimitInformation = 9


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class ProcessJobObject:
    """Binds child processes (mihomo.exe) to a Win32 Job Object with KILL_ON_JOB_CLOSE.

    Even if the parent GUI is forcibly killed via Task Manager or crashes unexpectedly,
    Windows immediately terminates mihomo.exe so the ephemeral Wintun adapter and its
    routes are automatically torn down by the OS kernel.
    """

    def __init__(self) -> None:
        self._handle: Optional[int] = None
        self._kernel32 = None
        if sys.platform == "win32":
            self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
            self._kernel32.CreateJobObjectW.restype = ctypes.c_void_p
            self._kernel32.SetInformationJobObject.argtypes = [
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            self._kernel32.SetInformationJobObject.restype = wintypes.BOOL
            self._kernel32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            self._kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
            self._kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            self._kernel32.CloseHandle.restype = wintypes.BOOL
            self._create_job()

    def _create_job(self) -> None:
        kernel32 = self._kernel32
        if kernel32 is None:
            return

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            logger.warning("Failed to create Win32 Job Object (error=%s)", ctypes.get_last_error())
            return

        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE

        ok = kernel32.SetInformationJobObject(
            ctypes.c_void_p(job),
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            logger.warning(
                "Failed to configure KILL_ON_JOB_CLOSE on Job Object (error=%s)",
                ctypes.get_last_error(),
            )
            kernel32.CloseHandle(ctypes.c_void_p(job))
            return

        self._handle = int(job)

    def assign_process(self, process_handle: int) -> bool:
        """Assign a running subprocess handle (Popen._handle) to this Job Object."""
        if sys.platform != "win32" or not self._handle or self._kernel32 is None:
            return False

        ok = bool(
            self._kernel32.AssignProcessToJobObject(
                ctypes.c_void_p(self._handle),
                ctypes.c_void_p(process_handle),
            )
        )
        if not ok:
            logger.warning(
                "AssignProcessToJobObject failed (error=%s; process may already be in a nested job)",
                ctypes.get_last_error(),
            )
        return ok

    def close(self) -> None:
        """Close the Job Object handle (kills any remaining assigned processes)."""
        if sys.platform == "win32" and self._handle and self._kernel32 is not None:
            self._kernel32.CloseHandle(ctypes.c_void_p(self._handle))
            self._handle = None
