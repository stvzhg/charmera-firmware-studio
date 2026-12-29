export interface ProfileSummary {
  id: string;
  display_name: string;
  camera_family: string;
  sensor: string;
  status: string;
  notes: string;
  sha1_fw: string;
  gain_normal: number;
  has_local_stock: boolean;
  loader_ram: string | null;
  symbol_count: number;
  mapping_summary?: {
    reference_profile: string;
    verified: number;
    inferred: number;
    missing: number;
    ram_delta: number;
  };
}

export interface FilmLook {
  name: string;
  u_off: number;
  v_off: number;
  u_gain: number;
  v_gain: number;
  contrast: number;
  fade: number;
  ev_step: number;
  wb: number;
  sharpness: number;
  grain: number;
  border_type: number;
  border_idx: number;
}

export interface PixelPalette {
  name: string;
  block_scale: number;
  bayer_size: number;
  mono_mode: number;
  colors: string[];
  levels: number[];
}

export interface KodakFrameCfg {
  name: string;
  emulsion: string;
  style: number;
  stamp_mode: number;
  dx_barcode: boolean;
  batch_code: boolean;
  retro_date_overlay: boolean;
  half_frame_a: boolean;
  rand_min: number;
  rand_max: number;
  prefix: string;
  suffix: string;
}

export interface BuildManifest {
  studio_version: string;
  profile_id: string;
  sensor: string;
  camera_family: string;
  built_at: string;
  version_stamp: string;
  install_file: string;
  restore_file: string;
  bundle_zip: string;
  loader_bytes: number;
  loader_slot_bytes: number;
  payload_image_bytes: number;
  payload_bss_end: number;
  payload_budget_bytes: number;
  payload_rotl_sum: string;
  jpeg_quality: string;
  uvc_webcam: boolean;
  features: Record<string, boolean>;
  files: Record<string, { bytes: number; sha256: string }>;
}

export interface BuildRecord {
  build_id: string;
  manifest: BuildManifest;
}

export interface VerifyStage {
  stage: number;
  name: string;
  passed: boolean;
  details: string[];
  extra: Record<string, unknown>;
}

export interface VerifyReport {
  profile_id: string;
  sensor: string;
  overall_passed: boolean;
  stages: VerifyStage[];
  manifest?: BuildManifest;
}
