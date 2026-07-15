export interface AdminSystemConfig {
  free_comparisons_for_new_user: number
  admin_comparison_limit: number
  figma_request_cooldown_seconds: number
  max_issue_previews: number
  default_figma_source: 'link' | 'upload'
  default_implementation_target: 'website' | 'app'
  show_crop_screenshot_controls: boolean
  show_crop_figma_status_bar_control: boolean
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
}
