import { useEffect, useState } from "react";
import { fetchBuilds, fetchDefaults, fetchProfiles } from "./api";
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

  const reloadProfiles = async () => {
    const p = await fetchProfiles();
    setProfiles(p);
  };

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
          />
        )}
        {tab === "verify" && (
          <VerifyPage
            builds={builds}
            activeBuildId={activeBuildId}
            setActiveBuildId={setActiveBuildId}
          />
        )}
        {tab === "millennium" && (
          <MillenniumPage
            profiles={profiles}
            onProfileImported={reloadProfiles}
          />
        )}
      </main>
    </div>
  );
}
