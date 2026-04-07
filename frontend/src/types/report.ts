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
  summary: DiffReportSummary
  differences: Difference[]
  figma_screenshot_url?: string
  website_screenshot_url?: string
  visual_diff_url?: string
  report_html_url?: string
  error?: string
}

export type UserViewSeverity = 'critical' | 'warning' | 'info'

export interface UserViewIssue {
  title: string
  selector?: string | null
  issue: string
  figma?: string | null
  website?: string | null
}

export interface UserViewSection {
  severity: UserViewSeverity
  count: number
  issues: UserViewIssue[]
}

export interface UserViewSummary {
  critical: number
  warnings: number
  info: number
  critical_breakdown: Record<string, number>
  warning_breakdown: Record<string, number>
  info_breakdown: Record<string, number>
  impact: string
}

export interface UserViewReportResponse {
  job_id: string
  status: 'ready' | 'error'
  markdown?: string | null
  summary: UserViewSummary
  sections: UserViewSection[]
  error?: string | null
  provider?: string | null
}
