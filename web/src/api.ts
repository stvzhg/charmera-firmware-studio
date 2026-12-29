import type {
  BuildRecord,
  FilmLook,
  KodakFrameCfg,
  PixelPalette,
  ProfileSummary,
  VerifyReport,
} from "./types";

const jsonHeaders = { "Content-Type": "application/json" };

export async function fetchDefaults(): Promise<{
  films: FilmLook[];
  palettes: PixelPalette[];
  kodak_frames: KodakFrameCfg[];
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

export async function renderPreview(payload: {
  mode: "kodak" | "pixel" | "both";
  frame_cfg?: KodakFrameCfg;
  palette?: PixelPalette;
  seed?: number;
}): Promise<{ png_b64: string; meta: Record<string, unknown> }> {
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
