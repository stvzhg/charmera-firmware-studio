import { useState } from "react";
import {
  detectCameraFolder,
  detectMediaFiles,
  detectSensorTxt,
  detectUsbCameras,
  fingerprintFirmware,
} from "../api";
import type {
  DetectBatchReport,
  FirmwareFingerprintReport,
  ProfileSummary,
  SensorTxtReport,
  StagedBaseRom,
  UsbDetectReport,
} from "../types";

interface Props {
  profiles: ProfileSummary[];
  selectedProfile: string;
  detectedSensor: string | null;
  onApplyDetectedCamera: (profileId: string | null, sensor: string | null) => void;
  onUseVerifiedFirmware: (staged: StagedBaseRom) => void;
  onGoBuilder: () => void;
}

function confBadgeClass(conf: string) {
  if (conf === "definitive" || conf === "high") return "ok";
  if (conf === "medium") return "warn";
  return "err";
}

function fwBadgeClass(status: string) {
  if (status === "exact_stock_match" || status === "clean_variant_raw_dump") return "ok";
  if (status === "modified_firmware" || status === "unknown_generalplus") return "warn";
  return "err";
}

export default function DetectPage({
  profiles,
  selectedProfile,
  detectedSensor,
  onApplyDetectedCamera,
  onUseVerifiedFirmware,
  onGoBuilder,
}: Props) {
  const [usbBusy, setUsbBusy] = useState(false);
  const [usbReport, setUsbReport] = useState<UsbDetectReport | null>(null);
  const [folderPath, setFolderPath] = useState("");
  const [batchBusy, setBatchBusy] = useState(false);
  const [batchReport, setBatchReport] = useState<DetectBatchReport | null>(null);
  const [sensorReport, setSensorReport] = useState<SensorTxtReport | null>(null);
  const [detectErr, setDetectErr] = useState("");

  const [fwTarget, setFwTarget] = useState<string>(selectedProfile);
  const [fwBusy, setFwBusy] = useState(false);
  const [fwErr, setFwErr] = useState("");
  const [fwReport, setFwReport] = useState<FirmwareFingerprintReport | null>(null);
  const [fwFileName, setFwFileName] = useState("");

  const handleScanUsb = async () => {
    setUsbBusy(true);
    setDetectErr("");
    try {
      const res = await detectUsbCameras();
      setUsbReport(res);
    } catch (e) {
      setDetectErr(e instanceof Error ? e.message : String(e));
    } finally {
      setUsbBusy(false);
    }
  };

  const handleScanFolder = async () => {
    if (!folderPath.trim()) return;
    setBatchBusy(true);
    setDetectErr("");
    try {
      const res = await detectCameraFolder(folderPath.trim());
      setBatchReport(res);
      if (res.sensor && res.sensor !== "UNKNOWN") {
        onApplyDetectedCamera(res.recommended_profiles[0] || null, res.sensor);
      }
    } catch (e) {
      setDetectErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBatchBusy(false);
    }
  };

  const handleUploadMedia = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setBatchBusy(true);
    setDetectErr("");
    try {
      const res = await detectMediaFiles(Array.from(files));
      setBatchReport(res);
      if (res.sensor && res.sensor !== "UNKNOWN") {
        onApplyDetectedCamera(res.recommended_profiles[0] || null, res.sensor);
      }
    } catch (e) {
      setDetectErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBatchBusy(false);
    }
  };

  const handleUploadSensorTxt = async (file?: File) => {
    if (!file) return;
    setDetectErr("");
    try {
      const res = await detectSensorTxt(file);
      setSensorReport(res);
      if (res.family) {
        onApplyDetectedCamera(res.recommended_profiles[0] || null, res.family);
      }
    } catch (e) {
      setDetectErr(e instanceof Error ? e.message : String(e));
    }
  };

  const handleCheckFirmware = async (file?: File) => {
    if (!file) return;
    setFwBusy(true);
    setFwErr("");
    setFwFileName(file.name);
    try {
      const res = await fingerprintFirmware(file, fwTarget || undefined, detectedSensor || undefined, true);
      setFwReport(res);
    } catch (e) {
      setFwErr(e instanceof Error ? e.message : String(e));
      setFwReport(null);
    } finally {
      setFwBusy(false);
    }
  };

  const activeCameraSensor =
    (sensorReport?.confidence === "definitive" && sensorReport.family) ||
    batchReport?.family ||
    detectedSensor;

  return (
    <div className="grid-2">
      {/* LEFT: Camera Version & Hardware Detector */}
      <div>
        <div className="card">
          <h2>
            <span>1. Camera Version & Sensor Detector</span>
            {activeCameraSensor && <span className="badge ok">Detected: {activeCameraSensor}</span>}
          </h2>
          <p style={{ color: "var(--muted)", marginTop: 0, fontSize: 12 }}>
            Version stamp (<code>202505201029</code>) and shell color cannot tell 1987 Old (<code>SP140A</code>) from
            1987 New (<code>OV9732</code>). Use USB/SD scan, original <code>PICT*.JPG</code> headers, or a{" "}
            <code>SENSOR.TXT</code> I²C probe below.
          </p>

          {detectErr && <div className="alert err">{detectErr}</div>}

          <h3>A. USB Camera & Mounted SD Card Auto-Scan</h3>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginBottom: 10 }}>
            <button className="btn primary" disabled={usbBusy} onClick={handleScanUsb}>
              {usbBusy ? "Scanning..." : "Scan Connected USB & SD Cards"}
            </button>
            <input
              type="text"
              placeholder="/Volumes/CHARMERA or DCIM folder"
              value={folderPath}
              onChange={(e) => setFolderPath(e.target.value)}
              style={{ flex: 1, minWidth: 200 }}
            />
            <button className="btn" disabled={batchBusy || !folderPath.trim()} onClick={handleScanFolder}>
              Scan Folder
            </button>
          </div>

          {usbReport && (
            <div className="stage-card" style={{ marginBottom: 12 }}>
              <div style={{ fontSize: 12, marginBottom: 6 }}>{usbReport.note}</div>
              {usbReport.incompatible_clones.map((c, i) => (
                <div key={i} className="alert err" style={{ marginBottom: 6 }}>
                  <strong>INCOMPATIBLE CLONE:</strong> {c.vid_pid} {c.name} — {c.warning}
                </div>
              ))}
              {usbReport.usb_cameras.map((u, i) => (
                <div key={i} style={{ fontSize: 12, marginBottom: 4 }}>
                  <span className="badge ok">Generalplus USB</span> {u.vid_pid || ""} {u.name}
                </div>
              ))}
              {usbReport.mounted_cards.map((card) => (
                <div key={card.volume} style={{ marginTop: 8, paddingTop: 8, borderTop: "1px solid var(--border)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <strong style={{ fontSize: 12 }}>{card.volume}</strong>
                    <span className={`badge ${confBadgeClass(card.report.confidence)}`}>
                      {card.report.sensor} ({card.report.confidence})
                    </span>
                  </div>
                  <div style={{ fontSize: 11, color: "var(--muted)", margin: "4px 0" }}>{card.report.verdict}</div>
                  <button
                    className="btn"
                    style={{ padding: "5px 10px", fontSize: 11 }}
                    onClick={() => {
                      setBatchReport(card.report);
                      if (card.report.recommended_profiles[0]) {
                        onApplyDetectedCamera(card.report.recommended_profiles[0], card.report.family);
                      }
                    }}
                  >
                    Load Card Report
                  </button>
                </div>
              ))}
            </div>
          )}

          <h3>B. Multi-Photo (PICT*.JPG / AVI / HACKLOG.TXT) Analyzer</h3>
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", marginBottom: 10 }}>
            <label className="btn">
              Select Photos / AVIs / Card Files
              <input
                type="file"
                multiple
                accept=".jpg,.jpeg,.avi,.txt,.ini"
                style={{ display: "none" }}
                onChange={(e) => handleUploadMedia(e.target.files)}
              />
            </label>
            {batchBusy && <span style={{ fontSize: 12, color: "var(--muted)" }}>Analyzing headers...</span>}
          </div>

          {batchReport && (
            <div className={`stage-card ${batchReport.confidence === "low" ? "fail" : "pass"}`}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <strong style={{ fontSize: 13 }}>{batchReport.sensor}</strong>
                <div style={{ display: "flex", gap: 6 }}>
                  <span className={`badge ${confBadgeClass(batchReport.confidence)}`}>
                    {batchReport.confidence}
                  </span>
                  {batchReport.mixed_families && <span className="badge err">mixed families</span>}
                  {batchReport.is_stock === false && <span className="badge warn">modded</span>}
                </div>
              </div>
              <div style={{ fontSize: 12, marginTop: 6 }}>{batchReport.verdict}</div>
              {batchReport.caveats.length > 0 && (
                <ul style={{ margin: "6px 0 6px 18px", padding: 0, fontSize: 11, color: "var(--muted)" }}>
                  {batchReport.caveats.map((c, i) => (
                    <li key={i}>{c}</li>
                  ))}
                </ul>
              )}

              {batchReport.files.length > 0 && (
                <div className="mono-box" style={{ maxHeight: 170, marginTop: 8, fontSize: 11 }}>
                  {batchReport.files.map((f, idx) => (
                    <div key={idx} style={{ marginBottom: 4 }}>
                      {f.filename}: [{f.kind || f.type}] {f.header_hex || ""}
                      {f.width && f.height ? ` ${f.width}x${f.height}` : ""}
                      {f.estimated_quality ? ` Q~${f.estimated_quality}` : ""}
                      {f.sensor ? ` -> ${f.sensor}` : ""}
                      {f.reasons && f.reasons.length > 0 ? ` (${f.reasons[0]})` : ""}
                    </div>
                  ))}
                </div>
              )}

              {batchReport.recommended_profiles.length > 0 && (
                <div style={{ marginTop: 10, display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button
                    className="btn primary"
                    style={{ fontSize: 12, padding: "7px 12px" }}
                    onClick={() => {
                      const rec = batchReport.recommended_profiles[0];
                      setFwTarget(rec);
                      onApplyDetectedCamera(rec, batchReport.family);
                      onGoBuilder();
                    }}
                  >
                    Apply {batchReport.recommended_profiles[0]} to Builder →
                  </button>
                </div>
              )}
            </div>
          )}

          <h3>C. Definitive SENSOR.TXT I²C Probe Decoder</h3>
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", marginBottom: 10 }}>
            <label className="btn">
              Upload SENSOR.TXT
              <input
                type="file"
                accept=".txt,.bin"
                style={{ display: "none" }}
                onChange={(e) => handleUploadSensorTxt(e.target.files?.[0])}
              />
            </label>
            <span style={{ fontSize: 11, color: "var(--muted)" }}>
              Supports <code>0xA7</code> (16-bit OV9732), <code>0xA6</code> (8-bit SP140A), <code>0xA5</code> scan &amp; legacy 2-byte dumps.
            </span>
          </div>

          {sensorReport && (
            <div className={`stage-card ${sensorReport.confidence === "definitive" || sensorReport.confidence === "high" ? "pass" : "fail"}`}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <strong>{sensorReport.sensor}</strong>
                <span className={`badge ${confBadgeClass(sensorReport.confidence)}`}>
                  {sensorReport.confidence}
                </span>
              </div>
              <div style={{ fontSize: 11, fontFamily: "var(--mono)", color: "var(--muted)", marginTop: 4 }}>
                {sensorReport.format_detected} · Addr: {sensorReport.i2c_address || "n/a"} · ID: {sensorReport.chip_id_hex || "n/a"}
              </div>
              <div style={{ fontSize: 12, marginTop: 6 }}>{sensorReport.explanation}</div>
              {sensorReport.raw_hex_preview && (
                <div className="mono-box" style={{ marginTop: 8, maxHeight: 80, fontSize: 11 }}>
                  {sensorReport.raw_hex_preview}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* RIGHT: Firmware Fingerprint & SHA Verifier */}
      <div>
        <div className="card">
          <h2>
            <span>2. Firmware Fingerprint & SHA Checker</span>
            {fwReport && <span className={`badge ${fwBadgeClass(fwReport.status)}`}>{fwReport.status}</span>}
          </h2>
          <p style={{ color: "var(--muted)", marginTop: 0, fontSize: 12 }}>
            Drop any user-provided <code>.bin</code> firmware dump or <code>JH_5408*.bin</code> update file to verify
            its SHA-256, FW SHA-1, ARM vector table, sensor init table, and flash safety before building.
          </p>

          <div className="field-row" style={{ marginBottom: 12 }}>
            <label className="field">
              Expected Target Profile (optional cross-check)
              <select value={fwTarget} onChange={(e) => setFwTarget(e.target.value)}>
                <option value="">Auto-detect only</option>
                {profiles
                  .filter((p) => p.status !== "awaiting_dump")
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.id} ({p.sensor})
                    </option>
                  ))}
              </select>
            </label>
          </div>

          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", marginBottom: 14 }}>
            <label className="btn primary">
              {fwBusy ? "Hashing & Checking..." : "Select Firmware .bin to Verify"}
              <input
                type="file"
                accept=".bin"
                style={{ display: "none" }}
                onChange={(e) => handleCheckFirmware(e.target.files?.[0])}
              />
            </label>
            {fwFileName && <span style={{ fontFamily: "var(--mono)", fontSize: 12 }}>{fwFileName}</span>}
          </div>

          {fwErr && <div className="alert err">{fwErr}</div>}

          {fwReport && (
            <div>
              <div
                className={`alert ${
                  fwReport.safe_as_build_base && fwReport.matches_target_profile !== false && fwReport.matches_detected_sensor !== false
                    ? "ok"
                    : "err"
                }`}
              >
                <div style={{ fontWeight: 700, marginBottom: 3 }}>{fwReport.verdict_title}</div>
                <div style={{ fontSize: 12 }}>{fwReport.summary}</div>
              </div>

              {fwReport.warnings.length > 0 && (
                <div className="stage-card fail" style={{ marginBottom: 12 }}>
                  <strong style={{ fontSize: 12 }}>Warnings</strong>
                  <ul style={{ margin: "6px 0 0 18px", padding: 0, fontSize: 12 }}>
                    {fwReport.warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
                <span className={`badge ${fwReport.safe_as_build_base ? "ok" : "err"}`}>
                  Compiler base: {fwReport.safe_as_build_base ? "SAFE" : "REJECTED"}
                </span>
                <span className={`badge ${fwReport.safe_for_sd_root ? "ok" : "warn"}`}>
                  Direct SD root: {fwReport.safe_for_sd_root ? "SAFE (0x169000)" : "UNSAFE — DO NOT COPY"}
                </span>
                <span className="badge">Sensor: {fwReport.detected_sensor}</span>
                {fwReport.detected_profile_id && <span className="badge ok">Profile: {fwReport.detected_profile_id}</span>}
              </div>

              {fwReport.safe_as_build_base && fwReport.uploaded_rom_id && fwReport.detected_profile_id && (
                <div style={{ marginBottom: 14 }}>
                  <button
                    className="btn primary"
                    onClick={() => {
                      onUseVerifiedFirmware({
                        uploaded_rom_id: fwReport.uploaded_rom_id!,
                        filename: fwReport.filename,
                        report: fwReport,
                      });
                      onGoBuilder();
                    }}
                  >
                    Use This Verified Firmware as Builder Base →
                  </button>
                </div>
              )}

              <h3>Integrity Checks</h3>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: 12 }}>
                {fwReport.checks.map((c, idx) => (
                  <div
                    key={idx}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      gap: 10,
                      fontSize: 12,
                      padding: "6px 10px",
                      background: "var(--panel-2)",
                      borderRadius: 6,
                      border: "1px solid var(--border)",
                    }}
                  >
                    <span style={{ fontWeight: 600 }}>{c.label}</span>
                    <span style={{ display: "flex", alignItems: "center", gap: 8, textAlign: "right" }}>
                      <span style={{ color: "var(--muted)", fontSize: 11 }}>{c.detail}</span>
                      <span className={`badge ${c.state === "pass" ? "ok" : c.state === "warn" ? "warn" : "err"}`}>
                        {c.state.toUpperCase()}
                      </span>
                    </span>
                  </div>
                ))}
              </div>

              <h3>Cryptographic Fingerprints</h3>
              <div className="mono-box" style={{ maxHeight: 280, fontSize: 11 }}>
                <div>File Size:      {fwReport.size_bytes.toLocaleString()} B ({fwReport.size_hex})</div>
                <div>Full SHA-256:   {fwReport.hashes.sha256_full}</div>
                <div>Full SUM32:     {fwReport.hashes.sum32_full}</div>
                <div>FW SHA-1:       {fwReport.hashes.sha1_fw || "n/a"}  (0x000000..0x168FFF)</div>
                <div>FW SHA-256:     {fwReport.hashes.sha256_fw || "n/a"}</div>
                <div>FW SUM32:       {fwReport.hashes.fw_sum32 || "n/a"}</div>
                <div>SW SHA-256:     {fwReport.hashes.sha256_software || "n/a"}  (0x000000..0x16FFFF)</div>
                <div>Code SHA-256:   {fwReport.hashes.sha256_code || "n/a"}  (0x000200..0x0FFFFF)</div>
                <div>Vector SHA-256: {fwReport.hashes.sha256_vector_table || "n/a"}  (0x000200..0x00023F)</div>
                <div>Sensor Table:   {fwReport.sensor_table.verified ? `${fwReport.sensor_table.sensor} @ ${fwReport.sensor_table.offset} (${fwReport.sensor_table.length} B)` : "not matched"}</div>
                {fwReport.sensor_table.sha256 && <div>Sensor SHA-256: {fwReport.sensor_table.sha256}</div>}
                <div>Build String:   {fwReport.metadata.build_string || "n/a"}</div>
                <div>Compile Date:   {fwReport.metadata.compile_date || "n/a"}</div>
                <div>Version Stamp:  {fwReport.metadata.version_stamp || "n/a"}</div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
