import { FormEvent, useEffect, useMemo, useState } from 'react'
import { SlidersHorizontal } from 'lucide-react'
import { toast } from 'react-toastify'
import AppLayout from '@/components/layout/AppLayout'
import ErrorState from '@/components/common/ErrorState'
import { adminConfigService } from '@/services/adminConfigService'
import { AdminSystemConfig } from '@/types/systemConfig'
import { getApiErrorMessage } from '@/utils/error'

const emptyConfig: AdminSystemConfig = {
  free_comparisons_for_new_user: 5,
  admin_comparison_limit: 1000,
  figma_request_cooldown_seconds: 240,
  max_issue_previews: 80,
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
      config.max_issue_previews !== initialConfig.max_issue_previews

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
