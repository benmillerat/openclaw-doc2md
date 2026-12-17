"""Private Telegram handoff. A normal --output path is never a cleanup target."""

import hashlib
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

# Allow time for the message tool to read the file. If the agent is interrupted
# or forgets to finish the job, the expiry process still removes its own file.
JOB_LIFETIME_SECONDS = 300


def job_root() -> Path:
    return Path.cwd() / ".openclaw" / "tmp"


def workspace_id() -> str:
    # A missing folder in another workspace is not proof of successful cleanup.
    return hashlib.sha256(os.fsencode(job_root())).hexdigest()[:16]


def finish_job(receipt: str) -> None:
    """Remove only the file created by this job, even if cleanup runs twice."""
    if not re.fullmatch(r"[a-f0-9]{32}-[a-f0-9]{16}-[0-9]+-[0-9]+", receipt):
        raise ValueError("Invalid doc2md receipt.")
    token, workspace, directory_id, file_id = receipt.split("-")
    if workspace != workspace_id():
        raise ValueError("Run cleanup from the original workspace.")
    folder = job_root() / f"doc2md.{token}"
    try:
        # Keep the directory open and reject symlinks or replacement files.
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if os.fstat(fd).st_ino != int(directory_id):
                raise ValueError("Job directory changed.")
            for name in os.listdir(fd):
                if not name.endswith(".md"):
                    continue
                stat = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.st_ino == int(file_id):
                    os.unlink(name, dir_fd=fd)
                    break
        finally:
            os.close(fd)
        # Never recursively remove a directory containing unrelated files.
        folder.rmdir()
    except FileNotFoundError:
        if folder.exists():
            raise


def stage_output(source: Path, markdown: str) -> tuple[Path, str]:
    """Publish a path to the agent only after automatic expiry is scheduled."""
    from doc2md import write_output

    token = secrets.token_hex(16)
    folder = job_root() / f"doc2md.{token}"
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    stem = re.sub(r"---[a-fA-F0-9-]{36}$", "", source.stem).removeprefix("input-")
    stem = re.sub(r"[^a-zA-Z0-9._-]", "_", stem).strip(".-")[:100] or "document"
    path = folder / f"{stem}.md"
    try:
        write_output(path, markdown)
        receipt = f"{token}-{workspace_id()}-{folder.stat().st_ino}-{path.stat().st_ino}"
        # Do not keep the agent's pipes open or pass provider credentials along.
        subprocess.Popen(
            [sys.executable, "-I", str(Path(__file__).resolve()), "--expire", receipt],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True, env={},
        )
        return path, receipt
    except FileExistsError:
        # The exclusive write refused an existing file. Never unlink it.
        raise
    except BaseException:
        path.unlink(missing_ok=True)
        folder.rmdir()
        raise


def expire_job(receipt: str, lifetime: float = JOB_LIFETIME_SECONDS) -> None:
    """Exit early on normal completion, otherwise enforce the handoff deadline."""
    folder = job_root() / ("doc2md." + receipt.split("-")[0])
    deadline = time.monotonic() + lifetime
    while folder.exists():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            finish_job(receipt)
            return
        time.sleep(min(2, remaining))


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("--finish", "--expire"):
        sys.exit("Usage: doc2md_job.py --finish RECEIPT")
    if sys.argv[1] == "--expire":
        expire_job(sys.argv[2])
    else:
        finish_job(sys.argv[2])
        print("Job cleaned up.")
