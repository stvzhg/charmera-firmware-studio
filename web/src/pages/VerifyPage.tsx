import { useState } from "react";
import { runVerify } from "../api";
import type { BuildRecord, VerifyReport } from "../types";

interface Props {
  builds: BuildRecord[];
  activeBuildId: string;
  setActiveBuildId: (id: string) => void;
}

export default function VerifyPage({ builds, activeBuildId, setActiveBuildId }: Props) {
  const [report, setReport] = useState<VerifyReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const handleRun = async () => {
    if (!activeBuildId) return;
    setBusy(true);
    setError("");
    try {
      const r = await runVerify(activeBuildId);
      setReport(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {error && <div className="alert err">{error}</div>}

      <div className="card">
        <h2>6-Stage Fail-Closed Verification & Emulator Test Suite</h2>
        <div className="field-row">
          <label className="field">
            Build to Verify
            <select value={activeBuildId} onChange={(e) => setActiveBuildId(e.target.value)}>
              <option value="">— select build —</option>
              {builds.map((b) => (
                <option key={b.build_id} value={b.build_id}>
                  {b.build_id} ({b.manifest.sensor})
                </option>
              ))}
            </select>
          </label>
          <div style={{ display: "flex", alignItems: "flex-end" }}>
            <button className="btn primary" disabled={!activeBuildId || busy} onClick={handleRun}>
              {busy ? "Running Unicorn Verification Suite..." : "Run All 6 Stages"}
            </button>
          </div>
        </div>
      </div>

      {report && (
        <div className="card">
          <h2>
            <span>
              Result: {report.profile_id} ({report.sensor})
            </span>
            <span className={`badge ${report.overall_passed ? "ok" : "err"}`}>
              {report.overall_passed ? "ALL 6 STAGES PASSED" : "VERIFICATION FAILED"}
            </span>
          </h2>

          {report.stages.map((st) => {
            const thumbs = (st.extra?.thumbnails as { shot: number; label: string; batch: number; png_b64: string }[]) || [];
            return (
              <div key={st.stage} className={`stage-card ${st.passed ? "pass" : "fail"}`}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                  <strong>
                    Stage {st.stage}: {st.name}
                  </strong>
                  <span className={`badge ${st.passed ? "ok" : "err"}`}>
                    {st.passed ? "PASS" : "FAIL"}
                  </span>
                </div>
                <div className="mono-box" style={{ maxHeight: 160 }}>
                  {st.details.join("\n")}
                </div>
                {thumbs.length > 0 && (
                  <div className="thumb-grid">
                    {thumbs.map((th) => (
                      <div key={th.shot} className="thumb-card">
                        <img src={`data:image/png;base64,${th.png_b64}`} alt={`Shot ${th.shot}`} />
                        <div>
                          Shot #{th.shot} · {th.label} {th.batch ? `(${th.batch})` : ""}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
