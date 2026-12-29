import { useState } from "react";
import { importDump } from "../api";
import type { ProfileSummary } from "../types";

interface Props {
  profiles: ProfileSummary[];
  onProfileImported: () => Promise<void>;
}

export default function MillenniumPage({ profiles, onProfileImported }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [refId, setRefId] = useState("v012_ov9732");
  const [profileId, setProfileId] = useState("millennium_ii");
  const [displayName, setDisplayName] = useState("Millennium II (OV9732)");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Record<string, unknown> | null>(null);

  const handleImport = async () => {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("ref_profile_id", refId);
      fd.append("profile_id", profileId);
      fd.append("display_name", displayName);
      fd.append("extract_assets", "true");
      const res = await importDump(fd);
      setResult(res);
      await onProfileImported();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid-2">
      <div className="card">
        <h2>Millennium / Future Hardware Dump Profiler</h2>
        <p style={{ color: "var(--muted)", fontSize: 13 }}>
          Once your Raspberry Pi 4B <code>flashrom</code> dump of a Millennium / Millennium II unit is ready, upload the
          2 MiB SPI <code>.bin</code> here. The profiler inspects <code>SPII</code> &amp; sensor signatures, extracts all
          exclusive <code>GP+</code> frames/logos/sounds, and runs masked 8-instruction anchor matching + literal-pool voting
          to register a runnable profile immediately.
        </p>

        {error && <div className="alert err">{error}</div>}

        <label className="field" style={{ marginBottom: 10 }}>
          2 MiB SPI Flash Dump (.bin)
          <input
            type="file"
            accept=".bin"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
          />
        </label>

        <div className="field-row">
          <label className="field">
            Reference Profile
            <select value={refId} onChange={(e) => setRefId(e.target.value)}>
              {profiles
                .filter((p) => p.status !== "awaiting_dump")
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.id} ({p.sensor})
                  </option>
                ))}
            </select>
          </label>
          <label className="field">
            New Profile ID
            <input
              type="text"
              value={profileId}
              onChange={(e) => setProfileId(e.target.value)}
            />
          </label>
        </div>

        <label className="field" style={{ marginBottom: 14 }}>
          Display Name
          <input
            type="text"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
          />
        </label>

        <button className="btn primary" disabled={!file || busy} onClick={handleImport}>
          {busy ? "Profiling & Extracting GP+ Assets..." : "Analyze Dump & Register Profile"}
        </button>
      </div>

      <div className="card">
        <h2>Profiler Report</h2>
        {!result ? (
          <p style={{ color: "var(--muted)" }}>
            Awaiting dump upload. Note: dump files stay local on your machine under gitignored <code>stock-firmware/</code>.
          </p>
        ) : (
          <div>
            <div className="alert ok">
              Saved profile <strong>{String(result.saved_profile)}</strong> · Extracted{" "}
              <strong>{String(result.extracted_count)}</strong> GP+ resources.
            </div>
            <div className="mono-box">{JSON.stringify(result.mapping_summary, null, 2)}</div>
          </div>
        )}
      </div>
    </div>
  );
}
