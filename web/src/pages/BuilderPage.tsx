import { useEffect, useState } from "react";
import { fingerprintFirmware, identifyPhoto, pickOutputFolder, revealBuildFolder, runBuild } from "../api";
import type {
  BuildRecord,
  FilmLook,
  KodakFrameCfg,
  PixelPalette,
  ProfileSummary,
  StagedBaseRom,
  StockFrameDef,
} from "../types";

interface Props {
  profiles: ProfileSummary[];
  selectedProfile: string;
  setSelectedProfile: (pid: string) => void;
  detectedSensor: string | null;
  stagedRom: StagedBaseRom | null;
  setStagedRom: (rom: StagedBaseRom | null) => void;
  ensureStockRom: (profileId: string, onReady?: () => void) => void;
  onProfilesChanged: () => void;
  defaultOutputDir: string;
  platform: string;
  builds: BuildRecord[];
  films: FilmLook[];
  palettes: PixelPalette[];
  kodakFrames: KodakFrameCfg[];
  stockFrames: StockFrameDef[];
  themes: string[];
  onBuildsCreated: (created: BuildRecord[]) => void;
  onGoDetect: () => void;
  onGoVerify: (buildId: string) => void;
  onGoEmulator: (buildId: string) => void;
}

const CORE_FEATURE_META: { key: string; label: string; desc: string }[] = [
  { key: "menu_osd", label: "In-Camera PLAY Menu", desc: "Quick OSD controls in Photo mode" },
  { key: "themes", label: "13+ UI Themes", desc: "Yellow/Azure/Mint/GB Green/Custom" },
  { key: "ux_tweaks", label: "UX Tweaks", desc: "Boot mode, sound mutes, flash, burst, keys" },
  { key: "pixel_fx", label: "Bayer Pixelizer & Grain", desc: "4x4/8x8 ordered dither, LUT, lottery, grain" },
  { key: "custom_frames", label: "Stock GP+ & SD .FRM Engine", desc: "STRIP/DESKTOP/STICKERS/1987 + custom PNGs" },
  { key: "restore", label: "Safe Factory Restore", desc: "Zero-write SD restore trigger" },
];

