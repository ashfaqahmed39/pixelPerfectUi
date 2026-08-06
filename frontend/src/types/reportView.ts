export const REPORT_VIEW_MODES = ['split', 'sideBySide', 'overlay', 'difference'] as const

export type ReportViewMode = typeof REPORT_VIEW_MODES[number]
export type DifferenceHeightMode = 'expected' | 'full'

export const REPORT_VIEW_LABELS: Record<ReportViewMode, string> = {
  split: 'Split',
  sideBySide: 'Side by Side',
  overlay: 'Overlay',
  difference: 'Difference',
}

export const DEFAULT_REPORT_VIEW_ORDER: ReportViewMode[] = [...REPORT_VIEW_MODES]

export interface ReportViewTargetDefaults {
  order: ReportViewMode[]
  default_view: ReportViewMode
  difference_height_mode: DifferenceHeightMode
}

export interface ReportViewDefaults {
  website: ReportViewTargetDefaults
  app: ReportViewTargetDefaults
}

export const DEFAULT_REPORT_VIEW_DEFAULTS: ReportViewDefaults = {
  website: { order: [...DEFAULT_REPORT_VIEW_ORDER], default_view: 'split', difference_height_mode: 'expected' },
  app: { order: [...DEFAULT_REPORT_VIEW_ORDER], default_view: 'split', difference_height_mode: 'expected' },
}

export const normalizeReportViewTargetDefaults = (value: unknown): ReportViewTargetDefaults => {
  const candidate = value as Partial<ReportViewTargetDefaults> | null
  const order = Array.isArray(candidate?.order) ? candidate.order : []
  const validOrder = order.length === REPORT_VIEW_MODES.length
    && order.every((mode) => REPORT_VIEW_MODES.includes(mode as ReportViewMode))
    && new Set(order).size === REPORT_VIEW_MODES.length
  const defaultView = candidate?.default_view
  const differenceHeightMode = candidate?.difference_height_mode

  return {
    order: validOrder ? [...order] as ReportViewMode[] : [...DEFAULT_REPORT_VIEW_ORDER],
    default_view: defaultView && REPORT_VIEW_MODES.includes(defaultView) ? defaultView : 'split',
    difference_height_mode: differenceHeightMode === 'full' ? 'full' : 'expected',
  }
}
