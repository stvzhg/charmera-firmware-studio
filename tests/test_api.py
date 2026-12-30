"""FastAPI endpoint integration tests."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.server import app

HAS_ARM_GCC = shutil.which("arm-none-eabi-gcc") is not None or Path("/opt/homebrew/bin/arm-none-eabi-gcc").is_file()
client = TestClient(app)


def test_health_and_profiles(monkeypatch: pytest.MonkeyPatch):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert isinstance(body["dependencies"], list)
    assert len(body["dependencies"]) >= 1
    assert isinstance(body["missing_dependencies"], list)
    assert isinstance(body["stock_firmware"], list)
    assert len(body["stock_firmware"]) >= 3
    assert isinstance(body["missing_stock_profiles"], list)
    assert isinstance(body["all_ready"], bool)
    assert isinstance(body["setup_command"], str)
    assert isinstance(body["default_output_dir"], str) and len(body["default_output_dir"]) > 0

    r_doc = client.get("/api/doctor")
    assert r_doc.status_code == 200
    assert r_doc.json()["stock_firmware"] == body["stock_firmware"]

    # Simulate missing ARM toolchain and verify install command is returned
    import studio.server as server_mod

    def _missing_tool(name: str):
        raise FileNotFoundError(f"Missing arm-none-eabi-{name}")

    monkeypatch.setattr(server_mod, "find_arm_tool", _missing_tool)
    r_miss = client.get("/api/health")
    assert r_miss.status_code == 200
    miss = r_miss.json()
    assert miss["arm_toolchain_available"] is False
    assert "arm_gcc" in miss["missing_dependencies"]
    assert miss["setup_command"]

    rp = client.get("/api/profiles")
    assert rp.status_code == 200
    ids = {p["id"] for p in rp.json()["profiles"]}
    assert {"v006_sp140a", "v008_sp140a", "v012_ov9732", "gpcv2237_1987_template", "millennium_template"}.issubset(ids)


def test_preview_kodak_and_pixel():
    r = client.post("/api/preview/frame", json={
        "mode": "both",
        "frame_cfg": {"style": 4, "stamp_mode": 1, "emulsion": "CHARMERA 87", "dx_barcode": True, "batch_code": True},
        "palette": {"name": "H1", "block_scale": 2, "bayer_size": 8, "mono_mode": 0, "colors": ["#141021", "#d88a3a", "#fdfbe8"]},
        "seed": 42,
    })
    assert r.status_code == 200
    data = r.json()
    assert len(data["png_b64"]) > 100
    assert 0 <= data["meta"]["frame_number"] <= 36


@pytest.mark.skipif(not HAS_ARM_GCC, reason="arm-none-eabi-gcc not installed")
def test_api_build_verify_and_emulator_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    custom_out = tmp_path / "custom_fw_out"
    rb = client.post("/api/build", json={
        "profile_id": "v012_ov9732",
        "jpeg_quality": "high",
        "output_dir": str(custom_out),
    })
    assert rb.status_code == 200, rb.text
    b0 = rb.json()["builds"][0]
    build_id = b0["build_id"]
    assert Path(b0["manifest"]["output_dir"]).parent == custom_out.resolve()

    # Verify reveal endpoint launches OS file manager on the custom build folder
    import studio.server as server_mod
    launched = []
    monkeypatch.setattr(server_mod.subprocess, "Popen", lambda cmd: launched.append(cmd))
    r_rev = client.post(f"/api/builds/{build_id}/reveal")
    assert r_rev.status_code == 200
    assert r_rev.json()["ok"] is True
    assert len(launched) == 1 and str(custom_out.resolve()) in launched[0][1]

    rv = client.post("/api/verify", json={"build_id": build_id, "include_thumbnails": True})
    assert rv.status_code == 200, rv.text
    assert rv.json()["overall_passed"] is True

    re = client.post("/api/emulator/start", json={"build_id": build_id})
    assert re.status_code == 200, re.text
    sid = re.json()["session_id"]

    rbtn = client.post("/api/emulator/button", json={"session_id": sid, "button": "PLAY"})
    assert rbtn.status_code == 200
    assert rbtn.json()["menu_open"] is True

    rcap = client.post("/api/emulator/capture", json={"session_id": sid, "width": 800, "height": 600, "kodak_frame_idx": 4, "stamp_mode": 1})
    assert rcap.status_code == 200
    cap = rcap.json()
    assert cap["canary_pre_ok"] is True
    assert cap["canary_post_ok"] is True
    assert len(cap["png_b64"]) > 500
