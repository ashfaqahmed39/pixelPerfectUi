export type PrivateLoginMode = 'auto' | 'script'
export type PrivateLoginType = 'normal' | 'google'

export type GoogleProfileStatus = 'pending' | 'setting_up' | 'ready' | 'invalid' | 'error'

export interface GoogleBrowserProfile {
  id: string
  target_origin: string
  login_url?: string | null
  masked_email: string
  status: GoogleProfileStatus
  last_saved_at?: string | null
  last_verified_at?: string | null
  last_used_at?: string | null
  last_error?: string | null
  created_at: string
  updated_at: string
}

export interface AutoLoginValues {
  username: string
  password: string
  usernameLocator: string
  passwordLocator: string
  submitLocator: string
  postLoginLocator: string
}

export const EMPTY_AUTO_LOGIN_VALUES: AutoLoginValues = {
  username: '',
  password: '',
  usernameLocator: '',
  passwordLocator: '',
  submitLocator: '',
  postLoginLocator: '',
}

export interface CachedFormData {
  figmaUrl: string
  figmaToken: string
  figmaNodeId?: string
  websiteUrl: string
  implementationTarget?: 'website' | 'app'
  implementationSource?: 'website_url' | 'website_upload' | 'app_capture' | 'app_upload'
  viewportWidth: string
  viewportHeight: string
  comparisonMode: string
  screenshotMode?: 'fullpage' | 'component'
  componentSelector?: string
  loginScript?: string
  manualLoginScript?: string
  privateLoginEnabled?: boolean
  privateLoginType?: PrivateLoginType
  privateLoginMode?: PrivateLoginMode
  autoLoginValues?: AutoLoginValues
  googleProfileId?: string
  googleTargetOrigin?: string
  googleEmail?: string
  googlePassword?: string
  uploadedFigmaStatusBarHeight?: string
  cropFigmaStatusBar?: boolean
  figmaStatusBarHeight?: string
  cropFigmaBottomBar?: boolean
  figmaBottomBarHeight?: string
}
