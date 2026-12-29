import { useEffect, useState } from "react";
import { renderPreview } from "../api";
import PreviewSourceBar from "../components/PreviewSourceBar";
import type { FilmLook, KodakFrameCfg, UploadedPreviewAsset } from "../types";

interface Props {
  films: FilmLook[];
  kodakFrames: KodakFrameCfg[];
  setKodakFrames: (f: KodakFrameCfg[]) => void;
  previewSource: "stock" | "upload";
  setPreviewSource: (src: "stock" | "upload") => void;
  uploadedPreview: UploadedPreviewAsset | null;
  setUploadedPreview: (asset: UploadedPreviewAsset | null) => void;
  fitMode: "cover" | "contain";
  setFitMode: (mode: "cover" | "contain") => void;
}

const STYLE_OPTIONS = [
  { value: 0, label: "KODAK NEG AMBER (orange mask + rounded sprockets)" },
  { value: 1, label: "LAB SCAN DARK (black rebate + glowing amber)" },
  { value: 2, label: "EKTACHROME SLIDE (black + white sprockets)" },
  { value: 3, label: "TRI-X B&W (silver-gray negative + dark ink)" },
  { value: 4, label: "PIXEL KODAK FILM (8-bit dithered film rebate)" },
  { value: 5, label: "PIXEL HANDHELD LCD (bezel + corner brackets)" },
];

const STAMP_OPTIONS = [
  { value: 0, label: "None" },
  { value: 1, label: "Random 35mm Roll (00–36 + A)" },
  { value: 2, label: "Random Custom Range [min..max]" },
  { value: 3, label: "Sequential File Number" },
  { value: 4, label: "Random Retro '87–'99 Date" },
];

