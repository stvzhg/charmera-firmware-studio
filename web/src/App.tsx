import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { fetchBuilds, fetchDefaults, fetchDoctor, fetchProfiles, uploadProfileStockRom } from "./api";
import BuilderPage from "./pages/BuilderPage";
import DetectPage from "./pages/DetectPage";
import DoctorPage from "./pages/DoctorPage";
import EmulatorPage from "./pages/EmulatorPage";
import FilterLabPage from "./pages/FilterLabPage";
import FrameStudioPage from "./pages/FrameStudioPage";
import MillenniumPage from "./pages/MillenniumPage";
import PreviewPage from "./pages/PreviewPage";
import VerifyPage from "./pages/VerifyPage";
import type {
  BuildRecord,
  FilmLook,
  HealthReport,
  KodakFrameCfg,
  PixelPalette,
  ProfileSummary,
  StagedBaseRom,
  StockFrameDef,
  UploadedPreviewAsset,
} from "./types";

type TabId = "builder" | "detect" | "preview" | "filters" | "frames" | "emulator" | "verify" | "millennium" | "doctor";

const TABS: { id: TabId; label: string }[] = [
  { id: "builder", label: "Builder" },
  { id: "detect", label: "Detect & Verify FW" },
  { id: "preview", label: "Preview Studio" },
  { id: "filters", label: "Filter Lab" },
  { id: "frames", label: "Frame Studio" },
  { id: "emulator", label: "Emulator" },
  { id: "verify", label: "Verify Suite" },
  { id: "millennium", label: "Millennium Profiler" },
  { id: "doctor", label: "Studio Doctor" },
];

