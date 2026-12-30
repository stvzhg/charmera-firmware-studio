import type {
  BuildRecord,
  DetectBatchReport,
  FilmLook,
  FirmwareFingerprintReport,
  HealthReport,
  KodakFrameCfg,
  PixelPalette,
  PreviewImageInfo,
  ProfileSummary,
  SensorTxtReport,
  StockFrameDef,
  UsbDetectReport,
  VerifyReport,
} from "./types";

const jsonHeaders = { "Content-Type": "application/json" };

export async function fetchHealth(): Promise<HealthReport> {
  const r = await fetch("/api/health");
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function fetchDoctor(): Promise<HealthReport> {
  const r = await fetch("/api/doctor");
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function fetchDefaults(): Promise<{
  films: FilmLook[];
  palettes: PixelPalette[];
  kodak_frames: KodakFrameCfg[];
  stock_frames: StockFrameDef[];
  frame_styles: Record<string, string>;
  stamp_modes: Record<string, string>;
  themes: string[];
}> {
  const r = await fetch("/api/defaults");
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function fetchProfiles(): Promise<ProfileSummary[]> {
  const r = await fetch("/api/profiles");
  if (!r.ok) throw new Error(await r.text());
  const d = await r.json();
  return d.profiles;
}

export async function fetchBuilds(): Promise<BuildRecord[]> {
  const r = await fetch("/api/builds");
  if (!r.ok) throw new Error(await r.text());
  const d = await r.json();
  return d.builds;
}

export async function identifyPhoto(file: File): Promise<Record<string, unknown>> {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch("/api/photo-id", { method: "POST", body: fd });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function detectMediaFiles(files: File[]): Promise<DetectBatchReport> {
  const fd = new FormData();
  for (const f of files) fd.append("files", f);
  const r = await fetch("/api/detect/photo", { method: "POST", body: fd });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Detection failed");
  }
  return r.json();
}

export async function detectSensorTxt(file: File): Promise<SensorTxtReport> {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch("/api/detect/sensor-txt", { method: "POST", body: fd });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "SENSOR.TXT decode failed");
  }
  return r.json();
}

export async function detectUsbCameras(): Promise<UsbDetectReport> {
  const r = await fetch("/api/detect/usb", { method: "POST" });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "USB detection failed");
  }
  return r.json();
}

export async function detectCameraFolder(path: string): Promise<DetectBatchReport> {
  const r = await fetch("/api/detect/folder", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ path }),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Folder scan failed");
  }
  return r.json();
}

export async function uploadProfileStockRom(
  profileId: string,
  file: File,
): Promise<{
  profile_id: string;
  has_local_stock: boolean;
  stock_rom_path: string;
  filename: string;
  fingerprint: FirmwareFingerprintReport;
}> {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch(`/api/profiles/${encodeURIComponent(profileId)}/stock-rom`, {
    method: "POST",
    body: fd,
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Failed to save stock firmware");
  }
  return r.json();
}

export async function fingerprintFirmware(
  file: File,
  targetProfileId?: string,
  detectedSensor?: string,
  stageForBuild = true,
): Promise<FirmwareFingerprintReport> {
  const fd = new FormData();
  fd.append("file", file);
  if (targetProfileId) fd.append("target_profile_id", targetProfileId);
  if (detectedSensor) fd.append("detected_sensor", detectedSensor);
  fd.append("stage_for_build", stageForBuild ? "true" : "false");
  const r = await fetch("/api/firmware/fingerprint", { method: "POST", body: fd });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Fingerprint check failed");
  }
  return r.json();
}

export async function runBuild(payload: Record<string, unknown>): Promise<BuildRecord[]> {
  const r = await fetch("/api/build", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Build failed");
  }
  const d = await r.json();
  return d.builds;
}

export async function pickOutputFolder(initialDir?: string): Promise<{ cancelled: boolean; path: string | null }> {
  const r = await fetch("/api/system/pick-folder", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ initial_dir: initialDir || undefined }),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Folder picker failed");
  }
  return r.json();
}

export async function revealBuildFolder(buildId: string): Promise<{ ok: boolean; path: string; platform: string }> {
  const r = await fetch(`/api/builds/${encodeURIComponent(buildId)}/reveal`, { method: "POST" });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Failed to open folder");
  }
  return r.json();
}

export async function runVerify(buildId: string): Promise<VerifyReport> {
  const r = await fetch("/api/verify", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ build_id: buildId, include_thumbnails: true }),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Verification failed");
  }
  return r.json();
}

export async function convertPreviewUpload(
  file: File,
  fitMode: "cover" | "contain" = "cover",
): Promise<{
  image_b64: string;
  data_url: string;
  mime_type: string;
  image_info: PreviewImageInfo;
}> {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("fit_mode", fitMode);
  const r = await fetch("/api/preview/convert-upload", { method: "POST", body: fd });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Image conversion failed");
  }
  return r.json();
}

export async function renderPreview(payload: {
  mode: "original" | "film" | "kodak" | "pixel" | "both" | "pipeline";
  film_cfg?: FilmLook;
  grain_override?: number;
  frame_cfg?: KodakFrameCfg;
  palette?: PixelPalette;
  seed?: number;
  source?: "stock" | "upload" | "synthetic";
  fit_mode?: "cover" | "contain";
  output_format?: "png" | "jpeg";
  image_b64?: string;
}): Promise<{
  png_b64: string;
  data_url: string;
  mime_type: string;
  image_info: PreviewImageInfo;
  meta: Record<string, unknown>;
}> {
  const r = await fetch("/api/preview/frame", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function startEmulator(buildId: string, profileId?: string) {
  const r = await fetch("/api/emulator/start", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ build_id: buildId, profile_id: profileId }),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Failed to start emulator");
  }
  return r.json();
}

export async function pressEmuButton(sessionId: string, button: string) {
  const r = await fetch("/api/emulator/button", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ session_id: sessionId, button }),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function triggerEmuCapture(payload: {
  session_id: string;
  width?: number;
  height?: number;
  kodak_frame_idx?: number;
  stamp_mode?: number;
  pixel_mode?: number;
  film_mode?: number;
}) {
  const r = await fetch("/api/emulator/capture", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function importDump(form: FormData) {
  const r = await fetch("/api/profiles/import-dump", {
    method: "POST",
    body: form,
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    throw new Error(err.detail || "Dump import failed");
  }
  return r.json();
}