export default function FrameStudioPage({
  films,
  kodakFrames,
  setKodakFrames,
  previewSource,
  setPreviewSource,
  uploadedPreview,
  setUploadedPreview,
  fitMode,
  setFitMode,
}: Props) {
  const [idx, setIdx] = useState(0);
  const [filmOverlayIdx, setFilmOverlayIdx] = useState(-1);
  const [seed, setSeed] = useState(1987);
  const [previewUrl, setPreviewUrl] = useState("");
  const [meta, setMeta] = useState<Record<string, unknown>>({});

  const cur = kodakFrames[idx];
  const usingUpload = previewSource === "upload" && uploadedPreview !== null;

  useEffect(() => {
    if (!cur) return;
    let alive = true;
    renderPreview({
      mode: "pipeline",
      film_cfg: filmOverlayIdx >= 0 ? films[filmOverlayIdx] : undefined,
      frame_cfg: cur,
      seed,
      source: usingUpload ? "upload" : "stock",
      fit_mode: fitMode,
      output_format: "jpeg",
      image_b64: usingUpload ? uploadedPreview.image_b64 : undefined,
    })
      .then((res) => {
        if (alive) {
          setPreviewUrl(res.data_url);
          setMeta(res.meta);
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [cur, seed, filmOverlayIdx, films, usingUpload, uploadedPreview, fitMode]);

  const updateCur = (patch: Partial<KodakFrameCfg>) => {
    setKodakFrames(kodakFrames.map((f, i) => (i === idx ? { ...f, ...patch } : f)));
  };

  const addFrame = () => {
    const next: KodakFrameCfg = {
      name: `CUSTOM ${kodakFrames.length + 1}`,
      emulsion: "ULTRAMAX 400",
      style: 4,
      stamp_mode: 1,
      dx_barcode: true,
      batch_code: true,
      retro_date_overlay: true,
      half_frame_a: true,
      rand_min: 0,
      rand_max: 36,
      prefix: "",
      suffix: "A",
    };
    setKodakFrames([...kodakFrames, next]);
    setIdx(kodakFrames.length);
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
      <div className="grid-2">
      <div className="card">
        <h2>
          <span>Kodak Film & Pixel Frame Designer ({kodakFrames.length} / 16)</span>
          <button className="btn" onClick={addFrame} disabled={kodakFrames.length >= 16}>
            + Add Frame
          </button>
        </h2>

        <div className="field-row">
          <label className="field">
            Frame Preset
            <select value={idx} onChange={(e) => setIdx(Number(e.target.value))}>
              {kodakFrames.map((kf, i) => (
                <option key={i} value={i}>
                  {i}: {kf.name}
                </option>
              ))}
            </select>
          </label>
          {cur && (
            <label className="field">
              Emulsion Label
              <input
                type="text"
                maxLength={18}
                value={cur.emulsion}
                onChange={(e) => updateCur({ emulsion: e.target.value.toUpperCase() })}
              />
            </label>
          )}
        </div>

        {cur && (
          <>
            <label className="field" style={{ marginBottom: 10 }}>
              Frame Style (Classic Kodak Rebates + Pixel Frames)
              <select
                value={cur.style}
                onChange={(e) => updateCur({ style: Number(e.target.value) })}
              >
                {STYLE_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="field" style={{ marginBottom: 10 }}>
              Random Number Stamp Mode
              <select
                value={cur.stamp_mode}
                onChange={(e) => updateCur({ stamp_mode: Number(e.target.value) })}
              >
                {STAMP_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>

            {cur.stamp_mode === 2 && (
              <div className="field-row">
                <label className="field">
                  Min
                  <input
                    type="number"
                    value={cur.rand_min}
                    onChange={(e) => updateCur({ rand_min: Number(e.target.value) })}
                  />
                </label>
                <label className="field">
                  Max
                  <input
                    type="number"
                    value={cur.rand_max}
                    onChange={(e) => updateCur({ rand_max: Number(e.target.value) })}
                  />
                </label>
                <label className="field">
                  Prefix
                  <input
                    type="text"
                    maxLength={4}
                    value={cur.prefix}
                    onChange={(e) => updateCur({ prefix: e.target.value.toUpperCase() })}
                  />
                </label>
                <label className="field">
                  Suffix
                  <input
                    type="text"
                    maxLength={4}
                    value={cur.suffix}
                    onChange={(e) => updateCur({ suffix: e.target.value.toUpperCase() })}
                  />
                </label>
              </div>
            )}

            <div className="toggle-grid" style={{ marginBottom: 14 }}>
              <label className="toggle-item">
                <input
                  type="checkbox"
                  checked={cur.dx_barcode}
                  onChange={(e) => updateCur({ dx_barcode: e.target.checked })}
                />
                DX Latent Barcode
              </label>
              <label className="toggle-item">
                <input
                  type="checkbox"
                  checked={cur.batch_code}
                  onChange={(e) => updateCur({ batch_code: e.target.checked })}
                />
                Random 4-digit Batch Code
              </label>
              <label className="toggle-item">
                <input
                  type="checkbox"
                  checked={cur.half_frame_a}
                  onChange={(e) => updateCur({ half_frame_a: e.target.checked })}
                />
                Half-frame "A" Mark
              </label>
              <label className="toggle-item">
                <input
                  type="checkbox"
                  checked={cur.retro_date_overlay}
                  onChange={(e) => updateCur({ retro_date_overlay: e.target.checked })}
                />
                Retro '87 Quartz Date Back
              </label>
            </div>

            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              <button
                className="btn primary"
                onClick={() => setSeed(Math.floor(Math.random() * 1000000))}
              >
                Roll Random Stamp
              </button>
              <span className="badge ok">
                Stamped: {String(meta.label_left ?? "")} / {String(meta.label_right ?? "")}
                {meta.batch_code ? ` · Batch ${String(meta.batch_code)}` : ""}
              </span>
            </div>
          </>
        )}
      </div>

      <div className="card">
        <h2>
          <span>Live Kodak Frame Preview (1440×1080)</span>
          <select
            value={filmOverlayIdx}
            onChange={(e) => setFilmOverlayIdx(Number(e.target.value))}
            style={{ fontSize: 11, padding: "4px 8px" }}
          >
            <option value={-1}>No Film Look</option>
            {films.map((f, i) => (
              <option key={i} value={i}>
                Film: {f.name}
              </option>
            ))}
          </select>
        </h2>
        {previewUrl ? (
          <img src={previewUrl} alt="Kodak film frame preview (1440x1080)" className="preview-img" />
        ) : (
          <p style={{ color: "var(--muted)" }}>Rendering preview...</p>
        )}
        <div style={{ marginTop: 10, fontSize: 12, color: "var(--muted)" }}>
          On-camera entropy combines hardware tick jitter + 64-sample GP420 sensor LSB noise + shot counter.
          Stock GP+ frames (`STRIP`, `DESKTOP`, `STICKERS`, `1987`) remain available alongside these presets.
        </div>
      </div>
    </div>
    </div>
  );
}
