import type { DifferenceHeightMode, ReportViewMode } from '@/types/reportView'

export interface AdminSystemConfig {
  free_comparisons_for_new_user: number
  admin_comparison_limit: number
  figma_request_cooldown_seconds: number
  max_issue_previews: number
  default_figma_source: 'link' | 'upload'
  default_implementation_target: 'website' | 'app'
  show_crop_screenshot_controls: boolean
  show_crop_figma_status_bar_control: boolean
  default_select_all_crop_controls: boolean
  show_continue_with_google: boolean
  website_report_view_order: ReportViewMode[]
  website_report_default_view: ReportViewMode
  website_difference_height_mode: DifferenceHeightMode
  app_report_view_order: ReportViewMode[]
  app_report_default_view: ReportViewMode
  app_difference_height_mode: DifferenceHeightMode
}

export interface AdminSystemConfigUpdatePayload {
  free_comparisons_for_new_user: number
  admin_comparison_limit: number
  figma_request_cooldown_seconds: number
  max_issue_previews: number
  default_figma_source: 'link' | 'upload'
  default_implementation_target: 'website' | 'app'
  show_crop_screenshot_controls: boolean
  show_crop_figma_status_bar_control: boolean
  default_select_all_crop_controls: boolean
  show_continue_with_google: boolean
  website_report_view_order: ReportViewMode[]
  website_report_default_view: ReportViewMode
  website_difference_height_mode: DifferenceHeightMode
  app_report_view_order: ReportViewMode[]
  app_report_default_view: ReportViewMode
  app_difference_height_mode: DifferenceHeightMode
}