export default function App() {
  const [tab, setTab] = useState<TabId>("builder");
  const [profiles, setProfiles] = useState<ProfileSummary[]>([]);
  const [selectedProfile, setSelectedProfile] = useState<string>("v012_ov9732");
  const [detectedSensor, setDetectedSensor] = useState<string | null>(null);
  const [stagedRom, setStagedRom] = useState<StagedBaseRom | null>(null);
  const [previewSource, setPreviewSource] = useState<"stock" | "upload">("stock");
  const [uploadedPreview, setUploadedPreview] = useState<UploadedPreviewAsset | null>(null);
  const [fitMode, setFitMode] = useState<"cover" | "contain">("cover");
  const [builds, setBuilds] = useState<BuildRecord[]>([]);
  const [activeBuildId, setActiveBuildId] = useState<string>("");
  const [films, setFilms] = useState<FilmLook[]>([]);
  const [palettes, setPalettes] = useState<PixelPalette[]>([]);
  const [kodakFrames, setKodakFrames] = useState<KodakFrameCfg[]>([]);
  const [stockFrames, setStockFrames] = useState<StockFrameDef[]>([]);
  const [themes, setThemes] = useState<string[]>([]);
  const [loadErr, setLoadErr] = useState<string>("");
  const [uiScale, setUiScale] = useState<number>(1);
  const canvasRef = useRef<HTMLDivElement | null>(null);

  const recomputeScale = useCallback(() => {
    const el = canvasRef.current;
    if (!el) return;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const cw = Math.max(el.offsetWidth || 1360, 1);
    const ch = Math.max(el.scrollHeight || el.offsetHeight || 1, 1);
    const next = Math.min(vw / cw, vh / ch, 1.35);
    const clamped = Math.max(0.25, Math.round(next * 1000) / 1000);
    setUiScale((prev) => (Math.abs(prev - clamped) > 0.002 ? clamped : prev));
  }, []);

  useLayoutEffect(() => {
    recomputeScale();
  }, [tab, builds, profiles, loadErr, recomputeScale]);

  useEffect(() => {
    const el = canvasRef.current;
    window.addEventListener("resize", recomputeScale);
    let ro: ResizeObserver | undefined;
    let mo: MutationObserver | undefined;
    if (el && typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(() => recomputeScale());
      ro.observe(el);
    }
    if (el && typeof MutationObserver !== "undefined") {
      mo = new MutationObserver(() => requestAnimationFrame(recomputeScale));
      mo.observe(el, { childList: true, subtree: true, attributes: true });
    }
    const onLoad = () => recomputeScale();
    window.addEventListener("load", onLoad);
    return () => {
      window.removeEventListener("resize", recomputeScale);
      window.removeEventListener("load", onLoad);
      ro?.disconnect();
      mo?.disconnect();
    };
  }, [recomputeScale]);

  // Once-per-version stock firmware prompt modal (shared across Builder, Verify, Emulator)
  const [romPromptPid, setRomPromptPid] = useState<string | null>(null);
  const [romPromptBusy, setRomPromptBusy] = useState(false);
  const [romPromptErr, setRomPromptErr] = useState("");
  const romPromptCallbackRef = useRef<(() => void) | null>(null);

  const reloadProfiles = async () => {
    const p = await fetchProfiles();
    setProfiles(p);
    return p;
  };

  const ensureStockRom = (profileId: string, onReady?: () => void) => {
    const prof = profiles.find((p) => p.id === profileId);
    if (!prof || prof.status === "awaiting_dump") return;
    if (prof.has_local_stock) {
      if (onReady) onReady();
      return;
    }
    romPromptCallbackRef.current = onReady || null;
    setRomPromptErr("");
    setRomPromptPid(profileId);
  };

  const handleRomPromptFile = async (file?: File) => {
    if (!file || !romPromptPid) return;
    setRomPromptBusy(true);
    setRomPromptErr("");
    try {
      await uploadProfileStockRom(romPromptPid, file);
      await reloadProfiles();
      const cb = romPromptCallbackRef.current;
      romPromptCallbackRef.current = null;
      setRomPromptPid(null);
      if (cb) cb();
    } catch (e) {
      setRomPromptErr(e instanceof Error ? e.message : String(e));
    } finally {
      setRomPromptBusy(false);
    }
  };

  const promptProfile = romPromptPid ? profiles.find((p) => p.id === romPromptPid) : null;

  // Charmera Studio Doctor startup prompt (persisted "do not show next time")
  const DOCTOR_HIDE_KEY = "charmera_hide_doctor_prompt";
  const [doctorReport, setDoctorReport] = useState<HealthReport | null>(null);
  const [doctorPromptOpen, setDoctorPromptOpen] = useState(false);
  const [doctorDontShow, setDoctorDontShow] = useState<boolean>(() =>
    typeof window !== "undefined" && window.localStorage.getItem(DOCTOR_HIDE_KEY) === "1"
  );
  const [doctorChecking, setDoctorChecking] = useState(false);
  const [doctorCopied, setDoctorCopied] = useState(false);
  const [doctorBusyPid, setDoctorBusyPid] = useState<string | null>(null);
  const [doctorErr, setDoctorErr] = useState("");

  const refreshDoctor = useCallback(async (respectHidePref: boolean) => {
    setDoctorChecking(true);
    try {
      const h = await fetchDoctor();
      setDoctorReport(h);
      const hidden =
        respectHidePref &&
        typeof window !== "undefined" &&
        window.localStorage.getItem(DOCTOR_HIDE_KEY) === "1";
      if (!h.all_ready && !hidden) {
        setDoctorPromptOpen(true);
      } else if (h.all_ready) {
        setDoctorPromptOpen(false);
      }
    } catch {
      // Ignore transient doctor errors; loadErr already surfaces API connectivity issues
    } finally {
      setDoctorChecking(false);
    }
  }, []);

  const setHideDoctorPref = (hide: boolean) => {
    setDoctorDontShow(hide);
    if (typeof window !== "undefined") {
      if (hide) window.localStorage.setItem(DOCTOR_HIDE_KEY, "1");
      else window.localStorage.removeItem(DOCTOR_HIDE_KEY);
    }
  };

  const dismissDoctorPrompt = () => {
    setHideDoctorPref(doctorDontShow);
    setDoctorPromptOpen(false);
    setDoctorCopied(false);
    setDoctorErr("");
  };

  const handleDoctorRomSelect = async (profileId: string, file?: File) => {
    if (!file) return;
    setDoctorBusyPid(profileId);
    setDoctorErr("");
    try {
      await uploadProfileStockRom(profileId, file);
      await reloadProfiles();
      await refreshDoctor(false);
    } catch (e) {
      setDoctorErr(e instanceof Error ? e.message : String(e));
    } finally {
      setDoctorBusyPid(null);
    }
  };

  const copySetupCommand = async () => {
    const cmd = doctorReport?.setup_command;
    if (!cmd) return;
    try {
      await navigator.clipboard.writeText(cmd);
      setDoctorCopied(true);
      setTimeout(() => setDoctorCopied(false), 1800);
    } catch {
      setDoctorCopied(false);
    }
  };

  useEffect(() => {
    void refreshDoctor(true);
    Promise.all([fetchDefaults(), fetchProfiles(), fetchBuilds()])
      .then(([d, p, b]) => {
        setFilms(d.films);
        setPalettes(d.palettes);
        setKodakFrames(d.kodak_frames);
        setStockFrames(d.stock_frames || []);
        setThemes(d.themes);
        setProfiles(p);
        setBuilds(b);
        if (b.length > 0) setActiveBuildId(b[0].build_id);
      })
      .catch((e) => setLoadErr(String(e)));
  }, []);

  const handleBuildsCreated = (created: BuildRecord[]) => {
    setBuilds((prev) => [...created, ...prev]);
    if (created.length > 0) setActiveBuildId(created[0].build_id);
  };

  return (
    <div className="viewport-frame">
      <div
        ref={canvasRef}
        className="app-scale-canvas"
        style={{ transform: `scale(${uiScale})` }}
      >
        <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-badge">CF</div>
          <div>
            <h1>Charmera Firmware Studio</h1>
            <div className="sub">1987 v006 / v008 / v012 · Extensible to Millennium · ARM7TDMI</div>
          </div>
        </div>
        <nav className="tabs" aria-label="Studio navigation">
          {TABS.map((t) => {
            const doctorIssues =
              t.id === "doctor" && doctorReport && !doctorReport.all_ready
                ? doctorReport.missing_dependencies.length + doctorReport.missing_stock_profiles.length
                : 0;
            return (
              <button
                key={t.id}
                className={`tab-btn ${tab === t.id ? "active" : ""}`}
                onClick={() => setTab(t.id)}
              >
                {t.label}
                {doctorIssues > 0 && (
                  <span className="badge warn" style={{ marginLeft: 6, padding: "1px 6px", fontSize: 10 }}>
                    {doctorIssues}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </header>

      <main className="main-content">
        {loadErr && <div className="alert err">Failed to reach Studio API: {loadErr}</div>}

        {tab === "builder" && (
          <BuilderPage
            profiles={profiles}
            selectedProfile={selectedProfile}
            setSelectedProfile={setSelectedProfile}
            detectedSensor={detectedSensor}
            stagedRom={stagedRom}
            setStagedRom={setStagedRom}
            ensureStockRom={ensureStockRom}
            onProfilesChanged={() => void reloadProfiles()}
            defaultOutputDir={doctorReport?.default_output_dir || ""}
            platform={doctorReport?.platform || "darwin"}
            builds={builds}
            films={films}
            palettes={palettes}
            kodakFrames={kodakFrames}
            stockFrames={stockFrames}
            themes={themes}
            onBuildsCreated={handleBuildsCreated}
            onGoDetect={() => setTab("detect")}
            onGoVerify={(id) => {
              setActiveBuildId(id);
              setTab("verify");
            }}
            onGoEmulator={(id) => {
              setActiveBuildId(id);
              setTab("emulator");
            }}
          />
        )}
        {tab === "detect" && (
          <DetectPage
            profiles={profiles}
            selectedProfile={selectedProfile}
            detectedSensor={detectedSensor}
            onApplyDetectedCamera={(pid, sensor) => {
              if (pid && profiles.some((p) => p.id === pid && p.status !== "awaiting_dump")) {
                setSelectedProfile(pid);
              }
              if (sensor) setDetectedSensor(sensor);
            }}
            onUseVerifiedFirmware={(staged) => {
              setStagedRom(staged);
              if (staged.report.detected_profile_id) {
                setSelectedProfile(staged.report.detected_profile_id);
              }
              void reloadProfiles();
            }}
            onGoBuilder={() => setTab("builder")}
          />
        )}
        {tab === "preview" && (
          <PreviewPage
            films={films}
            palettes={palettes}
            kodakFrames={kodakFrames}
            previewSource={previewSource}
            setPreviewSource={setPreviewSource}
            uploadedPreview={uploadedPreview}
            setUploadedPreview={setUploadedPreview}
            fitMode={fitMode}
            setFitMode={setFitMode}
          />
        )}
        {tab === "filters" && (
          <FilterLabPage
            films={films}
            setFilms={setFilms}
            palettes={palettes}
            setPalettes={setPalettes}
            previewSource={previewSource}
            setPreviewSource={setPreviewSource}
            uploadedPreview={uploadedPreview}
            setUploadedPreview={setUploadedPreview}
            fitMode={fitMode}
            setFitMode={setFitMode}
          />
        )}
        {tab === "frames" && (
          <FrameStudioPage
            films={films}
            kodakFrames={kodakFrames}
            setKodakFrames={setKodakFrames}
            previewSource={previewSource}
            setPreviewSource={setPreviewSource}
            uploadedPreview={uploadedPreview}
            setUploadedPreview={setUploadedPreview}
            fitMode={fitMode}
            setFitMode={setFitMode}
          />
        )}
        {tab === "emulator" && (
          <EmulatorPage
            profiles={profiles}
            builds={builds}
            activeBuildId={activeBuildId}
            setActiveBuildId={setActiveBuildId}
            kodakFrames={kodakFrames}
            palettes={palettes}
            ensureStockRom={ensureStockRom}
          />
        )}
        {tab === "verify" && (
          <VerifyPage
            profiles={profiles}
            builds={builds}
            activeBuildId={activeBuildId}
            setActiveBuildId={setActiveBuildId}
            ensureStockRom={ensureStockRom}
          />
        )}
        {tab === "millennium" && (
          <MillenniumPage
            profiles={profiles}
            onProfileImported={async () => {
              await reloadProfiles();
              await refreshDoctor(false);
            }}
          />
        )}
        {tab === "doctor" && (
          <DoctorPage
            report={doctorReport}
            checking={doctorChecking}
            hideOnStartup={doctorDontShow}
            onToggleHideOnStartup={setHideDoctorPref}
            onRecheck={() => refreshDoctor(false)}
            onStockUploaded={async () => {
              await reloadProfiles();
              await refreshDoctor(false);
            }}
          />
        )}
      </main>
      </div>
      </div>

      {doctorPromptOpen && doctorReport && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="doctor-prompt-title"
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
          <div className="card" style={{ maxWidth: 620, width: "100%", maxHeight: "90vh", overflowY: "auto", marginBottom: 0 }}>
            <h2 id="doctor-prompt-title">
              <span>Charmera Studio Doctor</span>
              <span className="badge warn">
                {doctorReport.missing_dependencies.length + doctorReport.missing_stock_profiles.length} missing
              </span>
            </h2>
            <p style={{ fontSize: 13, color: "var(--muted)", marginTop: 0 }}>
              Some required build tools or stock firmware ROMs were not detected. You can select
              stock <code>.bin</code> files per version below or view this anytime in the{" "}
              <strong>Studio Doctor</strong> tab.
            </p>
            {doctorErr && <div className="alert err">{doctorErr}</div>}

            <h3 style={{ marginTop: 8, marginBottom: 6 }}>Toolchain Dependencies</h3>
            <div style={{ display: "grid", gap: 6, marginBottom: 10 }}>
              {doctorReport.dependencies.map((d) => (
                <div
                  key={d.id}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 10,
                    padding: "7px 10px",
                    borderRadius: 8,
                    background: "var(--panel-2)",
                    border: "1px solid var(--border)",
                    fontSize: 12,
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600, color: "var(--text)" }}>{d.name}</div>
                    <div style={{ color: "var(--muted)" }}>{d.required_for}</div>
                  </div>
                  <span className={`badge ${d.present ? "ok" : "warn"}`}>
                    {d.present ? "Installed" : "Missing"}
                  </span>
                </div>
              ))}
            </div>
            {doctorReport.setup_command && (
              <div style={{ marginBottom: 12 }}>
                <div style={{ fontSize: 12, color: "var(--muted)", marginBottom: 4 }}>
                  Run this command in your terminal to install missing toolchain dependencies:
                </div>
                <div className="mono-box" style={{ maxHeight: 90, userSelect: "all" }}>
                  {doctorReport.setup_command}
                </div>
              </div>
            )}

            <h3 style={{ marginTop: 10, marginBottom: 6 }}>Stock Firmware ROMs (Per Version)</h3>
            <div style={{ display: "grid", gap: 6, marginBottom: 12 }}>
              {doctorReport.stock_firmware.map((s) => (
                <div
                  key={s.profile_id}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 10,
                    padding: "7px 10px",
                    borderRadius: 8,
                    background: "var(--panel-2)",
                    border: "1px solid var(--border)",
                    fontSize: 12,
                    flexWrap: "wrap",
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600, color: "var(--text)" }}>
                      {s.display_name} <span className="badge">{s.sensor}</span>
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span className={`badge ${s.present ? "ok" : "warn"}`}>
                      {s.present ? "Ready" : "Missing"}
                    </span>
                    <label className={`btn ${s.present ? "" : "primary"}`} style={{ padding: "4px 9px", fontSize: 11 }}>
                      {doctorBusyPid === s.profile_id
                        ? "Verifying..."
                        : s.present
                          ? "Replace .bin"
                          : "Select .bin"}
                      <input
                        type="file"
                        accept=".bin"
                        style={{ display: "none" }}
                        disabled={doctorBusyPid !== null}
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) void handleDoctorRomSelect(s.profile_id, f);
                          e.currentTarget.value = "";
                        }}
                      />
                    </label>
                  </div>
                </div>
              ))}
            </div>

            <label
              className="toggle-item"
              style={{ marginBottom: 14, fontSize: 12, padding: "7px 10px" }}
            >
              <input
                type="checkbox"
                checked={doctorDontShow}
                onChange={(e) => setDoctorDontShow(e.target.checked)}
              />
              <span>Do not show next time</span>
            </label>
            <div style={{ display: "flex", gap: 10, justifyContent: "flex-end", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn"
                disabled={doctorChecking}
                onClick={() => void refreshDoctor(false)}
              >
                {doctorChecking ? "Checking..." : "Recheck"}
              </button>
              {doctorReport.setup_command && (
                <button type="button" className="btn" onClick={() => void copySetupCommand()}>
                  {doctorCopied ? "Copied!" : "Copy Command"}
                </button>
              )}
              <button type="button" className="btn primary" onClick={dismissDoctorPrompt}>
                Continue
              </button>
            </div>
          </div>
        </div>
      )}

      {promptProfile && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(0,0,0,0.68)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: 20,
            zIndex: 1000,
          }}
        >
          <div className="card" style={{ maxWidth: 480, width: "100%", marginBottom: 0 }}>
            <h2>
              <span>Stock Firmware Required</span>
              <span className="badge warn">{promptProfile.sensor}</span>
            </h2>
            <p style={{ fontSize: 13, color: "var(--muted)", marginTop: 0 }}>
              Select the clean stock firmware <code>.bin</code> for{" "}
              <strong style={{ color: "var(--text)" }}>{promptProfile.display_name}</strong>.
              It will be SHA-verified, saved once, and reused automatically by <strong>Builder</strong>,{" "}
              <strong>Verify Suite</strong>, and <strong>Emulator</strong>.
            </p>
            {romPromptErr && <div className="alert err">{romPromptErr}</div>}
            <div style={{ display: "flex", gap: 10, justifyContent: "flex-end", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn"
                disabled={romPromptBusy}
                onClick={() => {
                  romPromptCallbackRef.current = null;
                  setRomPromptPid(null);
                  setRomPromptErr("");
                }}
              >
                Cancel
              </button>
              <label className="btn primary">
                {romPromptBusy ? "Verifying & Saving..." : `Select ${promptProfile.id} .bin`}
                <input
                  type="file"
                  accept=".bin"
                  style={{ display: "none" }}
                  disabled={romPromptBusy}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void handleRomPromptFile(f);
                    e.currentTarget.value = "";
                  }}
                />
              </label>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
