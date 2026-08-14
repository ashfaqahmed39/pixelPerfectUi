import axios from 'axios'
import { API_BASE_URL, AUTH_TOKEN_KEY } from '@/admin/utils/constants'

type AuthFailureHandler = (statusCode: number) => void

let authFailureHandler: AuthFailureHandler | null = null

export const http = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
})

export const setAuthFailureHandler = (handler: AuthFailureHandler | null) => {
  authFailureHandler = handler
}

export const getStoredToken = (): string | null => {
  if (typeof window === 'undefined') return null
  return localStorage.getItem(AUTH_TOKEN_KEY)
}

export const setStoredToken = (token: string) => {
  localStorage.setItem(AUTH_TOKEN_KEY, token)
  http.defaults.headers.common.Authorization = `Bearer ${token}`
}

export const clearStoredToken = () => {
  localStorage.removeItem(AUTH_TOKEN_KEY)
  delete http.defaults.headers.common.Authorization
}

const existingToken = getStoredToken()
if (existingToken) {
  http.defaults.headers.common.Authorization = `Bearer ${existingToken}`
}

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const statusCode = error?.response?.status
    if ((statusCode === 401 || statusCode === 403) && authFailureHandler) {
      authFailureHandler(statusCode)
    }
    return Promise.reject(error)
  },
)
