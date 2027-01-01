"""Fetch the verified portable Windows herdr release, keeping ConPTY alongside it."""

import hashlib
import platform
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

VERSION = "0.9.5"
URL = f"https://github.com/herdrdev/herdr/releases/download/v{VERSION}/herdr-windows-x86_64.zip"
SHA256 = "d2c6c9c971c43a0bfdde8c692a9a1a7a45c3e4807cd01ae45662b4734fac1cbf"
APP = Path(__file__).resolve().parent / ".data" / "herdr"


def install():
    if platform.machine().lower() not in ("amd64", "x86_64"):
        raise SystemExit("The bundled herdr installer needs x64 Windows.")
    exe = APP / "herdr.exe"
    if not exe.exists():
        APP.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=APP.parent) as folder:
            package = Path(folder) / "herdr.zip"
            with urllib.request.urlopen(URL, timeout=60) as response:
                package.write_bytes(response.read())
            if hashlib.sha256(package.read_bytes()).hexdigest() != SHA256:
                raise SystemExit("Unexpected herdr download checksum.")
            with zipfile.ZipFile(package) as archive:
                archive.extractall(Path(folder) / "portable")
            (Path(folder) / "portable").rename(APP)
    subprocess.run([exe, "--version"], check=True)
    status = subprocess.check_output(
        [exe, "integration", "status"], text=True, encoding="utf-8"
    )
    pi = next(line for line in status.splitlines() if line.startswith("pi:"))
    if pi.startswith("pi: not installed"):
        subprocess.run([exe, "integration", "install", "pi"], check=True)
    else:
        print(pi)
    print("Run just agent doctor to check capture, sound and Pi.")


if __name__ == "__main__":
    install()
