import { AdminSystemConfig, AdminSystemConfigUpdatePayload } from '@/admin/types/systemConfig'
import { http } from './http'

export const adminConfigService = {
  async getConfig(): Promise<AdminSystemConfig> {
    const response = await http.get<AdminSystemConfig>('/admin/config')
    return response.data
  },

  async updateConfig(payload: AdminSystemConfigUpdatePayload): Promise<AdminSystemConfig> {
    const response = await http.put<AdminSystemConfig>('/admin/config', payload)
    return response.data
  },
}
