export type UserRole = 'admin' | 'user'

export interface AuthUser {
  id: string
  email: string
  full_name?: string
  role: UserRole
  is_active: boolean
  comparison_count: number
  comparison_limit: number
  comparison_used: number
  remaining_comparisons: number
  created_at?: string
}

export interface LoginResponse {
  access_token: string
  token_type: 'bearer'
}
