import { FormEvent, useEffect, useMemo, useState } from 'react'
import { SlidersHorizontal } from 'lucide-react'
import { toast } from 'react-toastify'
import AppLayout from '@/admin/components/layout/AppLayout'
import ErrorState from '@/admin/components/common/ErrorState'
import { adminConfigService } from '@/admin/services/adminConfigService'
import { AdminSystemConfig } from '@/admin/types/systemConfig'
import { getApiErrorMessage } from '@/admin/utils/error'

const emptyConfig: AdminSystemConfig = {
  free_comparisons_for_new_user: 5,
  admin_comparison_limit: 1000,
  figma_request_cooldown_seconds: 300,
  max_issue_previews: 0,
  default_figma_source: 'link',
  default_implementation_target: 'website',
  show_crop_screenshot_controls: false,
  show_crop_figma_status_bar_control: false,
}

export default function SettingsPage() {
  const [config, setConfig] = useState<AdminSystemConfig>(emptyConfig)
  const [initialConfig, setInitialConfig] = useState<AdminSystemConfig>(emptyConfig)

  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const loadConfig = async () => {
    setLoading(true)
    setError('')
    try {
      const response = await adminConfigService.getConfig()
      setConfig(response)
      setInitialConfig(response)
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to load admin settings'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadConfig()
  }, [])

  const hasChanges = useMemo(() => {
    const baseChanged =
      config.free_comparisons_for_new_user !== initialConfig.free_comparisons_for_new_user ||
      config.admin_comparison_limit !== initialConfig.admin_comparison_limit ||
      config.figma_request_cooldown_seconds !== initialConfig.figma_request_cooldown_seconds ||
      config.max_issue_previews !== initialConfig.max_issue_previews ||
      config.default_figma_source !== initialConfig.default_figma_source ||
      config.default_implementation_target !== initialConfig.default_implementation_target ||
      config.show_crop_screenshot_controls !== initialConfig.show_crop_screenshot_controls ||
      config.show_crop_figma_status_bar_control !== initialConfig.show_crop_figma_status_bar_control

    return baseChanged
  }, [config, initialConfig])

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    if (!Number.isFinite(config.free_comparisons_for_new_user) || config.free_comparisons_for_new_user < 0) {
      toast.error('Free comparisons for new users must be 0 or greater')
      return
    }

    if (!Number.isFinite(config.admin_comparison_limit) || config.admin_comparison_limit < 0) {
      toast.error('Admin comparison limit must be 0 or greater')
      return
    }

    if (!Number.isFinite(config.figma_request_cooldown_seconds) || config.figma_request_cooldown_seconds < 0) {
      toast.error('Figma request cooldown must be 0 or greater seconds')
      return
    }

    if (!Number.isFinite(config.max_issue_previews) || config.max_issue_previews < 1) {
      toast.error('Max issue previews must be at least 1')
      return
    }

    setSaving(true)
    try {
      const updated = await adminConfigService.updateConfig({
        free_comparisons_for_new_user: config.free_comparisons_for_new_user,
        admin_comparison_limit: config.admin_comparison_limit,
        figma_request_cooldown_seconds: config.figma_request_cooldown_seconds,
        max_issue_previews: config.max_issue_previews,
        default_figma_source: config.default_figma_source,
        default_implementation_target: config.default_implementation_target,
        show_crop_screenshot_controls: config.show_crop_screenshot_controls,
        show_crop_figma_status_bar_control: config.show_crop_figma_status_bar_control,
      })

      setConfig(updated)
      setInitialConfig(updated)
      toast.success('Configuration updated successfully')
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to save admin settings'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <AppLayout>
      {loading ? (
        <div className="card p-6 animate-pulse h-96" />
      ) : error ? (
        <ErrorState title="Unable to load settings" message={error} onRetry={() => void loadConfig()} />
      ) : (
        <div className="max-w-4xl space-y-5">
          <form onSubmit={handleSave} className="space-y-5">
            <div className="card p-5">
              <div className="flex items-start gap-3 mb-4">
                <div className="p-2 rounded-lg bg-primary-50 text-primary-600">
                  <SlidersHorizontal className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="text-lg font-semibold text-slate-900">Signup Defaults</h2>
                  <p className="text-sm text-slate-600 mt-1">
                    Values in this section apply only to newly created users. Existing users are not changed.
                  </p>
                </div>
              </div>

              <div>
                <label className="text-sm font-medium text-slate-700 mb-1 block">Free comparisons for new users</label>
                <input
                  type="number"
                  min={0}
                  step={1}
                  className="input max-w-xs"
                  value={config.free_comparisons_for_new_user}
                  onChange={(event) =>
                    setConfig((prev) => ({ ...prev, free_comparisons_for_new_user: Number(event.target.value || 0) }))
                  }
                  required
                />
              </div>

              <div className="mt-4">
                <label className="text-sm font-medium text-slate-700 mb-1 block">Admin comparison limit (bootstrap)</label>
                <input
                  type="number"
                  min={0}
                  step={1}
                  className="input max-w-xs"
                  value={config.admin_comparison_limit}
                  onChange={(event) =>
                    setConfig((prev) => ({ ...prev, admin_comparison_limit: Number(event.target.value || 0) }))
                  }
                  required
                />
                <p className="text-xs text-slate-500 mt-1">
                  Used when creating/promoting the default admin account on startup.
                </p>
              </div>

              <div className="mt-4">
                <label className="text-sm font-medium text-slate-700 mb-1 block">Figma request cooldown (seconds)</label>
                <input
                  type="number"
                  min={0}
                  step={1}
                  className="input max-w-xs"
                  value={config.figma_request_cooldown_seconds}
                  onChange={(event) =>
                    setConfig((prev) => ({ ...prev, figma_request_cooldown_seconds: Number(event.target.value || 0) }))
                  }
                  required
                />
                <p className="text-xs text-slate-500 mt-1">
                  Applied to uncached and force-refresh Figma requests per token. Set 0 to disable cooldown.
                </p>
              </div>

              <div className="mt-4">
                <label className="text-sm font-medium text-slate-700 mb-1 block">Max issue evidence image previews limit</label>
                <input
                  type="number"
                  min={1}
                  step={1}
                  className="input max-w-xs"
                  value={config.max_issue_previews}
                  onChange={(event) =>
                    setConfig((prev) => ({ ...prev, max_issue_previews: Number(event.target.value || 1) }))
                  }
                  required
                />
                <p className="text-xs text-slate-500 mt-1">
                  Maximum number of per-issue evidence previews generated in report output.
                </p>
              </div>

              <div className="mt-6 border-t border-slate-200 pt-5">
                <h3 className="text-base font-semibold text-slate-900">Comparison Form Defaults</h3>
                <p className="mt-1 text-sm text-slate-600">Controls the default selected tabs and optional app crop tools for new comparisons.</p>

                <div className="mt-4 grid gap-4 sm:grid-cols-2">
                  <div>
                    <label className="text-sm font-medium text-slate-700 mb-1 block">Default Figma input</label>
                    <select
                      className="input max-w-xs"
                      value={config.default_figma_source}
                      onChange={(event) =>
                        setConfig((prev) => ({ ...prev, default_figma_source: event.target.value as AdminSystemConfig['default_figma_source'] }))
                      }
                    >
                      <option value="link">Token &amp; Link</option>
                      <option value="upload">Upload</option>
                    </select>
                  </div>

                  <div>
                    <label className="text-sm font-medium text-slate-700 mb-1 block">Default implementation input</label>
                    <select
                      className="input max-w-xs"
                      value={config.default_implementation_target}
                      onChange={(event) =>
                        setConfig((prev) => ({ ...prev, default_implementation_target: event.target.value as AdminSystemConfig['default_implementation_target'] }))
                      }
                    >
                      <option value="website">Website</option>
                      <option value="app">App</option>
                    </select>
                  </div>
                </div>

                <label className="mt-4 flex items-center gap-3 text-sm font-medium text-slate-700">
                  <input
                    type="checkbox"
                    className="h-4 w-4 rounded border-slate-300 text-primary-600 focus:ring-primary-500"
                    checked={config.show_crop_screenshot_controls}
                    onChange={(event) => setConfig((prev) => ({ ...prev, show_crop_screenshot_controls: event.target.checked }))}
                  />
                  Show app screenshot crop controls
                </label>
                <p className="mt-1 text-xs text-slate-500">When off, the entire Crop from screenshot section is hidden by default.</p>

                <label className="mt-4 flex items-center gap-3 text-sm font-medium text-slate-700">
                  <input
                    type="checkbox"
                    className="h-4 w-4 rounded border-slate-300 text-primary-600 focus:ring-primary-500"
                    checked={config.show_crop_figma_status_bar_control}
                    onChange={(event) => setConfig((prev) => ({ ...prev, show_crop_figma_status_bar_control: event.target.checked }))}
                  />
                  Show Figma status bar crop control
                </label>
                <p className="mt-1 text-xs text-slate-500">When enabled, users can crop a top status bar from Figma images for app comparisons only.</p>
              </div>
            </div>

            <div className="card p-4 flex items-center justify-between">
              <p className="text-sm text-slate-600">Save applies to backend system config immediately.</p>
              <button type="submit" className="btn-primary" disabled={saving || !hasChanges}>
                {saving ? 'Saving...' : 'Save Config'}
              </button>
            </div>
          </form>
        </div>
      )}
    </AppLayout>
  )
}
