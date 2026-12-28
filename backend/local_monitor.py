"""Non-identifying resource samples for the single-user, local studio only."""

from pathlib import Path
from shutil import disk_usage


def sample(root: Path) -> dict:
    data = {"cpu_percent": None, "ram_used": None, "ram_total": None, "free_bytes": None}
    try:
        data["free_bytes"] = disk_usage(root).free
    except OSError:
        pass
    try:
        import psutil
    except ImportError:
        return data
    try:
        # Independent of previous calls. Run in the synchronous route thread, outside SQL transactions.
        cpu = psutil.cpu_percent(interval=0.1)
        memory = psutil.virtual_memory()
        data.update(cpu_percent=cpu, ram_used=memory.total - memory.available, ram_total=memory.total)
    except (psutil.Error, OSError):
        pass
    return data
