"""FastAPI backend for Charmera Firmware Studio GUI."""
from __future__ import annotations

import base64
import io
import json
import platform
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field

from studio import __version__
from studio.camera_detect import (
    analyze_media_batch,
    decode_sensor_txt,
    detect_connected_usb_cameras,
    scan_camera_folder,
)
from studio.compiler import BuildConfig, compile_build, find_arm_tool
from studio.fingerprint import fingerprint_firmware_bytes
from studio.paths import (
    builds_index_file,
    data_root,
    default_firmware_output_dir,
    is_frozen,
    web_dist_dir,
)
from studio.dat_format import (
    FRAME_STYLE_NAMES,
    STAMP_MODE_NAMES,
    default_film_looks,
    default_kodak_frames,
    default_pixel_palettes,
    default_stock_frames,
)
from studio.emulator import InteractiveSession
from studio.frames_codec import (
    CAMERA_HEIGHT,
    CAMERA_WIDTH,
    STOCK_LANDSCAPE_PATH,
    image_to_jpeg_bytes,
    image_to_png_bytes,
    load_stock_landscape,
    make_test_photo,
    pack_custom_frm,
    prepare_camera_image,
    render_film_look_preview,
    render_kodak_frame_preview,
    render_pixel_fx_preview,
)
from studio.photo_id import identify_photo_bytes
from studio.profiles.profiler import extract_gp_resources, inspect_rom, map_profile_from_reference
from studio.profiles.registry import (
    REPO_ROOT,
    find_stock_rom,
    get_profile,
    load_profiles,
    register_stock_rom,
    save_custom_profile,
)
from studio.verifier import verify_build

BUILDS_ROOT = data_root() / "studio_builds"
BUILDS_ROOT.mkdir(parents=True, exist_ok=True)
ASSETS_ROOT = data_root() / "extracted_assets"
ASSETS_ROOT.mkdir(parents=True, exist_ok=True)
UPLOADED_ROMS_ROOT = data_root() / "uploaded_roms"
UPLOADED_ROMS_ROOT.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Charmera Firmware Studio", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory active emulator sessions, build directory index & staged user ROMs
_SESSIONS: Dict[str, InteractiveSession] = {}
_BUILDS: Dict[str, Path] = {}
_UPLOADED_ROMS: Dict[str, Path] = {}


