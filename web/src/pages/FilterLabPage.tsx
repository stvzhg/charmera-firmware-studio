import { useEffect, useState } from "react";
import { renderPreview } from "../api";
import PreviewSourceBar from "../components/PreviewSourceBar";
import type { FilmLook, PixelPalette, UploadedPreviewAsset } from "../types";

interface Props {
  films: FilmLook[];
  setFilms: (f: FilmLook[]) => void;
  palettes: PixelPalette[];
  setPalettes: (p: PixelPalette[]) => void;
  previewSource: "stock" | "upload";
  setPreviewSource: (src: "stock" | "upload") => void;
  uploadedPreview: UploadedPreviewAsset | null;
  setUploadedPreview: (asset: UploadedPreviewAsset | null) => void;
  fitMode: "cover" | "contain";
  setFitMode: (mode: "cover" | "contain") => void;
}

export default function FilterLabPage({
  films,
  setFilms,
  palettes,
  setPalettes,
  previewSource,
  setPreviewSource,
  uploadedPreview,
  setUploadedPreview,
  fitMode,
  setFitMode,
}: Props) {
  const [filmIdx, setFilmIdx] = useState(0);
  const [palIdx, setPalIdx] = useState(0);
  const [previewMode, setPreviewMode] = useState<"film" | "pixel" | "both" | "original">("both");
  const [previewUrl, setPreviewUrl] = useState("");

  const curPal = palettes[palIdx];
  const curFilm = films[filmIdx];
  const usingUpload = previewSource === "upload" && uploadedPreview !== null;

  useEffect(() => {
    if (previewMode === "original") {
      setPreviewUrl(usingUpload ? uploadedPreview.data_url : "/api/preview/stock-image");
      return;
    }
    if ((previewMode === "pixel" || previewMode === "both") && !curPal) return;
    if ((previewMode === "film" || previewMode === "both") && !curFilm) return;
    let alive = true;
    renderPreview({
      mode: previewMode === "both" ? "pipeline" : previewMode,
      film_cfg: previewMode === "film" || previewMode === "both" ? curFilm : undefined,
      palette: previewMode === "pixel" || previewMode === "both" ? curPal : undefined,
      source: usingUpload ? "upload" : "stock",
      fit_mode: fitMode,
      output_format: "jpeg",
      image_b64: usingUpload ? uploadedPreview.image_b64 : undefined,
    })
      .then((res) => {
        if (alive) setPreviewUrl(res.data_url);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [curPal, curFilm, previewMode, usingUpload, uploadedPreview, fitMode]);

  const updateFilm = (patch: Partial<FilmLook>) => {
    setFilms(films.map((f, i) => (i === filmIdx ? { ...f, ...patch } : f)));
  };

  const updatePalette = (patch: Partial<PixelPalette>) => {
    setPalettes(palettes.map((p, i) => (i === palIdx ? { ...p, ...patch } : p)));
  };

  const addCustomFilm = () => {
    const next: FilmLook = {
      name: `CUSTOM ${films.length + 1}`,
      u_off: 0,
      v_off: 0,
      u_gain: 36,
      v_gain: 36,
      contrast: 15,
      fade: 6,
      ev_step: 6,
      wb: 1,
      sharpness: 2,
      grain: 8,
      border_type: 1,
      border_idx: 0,
    };
    setFilms([...films, next]);
    setFilmIdx(films.length);
  };

  const addCustomPalette = () => {
    const next: PixelPalette = {
      name: `USER PX ${palettes.length + 1}`,
      block_scale: 2,
      bayer_size: 8,
      mono_mode: 0,
      colors: ["#141021", "#3a6ea5", "#ff9f1c", "#fdfbe8"],
      levels: [64, 128, 192, 255],
    };
    setPalettes([...palettes, next]);
    setPalIdx(palettes.length);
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
          <span>Film Looks ({films.length} / 24)</span>
          <button className="btn" onClick={addCustomFilm} disabled={films.length >= 24}>
            + Add Look
          </button>
        </h2>
        <div className="field-row">
          <label className="field">
            Select Film Look
            <select value={filmIdx} onChange={(e) => setFilmIdx(Number(e.target.value))}>
              {films.map((f, i) => (
                <option key={i} value={i}>
                  {i}: {f.name}
                </option>
              ))}
            </select>
          </label>
          {curFilm && (
            <label className="field">
              Name (max 12 chars)
              <input
                type="text"
                maxLength={12}
                value={curFilm.name}
                onChange={(e) => updateFilm({ name: e.target.value.toUpperCase() })}
              />
            </label>
          )}
        </div>

        {curFilm && (
          <>
            <div className="field-row">
              <label className="field">
                U Offset ({curFilm.u_off})
                <input
                  type="range"
                  min={-40}
                  max={40}
                  value={curFilm.u_off}
                  onChange={(e) => updateFilm({ u_off: Number(e.target.value) })}
                />
              </label>
              <label className="field">
                V Offset ({curFilm.v_off})
                <input
                  type="range"
                  min={-40}
                  max={40}
                  value={curFilm.v_off}
                  onChange={(e) => updateFilm({ v_off: Number(e.target.value) })}
                />
              </label>
            </div>
            <div className="field-row">
              <label className="field">
                U Gain ({curFilm.u_gain})
                <input
                  type="range"
                  min={0}
                  max={64}
                  value={curFilm.u_gain}
                  onChange={(e) => updateFilm({ u_gain: Number(e.target.value) })}
                />
              </label>
              <label className="field">
                V Gain ({curFilm.v_gain})
                <input
                  type="range"
                  min={0}
                  max={64}
                  value={curFilm.v_gain}
                  onChange={(e) => updateFilm({ v_gain: Number(e.target.value) })}
                />
              </label>
            </div>
            <div className="field-row">
              <label className="field">
                Contrast ({curFilm.contrast})
                <input
                  type="range"
                  min={-100}
                  max={100}
                  value={curFilm.contrast}
                  onChange={(e) => updateFilm({ contrast: Number(e.target.value) })}
                />
              </label>
              <label className="field">
                Fade / Lift ({curFilm.fade})
                <input
                  type="range"
                  min={0}
                  max={64}
                  value={curFilm.fade}
                  onChange={(e) => updateFilm({ fade: Number(e.target.value) })}
                />
              </label>
              <label className="field">
                Grain ({curFilm.grain})
                <input
                  type="range"
                  min={0}
                  max={64}
                  value={curFilm.grain}
                  onChange={(e) => updateFilm({ grain: Number(e.target.value) })}
                />
              </label>
            </div>
            <div className="field-row">
              <label className="field">
                Border Type
                <select
                  value={curFilm.border_type}
                  onChange={(e) => updateFilm({ border_type: Number(e.target.value) })}
                >
                  <option value={0}>Off</option>
                  <option value={1}>Kodak / Pixel Frame</option>
                  <option value={2}>Stock GP+ Frame (0–3)</option>
                  <option value={3}>Custom SD .FRM</option>
                </select>
              </label>
              <label className="field">
                Border Index
                <input
                  type="number"
                  min={0}
                  max={15}
                  value={curFilm.border_idx}
                  onChange={(e) => updateFilm({ border_idx: Number(e.target.value) })}
                />
              </label>
            </div>
          </>
        )}
      </div>

      <div className="card">
        <h2>
          <span>Bayer Pixel Palettes ({palettes.length} / 16)</span>
          <button className="btn" onClick={addCustomPalette} disabled={palettes.length >= 16}>
            + Add Palette
          </button>
        </h2>
        <div className="field-row">
          <label className="field">
            Select Palette
            <select value={palIdx} onChange={(e) => setPalIdx(Number(e.target.value))}>
              {palettes.map((p, i) => (
                <option key={i} value={i}>
                  {i + 1}: {p.name}
                </option>
              ))}
            </select>
          </label>
          {curPal && (
            <label className="field">
              Block Scale
              <select
                value={curPal.block_scale}
                onChange={(e) => updatePalette({ block_scale: Number(e.target.value) })}
              >
                <option value={2}>2×2 Detailed (400×300)</option>
                <option value={4}>4×4 Soft (200×150)</option>
              </select>
            </label>
          )}
          {curPal && (
            <label className="field">
              Bayer Matrix
              <select
                value={curPal.bayer_size}
                onChange={(e) => updatePalette({ bayer_size: Number(e.target.value) })}
              >
                <option value={8}>8×8 Ordered</option>
                <option value={4}>4×4 Ordered</option>
              </select>
            </label>
          )}
        </div>

        {curPal && (
          <>
            <div style={{ marginBottom: 12 }}>
              <div style={{ fontSize: 12, color: "var(--muted)", marginBottom: 6 }}>
                Palette Swatches (clean-room MIT RGB555 redmean LUT)
              </div>
              <div className="swatch-row">
                {curPal.colors.map((hex, ci) => (
                  <input
                    key={ci}
                    type="color"
                    className="swatch-input"
                    value={hex}
                    onChange={(e) => {
                      const next = [...curPal.colors];
                      next[ci] = e.target.value;
                      updatePalette({ colors: next });
                    }}
                  />
                ))}
              </div>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
              {([
                ["film", "Film Look"],
                ["pixel", "Bayer Pixel"],
                ["both", "Film + Pixel"],
                ["original", "Original"],
              ] as const).map(([m, label]) => (
                <button
                  key={m}
                  type="button"
                  className={`btn ${previewMode === m ? "primary" : ""}`}
                  style={{ padding: "5px 10px", fontSize: 11 }}
                  onClick={() => setPreviewMode(m)}
                >
                  {label}
                </button>
              ))}
            </div>
            {previewUrl && <img src={previewUrl} alt="Filter preview (1440x1080)" className="preview-img" />}
          </>
        )}
      </div>
    </div>
    </div>
  );
}
