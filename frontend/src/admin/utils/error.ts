import { AxiosError } from 'axios'
import { ApiErrorResponse } from '@/admin/types/api'

export const getApiErrorMessage = (error: unknown, fallback: string): string => {
  if (error instanceof AxiosError) {
    const responseError = error.response?.data as ApiErrorResponse | undefined
    if (typeof responseError?.detail === 'string' && responseError.detail.trim()) {
      return responseError.detail
    }
    if (typeof error.message === 'string' && error.message.trim()) {
      return error.message
    }
  }
  return fallback
}