def _load_builds_index() -> Dict[str, str]:
    idx = builds_index_file()
    if not idx.is_file():
        return {}
    try:
        data = json.loads(idx.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except Exception:
        return {}


def _register_build_dir(build_id: str, out_dir: Path) -> None:
    resolved = out_dir.resolve()
    _BUILDS[build_id] = resolved
    data = _load_builds_index()
    data[build_id] = str(resolved)
    idx = builds_index_file()
    idx.parent.mkdir(parents=True, exist_ok=True)
    idx.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _resolve_build_dir(build_id: str) -> Optional[Path]:
    if build_id in _BUILDS and _BUILDS[build_id].is_dir():
        return _BUILDS[build_id]
    saved = _load_builds_index().get(build_id)
    if saved:
        p = Path(saved)
        if p.is_dir():
            _BUILDS[build_id] = p
            return p
    default_p = BUILDS_ROOT / build_id
    if default_p.is_dir():
        _BUILDS[build_id] = default_p
        return default_p
    return None


class BuildRequest(BaseModel):
    profile_id: str
    build_all_1987: bool = False
    uploaded_rom_id: Optional[str] = None
    output_dir: Optional[str] = None
    jpeg_quality: str = "high"
    uvc_webcam: bool = False
    features: Dict[str, bool] = Field(default_factory=lambda: {
        "film_looks": True,
        "pixel_fx": True,
        "kodak_frames": True,
        "custom_frames": True,
        "menu_osd": True,
        "themes": True,
        "ux_tweaks": True,
        "restore": True,
    })
    ini_settings: Dict[str, Any] = Field(default_factory=dict)
    films: Optional[List[Dict[str, Any]]] = None
    palettes: Optional[List[Dict[str, Any]]] = None
    kodak_frames: Optional[List[Dict[str, Any]]] = None
    standalone_frames: Optional[List[Dict[str, Any]]] = None
    stock_frames: Optional[List[int]] = None
    custom_theme: Optional[Dict[str, str]] = None


class VerifyRequest(BaseModel):
    build_id: str
    include_thumbnails: bool = True


class PreviewRequest(BaseModel):
    mode: str = "pipeline"  # original | film | pixel | kodak | both | pipeline
    film_cfg: Optional[Dict[str, Any]] = None
    grain_override: Optional[int] = None
    frame_cfg: Optional[Dict[str, Any]] = None
    palette: Optional[Dict[str, Any]] = None
    seed: Optional[int] = None
    sequential_num: int = 42
    source: str = "stock"  # stock | upload | synthetic
    fit_mode: str = "cover"  # cover | contain
    output_format: str = "png"  # png | jpeg
    image_b64: Optional[str] = None


class EmuStartRequest(BaseModel):
    build_id: str
    profile_id: Optional[str] = None


class EmuButtonRequest(BaseModel):
    session_id: str
    button: str


class EmuCaptureRequest(BaseModel):
    session_id: str
    width: int = 800
    height: int = 600
    kodak_frame_idx: Optional[int] = None
    stamp_mode: Optional[int] = None
    pixel_mode: Optional[int] = None
    film_mode: Optional[int] = None


def _collect_dependencies() -> Dict[str, Any]:
    """Check required external toolchain dependencies and return platform install guidance."""
    sys_name = platform.system().lower()
    if sys_name == "darwin":
        arm_cmd = "brew install arm-none-eabi-gcc"
    elif sys_name == "linux":
        arm_cmd = "sudo apt-get install -y gcc-arm-none-eabi binutils-arm-none-eabi"
    else:
        arm_cmd = "Install Arm GNU Toolchain (arm-none-eabi-gcc) and add its bin/ directory to PATH"

    deps: List[Dict[str, Any]] = []
    for tool_id, tool_key, label, required_for in (
        ("arm_gcc", "gcc", "arm-none-eabi-gcc", "Compile ARM7TDMI custom firmware & loader"),
        ("arm_binutils", "objcopy", "arm-none-eabi-binutils (objcopy/ld)", "Link & convert firmware ELF binaries"),
    ):
        try:
            path = find_arm_tool(tool_key)
            present = True
            found_path: Optional[str] = str(path)
        except FileNotFoundError:
            present = False
            found_path = None
        deps.append({
            "id": tool_id,
            "name": label,
            "required_for": required_for,
            "present": present,
            "path": found_path,
            "install_command": arm_cmd,
        })

    missing = [d for d in deps if not d["present"]]
    setup_commands = list(dict.fromkeys(d["install_command"] for d in missing))
    setup_command = " && ".join(setup_commands)
    arm_ok = all(d["present"] for d in deps)

    # Check stock firmware ROMs for every non-template hardware profile
    stock_firmware: List[Dict[str, Any]] = []
    for pid, p in load_profiles(include_templates=False).items():
        rom = find_stock_rom(pid)
        stock_firmware.append({
            "profile_id": pid,
            "display_name": p.get("display_name", pid),
            "sensor": p.get("sensor", "UNKNOWN"),
            "sha1_fw": p.get("sha1_fw", ""),
            "present": rom is not None,
            "path": str(rom) if rom is not None else None,
        })
    missing_stock = [s["profile_id"] for s in stock_firmware if not s["present"]]

    return {
        "platform": sys_name,
        "arm_toolchain_available": arm_ok,
        "dependencies": deps,
        "missing_dependencies": [d["id"] for d in missing],
        "stock_firmware": stock_firmware,
        "missing_stock_profiles": missing_stock,
        "all_ready": len(missing) == 0 and len(missing_stock) == 0,
        "setup_command": setup_command,
        "stock_dir": str(data_root() / "stock-firmware"),
        "default_output_dir": str(default_firmware_output_dir()),
    }


@app.get("/api/health")
@app.get("/api/doctor")
def health() -> Dict[str, Any]:
    dep_info = _collect_dependencies()
    return {
        "ok": True,
        "version": __version__,
        "profiles": len(load_profiles()),
        "frozen": is_frozen(),
        "data_dir": str(data_root()),
        **dep_info,
    }


@app.get("/api/defaults")
def get_defaults() -> Dict[str, Any]:
    return {
        "films": default_film_looks(),
        "palettes": default_pixel_palettes(),
        "kodak_frames": default_kodak_frames(),
        "stock_frames": default_stock_frames(),
        "frame_styles": FRAME_STYLE_NAMES,
        "stamp_modes": STAMP_MODE_NAMES,
        "themes": [
            "YELLOW", "AZURE", "MINT", "SAKURA", "GRAPE", "CHERRY", "SILVER",
            "GB GREEN", "RAINBOW", "SUNSET", "CANDY", "POLKA", "GINGHAM", "CUSTOM",
        ],
    }


@app.get("/api/profiles")
def list_profiles() -> Dict[str, Any]:
    items = []
    for pid, p in load_profiles(include_templates=True).items():
        stock = find_stock_rom(pid)
        items.append({
            "id": pid,
            "display_name": p.get("display_name", pid),
            "camera_family": p.get("camera_family", ""),
            "sensor": p.get("sensor", "UNKNOWN"),
            "status": p.get("status", "verified"),
            "notes": p.get("notes", ""),
            "sha1_fw": p.get("sha1_fw", ""),
            "gain_normal": p.get("gain_normal", 32),
            "has_local_stock": stock is not None,
            "stock_rom_path": str(stock) if stock is not None else None,
            "loader_ram": f"0x{int(p['loader_ram']):05X}" if p.get("loader_ram") else None,
            "symbol_count": len(p.get("addr", {})),
            "mapping_summary": p.get("mapping_summary"),
        })
    return {"profiles": items}


class FolderDetectRequest(BaseModel):
    path: str
    max_photos: int = 200


@app.post("/api/photo-id")
async def api_photo_id(file: UploadFile = File(...)) -> Dict[str, Any]:
    raw = await file.read()
    return identify_photo_bytes(raw)


@app.post("/api/detect/photo")
async def api_detect_photo(files: List[UploadFile] = File(...)) -> Dict[str, Any]:
    items = []
    for f in files:
        raw = await f.read(65536)
        items.append((f.filename or "upload.jpg", raw, None))
    return analyze_media_batch(items)


@app.post("/api/detect/sensor-txt")
async def api_detect_sensor_txt(file: UploadFile = File(...)) -> Dict[str, Any]:
    raw = await file.read(65536)
    return decode_sensor_txt(raw)


@app.post("/api/detect/usb")
def api_detect_usb() -> Dict[str, Any]:
    return detect_connected_usb_cameras()


@app.post("/api/detect/folder")
def api_detect_folder(req: FolderDetectRequest) -> Dict[str, Any]:
    target = Path(req.path).expanduser()
    if not target.is_dir():
        raise HTTPException(status_code=400, detail=f"Folder not found or not a directory: {req.path}")
    return scan_camera_folder(target, max_photos=max(1, min(req.max_photos, 1000)))


@app.post("/api/profiles/{profile_id}/stock-rom")
async def api_register_profile_stock_rom(
    profile_id: str,
    file: UploadFile = File(...),
) -> Dict[str, Any]:
    """Verify and save a user-provided stock firmware once for reuse across Build, Verify, and Emulator."""
    try:
        profile = get_profile(profile_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    raw = await file.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Firmware file exceeds 4 MiB safety limit.")

    report = fingerprint_firmware_bytes(
        raw,
        filename=file.filename or f"{profile_id}.bin",
        target_profile_id=profile_id,
    )
    if not report["safe_as_build_base"] or report["matches_target_profile"] is False:
        detail = f"Firmware rejected for {profile.get('display_name', profile_id)}: {report['verdict_title']}"
        if report["warnings"]:
            detail += " — " + "; ".join(report["warnings"])
        raise HTTPException(status_code=400, detail=detail)

    stock_dir = data_root() / "stock-firmware"
    stock_dir.mkdir(parents=True, exist_ok=True)
    dest = stock_dir / f"{profile_id}.bin"
    dest.write_bytes(raw)
    saved = register_stock_rom(profile_id, dest)
    return {
        "profile_id": profile_id,
        "has_local_stock": True,
        "stock_rom_path": str(saved),
        "filename": file.filename or dest.name,
        "fingerprint": report,
    }


@app.post("/api/firmware/fingerprint")
async def api_firmware_fingerprint(
    file: UploadFile = File(...),
    target_profile_id: Optional[str] = Form(None),
    detected_sensor: Optional[str] = Form(None),
    stage_for_build: bool = Form(True),
) -> Dict[str, Any]:
    raw = await file.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Firmware file exceeds 4 MiB safety limit.")
    report = fingerprint_firmware_bytes(
        raw,
        filename=file.filename or "firmware.bin",
        target_profile_id=target_profile_id or None,
        detected_sensor=detected_sensor or None,
    )
    uploaded_rom_id: Optional[str] = None
    if stage_for_build and report["safe_as_build_base"]:
        uploaded_rom_id = f"rom_{uuid.uuid4().hex[:12]}"
        dest = UPLOADED_ROMS_ROOT / f"{uploaded_rom_id}.bin"
        dest.write_bytes(raw)
        _UPLOADED_ROMS[uploaded_rom_id] = dest
        # Persist verified stock ROM once under its detected profile so Builder, Verify & Emulator reuse it
        det_pid = report.get("detected_profile_id")
        if det_pid:
            stock_dir = data_root() / "stock-firmware"
            stock_dir.mkdir(parents=True, exist_ok=True)
            stock_dest = stock_dir / f"{det_pid}.bin"
            stock_dest.write_bytes(raw)
            register_stock_rom(det_pid, stock_dest)
            report["registered_profile_id"] = det_pid
            report["registered_stock_path"] = str(stock_dest)
    report["uploaded_rom_id"] = uploaded_rom_id
    return report


@app.post("/api/build")
def api_build(req: BuildRequest) -> Dict[str, Any]:
    if req.uploaded_rom_id and req.build_all_1987:
        raise HTTPException(
            status_code=400,
            detail="Cannot batch-build all 1987 targets from a single uploaded firmware file.",
        )

    staged_rom_path: Optional[str] = None
    if req.uploaded_rom_id:
        if "/" in req.uploaded_rom_id or "\\" in req.uploaded_rom_id or ".." in req.uploaded_rom_id:
            raise HTTPException(status_code=400, detail="Invalid uploaded_rom_id.")
        p = _UPLOADED_ROMS.get(req.uploaded_rom_id) or (UPLOADED_ROMS_ROOT / f"{req.uploaded_rom_id}.bin")
        if not p.is_file():
            raise HTTPException(status_code=404, detail="Uploaded firmware image expired or not found. Upload again.")
        fp = fingerprint_firmware_bytes(p.read_bytes(), filename=p.name, target_profile_id=req.profile_id)
        if not fp["safe_as_build_base"] or fp["matches_target_profile"] is False:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Uploaded firmware rejected for {req.profile_id}: {fp['verdict_title']} "
                    + ("; ".join(fp["warnings"]) if fp["warnings"] else "")
                ),
            )
        staged_rom_path = str(p)

    base_out = BUILDS_ROOT
    if req.output_dir and req.output_dir.strip():
        base_out = Path(req.output_dir.strip()).expanduser().resolve()
        try:
            base_out.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot create or write to output directory {base_out}: {exc}",
            ) from exc

    targets = ["v006_sp140a", "v008_sp140a", "v012_ov9732"] if req.build_all_1987 else [req.profile_id]
    results = []
    for pid in targets:
        build_id = f"{pid}_{uuid.uuid4().hex[:8]}"
        out_dir = base_out / build_id
        try:
            cfg = BuildConfig(
                profile_id=pid,
                stock_rom_path=staged_rom_path,
                out_dir=str(out_dir),
                jpeg_quality=req.jpeg_quality,
                uvc_webcam=req.uvc_webcam,
                features=req.features,
                ini_settings=req.ini_settings or {},
                films=req.films,
                palettes=req.palettes,
                kodak_frames=req.kodak_frames,
                standalone_frames=req.standalone_frames,
                stock_frames=req.stock_frames,
                custom_theme=req.custom_theme,
            )
            manifest = compile_build(cfg)
            _register_build_dir(build_id, out_dir)
            results.append({"build_id": build_id, "manifest": manifest})
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Build failed for {pid}: {exc}") from exc
    return {"builds": results}


