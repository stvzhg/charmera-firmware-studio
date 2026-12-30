export interface DependencyItem {
  id: string;
  name: string;
  required_for: string;
  present: boolean;
  path: string | null;
  install_command: string;
}

export interface StockFirmwareCheck {
  profile_id: string;
  display_name: string;
  sensor: string;
  sha1_fw: string;
  present: boolean;
  path: string | null;
}

export interface HealthReport {
  ok: boolean;
  version: string;
  profiles: number;
  frozen: boolean;
  platform: string;
  arm_toolchain_available: boolean;
  data_dir: string;
  stock_dir: string;
  default_output_dir: string;
  dependencies: DependencyItem[];
  missing_dependencies: string[];
  stock_firmware: StockFirmwareCheck[];
  missing_stock_profiles: string[];
  all_ready: boolean;
  setup_command: string;
}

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
  stock_rom_path?: string | null;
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

export interface StockFrameDef {
  index: number;
  name: string;
  stock_name: string;
}

export interface CompiledEntryMeta {
  index: number;
  name: string;
  kind: "filter" | "frame" | "stock_frame" | "palette";
  u_off: number;
  v_off: number;
  u_gain: number;
  v_gain: number;
  border_type: number;
  border_idx: number;
  pixel_idx?: number;
  frame_name: string;
}

export interface BuildPipelineMeta {
  core_features: Record<string, boolean>;
  compiled_entries: CompiledEntryMeta[];
  compiled_kodak_frames: { index: number; name: string; style: number; stamp_mode: number }[];
  compiled_palettes: { index: number; name: string; block_scale: number; bayer_size: number }[];
}

export interface BuildManifest {
  studio_version: string;
  profile_id: string;
  sensor: string;
  camera_family: string;
  built_at: string;
  version_stamp: string;
  output_dir?: string;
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
  pipeline?: BuildPipelineMeta;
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

export interface SensorTxtReport {
  valid: boolean;
  format_detected: string;
  sensor: string;
  family: string | null;
  recommended_profiles: string[];
  confidence: string;
  i2c_address: string | null;
  chip_id_hex: string | null;
  responders: Record<string, unknown>[];
  raw_length: number;
  raw_hex_preview: string;
  explanation: string;
}

export interface DetectFileEntry {
  filename: string;
  type: string;
  mtime?: number | null;
  kind?: string;
  family?: string | null;
  sensor?: string;
  header_hex?: string | null;
  width?: number | null;
  height?: number | null;
  estimated_quality?: number | null;
  software?: string | null;
  is_camera_original?: boolean;
  is_stock?: boolean;
  is_generalplus?: boolean;
  packer?: string | null;
  confidence?: string;
  note?: string;
  reasons?: string[];
}

export interface DetectBatchReport {
  source: string;
  sensor: string;
  family: string | null;
  recommended_profiles: string[];
  confidence: string;
  is_stock: boolean | null;
  mixed_families: boolean;
  verdict: string;
  caveats: string[];
  counts: Record<string, number>;
  mod_hints: string[];
  sensor_txt: SensorTxtReport | null;
  files: DetectFileEntry[];
  scanned_path?: string;
  used_dcim?: boolean;
  capped?: boolean;
}

export interface UsbDetectReport {
  platform: string;
  usb_cameras: { name: string; vendor: string | null; vid_pid: string | null; status: string; warning: string | null }[];
  incompatible_clones: { name: string; vendor: string | null; vid_pid: string | null; status: string; warning: string | null }[];
  mounted_cards: { volume: string; name: string; report: DetectBatchReport }[];
  note: string;
}

export interface FirmwareFingerprintReport {
  filename: string;
  size_bytes: number;
  size_hex: string;
  status: string;
  verdict_title: string;
  summary: string;
  detected_profile_id: string | null;
  detected_sensor: string;
  recommended_profile_id: string | null;
  release_match: {
    profile_id: string;
    display_name: string;
    source_tree: string;
    variant: string;
  } | null;
  safe_as_build_base: boolean;
  safe_for_sd_root: boolean;
  matches_target_profile: boolean | null;
  matches_detected_sensor: boolean | null;
  uploaded_rom_id?: string | null;
  hashes: {
    sha256_full: string;
    sha1_full: string;
    sum32_full: string;
    sha1_fw: string | null;
    sha256_fw: string | null;
    sha256_software: string | null;
    sha256_code: string | null;
    sha256_vector_table: string | null;
    fw_sum32: string | null;
  };
  sensor_table: {
    sensor: string;
    offset: string | null;
    length: number;
    sha256: string | null;
    verified: boolean;
  };
  metadata: {
    build_string: string | null;
    compile_date: string | null;
    version_stamp: string | null;
    has_loader_mod?: boolean;
    has_uvc_patch?: boolean;
    has_calibration_tail?: boolean;
  };
  checks: { label: string; state: "pass" | "warn" | "fail"; detail: string }[];
  warnings: string[];
}

export interface StagedBaseRom {
  uploaded_rom_id: string;
  filename: string;
  report: FirmwareFingerprintReport;
}

export interface PreviewImageInfo {
  source: "stock" | "upload" | "synthetic";
  original_width: number;
  original_height: number;
  camera_width: number;
  camera_height: number;
  fit_mode: "cover" | "contain";
  was_converted: boolean;
  filename?: string;
}

export interface UploadedPreviewAsset {
  filename: string;
  file: File;
  image_b64: string;
  data_url: string;
  image_info: PreviewImageInfo;
}
