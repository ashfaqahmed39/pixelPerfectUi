import { UserRole } from './auth'

export interface AdminUser {
  id: string
  email: string
  full_name?: string
  role: UserRole
  is_active: boolean
  comparison_count: number
  comparison_limit: number
  comparison_used: number
  remaining_comparisons: number
  profile_image?: string
  created_at?: string
}

export interface UserListResponse {
  items: AdminUser[]
  total: number
}

export interface CreateUserPayload {
  email: string
  password: string
  full_name?: string | null
  role: UserRole
  is_active: boolean
  comparison_limit: number
}

export interface UpdateUserPayload {
  full_name?: string | null
  role?: UserRole
  is_active?: boolean
  comparison_limit?: number
  comparison_used?: number
}

export interface UpdatePasswordPayload {
  new_password: string
}