@app.get("/api/builds")
def api_list_builds() -> Dict[str, Any]:
    seen: Dict[str, Path] = {}
    for bid, p_str in _load_builds_index().items():
        p = Path(p_str)
        if p.is_dir() and (p / "MANIFEST.json").is_file():
            seen[bid] = p
    if BUILDS_ROOT.is_dir():
        for d in BUILDS_ROOT.iterdir():
            if d.is_dir() and (d / "MANIFEST.json").is_file():
                seen.setdefault(d.name, d)
    items = []
    for bid, d in seen.items():
        _BUILDS[bid] = d
        mf = json.loads((d / "MANIFEST.json").read_text(encoding="utf-8"))
        mf.setdefault("output_dir", str(d.resolve()))
        items.append({"build_id": bid, "manifest": mf})
    items.sort(key=lambda x: str(x["manifest"].get("built_at", "")), reverse=True)
    return {"builds": items[:25]}


class PickFolderRequest(BaseModel):
    initial_dir: Optional[str] = None


@app.post("/api/system/pick-folder")
def api_pick_folder(req: PickFolderRequest) -> Dict[str, Any]:
    """Open native OS folder picker dialog (Finder on macOS, Explorer on Windows)."""
    sys_name = platform.system()
    init_dir = Path(req.initial_dir).expanduser() if req.initial_dir else default_firmware_output_dir()
    try:
        if sys_name == "Darwin":
            loc = str(init_dir) if init_dir.is_dir() else str(Path.home())
            escaped = loc.replace("\\", "\\\\").replace('"', '\\"')
            script = (
                f'POSIX path of (choose folder with prompt "Select folder to store compiled Charmera firmware" '
                f'default location (POSIX file "{escaped}"))'
            )
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=120)
            if proc.returncode != 0:
                return {"cancelled": True, "path": None}
            chosen = proc.stdout.strip().rstrip("/")
            return {"cancelled": False, "path": chosen or "/"}
        if sys_name == "Windows":
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
                "$d.Description = 'Select folder to store compiled Charmera firmware';"
                "if ($d.ShowDialog() -eq 'OK') { Write-Output $d.SelectedPath }"
            )
            proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=120)
            chosen = proc.stdout.strip()
            return {"cancelled": not bool(chosen), "path": chosen or None}
        raise HTTPException(status_code=400, detail="Native folder picker is supported on macOS and Windows; type a path manually.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Folder picker failed: {exc}") from exc


