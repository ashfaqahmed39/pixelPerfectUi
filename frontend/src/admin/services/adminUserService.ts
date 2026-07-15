import {
  AdminUser,
  CreateUserPayload,
  UpdatePasswordPayload,
  UpdateUserPayload,
  UserListResponse,
} from '@/admin/types/user'
import { http } from './http'

export const adminUserService = {
  async listUsers(): Promise<UserListResponse> {
    const response = await http.get<UserListResponse>('/admin/users')
    return response.data
  },

  async getUser(userId: string): Promise<AdminUser> {
    const response = await http.get<AdminUser>(`/admin/users/${userId}`)
    return response.data
  },

  async createUser(payload: CreateUserPayload): Promise<AdminUser> {
    const response = await http.post<AdminUser>('/admin/users', payload)
    return response.data
  },

  async updateUser(userId: string, payload: UpdateUserPayload): Promise<AdminUser> {
    const response = await http.put<AdminUser>(`/admin/users/${userId}`, payload)
    return response.data
  },

  async updatePassword(userId: string, payload: UpdatePasswordPayload): Promise<void> {
    await http.put(`/admin/users/${userId}/password`, payload)
  },

  async updateStatus(userId: string, isActive: boolean): Promise<AdminUser> {
    const response = await http.patch<AdminUser>(`/admin/users/${userId}/status`, { is_active: isActive })
    return response.data
  },

  async updateComparisonLimit(userId: string, comparisonLimit: number): Promise<AdminUser> {
    const response = await http.patch<AdminUser>(`/admin/users/${userId}/comparison-limit`, {
      comparison_limit: comparisonLimit,
    })
    return response.data
  },
}
