import { useState } from "react";
import { pressEmuButton, startEmulator, triggerEmuCapture } from "../api";
import type { BuildRecord, KodakFrameCfg, PixelPalette, ProfileSummary } from "../types";

interface Props {
  profiles: ProfileSummary[];
  builds: BuildRecord[];
  activeBuildId: string;
  setActiveBuildId: (id: string) => void;
  kodakFrames: KodakFrameCfg[];
  palettes: PixelPalette[];
  ensureStockRom: (profileId: string, onReady?: () => void) => void;
}

export default function EmulatorPage({
  profiles,
  builds,
  activeBuildId,
  setActiveBuildId,
  ensureStockRom,
}: Props) {
  const [targetProfile, setTargetProfile] = useState("");
  const [sessionId, setSessionId] = useState("");
  const [lcdPng, setLcdPng] = useState("");
  const [capPng, setCapPng] = useState("");
  const [capMeta, setCapMeta] = useState<Record<string, unknown> | null>(null);
  const [hacklog, setHacklog] = useState("");
  const [status, setStatus] = useState("");
  const [activeModeIdx, setActiveModeIdx] = useState<number>(0);
  const [activeModeName, setActiveModeName] = useState<string>("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const activeBuild = builds.find((b) => b.build_id === activeBuildId);
  const compiledEntries = activeBuild?.manifest.pipeline?.compiled_entries || [];
  const neededProfileId = targetProfile || activeBuild?.manifest.profile_id || "";
  const neededProfile = profiles.find((p) => p.id === neededProfileId);

  const executeStart = async () => {
    if (!activeBuildId) return;
    setBusy(true);
    setError("");
    try {
      const res = await startEmulator(activeBuildId, targetProfile || undefined);
      setSessionId(res.session_id);
      setLcdPng(`data:image/png;base64,${res.lcd_png_b64}`);
      setHacklog(res.boot.hacklog || `(return r0=${res.boot.return_r0}, patches=${res.boot.patch_count})`);
      const firstEntry = compiledEntries[0];
      setActiveModeIdx(0);
      setActiveModeName(firstEntry ? firstEntry.name : "");
      setStatus(`Running ${res.profile_id} · ${res.boot.patch_count} verified patches`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleStart = () => {
    if (!activeBuildId) return;
    if (neededProfile && !neededProfile.has_local_stock) {
      ensureStockRom(neededProfile.id, () => void executeStart());
      return;
    }
    void executeStart();
  };

  const handleButton = async (btn: string) => {
    if (!sessionId) return;
    try {
      const res = await pressEmuButton(sessionId, btn);
      setLcdPng(`data:image/png;base64,${res.lcd_png_b64}`);
      setActiveModeIdx(res.film_mode ?? 0);
      setActiveModeName(res.film_name || "");
      setStatus(
        `Btn ${btn} · Mode #${(res.film_mode ?? 0) + 1}/${Math.max(1, compiledEntries.length)}: ${res.film_name} · Menu=${res.menu_open ? "OPEN" : "CLOSED"}`
      );
    } catch (e) {
      setError(String(e));
    }
  };

  const handleCapture = async () => {
    if (!sessionId) return;
    setBusy(true);
    try {
      const res = await triggerEmuCapture({
        session_id: sessionId,
        width: 800,
        height: 600,
      });
      setCapPng(`data:image/png;base64,${res.png_b64}`);
      setCapMeta(res);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {error && <div className="alert err">{error}</div>}

      <div className="card">
        <h2>
          <span>Interactive Multi-Hardware ARM7TDMI Emulator</span>
          {neededProfile && (
            <span className={`badge ${neededProfile.has_local_stock ? "ok" : "warn"}`}>
              {neededProfile.has_local_stock ? `${neededProfile.id}: ROM ready` : `${neededProfile.id}: ROM needed`}
            </span>
          )}
        </h2>
        <div className="field-row">
          <label className="field">
            Compiled Build
            <select value={activeBuildId} onChange={(e) => setActiveBuildId(e.target.value)}>
              <option value="">— select build —</option>
              {builds.map((b) => (
                <option key={b.build_id} value={b.build_id}>
                  {b.build_id} ({b.manifest.sensor})
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            Emulate on Hardware ROM (test mismatch guard too!)
            <select value={targetProfile} onChange={(e) => setTargetProfile(e.target.value)}>
              <option value="">Matching build target</option>
              {profiles
                .filter((p) => p.status !== "awaiting_dump")
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.display_name}
                  </option>
                ))}
            </select>
          </label>
          <div style={{ display: "flex", alignItems: "flex-end", gap: 8, flexWrap: "wrap" }}>
            {neededProfile && !neededProfile.has_local_stock && (
              <button className="btn" onClick={() => ensureStockRom(neededProfile.id)}>
                Provide {neededProfile.id} Stock FW
              </button>
            )}
            <button className="btn primary" disabled={!activeBuildId || busy} onClick={handleStart}>
              {sessionId ? "Reboot Emulator" : "Boot Unicorn Emulator"}
            </button>
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h2>Virtual Camera (160×80 RGB565 LCD)</h2>
          <div className="emu-body">
            <div className="emu-lcd-bezel">
              {lcdPng ? (
                <img src={lcdPng} alt="Emulated LCD" className="emu-lcd" />
              ) : (
                <div style={{ height: 140, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--muted)", fontFamily: "var(--mono)" }}>
                  POWER OFF — Boot Emulator
                </div>
              )}
            </div>
            <div className="emu-controls">
              {["UP", "DOWN", "PLAY", "SHUTTER", "POWER"].map((b) => (
                <button
                  key={b}
                  className={`btn ${b === "SHUTTER" ? "primary" : ""}`}
                  disabled={!sessionId}
                  onClick={() => handleButton(b)}
                >
                  {b}
                </button>
              ))}
            </div>
            {status && (
              <div style={{ marginTop: 12, textAlign: "center", fontFamily: "var(--mono)", fontSize: 12, color: "var(--amber)" }}>
                {status}
              </div>
            )}
          </div>

          <h3>Boot Log (`HACKLOG.TXT`)</h3>
          <div className="mono-box">{hacklog || "—"}</div>
        </div>

        <div className="card">
          <h2>
            <span>Full GP420 ARM Capture Preview (800×600)</span>
            {sessionId && activeModeName && (
              <span className="badge ok">
                #{activeModeIdx + 1}: {activeModeName}
              </span>
            )}
          </h2>
          <p style={{ fontSize: 12, color: "var(--muted)", marginTop: 0 }}>
            Use <strong>UP</strong> / <strong>DOWN</strong> on the virtual camera to cycle through
            the compiled filters, custom frames, stock GP+ frames, and pixel palettes, then capture
            the active mode.
          </p>

          {compiledEntries.length > 0 && (
            <div style={{ display: "flex", gap: 5, flexWrap: "wrap", marginBottom: 12, maxHeight: 110, overflowY: "auto" }}>
              {compiledEntries.map((ce) => (
                <span
                  key={ce.index}
                  className={`badge ${sessionId && activeModeIdx === ce.index ? "ok" : ""}`}
                  style={{ fontSize: 11 }}
                >
                  {ce.index + 1}. {ce.name}
                </span>
              ))}
            </div>
          )}

          <button
            className="btn primary"
            disabled={!sessionId || busy}
            onClick={handleCapture}
            style={{ marginBottom: 12 }}
          >
            Simulate Full Capture (Active Mode + Guard Canaries)
          </button>

          {capMeta && (
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
              <span className={`badge ${capMeta.canary_pre_ok && capMeta.canary_post_ok ? "ok" : "err"}`}>
                Canaries: {capMeta.canary_pre_ok && capMeta.canary_post_ok ? "CLEAN" : "CORRUPTED"}
              </span>
              {Boolean(capMeta.stamped_label) && (
                <span className="badge warn">Stamped: {String(capMeta.stamped_label)}</span>
              )}
              {Boolean(capMeta.stamped_batch) && <span className="badge">Batch: {String(capMeta.stamped_batch)}</span>}
            </div>
          )}

          {capPng && <img src={capPng} alt="Full GP420 ARM capture" className="preview-img" />}
        </div>
      </div>
    </div>
  );
}