export default function BuilderPage({
  profiles,
  selectedProfile,
  setSelectedProfile,
  detectedSensor,
  stagedRom,
  setStagedRom,
  ensureStockRom,
  onProfilesChanged,
  defaultOutputDir,
  platform,
  builds,
  films,
  palettes,
  kodakFrames,
  stockFrames,
  themes,
  onBuildsCreated,
  onGoDetect,
  onGoVerify,
  onGoEmulator,
}: Props) {
  const [buildAll, setBuildAll] = useState(false);
  const [jpegQuality, setJpegQuality] = useState("high");
  const [uvcWebcam, setUvcWebcam] = useState(false);
  const [bootMode, setBootMode] = useState(1);
  const [theme, setTheme] = useState(0);
  const [features, setFeatures] = useState<Record<string, boolean>>({
    menu_osd: true,
    themes: true,
    ux_tweaks: true,
    pixel_fx: true,
    custom_frames: true,
    restore: true,
  });
  const [selectedFilmIdx, setSelectedFilmIdx] = useState<number[]>([]);
  const [filmFrameEnabled, setFilmFrameEnabled] = useState<Record<number, boolean>>({});
  const [selectedFrameIdx, setSelectedFrameIdx] = useState<number[]>([]);
  const [selectedStockIdx, setSelectedStockIdx] = useState<number[]>([]);
  const [selectedPaletteIdx, setSelectedPaletteIdx] = useState<number[]>([]);
  const [addonSubTab, setAddonSubTab] = useState<"filters" | "frames" | "stock" | "palettes">("filters");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [idResult, setIdResult] = useState<Record<string, unknown> | null>(null);
  const [romCheckMsg, setRomCheckMsg] = useState("");
  const [compilePromptOpen, setCompilePromptOpen] = useState(false);
  const [outputDir, setOutputDir] = useState("");
  const [pickingDir, setPickingDir] = useState(false);
  const [revealMsg, setRevealMsg] = useState("");

  useEffect(() => {
    if (defaultOutputDir && !outputDir) {
      setOutputDir(defaultOutputDir);
    }
  }, [defaultOutputDir]);

  const revealLabel =
    platform === "windows"
      ? "Show in Explorer"
      : platform === "darwin"
        ? "Show in Finder"
        : "Open Folder";

  useEffect(() => {
    if (films.length > 0 && selectedFilmIdx.length === 0) {
      setSelectedFilmIdx(films.map((_, i) => i));
      const frameMap: Record<number, boolean> = {};
      films.forEach((f, i) => {
        frameMap[i] = f.border_type !== 0;
      });
      setFilmFrameEnabled(frameMap);
    }
  }, [films]);

  useEffect(() => {
    if (kodakFrames.length > 0 && selectedFrameIdx.length === 0) {
      // Default: select Pixel Film & Pixel LCD standalone frames as examples
      setSelectedFrameIdx(kodakFrames.map((_, i) => i));
    }
  }, [kodakFrames]);

  useEffect(() => {
    if (stockFrames.length > 0 && selectedStockIdx.length === 0) {
      setSelectedStockIdx(stockFrames.map((s) => s.index));
    }
  }, [stockFrames]);

  useEffect(() => {
    if (palettes.length > 0 && selectedPaletteIdx.length === 0) {
      setSelectedPaletteIdx(palettes.map((_, i) => i));
    }
  }, [palettes]);

  const toggleIndex = (list: number[], idx: number, setter: (next: number[]) => void) => {
    if (list.includes(idx)) setter(list.filter((x) => x !== idx));
    else setter([...list, idx].sort((a, b) => a - b));
  };

  const handlePhotoId = async (file?: File) => {
    if (!file) return;
    setError("");
    try {
      const res = await identifyPhoto(file);
      setIdResult(res);
      const recs = (res.recommended_profiles as string[]) || [];
      if (recs.length > 0 && profiles.some((p) => p.id === recs[0] && p.status !== "awaiting_dump")) {
        setSelectedProfile(recs[0]);
      }
    } catch (e) {
      setError(String(e));
    }
  };

  const handleUploadBaseRom = async (file?: File) => {
    if (!file) return;
    setError("");
    setRomCheckMsg("Verifying firmware SHA fingerprint...");
    try {
      const report = await fingerprintFirmware(file, selectedProfile, detectedSensor || undefined, true);
      if (!report.safe_as_build_base || !report.uploaded_rom_id) {
        setStagedRom(null);
        setError(`Firmware rejected (${report.status}): ${report.verdict_title}`);
        setRomCheckMsg("");
        return;
      }
      setBuildAll(false);
      if (report.detected_profile_id) setSelectedProfile(report.detected_profile_id);
      setStagedRom({ uploaded_rom_id: report.uploaded_rom_id, filename: file.name, report });
      onProfilesChanged();
      setRomCheckMsg("");
    } catch (e) {
      setRomCheckMsg("");
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const handleOpenCompilePrompt = () => {
    setError("");
    setRevealMsg("");
    if (!outputDir && defaultOutputDir) setOutputDir(defaultOutputDir);
    setCompilePromptOpen(true);
  };

  const handleBrowseOutputDir = async () => {
    setPickingDir(true);
    try {
      const res = await pickOutputFolder(outputDir || defaultOutputDir);
      if (!res.cancelled && res.path) {
        setOutputDir(res.path);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setPickingDir(false);
    }
  };

  const handleRevealBuild = async (buildId: string) => {
    setError("");
    setRevealMsg("");
    try {
      const res = await revealBuildFolder(buildId);
      setRevealMsg(`Opened ${res.path}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const handleCompile = async (chosenDir?: string) => {
    setCompilePromptOpen(false);
    setBusy(true);
    setError("");
    setRevealMsg("");
    try {
      // Pipeline Step 2: collect selected film filters (preserving per-entry frame toggle) & standalone frames
      const chosenFilms = selectedFilmIdx
        .filter((i) => i >= 0 && i < films.length)
        .map((i) => {
          const f = films[i];
          const wantsFrame = filmFrameEnabled[i] ?? f.border_type !== 0;
          return {
            ...f,
            border_type: wantsFrame ? (f.border_type || 1) : 0,
          };
        });
      const chosenStandaloneFrames = selectedFrameIdx
        .filter((i) => i >= 0 && i < kodakFrames.length)
        .map((i) => kodakFrames[i]);
      const chosenPalettes = features.pixel_fx
        ? selectedPaletteIdx.filter((i) => i >= 0 && i < palettes.length).map((i) => palettes[i])
        : [];

      const created = await runBuild({
        profile_id: selectedProfile,
        build_all_1987: buildAll && !stagedRom,
        uploaded_rom_id: stagedRom ? stagedRom.uploaded_rom_id : undefined,
        output_dir: (chosenDir ?? outputDir).trim() || undefined,
        jpeg_quality: jpegQuality,
        uvc_webcam: uvcWebcam,
        features: {
          ...features,
          custom_frames: features.custom_frames || selectedStockIdx.length > 0,
          film_looks:
            chosenFilms.length > 0 ||
            chosenStandaloneFrames.length > 0 ||
            selectedStockIdx.length > 0 ||
            chosenPalettes.length > 0,
          kodak_frames:
            chosenStandaloneFrames.length > 0 ||
            chosenFilms.some((f) => f.border_type === 1),
        },
        ini_settings: { boot_mode: bootMode, theme, mute_click: 1, stamp_mode: 1 },
        films: chosenFilms,
        palettes: chosenPalettes,
        kodak_frames: kodakFrames,
        standalone_frames: chosenStandaloneFrames,
        stock_frames: selectedStockIdx,
      });
      onBuildsCreated(created);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const latest = builds[0];

  return (
    <div>
      {error && <div className="alert err">{error}</div>}

      <div className="card">
        <h2>
          <span>1. Target Hardware Profile</span>
          <label className="toggle-item" style={{ padding: "5px 10px", fontSize: 12 }}>
            <input
              type="checkbox"
              disabled={!!stagedRom}
              checked={buildAll && !stagedRom}
              onChange={(e) => setBuildAll(e.target.checked)}
            />
            Batch build all 1987 targets (v006 + v008 + v012)
          </label>
        </h2>

        <div className="grid-3">
          {profiles.map((p) => {
            const isTemplate = p.status === "awaiting_dump";
            const isSel = !buildAll && selectedProfile === p.id;
            return (
              <button
                key={p.id}
                type="button"
                className={`profile-card ${isSel ? "selected" : ""} ${isTemplate ? "disabled" : ""}`}
                onClick={() => {
                  if (!isTemplate) {
                    setBuildAll(false);
                    setSelectedProfile(p.id);
                    if (!p.has_local_stock) {
                      ensureStockRom(p.id);
                    }
                  }
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <strong style={{ fontSize: 13 }}>{p.display_name}</strong>
                  <span className={`badge ${p.status === "verified" ? "ok" : isTemplate ? "warn" : ""}`}>
                    {p.status}
                  </span>
                </div>
                <div style={{ marginTop: 6, display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <span className="badge">{p.sensor}</span>
                  <span className="badge">gain {p.gain_normal}</span>
                  {!isTemplate && (
                    p.has_local_stock
                      ? <span className="badge ok">ROM ready</span>
                      : <span className="badge warn">ROM needed</span>
                  )}
                </div>
                <div style={{ marginTop: 6, fontSize: 11, color: "var(--muted)" }}>{p.notes}</div>
              </button>
            );
          })}
        </div>

        <div style={{ marginTop: 14, display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <label className="btn" style={{ fontSize: 12 }}>
            Identify from PICT*.JPG
            <input
              type="file"
              accept="image/jpeg"
              style={{ display: "none" }}
              onChange={(e) => handlePhotoId(e.target.files?.[0])}
            />
          </label>
          <label className="btn" style={{ fontSize: 12 }}>
            Upload &amp; Verify Base FW (.bin)
            <input
              type="file"
              accept=".bin"
              style={{ display: "none" }}
              onChange={(e) => handleUploadBaseRom(e.target.files?.[0])}
            />
          </label>
          <button className="btn" style={{ fontSize: 12 }} onClick={onGoDetect}>
            Full Detect &amp; SHA Fingerprint Tool →
          </button>
          {detectedSensor && <span className="badge ok">Camera sensor: {detectedSensor}</span>}
          {romCheckMsg && <span className="badge warn">{romCheckMsg}</span>}
          {idResult && (
            <span className={`badge ${idResult.confidence === "high" ? "ok" : "warn"}`}>
              Sensor hint: {String(idResult.sensor)} — {String(idResult.note)}
            </span>
          )}
        </div>

        {stagedRom && (
          <div className="alert ok" style={{ marginTop: 12, marginBottom: 0, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <div style={{ fontSize: 12 }}>
              <strong>Using Verified Uploaded Base FW:</strong>{" "}
              <span style={{ fontFamily: "var(--mono)" }}>{stagedRom.filename}</span> —{" "}
              {stagedRom.report.verdict_title} (SHA-256{" "}
              <code>{stagedRom.report.hashes.sha256_full.slice(0, 12)}…</code>)
            </div>
            <button className="btn" style={{ padding: "4px 10px", fontSize: 11 }} onClick={() => setStagedRom(null)}>
              Use Local Stock ROM Instead
            </button>
          </div>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <h2>
            <span>2. Modular Pipeline (`HACK.BIN` + `STUDIO.DAT`)</span>
            <span className="badge ok">
              {Object.values(features).filter(Boolean).length} features →{" "}
              {selectedFilmIdx.length +
                selectedFrameIdx.length +
                selectedStockIdx.length +
                (features.pixel_fx ? selectedPaletteIdx.length : 0)}{" "}
              modes
            </span>
          </h2>

          <h3 style={{ marginTop: 4 }}>Step 1 · Core Firmware Features</h3>
          <div className="toggle-grid">
            {CORE_FEATURE_META.map((f) => (
              <label key={f.key} className="toggle-item">
                <input
                  type="checkbox"
                  checked={!!features[f.key]}
                  onChange={(e) =>
                    setFeatures((prev) => ({ ...prev, [f.key]: e.target.checked }))
                  }
                />
                <div>
                  <div style={{ fontWeight: 600 }}>{f.label}</div>
                  <div style={{ fontSize: 11, color: "var(--muted)" }}>{f.desc}</div>
                </div>
              </label>
            ))}
          </div>

          <h3>Step 2 · Filter &amp; Frame Addons (Appended to `STUDIO.DAT`)</h3>
          <p style={{ fontSize: 12, color: "var(--muted)", marginTop: 0, marginBottom: 8 }}>
            Each checked filter (with or without its frame) and each checked standalone frame (no
            filter) is appended directly as its own selectable camera mode — no combinatorial
            multiplication.
          </p>

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 8 }}>
            <button
              type="button"
              className={`btn ${addonSubTab === "filters" ? "primary" : ""}`}
              style={{ padding: "5px 10px", fontSize: 12 }}
              onClick={() => setAddonSubTab("filters")}
            >
              Film Filters ({selectedFilmIdx.length}/{films.length})
            </button>
            <button
              type="button"
              className={`btn ${addonSubTab === "frames" ? "primary" : ""}`}
              style={{ padding: "5px 10px", fontSize: 12 }}
              onClick={() => setAddonSubTab("frames")}
            >
              Kodak / Pixel Frames ({selectedFrameIdx.length}/{kodakFrames.length})
            </button>
            <button
              type="button"
              className={`btn ${addonSubTab === "stock" ? "primary" : ""}`}
              style={{ padding: "5px 10px", fontSize: 12 }}
              onClick={() => setAddonSubTab("stock")}
            >
              Stock GP+ Frames ({selectedStockIdx.length}/{stockFrames.length})
            </button>
            {features.pixel_fx && (
              <button
                type="button"
                className={`btn ${addonSubTab === "palettes" ? "primary" : ""}`}
                style={{ padding: "5px 10px", fontSize: 12 }}
                onClick={() => setAddonSubTab("palettes")}
              >
                Pixel Palettes ({selectedPaletteIdx.length}/{palettes.length})
              </button>
            )}
          </div>

          {addonSubTab === "filters" && (
            <div style={{ marginBottom: 12 }}>
              <div style={{ display: "flex", gap: 6, marginBottom: 6 }}>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "3px 8px", fontSize: 11 }}
                  onClick={() => setSelectedFilmIdx(films.map((_, i) => i))}
                >
                  Select All
                </button>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "3px 8px", fontSize: 11 }}
                  onClick={() => setSelectedFilmIdx([])}
                >
                  Clear
                </button>
              </div>
              <div className="toggle-grid" style={{ maxHeight: 190, overflowY: "auto" }}>
                {films.map((f, i) => {
                  const checked = selectedFilmIdx.includes(i);
                  const withFrame = filmFrameEnabled[i] ?? f.border_type !== 0;
                  const kname = kodakFrames[f.border_idx]?.name || `Frame #${f.border_idx}`;
                  return (
                    <div
                      key={`${f.name}-${i}`}
                      className="toggle-item"
                      style={{ justifyContent: "space-between", padding: "6px 8px", fontSize: 12 }}
                    >
                      <label style={{ display: "flex", alignItems: "center", gap: 7, cursor: "pointer" }}>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleIndex(selectedFilmIdx, i, setSelectedFilmIdx)}
                        />
                        <span style={{ fontWeight: 600 }}>{f.name}</span>
                      </label>
                      {checked && (
                        <button
                          type="button"
                          className={`badge ${withFrame ? "ok" : ""}`}
                          style={{ cursor: "pointer", border: "1px solid var(--border)" }}
                          title="Toggle whether this filter entry includes its frame"
                          onClick={() =>
                            setFilmFrameEnabled((prev) => ({ ...prev, [i]: !withFrame }))
                          }
                        >
                          {withFrame ? `+ ${kname}` : "No Frame"}
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {addonSubTab === "frames" && (
            <div style={{ marginBottom: 12 }}>
              <div style={{ display: "flex", gap: 6, marginBottom: 6 }}>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "3px 8px", fontSize: 11 }}
                  onClick={() => setSelectedFrameIdx(kodakFrames.map((_, i) => i))}
                >
                  Select All
                </button>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "3px 8px", fontSize: 11 }}
                  onClick={() => setSelectedFrameIdx([])}
                >
                  Clear
                </button>
              </div>
              <div className="toggle-grid" style={{ maxHeight: 190, overflowY: "auto" }}>
                {kodakFrames.map((kf, i) => (
                  <label key={`${kf.name}-${i}`} className="toggle-item" style={{ padding: "6px 8px", fontSize: 12 }}>
                    <input
                      type="checkbox"
                      checked={selectedFrameIdx.includes(i)}
                      onChange={() => toggleIndex(selectedFrameIdx, i, setSelectedFrameIdx)}
                    />
                    <div>
                      <div style={{ fontWeight: 600 }}>{kf.name}</div>
                      <div style={{ fontSize: 10, color: "var(--muted)" }}>
                        Frame only (no color filter) · {kf.emulsion}
                      </div>
                    </div>
                  </label>
                ))}
              </div>
            </div>
          )}

          {addonSubTab === "stock" && (
            <div style={{ marginBottom: 12 }}>
              <div style={{ display: "flex", gap: 6, marginBottom: 6 }}>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "3px 8px", fontSize: 11 }}
                  onClick={() => setSelectedStockIdx(stockFrames.map((s) => s.index))}
                >
                  Select All
                </button>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "3px 8px", fontSize: 11 }}
                  onClick={() => setSelectedStockIdx([])}
                >
                  Clear
                </button>
              </div>
              <div className="toggle-grid" style={{ maxHeight: 190, overflowY: "auto" }}>
                {stockFrames.map((sf) => (
                  <label key={sf.index} className="toggle-item" style={{ padding: "6px 8px", fontSize: 12 }}>
                    <input
                      type="checkbox"
                      checked={selectedStockIdx.includes(sf.index)}
                      onChange={() => toggleIndex(selectedStockIdx, sf.index, setSelectedStockIdx)}
                    />
                    <div>
                      <div style={{ fontWeight: 600 }}>{sf.name}</div>
                      <div style={{ fontSize: 10, color: "var(--muted)" }}>
                        Built-in GP+ stock frame ({sf.stock_name})
                      </div>
                    </div>
                  </label>
                ))}
              </div>
            </div>
          )}

          {addonSubTab === "palettes" && features.pixel_fx && (
            <div style={{ marginBottom: 12 }}>
              <div style={{ display: "flex", gap: 6, marginBottom: 6 }}>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "3px 8px", fontSize: 11 }}
                  onClick={() => setSelectedPaletteIdx(palettes.map((_, i) => i))}
                >
                  Select All
                </button>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "3px 8px", fontSize: 11 }}
                  onClick={() => setSelectedPaletteIdx([])}
                >
                  Clear
                </button>
              </div>
              <div className="toggle-grid" style={{ maxHeight: 190, overflowY: "auto" }}>
                {palettes.map((pal, i) => (
                  <label key={`${pal.name}-${i}`} className="toggle-item" style={{ padding: "6px 8px", fontSize: 12 }}>
                    <input
                      type="checkbox"
                      checked={selectedPaletteIdx.includes(i)}
                      onChange={() => toggleIndex(selectedPaletteIdx, i, setSelectedPaletteIdx)}
                    />
                    <div>
                      <div style={{ fontWeight: 600 }}>{pal.name}</div>
                      <div style={{ fontSize: 10, color: "var(--muted)" }}>
                        {pal.block_scale}×{pal.block_scale} · {pal.colors.length} colors
                      </div>
                    </div>
                  </label>
                ))}
              </div>
            </div>
          )}

          <h3>Flash &amp; Default Options</h3>
          <div className="field-row">
            <label className="field">
              JPEG Quality
              <select value={jpegQuality} onChange={(e) => setJpegQuality(e.target.value)}>
                <option value="stock">Stock (85/75/80)</option>
                <option value="high">High (92/85/90)</option>
                <option value="ultra">Ultra (95/88/92)</option>
              </select>
            </label>
            <label className="field">
              Boot Mode
              <select value={bootMode} onChange={(e) => setBootMode(Number(e.target.value))}>
                <option value={0}>Stock Menu</option>
                <option value={1}>Straight to Photo</option>
                <option value={2}>Straight to Video</option>
              </select>
            </label>
            <label className="field">
              Default UI Theme
              <select value={theme} onChange={(e) => setTheme(Number(e.target.value))}>
                {themes.map((t, i) => (
                  <option key={t} value={i}>
                    {i}: {t}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="toggle-item" style={{ marginBottom: 14 }}>
            <input
              type="checkbox"
              checked={uvcWebcam}
              onChange={(e) => setUvcWebcam(e.target.checked)}
            />
            <div>
              <div style={{ fontWeight: 600 }}>Enable USB-C UVC Webcam Patch</div>
              <div style={{ fontSize: 11, color: "var(--muted)" }}>
                Verified 1-instruction BNE→NOP toggle (v006, v008_test & v012)
              </div>
            </div>
          </label>

          <button className="btn primary" disabled={busy} onClick={handleOpenCompilePrompt}>
            {busy ? "Compiling ARM7TDMI Firmware..." : buildAll ? "Compile All 1987 Targets" : `Compile ${selectedProfile}`}
          </button>
        </div>

        <div className="card">
          <h2>
            <span>3. Build Output & Memory Budget</span>
            {latest && <span className="badge ok">{latest.manifest.profile_id}</span>}
          </h2>
          {!latest ? (
            <p style={{ color: "var(--muted)" }}>
              No build compiled yet. Click <strong>Compile</strong> to build safe 0x169000-byte install/restore images and HACK.BIN.
            </p>
          ) : (
            <div>
              <div style={{ fontSize: 12, color: "var(--muted)" }}>
                Payload + `.bss`:{" "}
                <strong style={{ color: "var(--text)" }}>
                  {latest.manifest.payload_bss_end.toLocaleString()} /{" "}
                  {latest.manifest.payload_budget_bytes.toLocaleString()} B
                </strong>{" "}
                ({Math.round((latest.manifest.payload_bss_end / latest.manifest.payload_budget_bytes) * 100)}%)
              </div>
              <div className="meter">
                <div
                  className="meter-fill"
                  style={{
                    width: `${Math.min(100, (latest.manifest.payload_bss_end / latest.manifest.payload_budget_bytes) * 100)}%`,
                  }}
                />
              </div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginBottom: 8 }}>
                Loader: {latest.manifest.loader_bytes} / {latest.manifest.loader_slot_bytes} B · JPEG: {latest.manifest.jpeg_quality} · UVC:{" "}
                {latest.manifest.uvc_webcam ? "ON" : "OFF"}
              </div>
              {latest.manifest.output_dir && (
                <div
                  style={{
                    fontSize: 11,
                    fontFamily: "var(--mono)",
                    color: "var(--muted)",
                    background: "var(--panel-2)",
                    border: "1px solid var(--border)",
                    borderRadius: 6,
                    padding: "6px 8px",
                    marginBottom: 10,
                    wordBreak: "break-all",
                  }}
                >
                  Saved to: {latest.manifest.output_dir}
                </div>
              )}
              {revealMsg && <div className="alert ok" style={{ fontSize: 12, marginBottom: 10 }}>{revealMsg}</div>}

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
                <button
                  type="button"
                  className="btn primary"
                  onClick={() => void handleRevealBuild(latest.build_id)}
                >
                  {revealLabel}
                </button>
                <button className="btn" onClick={() => onGoVerify(latest.build_id)}>
                  Run 6-Stage Verify Suite
                </button>
                <button className="btn" onClick={() => onGoEmulator(latest.build_id)}>
                  Open in Emulator
                </button>
              </div>

              <h3>Download Artifacts</h3>
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                {[
                  latest.manifest.bundle_zip,
                  latest.manifest.install_file,
                  latest.manifest.restore_file,
                  "HACK.BIN",
                  "STUDIO.DAT",
                  "STUDIO.INI",
                ].map((fn) => (
                  <a
                    key={fn}
                    className="btn"
                    style={{ justifyContent: "space-between", fontFamily: "var(--mono)", fontSize: 12 }}
                    href={`/api/downloads/${latest.build_id}/${fn}`}
                  >
                    <span>{fn}</span>
                    <span className="badge">
                      {latest.manifest.files[fn]?.bytes?.toLocaleString() || ""} B
                    </span>
                  </a>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {builds.length > 1 && (
        <div className="card">
          <h2>Recent Builds</h2>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {builds.slice(0, 8).map((b) => (
              <button key={b.build_id} className="btn" onClick={() => onGoVerify(b.build_id)}>
                <span style={{ fontFamily: "var(--mono)", fontSize: 12 }}>{b.build_id}</span>
                <span className="badge">{b.manifest.sensor}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {compilePromptOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="compile-dir-title"
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(0,0,0,0.72)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: 20,
            zIndex: 1050,
          }}
        >
          <div className="card" style={{ maxWidth: 540, width: "100%", marginBottom: 0 }}>
            <h2 id="compile-dir-title">
              <span>Choose Firmware Output Folder</span>
              <span className="badge">{buildAll ? "All 1987" : selectedProfile}</span>
            </h2>
            <p style={{ fontSize: 13, color: "var(--muted)", marginTop: 0 }}>
              Compiled firmware files (<code>JH_5408*.bin</code>, <code>HACK.BIN</code>,{" "}
              <code>STUDIO.DAT</code>, <code>STUDIO.INI</code>, and SD bundle <code>.zip</code>)
              will be saved inside a new build subfolder at this location:
            </p>
            <div style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 10 }}>
              <input
                type="text"
                value={outputDir}
                onChange={(e) => setOutputDir(e.target.value)}
                placeholder={defaultOutputDir || "/path/to/output"}
                style={{ flex: 1 }}
              />
              <button
                type="button"
                className="btn"
                disabled={pickingDir}
                onClick={() => void handleBrowseOutputDir()}
              >
                {pickingDir ? "Opening..." : "Browse…"}
              </button>
            </div>
            {defaultOutputDir && outputDir !== defaultOutputDir && (
              <div style={{ marginBottom: 10 }}>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "4px 9px", fontSize: 11 }}
                  onClick={() => setOutputDir(defaultOutputDir)}
                >
                  Reset to Default ({defaultOutputDir})
                </button>
              </div>
            )}
            <div style={{ display: "flex", gap: 10, justifyContent: "flex-end", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn"
                onClick={() => setCompilePromptOpen(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn primary"
                disabled={!outputDir.trim()}
                onClick={() => void handleCompile(outputDir)}
              >
                Compile &amp; Save
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
