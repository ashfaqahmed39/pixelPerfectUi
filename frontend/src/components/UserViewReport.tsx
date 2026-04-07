import { useMemo, useState, type RefObject } from 'react'
import { AlertCircle, AlertTriangle, Download, Info, Loader2, RefreshCw } from 'lucide-react'
import type {
  DiffReport,
  Difference,
  UserViewIssue,
  UserViewReportResponse,
  UserViewSection,
  UserViewSummary
} from '../types/report'

interface UserViewReportProps {
  rawReport: DiffReport
  userViewReport: UserViewReportResponse | null
  loading: boolean
  error: string | null
  onRetry: () => void
  showDownloadButton?: boolean
  activeFilter?: Filter
  onFilterChange?: (filter: Filter) => void
  differencesSectionRef?: RefObject<HTMLDivElement>
}

type Filter = 'all' | 'critical' | 'warning'

const sectionStyles: Record<string, string> = {
  critical: 'border-l-4 border-l-red-500 bg-red-50',
  warning: 'border-l-4 border-l-yellow-500 bg-yellow-50',
  info: 'border-l-4 border-l-blue-500 bg-blue-50'
}

const sectionHeadingStyles: Record<string, string> = {
  critical: 'text-red-700',
  warning: 'text-amber-700',
  info: 'text-blue-700'
}

function normalizeSeverity(value: string): 'critical' | 'warning' | 'info' {
  if (value === 'critical' || value === 'warning' || value === 'info') return value
  return 'info'
}

function stringifyValue(value: unknown): string | undefined {
  if (value === null || value === undefined) return undefined
  if (typeof value === 'string') {
    const trimmed = value.trim()
    return trimmed ? trimmed : undefined
  }
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function makeFallbackIssue(diff: Difference): UserViewIssue {
  const type = diff.type?.replace(/_/g, ' ') || 'issue'
  const shortElement = diff.element_name?.split('>').pop()?.split('[')[0]?.trim()
  return {
    title: shortElement ? `${type} - ${shortElement}` : type,
    selector: diff.element_selector || undefined,
    issue: diff.description || 'Difference detected',
    figma: stringifyValue(diff.figma_value),
    website: stringifyValue(diff.website_value)
  }
}

function buildFallbackSections(rawReport: DiffReport): UserViewSection[] {
  const grouped: Record<'critical' | 'warning' | 'info', UserViewIssue[]> = {
    critical: [],
    warning: [],
    info: []
  }

  rawReport.differences.forEach((diff) => {
    grouped[normalizeSeverity(diff.severity)].push(makeFallbackIssue(diff))
  })

  return [
    { severity: 'critical', count: rawReport.summary.critical, issues: grouped.critical },
    { severity: 'warning', count: rawReport.summary.warnings, issues: grouped.warning },
    { severity: 'info', count: rawReport.summary.info, issues: grouped.info }
  ]
}

function buildFallbackSummary(rawReport: DiffReport): UserViewSummary {
  return {
    critical: rawReport.summary.critical,
    warnings: rawReport.summary.warnings,
    info: rawReport.summary.info,
    critical_breakdown: {},
    warning_breakdown: {},
    info_breakdown: {},
    impact: rawReport.summary.critical > 0
      ? 'Critical visual inconsistencies are present and should be fixed before release.'
      : rawReport.summary.warnings > 0
        ? 'The UI is mostly aligned, with warnings that should be addressed for polish.'
        : 'Only informational visual differences were found with low release risk.'
  }
}

function renderBreakdown(breakdown: Record<string, number>): string {
  const entries = Object.entries(breakdown)
  if (entries.length === 0) return 'none'
  return entries
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([type, count]) => `${type}: ${count}`)
    .join(', ')
}

function formatSeverityLabel(severity: 'critical' | 'warning' | 'info'): string {
  if (severity === 'critical') return 'Critical'
  if (severity === 'warning') return 'Warning'
  return 'Info'
}

function escapeCsvCell(value: string): string {
  const escaped = value.replace(/"/g, '""')
  return `"${escaped}"`
}

function isColorValue(value: string): boolean {
  const trimmed = value.trim()
  if (!trimmed) return false

  const hexPattern = /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/
  const rgbPattern = /^rgba?\(([^)]+)\)$/
  const hslPattern = /^hsla?\(([^)]+)\)$/

  return hexPattern.test(trimmed) || rgbPattern.test(trimmed) || hslPattern.test(trimmed)
}

