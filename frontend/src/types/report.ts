export type DifferenceSeverity = 'critical' | 'warning' | 'info'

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
  coordinates?: { x: number; y: number }
  figma_coordinates?: { x: number; y: number; width?: number; height?: number }
  website_coordinates?: { x: number; y: number; width?: number; height?: number }
  figma_marker_image_url?: string
  website_marker_image_url?: string
  figma_crop_image_url?: string
  website_crop_image_url?: string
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
  error?: string
}
