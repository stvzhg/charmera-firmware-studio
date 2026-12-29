import { useEffect, useState } from "react";
import { renderPreview } from "../api";
import type { KodakFrameCfg } from "../types";

interface Props {
  kodakFrames: KodakFrameCfg[];
  setKodakFrames: (f: KodakFrameCfg[]) => void;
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

export default function FrameStudioPage({ kodakFrames, setKodakFrames }: Props) {
  const [idx, setIdx] = useState(0);
  const [seed, setSeed] = useState(1987);
  const [previewPng, setPreviewPng] = useState("");
  const [meta, setMeta] = useState<Record<string, unknown>>({});

  const cur = kodakFrames[idx];

  useEffect(() => {
    if (!cur) return;
    let alive = true;
    renderPreview({ mode: "kodak", frame_cfg: cur, seed })
      .then((res) => {
        if (alive) {
          setPreviewPng(`data:image/png;base64,${res.png_b64}`);
          setMeta(res.meta);
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [cur, seed]);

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
        <h2>Live Kodak Frame Preview (800×600)</h2>
        {previewPng ? (
          <img src={previewPng} alt="Kodak film frame preview" className="preview-img" />
        ) : (
          <p style={{ color: "var(--muted)" }}>Rendering preview...</p>
        )}
        <div style={{ marginTop: 10, fontSize: 12, color: "var(--muted)" }}>
          On-camera entropy combines hardware tick jitter + 64-sample GP420 sensor LSB noise + shot counter.
          Stock GP+ frames (`STRIP`, `DESKTOP`, `STICKERS`, `1987`) remain available alongside these presets.
        </div>
      </div>
    </div>
  );
}