export default function UserViewReport({
  rawReport,
  userViewReport,
  loading,
  error,
  onRetry,
  showDownloadButton = true,
  activeFilter,
  onFilterChange,
  differencesSectionRef
}: UserViewReportProps) {
  const [internalFilter, setInternalFilter] = useState<Filter>('all')
  const filter = activeFilter ?? internalFilter
  const setFilter = (value: Filter) => {
    if (onFilterChange) {
      onFilterChange(value)
      return
    }
    setInternalFilter(value)
  }

  const summary = userViewReport?.summary ?? buildFallbackSummary(rawReport)
  const sections = useMemo(
    () => (userViewReport?.sections?.length ? userViewReport.sections : buildFallbackSections(rawReport)),
    [rawReport, userViewReport]
  )

  const criticalSection = sections.find((section) => section.severity === 'critical') ?? {
    severity: 'critical',
    count: summary.critical,
    issues: []
  }
  const warningSection = sections.find((section) => section.severity === 'warning') ?? {
    severity: 'warning',
    count: summary.warnings,
    issues: []
  }
  const infoSection = sections.find((section) => section.severity === 'info') ?? {
    severity: 'info',
    count: summary.info,
    issues: []
  }

  const filteredSections =
    filter === 'all'
      ? [criticalSection, warningSection, infoSection]
      : filter === 'critical'
        ? [criticalSection]
        : [warningSection]

  const visibleError = error || userViewReport?.error || null

  const csvRows = useMemo(() => {
    const rows: string[][] = []
    let serial = 1

    sections.forEach((section) => {
      section.issues.forEach((issue) => {
        rows.push([
          String(serial),
          formatSeverityLabel(section.severity),
          issue.title || '',
          issue.issue || '',
          issue.selector || ''
        ])
        serial += 1
      })
    })

    return rows
  }, [sections])

  const handleDownloadCsv = () => {
    const header = ['SL', 'Severity', 'Title', 'Description', 'Selector']
    const lines = [header, ...csvRows].map((row) => row.map((cell) => escapeCsvCell(cell)).join(','))
    const csvContent = lines.join('\n')
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.setAttribute('download', `user-view-report-${rawReport.job_id}.csv`)
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6">
      <section className="card">
        <div className="flex items-start justify-between gap-4 mb-3">
          <div>
            <div className="text-xs font-semibold text-gray-600 uppercase mb-1">Impact</div>
            <p className="text-sm text-gray-900">{summary.impact}</p>
          </div>
          <div className="flex items-center gap-2">
            {showDownloadButton && (
              <button
                onClick={handleDownloadCsv}
                className="btn-secondary !px-3 !py-2 flex items-center gap-2 text-sm"
              >
                <Download className="w-4 h-4" />
                Download CSV
              </button>
            )}
            {userViewReport?.provider && (
              <span className="text-xs text-gray-500 bg-gray-100 px-2 py-1 rounded">
                {userViewReport.provider}
              </span>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <div className="rounded-lg border border-red-100 bg-red-50 p-3 text-center">
            <div className="text-sm text-red-700 font-medium">Critical Issues</div>
            <div className="text-3xl font-semibold text-gray-900 leading-tight">{summary.critical}</div>
            <div className="text-xs text-red-700">{renderBreakdown(summary.critical_breakdown)}</div>
          </div>
          <div className="rounded-lg border border-amber-100 bg-amber-50 p-3 text-center">
            <div className="text-sm text-amber-700 font-medium">Warnings</div>
            <div className="text-3xl font-semibold text-gray-900 leading-tight">{summary.warnings}</div>
            <div className="text-xs text-amber-700">{renderBreakdown(summary.warning_breakdown)}</div>
          </div>
          <div className="rounded-lg border border-blue-100 bg-blue-50 p-3 text-center">
            <div className="text-sm text-blue-700 font-medium">Info</div>
            <div className="text-3xl font-semibold text-gray-900 leading-tight">{summary.info}</div>
            <div className="text-xs text-blue-700">{renderBreakdown(summary.info_breakdown)}</div>
          </div>
        </div>
      </section>

      {loading && (
        <section className="card flex items-center justify-center gap-3 py-10">
          <Loader2 className="w-5 h-5 text-primary-600 animate-spin" />
          <span className="text-sm text-gray-700">Generating user-friendly report...</span>
        </section>
      )}

      {visibleError && (
        <section className="card border border-amber-200 bg-amber-50">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-start gap-2">
              <AlertTriangle className="w-5 h-5 text-amber-600 mt-0.5" />
              <div>
                <div className="text-sm font-semibold text-amber-900">User View Fallback</div>
                <p className="text-sm text-amber-800">{visibleError}</p>
              </div>
            </div>
            <button
              onClick={onRetry}
              className="btn-secondary !px-3 !py-2 flex items-center gap-2 text-sm"
            >
              <RefreshCw className="w-4 h-4" />
              Retry
            </button>
          </div>
        </section>
      )}

      <div className="card" ref={differencesSectionRef}>
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-xl font-bold text-gray-900">Detected Differences ({rawReport.summary.total_differences})</h3>
          <div className="flex gap-2">
            <button
              onClick={() => setFilter('all')}
              className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
                filter === 'all'
                  ? 'bg-primary-600 text-white'
                  : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
              }`}
            >
              All
            </button>
            <button
              onClick={() => setFilter('critical')}
              className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
                filter === 'critical'
                  ? 'bg-red-600 text-white'
                  : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
              }`}
            >
              Critical
            </button>
            <button
              onClick={() => setFilter('warning')}
              className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
                filter === 'warning'
                  ? 'bg-yellow-600 text-white'
                  : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
              }`}
            >
              Warnings
            </button>
          </div>
        </div>

        <div className="space-y-4">
          {filteredSections.map((section) => (
            section.issues.length > 0 ? (
              <div key={section.severity}>
                {filter === 'all' && (
                  <div className={`text-sm font-semibold mb-2 ${sectionHeadingStyles[section.severity]}`}>
                    {section.severity === 'critical' && 'Critical Issues'}
                    {section.severity === 'warning' && 'Warnings'}
                    {section.severity === 'info' && 'Info'}
                    {' '}
                    ({section.count})
                  </div>
                )}

                <div className="space-y-3">
                  {section.issues.map((issue, index) => (
                    <article
                      key={`${section.severity}-${index}`}
                      className={`rounded-lg p-4 transition-all ${sectionStyles[section.severity]}`}
                    >
                      <div className="flex items-start gap-2">
                        {section.severity === 'critical' && <AlertCircle className="w-4 h-4 text-red-600 mt-1" />}
                        {section.severity === 'warning' && <AlertTriangle className="w-4 h-4 text-amber-600 mt-1" />}
                        {section.severity === 'info' && <Info className="w-4 h-4 text-blue-600 mt-1" />}
                        <div className="min-w-0 flex-1">
                          <h4 className="text-sm font-semibold text-gray-900">{index + 1}. {issue.title}</h4>
                          {issue.selector && (
                            <div className="text-xs text-gray-600 mt-1">
                              Selector:{' '}
                              <code className="bg-white border border-gray-200 px-1.5 py-0.5 rounded">
                                {issue.selector}
                              </code>
                            </div>
                          )}
                          <p className="text-sm text-gray-800 mt-2">{issue.issue}</p>
                          {(issue.figma || issue.website) && (
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3">
                              {issue.figma && (
                                <div className="bg-white border border-gray-200 rounded p-2">
                                  <div className="text-xs font-semibold text-gray-500 uppercase mb-1">Figma</div>
                                  <div className="text-sm font-mono text-gray-900 break-all">{issue.figma}</div>
                                  {isColorValue(issue.figma) && (
                                    <div
                                      className="w-full h-6 mt-2 rounded border border-gray-300"
                                      style={{ backgroundColor: issue.figma }}
                                    />
                                  )}
                                </div>
                              )}
                              {issue.website && (
                                <div className="bg-white border border-gray-200 rounded p-2">
                                  <div className="text-xs font-semibold text-gray-500 uppercase mb-1">Website</div>
                                  <div className="text-sm font-mono text-gray-900 break-all">{issue.website}</div>
                                  {isColorValue(issue.website) && (
                                    <div
                                      className="w-full h-6 mt-2 rounded border border-gray-300"
                                      style={{ backgroundColor: issue.website }}
                                    />
                                  )}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      </div>
                    </article>
                  ))}
                </div>
              </div>
            ) : null
          ))}

          {filteredSections.every((section) => section.issues.length === 0) && !loading && (
            <div className="text-center py-8 text-gray-500">
              <Info className="w-10 h-10 mx-auto mb-2 opacity-50" />
              <p className="text-sm">No issues in this category.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
