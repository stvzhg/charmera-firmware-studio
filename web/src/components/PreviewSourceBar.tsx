import { useState } from "react";
import { convertPreviewUpload } from "../api";
import type { UploadedPreviewAsset } from "../types";

interface Props {
  previewSource: "stock" | "upload";
  setPreviewSource: (src: "stock" | "upload") => void;
  uploadedPreview: UploadedPreviewAsset | null;
  setUploadedPreview: (asset: UploadedPreviewAsset | null) => void;
  fitMode: "cover" | "contain";
  setFitMode: (mode: "cover" | "contain") => void;
}

export default function PreviewSourceBar({
  previewSource,
  setPreviewSource,
  uploadedPreview,
  setUploadedPreview,
  fitMode,
  setFitMode,
}: Props) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const convertFile = async (file: File, nextFit: "cover" | "contain") => {
    setBusy(true);
    setErr("");
    try {
      const res = await convertPreviewUpload(file, nextFit);
      setUploadedPreview({
        filename: file.name,
        file,
        image_b64: res.image_b64,
        data_url: res.data_url,
        image_info: res.image_info,
      });
      setPreviewSource("upload");
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleFitChange = async (nextFit: "cover" | "contain") => {
    setFitMode(nextFit);
    if (previewSource === "upload" && uploadedPreview?.file) {
      await convertFile(uploadedPreview.file, nextFit);
    }
  };

  return (
    <div className="card" style={{ padding: "12px 16px", marginBottom: 14 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <strong style={{ fontSize: 12, color: "var(--muted)", textTransform: "uppercase", letterSpacing: "0.05em" }}>
            Preview Image
          </strong>
          <button
            type="button"
            className={`btn ${previewSource === "stock" ? "primary" : ""}`}
            style={{ padding: "6px 12px", fontSize: 12 }}
            onClick={() => setPreviewSource("stock")}
          >
            Stock AI Landscape (1440×1080)
          </button>
          <label className={`btn ${previewSource === "upload" ? "primary" : ""}`} style={{ padding: "6px 12px", fontSize: 12 }}>
            {busy ? "Converting to 1440×1080..." : uploadedPreview ? "Replace Uploaded Image" : "Upload Your Image"}
            <input
              type="file"
              accept="image/*"
              style={{ display: "none" }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void convertFile(f, fitMode);
                e.currentTarget.value = "";
              }}
            />
          </label>
          {uploadedPreview && previewSource === "stock" && (
            <button
              type="button"
              className="btn"
              style={{ padding: "6px 10px", fontSize: 12 }}
              onClick={() => setPreviewSource("upload")}
            >
              Use {uploadedPreview.filename}
            </button>
          )}
          {previewSource === "upload" && uploadedPreview && (
            <select
              value={fitMode}
              onChange={(e) => void handleFitChange(e.target.value as "cover" | "contain")}
              style={{ padding: "5px 8px", fontSize: 12 }}
            >
              <option value="cover">Fill 4:3 Crop (1440×1080)</option>
              <option value="contain">Fit with Letterbox (1440×1080)</option>
            </select>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          {previewSource === "stock" ? (
            <span className="badge ok">Native 1440×1080 · 4:3 Charmera</span>
          ) : uploadedPreview ? (
            <span className="badge ok">
              {uploadedPreview.filename}:{" "}
              {uploadedPreview.image_info.was_converted
                ? `Converted ${uploadedPreview.image_info.original_width}×${uploadedPreview.image_info.original_height} → 1440×1080`
                : "Already native 1440×1080"}
            </span>
          ) : null}
        </div>
      </div>
      {err && (
        <div className="alert err" style={{ marginTop: 8, marginBottom: 0 }}>
          {err}
        </div>
      )}
    </div>
  );
}