@app.post("/api/builds/{build_id}/reveal")
def api_reveal_build(build_id: str) -> Dict[str, Any]:
    """Launch Finder (macOS), Explorer (Windows), or xdg-open (Linux) to show compiled firmware."""
    build_dir = _resolve_build_dir(build_id)
    if not build_dir:
        raise HTTPException(status_code=404, detail="Build folder not found")
    sys_name = platform.system()
    try:
        if sys_name == "Darwin":
            subprocess.Popen(["open", str(build_dir)])
        elif sys_name == "Windows":
            subprocess.Popen(["explorer", str(build_dir)])
        else:
            subprocess.Popen(["xdg-open", str(build_dir)])
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to open file manager: {exc}") from exc
    return {"ok": True, "path": str(build_dir), "platform": sys_name.lower()}


@app.post("/api/verify")
def api_verify(req: VerifyRequest) -> Dict[str, Any]:
    build_dir = _resolve_build_dir(req.build_id)
    if not build_dir:
        raise HTTPException(status_code=404, detail=f"Build {req.build_id} not found")
    try:
        return verify_build(build_dir, run_emulator=True, include_thumbnails=req.include_thumbnails)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/downloads/{build_id}/{filename}")
def api_download(build_id: str, filename: str) -> FileResponse:
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    build_dir = _resolve_build_dir(build_id)
    if not build_dir:
        raise HTTPException(status_code=404, detail="Build not found")
    target = build_dir / filename
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Artifact not found")
    return FileResponse(target, filename=filename)


