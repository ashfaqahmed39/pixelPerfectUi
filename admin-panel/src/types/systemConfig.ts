export interface AdminSystemConfig {
  free_comparisons_for_new_user: number
  admin_comparison_limit: number
  figma_request_cooldown_seconds: number
  max_issue_previews: number
}

export interface AdminSystemConfigUpdatePayload {
  free_comparisons_for_new_user: number
  admin_comparison_limit: number
  figma_request_cooldown_seconds: number
  max_issue_previews: number
}
