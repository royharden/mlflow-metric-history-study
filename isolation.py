"""Linux process-tree confinement; never imports MLflow."""

import ctypes
import errno
import fcntl
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys


class GateError(RuntimeError):
    pass


def checked(result):
    if result < 0:
        raise GateError("OS isolation unavailable")
    return result


def syscall_filter(names):
    sec = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    sec.seccomp_init.argtypes = [ctypes.c_uint32]
    sec.seccomp_init.restype = ctypes.c_void_p
    sec.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    sec.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    sec.seccomp_load.argtypes = [ctypes.c_void_p]
    sec.seccomp_release.argtypes = [ctypes.c_void_p]
    ctx = sec.seccomp_init(0x7FFF0000)
    if not ctx:
        raise GateError("seccomp unavailable")
    try:
        for name in names:
            number = sec.seccomp_syscall_resolve_name(name.encode())
            if number == -1:
                # Linux v6.18 arch/x86/entry/syscalls/syscall_64.tbl (x86_64 only).
                number = {"fchmodat2": 452, "setxattrat": 463, "removexattrat": 466,
                          "file_setattr": 469}.get(name, -1)
            checked(number)
            checked(sec.seccomp_rule_add(ctx, 0x00050000 | errno.EACCES, number, 0))
        checked(sec.seccomp_load(ctx))
    finally:
        sec.seccomp_release(ctx)


def confine(root):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise GateError("Linux x86_64 isolation required")
    root = Path(root)
    if root.is_symlink() or root.resolve(strict=True) != root:
        raise GateError("Invalid owned root")
    libc = ctypes.CDLL(None, use_errno=True)
    if checked(libc.syscall(444, 0, 0, 1)) < 5:
        raise GateError("Landlock ABI >=5 required")
    # Handle filesystem rights through ABI 5, including TRUNCATE and IOCTL_DEV.
    rights = sum(1 << bit for bit in [1, *range(4, 16)])

    class Ruleset(ctypes.Structure):
        _fields_ = [("handled", ctypes.c_uint64)]

    class Beneath(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed", ctypes.c_uint64), ("parent", ctypes.c_int32)]

    rules = Ruleset(rights)
    fd = checked(libc.syscall(444, ctypes.byref(rules), ctypes.sizeof(rules), 0))
    parent = os.open(root, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        rule = Beneath(rights, parent)
        checked(libc.syscall(445, fd, 1, ctypes.byref(rule), 0))
        checked(libc.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
        checked(libc.syscall(446, fd, 0))
    finally:
        os.close(parent)
        os.close(fd)

    syscall_filter(("connect", "bind", "sendto", "sendmsg", "sendmmsg",
                    "io_uring_setup", "ptrace", "process_vm_writev",
                    "chmod", "fchmod", "fchmodat", "fchmodat2", "chown", "lchown",
                    "fchown", "fchownat", "utime", "utimes", "futimesat", "utimensat",
                    "setxattr", "lsetxattr", "fsetxattr", "removexattr",
                    "lremovexattr", "fremovexattr", "setxattrat", "removexattrat", "file_setattr",
                    "ioctl"))


def canaries(root):
    """Successful socket creation followed by policy-denied connect and bind."""
    for operation in ("connect", "bind"):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                getattr(sock, operation)(("127.0.0.1", 9 if operation == "connect" else 0))
            except OSError as exc:
                if exc.errno != errno.EACCES:
                    raise GateError("Socket denial was not policy-attributed") from exc
            else:
                raise GateError("Socket policy failed")
    outside = Path(root).parent / (Path(root).name + "-denied-canary")
    if outside.exists():
        raise GateError("Outside canary collision")
    try:
        with outside.open("xb"):
            pass
    except OSError as exc:
        if exc.errno != errno.EACCES:
            raise GateError("Write denial was not policy-attributed") from exc
    else:
        raise GateError("Write confinement failed")
    if outside.exists():
        raise GateError("Outside modification detected")
    target = Path(__file__).resolve()
    before = target.stat()
    try:
        os.chmod(target, before.st_mode & 0o777)
    except OSError as exc:
        if exc.errno != errno.EACCES:
            raise GateError("Metadata denial was not policy-attributed") from exc
    else:
        raise GateError("Metadata confinement failed")
    if target.stat() != before:
        raise GateError("Outside metadata modification detected")
    with target.open("rb") as source:
        try:
            fcntl.ioctl(source.fileno(), 0)
        except OSError as exc:
            if exc.errno != errno.EACCES:
                raise GateError("ioctl denial was not policy-attributed") from exc
        else:
            raise GateError("ioctl confinement failed")


def prove(root):
    confine(root)
    canaries(root)
    child = subprocess.run(
        [sys.executable, "-B", str(Path(__file__).resolve()), str(root)],
        capture_output=True, text=True, check=False,
    )
    if child.returncode or child.stdout != "inherited-policy-ok\n":
        raise GateError("Child isolation proof failed")
    # Prevent WSL interop from launching a Windows executable outside Linux policy.
    syscall_filter(("execve", "execveat"))


if __name__ == "__main__":
    canaries(Path(sys.argv[1]))
    print("inherited-policy-ok")