@app.get("/api/preview/stock-info")
def api_preview_stock_info() -> Dict[str, Any]:
    return {
        "width": CAMERA_WIDTH,
        "height": CAMERA_HEIGHT,
        "aspect": "4:3",
        "source": "stock_ai_landscape" if STOCK_LANDSCAPE_PATH.is_file() else "synthetic_fallback",
        "filename": STOCK_LANDSCAPE_PATH.name,
        "exists": STOCK_LANDSCAPE_PATH.is_file(),
    }


@app.get("/api/preview/stock-image")
def api_preview_stock_image() -> Response:
    if STOCK_LANDSCAPE_PATH.is_file():
        return FileResponse(
            STOCK_LANDSCAPE_PATH,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=3600"},
        )
    img = load_stock_landscape()
    return Response(content=image_to_png_bytes(img), media_type="image/png")


@app.post("/api/preview/convert-upload")
async def api_preview_convert_upload(
    file: UploadFile = File(...),
    fit_mode: str = Form("cover"),
) -> Dict[str, Any]:
    raw = await file.read(20 * 1024 * 1024 + 1)
    if len(raw) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image exceeds 20 MiB upload limit.")
    try:
        src = Image.open(io.BytesIO(raw))
        src.load()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not decode image: {exc}") from exc

    cam_img, info = prepare_camera_image(src, CAMERA_WIDTH, CAMERA_HEIGHT, fit=fit_mode)
    info["source"] = "upload"
    info["filename"] = file.filename or "upload.jpg"
    jpeg = image_to_jpeg_bytes(cam_img, quality=92)
    b64 = base64.b64encode(jpeg).decode("ascii")
    return {
        "image_b64": b64,
        "data_url": f"data:image/jpeg;base64,{b64}",
        "mime_type": "image/jpeg",
        "image_info": info,
    }


