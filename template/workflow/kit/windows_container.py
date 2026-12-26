"""Starts a program inside a Windows app container. Used by isolated.py only.

An app container has an identity of its own. Windows lets it open a file only when the file names that identity, so files of
the person stay closed without any setup as administrator. It is started without the right to use a network. A job object
ends everything it started and limits its memory. All calls go to Windows itself, no further package is needed.
"""
import ctypes
import msvcrt
import os
import subprocess
import threading
import time
from ctypes import wintypes

import project                                                   # isolated.py has already named the folder.

NAME = f'{project.NAME}.HelperTests'
MEMORY = 2 * 1024**3
PROCESSES = 16
OUTPUT = 2 * 1024**2                          # More output than this ends the program.

_ALREADY_THERE = 0x800700B7
_NOT_THERE = 0x80070002
_HANDLE_LIST, _SECURITY = 0x00020002, 0x00020009
_SUSPENDED, _UNICODE, _EXTENDED, _NO_WINDOW = 0x4, 0x400, 0x80000, 0x08000000
_USE_HANDLES = 0x100
_LIMITS = 0x8 | 0x200 | 0x2000                # Number of processes, memory, end everything when the job is closed.
_STILL_WAITING = 0x102


class _Security(ctypes.Structure):
    _fields_ = [('sid', wintypes.LPVOID), ('rights', wintypes.LPVOID), ('count', wintypes.DWORD), ('reserved', wintypes.DWORD)]


class _Startup(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('reserved', wintypes.LPWSTR), ('desktop', wintypes.LPWSTR), ('title', wintypes.LPWSTR)] + [
        (name, wintypes.DWORD) for name in ('x', 'y', 'width', 'height', 'columns', 'rows', 'fill', 'flags')] + [
        ('show', wintypes.WORD), ('reserved_size', wintypes.WORD), ('reserved_data', wintypes.LPVOID),
        ('stdin', wintypes.HANDLE), ('stdout', wintypes.HANDLE), ('stderr', wintypes.HANDLE), ('attributes', wintypes.LPVOID)]


class _Process(ctypes.Structure):
    _fields_ = [('process', wintypes.HANDLE), ('thread', wintypes.HANDLE), ('process_id', wintypes.DWORD), ('thread_id', wintypes.DWORD)]


class _Job(ctypes.Structure):
    _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64), ('flags', wintypes.DWORD), ('smallest', ctypes.c_size_t),
                ('largest', ctypes.c_size_t), ('processes', wintypes.DWORD), ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD),
                ('scheduling', wintypes.DWORD), ('counters', ctypes.c_uint64 * 6), ('process_memory', ctypes.c_size_t),
                ('job_memory', ctypes.c_size_t), ('process_peak', ctypes.c_size_t), ('job_peak', ctypes.c_size_t)]


def _library(name, functions):
    """Loads a library of Windows and gives every function its result and parameter types."""
    library = ctypes.WinDLL(name, use_last_error=True)
    for function, (result, parameters) in functions.items():
        getattr(library, function).restype = result
        getattr(library, function).argtypes = parameters
    return library


_P, _H, _D, _B, _W = wintypes.LPVOID, wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR
_kernel = _library('kernel32', {
    'CreateJobObjectW': (_H, [_P, _W]),
    'SetInformationJobObject': (_B, [_H, ctypes.c_int, _P, _D]),
    'AssignProcessToJobObject': (_B, [_H, _H]),
    'TerminateJobObject': (_B, [_H, wintypes.UINT]),
    'TerminateProcess': (_B, [_H, wintypes.UINT]),
    'InitializeProcThreadAttributeList': (_B, [_P, _D, _D, ctypes.POINTER(ctypes.c_size_t)]),
    'UpdateProcThreadAttribute': (_B, [_P, _D, ctypes.c_size_t, _P, ctypes.c_size_t, _P, _P]),
    'DeleteProcThreadAttributeList': (None, [_P]),
    'CreateProcessW': (_B, [_W, wintypes.LPWSTR, _P, _P, _B, _D, _P, _W, _P, _P]),
    'ResumeThread': (_D, [_H]),
    'WaitForSingleObject': (_D, [_H, _D]),
    'GetExitCodeProcess': (_B, [_H, ctypes.POINTER(_D)]),
    'CloseHandle': (_B, [_H]),
    'LocalFree': (_P, [_P]),
})
_profile = _library('userenv', {
    'CreateAppContainerProfile': (ctypes.c_uint32, [_W, _W, _W, _P, _D, ctypes.POINTER(_P)]),
    'DeriveAppContainerSidFromAppContainerName': (ctypes.c_uint32, [_W, ctypes.POINTER(_P)]),
    'DeleteAppContainerProfile': (ctypes.c_uint32, [_W]),
})
_rights = _library('advapi32', {
    'ConvertSidToStringSidW': (_B, [_P, ctypes.POINTER(_P)]),
    'FreeSid': (_P, [_P]),
})


def _need(worked):
    if not worked:
        raise ctypes.WinError(ctypes.get_last_error())
    return worked


