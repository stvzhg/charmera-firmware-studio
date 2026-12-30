import { useState } from "react";
import { uploadProfileStockRom } from "../api";
import type { HealthReport } from "../types";

interface Props {
  report: HealthReport | null;
  checking: boolean;
  hideOnStartup: boolean;
  onToggleHideOnStartup: (hide: boolean) => void;
  onRecheck: () => Promise<void>;
  onStockUploaded: () => Promise<void>;
}

export default function DoctorPage({
  report,
  checking,
  hideOnStartup,
  onToggleHideOnStartup,
  onRecheck,
  onStockUploaded,
}: Props) {
  const [busyPid, setBusyPid] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [copied, setCopied] = useState(false);

  const handleSelectRom = async (profileId: string, file?: File) => {
    if (!file) return;
    setBusyPid(profileId);
    setErr("");
    setMsg("");
    try {
      const res = await uploadProfileStockRom(profileId, file);
      setMsg(`Verified and saved stock firmware for ${profileId}: ${res.filename}`);
      await onStockUploaded();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusyPid(null);
    }
  };

  const handleCopy = async () => {
    if (!report?.setup_command) return;
    try {
      await navigator.clipboard.writeText(report.setup_command);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  const missingTotal =
    (report?.missing_dependencies.length || 0) + (report?.missing_stock_profiles.length || 0);

  return (
    <div>
      {err && <div className="alert err">{err}</div>}
      {msg && <div className="alert ok">{msg}</div>}

      <div className="card">
        <h2>
          <span>Charmera Studio Doctor</span>
          <span className={`badge ${report?.all_ready ? "ok" : "warn"}`}>
            {!report
              ? "Checking..."
              : report.all_ready
                ? "All Dependencies & ROMs Ready"
                : `${missingTotal} item${missingTotal === 1 ? "" : "s"} missing`}
          </span>
        </h2>
        <p style={{ fontSize: 13, color: "var(--muted)", marginTop: 0 }}>
          Diagnoses required ARM7TDMI build tools and clean stock firmware ROMs for every supported
          Charmera hardware revision. Select missing stock <code>.bin</code> files below to SHA-verify
          and save them once for Builder, Verify Suite, and Emulator.
        </p>

        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn primary"
            disabled={checking}
            onClick={() => void onRecheck()}
          >
            {checking ? "Checking..." : "Recheck Environment"}
          </button>
          <label className="toggle-item" style={{ padding: "6px 10px", fontSize: 12 }}>
            <input
              type="checkbox"
              checked={hideOnStartup}
              onChange={(e) => onToggleHideOnStartup(e.target.checked)}
            />
            <span>Do not show Doctor prompt on startup</span>
          </label>
          {report && (
            <span className="badge">
              Platform: {report.platform} · v{report.version}
            </span>
          )}
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h2>
            <span>1. Toolchain Dependencies</span>
            <span className={`badge ${report && report.missing_dependencies.length === 0 ? "ok" : "warn"}`}>
              {report && report.missing_dependencies.length === 0
                ? "Installed"
                : `${report?.missing_dependencies.length || 0} missing`}
            </span>
          </h2>

          <div style={{ display: "grid", gap: 8, marginBottom: 12 }}>
            {(report?.dependencies || []).map((d) => (
              <div
                key={d.id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 10,
                  padding: "9px 11px",
                  borderRadius: 8,
                  background: "var(--panel-2)",
                  border: "1px solid var(--border)",
                  fontSize: 12,
                }}
              >
                <div>
                  <div style={{ fontWeight: 600, color: "var(--text)" }}>{d.name}</div>
                  <div style={{ color: "var(--muted)" }}>{d.required_for}</div>
                  {d.path && (
                    <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--muted)", marginTop: 2 }}>
                      {d.path}
                    </div>
                  )}
                </div>
                <span className={`badge ${d.present ? "ok" : "warn"}`}>
                  {d.present ? "Installed" : "Missing"}
                </span>
              </div>
            ))}
          </div>

          {report?.setup_command ? (
            <div>
              <div style={{ fontSize: 12, color: "var(--muted)", marginBottom: 6 }}>
                Run this command in your terminal to install missing toolchain dependencies:
              </div>
              <div className="mono-box" style={{ maxHeight: 90, userSelect: "all", marginBottom: 8 }}>
                {report.setup_command}
              </div>
              <button type="button" className="btn" onClick={() => void handleCopy()}>
                {copied ? "Copied!" : "Copy Setup Command"}
              </button>
            </div>
          ) : (
            <div className="alert ok" style={{ marginBottom: 0, fontSize: 12 }}>
              ARM7TDMI toolchain is installed and ready to compile custom firmware.
            </div>
          )}
        </div>

        <div className="card">
          <h2>
            <span>2. Stock Firmware ROMs (Per Version)</span>
            <span className={`badge ${report && report.missing_stock_profiles.length === 0 ? "ok" : "warn"}`}>
              {report
                ? `${report.stock_firmware.filter((s) => s.present).length}/${report.stock_firmware.length} ready`
                : "..."}
            </span>
          </h2>

          <div style={{ display: "grid", gap: 8, marginBottom: 12 }}>
            {(report?.stock_firmware || []).map((s) => (
              <div
                key={s.profile_id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 10,
                  padding: "9px 11px",
                  borderRadius: 8,
                  background: "var(--panel-2)",
                  border: "1px solid var(--border)",
                  fontSize: 12,
                  flexWrap: "wrap",
                }}
              >
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div style={{ fontWeight: 600, color: "var(--text)" }}>
                    {s.display_name}{" "}
                    <span className="badge" style={{ marginLeft: 4 }}>
                      {s.sensor}
                    </span>
                  </div>
                  <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--muted)", marginTop: 2, wordBreak: "break-all" }}>
                    {s.present ? s.path : `Expected FW SHA-1: ${s.sha1_fw.slice(0, 12)}…`}
                  </div>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span className={`badge ${s.present ? "ok" : "warn"}`}>
                    {s.present ? "Ready" : "Missing"}
                  </span>
                  <label className={`btn ${s.present ? "" : "primary"}`} style={{ padding: "5px 10px", fontSize: 12 }}>
                    {busyPid === s.profile_id
                      ? "Verifying..."
                      : s.present
                        ? "Replace .bin"
                        : "Select .bin"}
                    <input
                      type="file"
                      accept=".bin"
                      style={{ display: "none" }}
                      disabled={busyPid !== null}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) void handleSelectRom(s.profile_id, f);
                        e.currentTarget.value = "";
                      }}
                    />
                  </label>
                </div>
              </div>
            ))}
          </div>

          {report?.stock_dir && (
            <div style={{ fontSize: 11, color: "var(--muted)", fontFamily: "var(--mono)" }}>
              Stock ROM storage: {report.stock_dir}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