@app.post("/api/preview/frame")
def api_preview_frame(req: PreviewRequest) -> Dict[str, Any]:
    if req.image_b64:
        raw = base64.b64decode(req.image_b64.split(",", 1)[-1])
        src = Image.open(io.BytesIO(raw))
        img, img_info = prepare_camera_image(src, CAMERA_WIDTH, CAMERA_HEIGHT, fit=req.fit_mode)
        img_info["source"] = "upload"
    elif req.source == "synthetic":
        img = make_test_photo(CAMERA_WIDTH, CAMERA_HEIGHT)
        img_info = {
            "source": "synthetic",
            "original_width": CAMERA_WIDTH,
            "original_height": CAMERA_HEIGHT,
            "camera_width": CAMERA_WIDTH,
            "camera_height": CAMERA_HEIGHT,
            "fit_mode": req.fit_mode,
            "was_converted": False,
        }
    else:
        img = load_stock_landscape()
        img_info = {
            "source": "stock",
            "original_width": CAMERA_WIDTH,
            "original_height": CAMERA_HEIGHT,
            "camera_width": CAMERA_WIDTH,
            "camera_height": CAMERA_HEIGHT,
            "fit_mode": req.fit_mode,
            "was_converted": False,
        }

    meta: Dict[str, Any] = {}
    if req.mode in ("film", "both", "pipeline") and req.film_cfg:
        img = render_film_look_preview(img, req.film_cfg, grain_override=req.grain_override, seed=req.seed)
    if req.mode in ("pixel", "both", "pipeline") and req.palette:
        img = render_pixel_fx_preview(img, req.palette)
    if req.mode in ("kodak", "both", "pipeline") and req.frame_cfg:
        img, meta = render_kodak_frame_preview(img, req.frame_cfg, seed=req.seed, sequential_num=req.sequential_num)

    if req.output_format.lower() == "jpeg":
        raw_out = image_to_jpeg_bytes(img, quality=92)
        mime = "image/jpeg"
    else:
        raw_out = image_to_png_bytes(img)
        mime = "image/png"
    b64 = base64.b64encode(raw_out).decode("ascii")
    return {
        "png_b64": b64,
        "data_url": f"data:{mime};base64,{b64}",
        "mime_type": mime,
        "image_info": img_info,
        "meta": meta,
    }


