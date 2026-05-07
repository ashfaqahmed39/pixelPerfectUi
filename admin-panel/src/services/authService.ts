import { AuthUser, LoginResponse } from '@/types/auth'
import { http } from './http'

export const authService = {
  async login(email: string, password: string): Promise<LoginResponse> {
    const response = await http.post<LoginResponse>('/auth/admin/login', { email, password })
    return response.data
  },

  async getCurrentUser(): Promise<AuthUser> {
    const response = await http.get<AuthUser>('/auth/me')
    return response.data
  },
}
