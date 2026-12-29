import { useEffect, useState } from "react";
import { renderPreview } from "../api";
import PreviewSourceBar from "../components/PreviewSourceBar";
import type {
  FilmLook,
  KodakFrameCfg,
  PixelPalette,
  PreviewImageInfo,
  UploadedPreviewAsset,
} from "../types";

interface Props {
  films: FilmLook[];
  palettes: PixelPalette[];
  kodakFrames: KodakFrameCfg[];
  previewSource: "stock" | "upload";
  setPreviewSource: (src: "stock" | "upload") => void;
  uploadedPreview: UploadedPreviewAsset | null;
  setUploadedPreview: (asset: UploadedPreviewAsset | null) => void;
  fitMode: "cover" | "contain";
  setFitMode: (mode: "cover" | "contain") => void;
}

export default function PreviewPage({
  films,
  palettes,
  kodakFrames,
  previewSource,
  setPreviewSource,
  uploadedPreview,
  setUploadedPreview,
  fitMode,
  setFitMode,
}: Props) {
  const [filmIdx, setFilmIdx] = useState<number>(0); // -1 = none
  const [palIdx, setPalIdx] = useState<number>(-1); // -1 = none
  const [frameIdx, setFrameIdx] = useState<number>(0); // -1 = none
  const [grainOverride, setGrainOverride] = useState<number>(-1); // -1 = film default
  const [seed, setSeed] = useState<number>(1987);
  const [viewMode, setViewMode] = useState<"filtered" | "original" | "compare">("filtered");
  const [dataUrl, setDataUrl] = useState<string>("");
  const [info, setInfo] = useState<PreviewImageInfo | null>(null);
  const [meta, setMeta] = useState<Record<string, unknown>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const usingUpload = previewSource === "upload" && uploadedPreview !== null;
  const originalUrl = usingUpload ? uploadedPreview.data_url : "/api/preview/stock-image";

  const selectedFilm = filmIdx >= 0 ? films[filmIdx] : undefined;
  const selectedPal = palIdx >= 0 ? palettes[palIdx] : undefined;
  const selectedFrame = frameIdx >= 0 ? kodakFrames[frameIdx] : undefined;

  useEffect(() => {
    let alive = true;
    setBusy(true);
    setErr("");
    renderPreview({
      mode: "pipeline",
      film_cfg: selectedFilm,
      grain_override: grainOverride >= 0 ? grainOverride : undefined,
      palette: selectedPal,
      frame_cfg: selectedFrame,
      seed,
      source: usingUpload ? "upload" : "stock",
      fit_mode: fitMode,
      output_format: "jpeg",
      image_b64: usingUpload ? uploadedPreview.image_b64 : undefined,
    })
      .then((res) => {
        if (!alive) return;
        setDataUrl(res.data_url);
        setInfo(res.image_info);
        setMeta(res.meta);
      })
      .catch((e) => {
        if (alive) setErr(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (alive) setBusy(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedFilm, selectedPal, selectedFrame, grainOverride, seed, usingUpload, uploadedPreview, fitMode]);

  const handleDownloadPng = async () => {
    setErr("");
    try {
      const res = await renderPreview({
        mode: "pipeline",
        film_cfg: selectedFilm,
        grain_override: grainOverride >= 0 ? grainOverride : undefined,
        palette: selectedPal,
        frame_cfg: selectedFrame,
        seed,
        source: usingUpload ? "upload" : "stock",
        fit_mode: fitMode,
        output_format: "png",
        image_b64: usingUpload ? uploadedPreview.image_b64 : undefined,
      });
      const a = document.createElement("a");
      a.href = res.data_url;
      a.download = `charmera_preview_1440x1080.png`;
      a.click();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div>
      <PreviewSourceBar
        previewSource={previewSource}
        setPreviewSource={setPreviewSource}
        uploadedPreview={uploadedPreview}
        setUploadedPreview={setUploadedPreview}
        fitMode={fitMode}
        setFitMode={setFitMode}
      />

      {err && <div className="alert err">{err}</div>}

      <div className="grid-2" style={{ gridTemplateColumns: "360px 1fr" }}>
        <div className="card">
          <h2>
            <span>Effect Pipeline</span>
            {busy && <span className="badge warn">Rendering...</span>}
          </h2>

          <label className="field" style={{ marginBottom: 12 }}>
            1. Film Look (ISP Color / Tone / S-Curve)
            <select value={filmIdx} onChange={(e) => setFilmIdx(Number(e.target.value))}>
              <option value={-1}>None (Stock Neutral)</option>
              {films.map((f, i) => (
                <option key={i} value={i}>
                  {i}: {f.name}
                </option>
              ))}
            </select>
          </label>

          <label className="field" style={{ marginBottom: 12 }}>
            Film Grain Override ({grainOverride >= 0 ? grainOverride : `Film default (${selectedFilm?.grain ?? 0})`})
            <input
              type="range"
              min={-1}
              max={64}
              value={grainOverride}
              onChange={(e) => setGrainOverride(Number(e.target.value))}
            />
          </label>

          <label className="field" style={{ marginBottom: 12 }}>
            2. Bayer Pixelizer Palette
            <select value={palIdx} onChange={(e) => setPalIdx(Number(e.target.value))}>
              <option value={-1}>None (Full Resolution)</option>
              {palettes.map((p, i) => (
                <option key={i} value={i}>
                  {i + 1}: {p.name} ({p.block_scale}×{p.block_scale}, {p.bayer_size}×{p.bayer_size})
                </option>
              ))}
            </select>
          </label>

          <label className="field" style={{ marginBottom: 12 }}>
            3. Kodak Film / Pixel Frame
            <select value={frameIdx} onChange={(e) => setFrameIdx(Number(e.target.value))}>
              <option value={-1}>None (Borderless)</option>
              {kodakFrames.map((kf, i) => (
                <option key={i} value={i}>
                  {i}: {kf.name} ({kf.emulsion})
                </option>
              ))}
            </select>
          </label>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
            <button
              className="btn primary"
              onClick={() => setSeed(Math.floor(Math.random() * 1000000))}
            >
              Roll Random Stamp
            </button>
            <button className="btn" onClick={() => void handleDownloadPng()}>
              Download 1440×1080 PNG
            </button>
          </div>

          {selectedFrame && meta.label_left !== undefined && (
            <div className="stage-card pass" style={{ marginBottom: 0 }}>
              <div style={{ fontSize: 12 }}>
                <strong>Stamped:</strong> {String(meta.label_left)} / {String(meta.label_right)}
                {meta.batch_code ? ` · Batch ${String(meta.batch_code)}` : ""}
                {meta.date_stamp ? ` · ${String(meta.date_stamp)}` : ""}
              </div>
              <div style={{ fontSize: 11, color: "var(--muted)", marginTop: 4 }}>
                Seed: <code>{seed}</code> · Emulsion: {String(meta.emulsion)}
              </div>
            </div>
          )}
        </div>

        <div className="card">
          <h2>
            <span>Native Camera Preview (1440×1080)</span>
            <div style={{ display: "flex", gap: 6 }}>
              {(["filtered", "original", "compare"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  className={`btn ${viewMode === m ? "primary" : ""}`}
                  style={{ padding: "5px 10px", fontSize: 11 }}
                  onClick={() => setViewMode(m)}
                >
                  {m === "filtered" ? "Filtered" : m === "original" ? "Original" : "Side-by-Side"}
                </button>
              ))}
            </div>
          </h2>

          {viewMode === "compare" ? (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
              <div>
                <div style={{ fontSize: 11, color: "var(--muted)", marginBottom: 4 }}>Original (1440×1080)</div>
                <img src={originalUrl} alt="Original camera image" className="preview-img" />
              </div>
              <div>
                <div style={{ fontSize: 11, color: "var(--muted)", marginBottom: 4 }}>Filtered &amp; Framed (1440×1080)</div>
                {dataUrl && <img src={dataUrl} alt="Filtered camera preview" className="preview-img" />}
              </div>
            </div>
          ) : (
            <img
              src={viewMode === "original" ? originalUrl : (dataUrl || originalUrl)}
              alt="Charmera 1440x1080 preview"
              className="preview-img"
            />
          )}

          {info && (
            <div style={{ marginTop: 10, fontSize: 11, color: "var(--muted)", fontFamily: "var(--mono)" }}>
              Source: {info.source === "stock" ? "Stock AI Landscape" : (uploadedPreview?.filename || "Uploaded Image")} ·
              Input: {info.original_width}×{info.original_height} → Output: {info.camera_width}×{info.camera_height} (4:3)
              {info.was_converted ? ` · converted (${info.fit_mode})` : " · native size (no resize)"}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