@app.post("/api/frames/pack-frm")
async def api_pack_frm(
    file: UploadFile = File(...),
    name: str = Form("CUSTOM"),
    stamp_mode: int = Form(1),
) -> Response:
    raw = await file.read()
    img = Image.open(io.BytesIO(raw)).convert("RGBA")
    blob, meta = pack_custom_frm(img, name=name, stamp_mode=stamp_mode)
    return Response(
        content=blob,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{name[:8].upper() or "CUSTOM"}.FRM"',
            "X-FRM-Nudged-Pairs": str(meta["nudged_pairs"]),
        },
    )


@app.post("/api/emulator/start")
def api_emu_start(req: EmuStartRequest) -> Dict[str, Any]:
    build_dir = _resolve_build_dir(req.build_id)
    if not build_dir:
        raise HTTPException(status_code=404, detail="Build not found")
    manifest = json.loads((build_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    pid = req.profile_id or manifest["profile_id"]
    profile = get_profile(pid)
    stock_p = find_stock_rom(pid)
    if not stock_p:
        raise HTTPException(status_code=400, detail=f"Stock ROM not found for {pid}")

    # Use build's own loader image when running on matching target, else target stock ROM
    if pid == manifest["profile_id"] and (build_dir / "loader_full_2mb.internal.bin").is_file():
        rom = (build_dir / "loader_full_2mb.internal.bin").read_bytes()
    else:
        raw = stock_p.read_bytes()
        rom = raw + b"\xff" * (0x200000 - len(raw)) if len(raw) == 0x169000 else raw

    hack_bytes = (build_dir / "HACK.BIN").read_bytes()
    ini_text = (build_dir / "STUDIO.INI").read_text(encoding="utf-8") if (build_dir / "STUDIO.INI").is_file() else ""
    studio_dat = (build_dir / "STUDIO.DAT").read_bytes() if (build_dir / "STUDIO.DAT").is_file() else b""
    sess = InteractiveSession(
        profile=profile,
        rom_bytes=rom,
        payload_bytes=hack_bytes,
        map_path=build_dir / "HACK.map",
        ini_text=ini_text,
        studio_dat=studio_dat,
    )
    boot = sess.boot()
    sid = uuid.uuid4().hex[:12]
    _SESSIONS[sid] = sess
    lcd_png = sess.render_preview_png()
    return {
        "session_id": sid,
        "profile_id": pid,
        "boot": boot,
        "pipeline": manifest.get("pipeline", {}),
        "lcd_png_b64": base64.b64encode(lcd_png).decode("ascii"),
    }


@app.post("/api/emulator/button")
def api_emu_button(req: EmuButtonRequest) -> Dict[str, Any]:
    sess = _SESSIONS.get(req.session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Emulator session expired")
    res = sess.press_button(req.button)
    return {
        "button": res["button"],
        "menu_open": res["menu_open"],
        "film_mode": res["film_mode"],
        "film_name": res["film_name"],
        "kodak_frame_idx": res["kodak_frame_idx"],
        "pixel_mode": res["pixel_mode"],
        "isp_log": res["isp_log"],
        "lcd_png_b64": base64.b64encode(res["lcd_png"]).decode("ascii"),
    }


@app.post("/api/emulator/capture")
def api_emu_capture(req: EmuCaptureRequest) -> Dict[str, Any]:
    sess = _SESSIONS.get(req.session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Emulator session expired")
    if req.film_mode is not None and "film_select_mode" in sess.syms:
        sess.call_symbol("film_select_mode", r0=req.film_mode)
    if req.kodak_frame_idx is not None and "kodak_frame_set_index" in sess.syms:
        sess.call_symbol("kodak_frame_set_index", r0=req.kodak_frame_idx)
    if req.stamp_mode is not None and "kodak_stamp_set_mode" in sess.syms:
        sess.call_symbol("kodak_stamp_set_mode", r0=req.stamp_mode)
    if req.pixel_mode is not None and "pixel_set_mode" in sess.syms:
        sess.call_symbol("pixel_set_mode", r0=req.pixel_mode)
    cap = sess.simulate_capture(width=req.width, height=req.height)
    return {
        "width": cap["width"],
        "height": cap["height"],
        "canary_pre_ok": cap["canary_pre_ok"],
        "canary_post_ok": cap["canary_post_ok"],
        "stamped_number": cap["stamped_number"],
        "stamped_batch": cap["stamped_batch"],
        "stamped_label": cap["stamped_label"],
        "png_b64": base64.b64encode(cap["png_bytes"]).decode("ascii"),
    }


@app.post("/api/profiles/import-dump")
async def api_import_dump(
    file: UploadFile = File(...),
    ref_profile_id: str = Form("v012_ov9732"),
    profile_id: str = Form("millennium_ii"),
    display_name: str = Form("Millennium II (Imported)"),
    extract_assets: bool = Form(True),
) -> Dict[str, Any]:
    raw = await file.read()
    info = inspect_rom(raw)
    if not info["spii_ok"]:
        raise HTTPException(status_code=400, detail="Not a valid Generalplus SPII Charmera dump")

    ref_prof = get_profile(ref_profile_id)
    ref_rom_path = find_stock_rom(ref_profile_id)
    if not ref_rom_path:
        raise HTTPException(status_code=400, detail=f"Reference ROM for {ref_profile_id} not found locally")
    ref_rom = ref_rom_path.read_bytes()

    mapped = map_profile_from_reference(
        target_rom=raw,
        ref_rom=ref_rom,
        ref_profile=ref_prof,
        profile_id=profile_id,
        display_name=display_name,
        camera_family=info["sensor_info"]["camera_family"],
    )
    saved_path = save_custom_profile(mapped)
    stock_dir = data_root() / "stock-firmware"
    stock_dir.mkdir(parents=True, exist_ok=True)
    (stock_dir / f"{mapped['id']}.bin").write_bytes(raw)

    extracted = []
    if extract_assets and info["gp_resource_count"] > 0:
        out_dir = ASSETS_ROOT / mapped["id"]
        extracted = extract_gp_resources(raw, out_dir, convert_frames=True)

    return {
        "saved_profile": str(saved_path.name),
        "inspection": info,
        "mapping_summary": mapped["mapping_summary"],
        "confidence": mapped["confidence"],
        "extracted_count": len(extracted),
        "extracted_assets": extracted[:30],
    }


# Serve built React frontend if web/dist exists
WEB_DIST = web_dist_dir()
if WEB_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB_DIST), html=True), name="static")
