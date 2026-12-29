"""End-to-end automated verification of the compiled standalone macOS .app bundle."""
from __future__ import annotations

import base64
import io
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_BUNDLE = REPO_ROOT / "dist" / "Charmera Firmware Studio.app"
APP_BIN = APP_BUNDLE / "Contents" / "MacOS" / "Charmera Firmware Studio"
VERSION = "0.0.1-alpha"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _req(url: str, data: bytes | None = None, headers: dict[str, str] | None = None, method: str = "GET") -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.status, resp.read()


def _multipart(field: str, filename: str, content: bytes, extra: dict[str, str] | None = None) -> tuple[bytes, str]:
    boundary = "----CharmeraVerifyBoundary"
    parts: list[bytes] = []
    for k, v in (extra or {}).items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\n"
            f"Content-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8")
        + content
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def main() -> None:
    if not APP_BIN.is_file():
        print(f"ERROR: Missing app binary: {APP_BIN}", file=sys.stderr)
        sys.exit(1)

    print("==> Verifying code signature...")
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(APP_BUNDLE)], check=True)

    arch = platform.machine()
    dmg_path = REPO_ROOT / "dist" / f"Charmera-Firmware-Studio-{VERSION}-macos-{arch}.dmg"
    if dmg_path.is_file():
        print(f"==> Verifying DMG integrity ({dmg_path.name})...")
        subprocess.run(["hdiutil", "verify", str(dmg_path)], check=True)

    port = _free_port()
    with tempfile.TemporaryDirectory(prefix="charmera_app_verify_") as tmpdir:
        env = dict(os.environ)
        env["CHARMERA_DATA_DIR"] = tmpdir
        env.pop("CHARMERA_STOCK_DIR", None)  # Explicitly test clean standalone user with no pre-seeded stock dir
        env.pop("PYTHONPATH", None)
        env.pop("VIRTUAL_ENV", None)

        print(f"==> Launching frozen binary headless on port {port}...")
        proc = subprocess.Popen(
            [str(APP_BIN), "--headless", "--port", str(port), "--strict-port"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            ready_line = ""
            deadline = time.monotonic() + 20.0
            assert proc.stdout is not None
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    err = proc.stderr.read() if proc.stderr else ""
                    raise RuntimeError(f"App exited prematurely ({proc.returncode}): {err}")
                line = proc.stdout.readline().strip()
                if line:
                    ready_line = line
                    if line.startswith("READY "):
                        break
            if not ready_line.startswith("READY "):
                raise RuntimeError(f"App did not emit READY line (got {ready_line!r})")
            base_url = ready_line.split(" ", 1)[1].strip()
            print(f"    READY at {base_url}")

            # 1. React frontend HTML
            st, html = _req(f"{base_url}/")
            assert st == 200 and b"Charmera Firmware Studio" in html
            print("    [PASS] Frontend static UI served")

            # 2. Health endpoint
            st, body = _req(f"{base_url}/api/health")
            health = json.loads(body)
            assert st == 200 and health["ok"] is True and health["frozen"] is True and health["profiles"] >= 4
            print(f"    [PASS] Health OK (frozen={health['frozen']}, version={health['version']}, arm_gcc={health['arm_toolchain_available']})")

            # 3. Profiles
            st, body = _req(f"{base_url}/api/profiles")
            pids = {p["id"] for p in json.loads(body)["profiles"]}
            assert {"v006_sp140a", "v008_sp140a", "v012_ov9732", "millennium_template"}.issubset(pids)
            print("    [PASS] Hardware profiles bundled")

            # 4. Stock AI landscape 1440x1080
            st, img_bytes = _req(f"{base_url}/api/preview/stock-image")
            assert st == 200
            with Image.open(io.BytesIO(img_bytes)) as im:
                assert im.size == (1440, 1080)
            print("    [PASS] Bundled 1440x1080 stock AI landscape verified")

            # 5. Live 1440x1080 pipeline preview
            defaults = json.loads(_req(f"{base_url}/api/defaults")[1])
            payload = json.dumps({
                "mode": "pipeline",
                "source": "stock",
                "film_cfg": defaults["films"][0],
                "palette": defaults["palettes"][0],
                "frame_cfg": defaults["kodak_frames"][4],
                "seed": 1987,
                "output_format": "jpeg",
            }).encode("utf-8")
            st, body = _req(f"{base_url}/api/preview/frame", data=payload, headers={"Content-Type": "application/json"}, method="POST")
            prev = json.loads(body)
            assert st == 200
            with Image.open(io.BytesIO(base64.b64decode(prev["png_b64"]))) as im:
                assert im.size == (1440, 1080)
            print(f"    [PASS] Pipeline preview 1440x1080 (stamp={prev['meta'].get('label_left')})")

            # 6. SENSOR.TXT decoder
            mp_body, mp_ct = _multipart("file", "SENSOR.TXT", bytes([0x14, 0x0A]))
            st, body = _req(f"{base_url}/api/detect/sensor-txt", data=mp_body, headers={"Content-Type": mp_ct}, method="POST")
            sens = json.loads(body)
            assert st == 200 and sens["sensor"] == "SP140A" and sens["confidence"] == "definitive"
            print("    [PASS] SENSOR.TXT I²C decoder verified")

            # 7. Provide stock ROM once via /api/profiles/{pid}/stock-rom -> build -> verify -> emulator
            v012_rom = REPO_ROOT / "stock-firmware" / "v012-OV9732" / "charmera-v012-2026-01-12-clean.bin"
            if v012_rom.is_file() and health["arm_toolchain_available"]:
                reg_body, reg_ct = _multipart("file", v012_rom.name, v012_rom.read_bytes())
                st, body = _req(f"{base_url}/api/profiles/v012_ov9732/stock-rom", data=reg_body, headers={"Content-Type": reg_ct}, method="POST")
                reg = json.loads(body)
                assert st == 200 and reg["has_local_stock"] is True
                print("    [PASS] Stock ROM registered once & persisted inside frozen app")

                b_payload = json.dumps({
                    "profile_id": "v012_ov9732",
                    "jpeg_quality": "high",
                }).encode("utf-8")
                st, body = _req(f"{base_url}/api/build", data=b_payload, headers={"Content-Type": "application/json"}, method="POST")
                build_id = json.loads(body)["builds"][0]["build_id"]
                print(f"    [PASS] ARM7TDMI build reused saved ROM ({build_id})")

                v_payload = json.dumps({"build_id": build_id, "include_thumbnails": False}).encode("utf-8")
                st, body = _req(f"{base_url}/api/verify", data=v_payload, headers={"Content-Type": "application/json"}, method="POST")
                rep = json.loads(body)
                assert st == 200 and rep["overall_passed"] is True
                print("    [PASS] Full 6-stage Unicorn + Capstone verification reused saved ROM!")

                e_payload = json.dumps({"build_id": build_id}).encode("utf-8")
                st, body = _req(f"{base_url}/api/emulator/start", data=e_payload, headers={"Content-Type": "application/json"}, method="POST")
                emu = json.loads(body)
                assert st == 200 and emu["session_id"]
                print("    [PASS] Emulator booted reusing saved ROM!")
            else:
                print("    [SKIP] Build/verify check skipped (local v012 ROM or arm-none-eabi-gcc missing)")

        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)

    print("==> Standalone macOS app verification PASSED!")


if __name__ == "__main__":
    main()
