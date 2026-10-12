export type DifferenceSeverity = 'critical' | 'warning' | 'info'

/** How a difference's on-screen location was determined. */
export type EvidenceProvenance =
  | 'diff_region'       // measured from the pixels themselves — most reliable
  | 'registered_dom'    // DOM/Figma box mapped through a trusted registration
  | 'registered_affine' // mapped through an anchor-estimated transform
  | 'approximate'       // registration confidence was low; treat as a hint
  | 'unavailable'       // could not be located; no marker is shown

export interface BoxCoordinates {
  x: number
  y: number
  width?: number
  height?: number
}

export interface Difference {
  id: string
  type: string
  severity: DifferenceSeverity | string
  element_selector?: string
  element_name?: string
  figma_value: any
  website_value: any
  delta?: string
  description: string
  screenshot_url?: string
  // Source-space boxes: Figma canvas units and CSS pixels respectively.
  coordinates?: BoxCoordinates
  figma_coordinates?: BoxCoordinates
  website_coordinates?: BoxCoordinates
  // Image-space boxes: pixels of the exported PNG / the screenshot.
  figma_image_coordinates?: BoxCoordinates
  website_image_coordinates?: BoxCoordinates
  region_id?: string
  evidence_provenance?: EvidenceProvenance
  evidence_confidence?: number
  evidence_skip_reason?: string | null
  figma_marker_image_url?: string
  website_marker_image_url?: string
  figma_crop_image_url?: string
  website_crop_image_url?: string
}

export interface RegistrationSideMapping {
  confidence: number
  source: string
  image_size?: number[]
  warnings?: string[]
}

export interface RegistrationInfo {
  figma: RegistrationSideMapping
  website: RegistrationSideMapping
  cross?: Record<string, any> | null
  cross_confidence: number
  method: 'analytic' | 'anchor_refined' | 'anchor_only' | 'degraded'
  anchor_count?: number
  inlier_count?: number
  residual_px_p50?: number
  residual_px_p95?: number
  anisotropy?: number
  degraded_reason?: string | null
}

export interface DiffRegion {
  id: string
  figma_box: BoxCoordinates
  website_box?: BoxCoordinates | null
  area_ratio: number
  diff_density: number
  mean_delta_e: number
  max_delta_e: number
  kind: 'text' | 'color' | 'geometry' | 'content' | string
  severity: DifferenceSeverity | string
  rank: number
  overlaps_text?: boolean
  matched_difference_ids?: string[]
}

export interface DiffReportSummary {
  total_differences: number
  critical: number
  warnings: number
  info: number
  match_score: number
}

export interface DiffReport {
  job_id: string
  status: string
  implementation_target?: 'website' | 'app'
  implementation_source?: 'website_url' | 'website_upload' | 'app_capture' | 'app_upload'
  run_context?: {
    implementation_target?: 'website' | 'app'
    implementation_source?: 'website_url' | 'website_upload' | 'app_capture' | 'app_upload'
    screenshot_mode?: string
    login_script_used?: boolean
  }
  report_version?: string
  report_mode?: 'detailed' | 'early_exit'
  stage_0_basic_match?: boolean
  stage_0_basic_match_score?: number
  stage_1_detail_score?: number | null
  ignored_difference_ids?: string[]
  ignored_count?: number
  early_exit_reason?: {
    code?: string
    message?: string
  } | null
  matched_elements?: {
    count?: number
    sample?: Array<{ figma?: string; website?: string; confidence?: number }>
  } | null
  matched_element_coverage?: Record<string, any> | null
  severity_summary?: Record<string, number>
  decision_trace?: Record<string, any>
  overall_match_score?: number
  summary: DiffReportSummary
  differences: Difference[]
  content_differences?: Difference[]
  style_differences?: Difference[]
  figma_screenshot_url?: string
  website_screenshot_url?: string
  visual_diff_url?: string
  visual_processing?: boolean
  visual_status?: 'not_started' | 'processing' | 'completed' | 'failed'
  issue_preview_processing?: boolean
  issue_preview_status?: 'not_started' | 'processing' | 'completed' | 'failed'
  report_html_url?: string
  registration?: RegistrationInfo | null
  diff_regions?: DiffRegion[]
  engine_version?: string
  error?: string
}