def _identity():
    """The identity of the container. Windows makes it at the first call and keeps it. The caller frees it with FreeSid."""
    sid = _P()
    text = f'Tests of the {project.NAME} helper program'
    result = _profile.CreateAppContainerProfile(NAME, NAME, text, None, 0, ctypes.byref(sid))
    if result == _ALREADY_THERE:
        result = _profile.DeriveAppContainerSidFromAppContainerName(NAME, ctypes.byref(sid))
    if result:
        raise OSError(f'Windows did not create the app container (0x{result:08X}).')
    return sid


def allow(folder, right):
    """Opens one folder for the container: 'RX' to read and run, 'M' to change. New files in it take over the right."""
    sid, text = _identity(), _P()
    try:
        _need(_rights.ConvertSidToStringSidW(sid, ctypes.byref(text)))
        name = ctypes.wstring_at(text.value)
        _kernel.LocalFree(text)
    finally:
        _rights.FreeSid(sid)
    tool = os.path.join(os.environ['SystemRoot'], 'System32', 'icacls.exe')
    done = subprocess.run([tool, str(folder), '/grant', f'*{name}:(OI)(CI)({right})', '/Q'], capture_output=True,
                          creationflags=_NO_WINDOW)
    if done.returncode:
        raise OSError(f'icacls could not open the folder for the container (code {done.returncode}).')


def forget():
    """Removes the identity of the container from Windows."""
    result = _profile.DeleteAppContainerProfile(NAME)
    if result not in (0, _NOT_THERE):
        raise OSError(f'Windows did not remove the app container (0x{result:08X}).')


def _new_job():
    job = _need(_kernel.CreateJobObjectW(None, None))
    limits = _Job(flags=_LIMITS, processes=PROCESSES, job_memory=MEMORY)
    try:
        _need(_kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
    except OSError:
        _kernel.CloseHandle(job)
        raise
    return job


def _start(command, folder, environment, sid, reading, writing):
    """Starts the program without letting it run. Only the two given handles are passed on to it."""
    size = ctypes.c_size_t()
    _kernel.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
    attributes = ctypes.create_string_buffer(size.value)
    _need(_kernel.InitializeProcThreadAttributeList(attributes, 2, 0, ctypes.byref(size)))
    try:
        security = _Security(sid=sid, rights=None, count=0)       # No rights at all, so no network either.
        handles = (_H * 2)(reading, writing)
        for kind, value in ((_SECURITY, security), (_HANDLE_LIST, handles)):
            _need(_kernel.UpdateProcThreadAttribute(attributes, 0, kind, ctypes.byref(value), ctypes.sizeof(value), None, None))
        startup = _Startup(cb=ctypes.sizeof(_Startup), flags=_USE_HANDLES, stdin=reading, stdout=writing, stderr=writing,
                           attributes=ctypes.addressof(attributes))
        lines = ''.join(f'{name}={value}\0' for name, value in sorted(environment.items(), key=lambda pair: pair[0].upper()))
        block = ctypes.create_unicode_buffer(lines + '\0')
        line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
        process = _Process()
        _need(_kernel.CreateProcessW(command[0], line, None, None, True, _SUSPENDED | _UNICODE | _EXTENDED | _NO_WINDOW, block,
                                     str(folder), ctypes.byref(startup), ctypes.byref(process)))
        return process
    finally:
        _kernel.DeleteProcThreadAttributeList(attributes)


def _collect(source, chunks, full):
    """Reads the output until its end. After too much output it only empties the pipe."""
    size = 0
    while data := os.read(source, 65536):
        if size < OUTPUT:
            chunks.append(data)
        size += len(data)
        if size >= OUTPUT:
            full.set()


def _wait(process, job, seconds, full):
    """Waits for the program, then ends everything it left behind. Returns its exit code, or None when it was ended."""
    end = time.monotonic() + seconds
    in_time = False
    while not full.is_set() and time.monotonic() < end and not in_time:
        in_time = _kernel.WaitForSingleObject(process.process, 100) != _STILL_WAITING
    code = _D()
    if in_time:
        _need(_kernel.GetExitCodeProcess(process.process, ctypes.byref(code)))
    _kernel.TerminateJobObject(job, 1)
    return code.value if in_time else None


def run(command, folder, environment, seconds):
    """Runs the command in the container. Returns the exit code, or None when a limit ended it, and the output as bytes."""
    source, target = os.pipe()
    empty = os.open(os.devnull, os.O_RDONLY)
    handles = [msvcrt.get_osfhandle(number) for number in (empty, target)]
    job, sid, process = None, None, None
    chunks, full = [], threading.Event()
    try:
        job, sid = _new_job(), _identity()
        for handle in handles:
            os.set_handle_inheritable(handle, True)
        process = _start(command, folder, environment, sid, *handles)
        if not _kernel.AssignProcessToJobObject(job, process.process):
            problem = ctypes.WinError(ctypes.get_last_error())
            _kernel.TerminateProcess(process.process, 1)
            raise problem
        os.close(target)
        target = None
        reader = threading.Thread(target=_collect, args=(source, chunks, full), daemon=True)
        reader.start()
        _kernel.ResumeThread(process.thread)
        code = _wait(process, job, seconds, full)
        reader.join(10)
        return code, b''.join(chunks)[:OUTPUT]
    finally:
        for handle in (process.thread, process.process) if process else ():
            _kernel.CloseHandle(handle)
        if job:
            _kernel.CloseHandle(job)
        if sid:
            _rights.FreeSid(sid)
        for number in (source, target, empty):
            if number is not None:
                os.close(number)
