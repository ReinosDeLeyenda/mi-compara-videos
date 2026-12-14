import os
import platform
import subprocess

def detect_storage_type(path):
    """Detecta si una ruta reside en 'SSD', 'HDD' o 'RED'."""
    if not path:
        return "SSD"
    norm = os.path.abspath(path)
    if norm.startswith("\\\\") or norm.startswith("//"):
        return "RED"

    sys_name = platform.system()
    try:
        if sys_name == "Windows":
            drive = os.path.splitdrive(norm)[0].replace(":", "")
            if not drive:
                return "SSD"
            cmd = (
                f"$p = Get-Partition -DriveLetter '{drive}' -ErrorAction SilentlyContinue; "
                f"if ($p) {{ (Get-PhysicalDisk | Where-Object DeviceId -eq $p.DiskNumber).MediaType }}"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=4
            )
            out = res.stdout.strip().upper()
            if "HDD" in out:
                return "HDD"
            if "SSD" in out:
                return "SSD"
            # Comprobar si es unidad de red mapeada (DriveType 4)
            cmd_net = f"(Get-CimInstance Win32_LogicalDisk -Filter \"DeviceID='{drive}:'\").DriveType"
            res_net = subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd_net],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=3
            )
            if res_net.stdout.strip() == "4":
                return "RED"

        elif sys_name == "Linux":
            st_dev = os.stat(norm).st_dev
            major = os.major(st_dev)
            sys_block = f"/sys/dev/block/{major}:0/queue/rotational"
            if os.path.exists(sys_block):
                with open(sys_block, "r") as f:
                    return "HDD" if f.read().strip() == "1" else "SSD"

        elif sys_name == "Darwin":
            res = subprocess.run(["df", norm], stdout=subprocess.PIPE, text=True, timeout=3)
            lines = res.stdout.strip().splitlines()
            if len(lines) >= 2:
                dev = lines[1].split()[0]
                info = subprocess.run(["diskutil", "info", dev], stdout=subprocess.PIPE, text=True, timeout=3).stdout
                if "Solid State: No" in info:
                    return "HDD"
    except Exception:
        pass

    return "SSD"

def resolve_worker_threads(paths, thread_setting="Auto"):
    """Devuelve (num_hilos, descripcion_detectada)."""
    setting = str(thread_setting).strip()
    if setting.isdigit():
        n = max(1, min(32, int(setting)))
        return n, f"Manual ({n} hilos)"

    valid = [p for p in paths if p and os.path.isdir(p)]
    if not valid:
        return 4, "Auto (4 hilos)"

    types = [detect_storage_type(p) for p in valid]
    cpu_cores = os.cpu_count() or 4

    # Si algún directorio está en HDD mecánico, priorizar no saturar el cabezal
    if "HDD" in types:
        n = 2
        return n, f"Auto: HDD mecánico detectado ({n} hilos)"
    if "RED" in types:
        n = 3
        return n, f"Auto: Unidad de red/NAS detectada ({n} hilos)"

    n = min(12, cpu_cores * 2)
    return n, f"Auto: SSD/NVMe detectado ({n} hilos)"
