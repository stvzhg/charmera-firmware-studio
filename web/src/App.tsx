import { useEffect, useState } from "react";
import { fetchBuilds, fetchDefaults, fetchProfiles } from "./api";
import BuilderPage from "./pages/BuilderPage";
import EmulatorPage from "./pages/EmulatorPage";
import FilterLabPage from "./pages/FilterLabPage";
import FrameStudioPage from "./pages/FrameStudioPage";
import MillenniumPage from "./pages/MillenniumPage";
import VerifyPage from "./pages/VerifyPage";
import type {
  BuildRecord,
  FilmLook,
  KodakFrameCfg,
  PixelPalette,
  ProfileSummary,
} from "./types";

type TabId = "builder" | "filters" | "frames" | "emulator" | "verify" | "millennium";

const TABS: { id: TabId; label: string }[] = [
  { id: "builder", label: "Builder" },
  { id: "filters", label: "Filter Lab" },
  { id: "frames", label: "Frame Studio" },
  { id: "emulator", label: "Emulator" },
  { id: "verify", label: "Verify Suite" },
  { id: "millennium", label: "Millennium Profiler" },
];

export default function App() {
  const [tab, setTab] = useState<TabId>("builder");
  const [profiles, setProfiles] = useState<ProfileSummary[]>([]);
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
            builds={builds}
            films={films}
            palettes={palettes}
            kodakFrames={kodakFrames}
            themes={themes}
            onBuildsCreated={handleBuildsCreated}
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
        {tab === "filters" && (
          <FilterLabPage
            films={films}
            setFilms={setFilms}
            palettes={palettes}
            setPalettes={setPalettes}
          />
        )}
        {tab === "frames" && (
          <FrameStudioPage
            kodakFrames={kodakFrames}
            setKodakFrames={setKodakFrames}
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
