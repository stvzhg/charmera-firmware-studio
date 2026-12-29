import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { fetchBuilds, fetchDefaults, fetchProfiles, uploadProfileStockRom } from "./api";
import BuilderPage from "./pages/BuilderPage";
import DetectPage from "./pages/DetectPage";
import EmulatorPage from "./pages/EmulatorPage";
import FilterLabPage from "./pages/FilterLabPage";
import FrameStudioPage from "./pages/FrameStudioPage";
import MillenniumPage from "./pages/MillenniumPage";
import PreviewPage from "./pages/PreviewPage";
import VerifyPage from "./pages/VerifyPage";
import type {
  BuildRecord,
  FilmLook,
  KodakFrameCfg,
  PixelPalette,
  ProfileSummary,
  StagedBaseRom,
  UploadedPreviewAsset,
} from "./types";

type TabId = "builder" | "detect" | "preview" | "filters" | "frames" | "emulator" | "verify" | "millennium";

const TABS: { id: TabId; label: string }[] = [
  { id: "builder", label: "Builder" },
  { id: "detect", label: "Detect & Verify FW" },
  { id: "preview", label: "Preview Studio" },
  { id: "filters", label: "Filter Lab" },
  { id: "frames", label: "Frame Studio" },
  { id: "emulator", label: "Emulator" },
  { id: "verify", label: "Verify Suite" },
  { id: "millennium", label: "Millennium Profiler" },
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

  useEffect(() => {
    Promise.all([fetchDefaults(), fetchProfiles(), fetchBuilds()])
      .then(([d, p, b]) => {
        setFilms(d.films);
        setPalettes(d.palettes);
        setKodakFrames(d.kodak_frames);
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
          {TABS.map((t) => (
            <button
              key={t.id}
              className={`tab-btn ${tab === t.id ? "active" : ""}`}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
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
            builds={builds}
            films={films}
            palettes={palettes}
            kodakFrames={kodakFrames}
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
            }}
          />
        )}
      </main>
      </div>
      </div>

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
