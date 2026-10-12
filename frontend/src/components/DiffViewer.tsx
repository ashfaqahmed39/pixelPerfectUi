import { useEffect, useState } from 'react'
import { AlertCircle, AlertTriangle, Info, ChevronDown, ChevronUp, Ban, RotateCcw } from 'lucide-react'
import type { Difference } from '../types/report'

type RGBTuple = [number, number, number]

const clamp01 = (value: number): number => Math.max(0, Math.min(1, value))

const parseRgbString = (value: string): RGBTuple | null => {
  const match = value.match(/rgba?\(([^)]+)\)/i)
  if (!match) return null
  const parts = match[1].split(',').map((part) => part.trim())
  if (parts.length < 3) return null

  const toChannel = (part: string): number | null => {
    if (part.endsWith('%')) {
      const parsed = Number.parseFloat(part.slice(0, -1))
      if (!Number.isFinite(parsed)) return null
      return Math.round(clamp01(parsed / 100) * 255)
    }
    const parsed = Number.parseFloat(part)
    if (!Number.isFinite(parsed)) return null
    return Math.round(Math.max(0, Math.min(255, parsed)))
  }

  const r = toChannel(parts[0])
  const g = toChannel(parts[1])
  const b = toChannel(parts[2])
  if (r === null || g === null || b === null) return null
  return [r, g, b]
}

const parseColorToRgb = (value: unknown): RGBTuple | null => {
  if (typeof value !== 'string') return null
  const input = value.trim()
  if (!input) return null

  const direct = parseRgbString(input)
  if (direct) return direct

  if (typeof document === 'undefined') return null
  const probe = document.createElement('span')
  probe.style.color = ''
  probe.style.color = input
  if (!probe.style.color) return null
  probe.style.display = 'none'
  document.body.appendChild(probe)
  const computed = window.getComputedStyle(probe).color
  probe.remove()
  return parseRgbString(computed)
}

const rgbToHex = ([r, g, b]: RGBTuple): string => {
  const toHex = (channel: number): string => channel.toString(16).padStart(2, '0').toUpperCase()
  return `#${toHex(r)}${toHex(g)}${toHex(b)}`
}

const rgbToOklch = ([r, g, b]: RGBTuple): string => {
  const toLinear = (channel: number): number => {
    const normalized = channel / 255
    if (normalized <= 0.04045) return normalized / 12.92
    return ((normalized + 0.055) / 1.055) ** 2.4
  }

  const rl = toLinear(r)
  const gl = toLinear(g)
  const bl = toLinear(b)

  const l = 0.4122214708 * rl + 0.5363325363 * gl + 0.0514459929 * bl
  const m = 0.2119034982 * rl + 0.6806995451 * gl + 0.1073969566 * bl
  const s = 0.0883024619 * rl + 0.2817188376 * gl + 0.6299787005 * bl

  const lCbrt = Math.cbrt(l)
  const mCbrt = Math.cbrt(m)
  const sCbrt = Math.cbrt(s)

  const okL = 0.2104542553 * lCbrt + 0.793617785 * mCbrt - 0.0040720468 * sCbrt
  const a = 1.9779984951 * lCbrt - 2.428592205 * mCbrt + 0.4505937099 * sCbrt
  const bAxis = 0.0259040371 * lCbrt + 0.7827717662 * mCbrt - 0.808675766 * sCbrt

  const c = Math.sqrt((a * a) + (bAxis * bAxis))
  let h = (Math.atan2(bAxis, a) * 180) / Math.PI
  if (h < 0) h += 360

  return `oklch(${okL.toFixed(4)} ${c.toFixed(4)} ${h.toFixed(2)})`
}

const formatColorValue = (value: unknown): { lines: string[]; swatch: string | null } => {
  if (value === null || value === undefined) return { lines: ['Not found'], swatch: null }
  const raw = typeof value === 'object' ? JSON.stringify(value) : String(value)
  const rgb = parseColorToRgb(raw)
  if (!rgb) return { lines: [raw], swatch: null }

  const hex = rgbToHex(rgb)
  const rgbText = `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`
  const oklch = rgbToOklch(rgb)
  return {
    lines: [`HEX: ${hex}`, `RGB: ${rgbText}`, `OKLCH: ${oklch}`],
    swatch: rgbText,
  }
}

interface DiffViewerProps {
  differences: Difference[]
  activeFilter?: 'all' | 'critical' | 'warning' | 'info' | 'ignored'
  onFilterChange?: (filter: 'all' | 'critical' | 'warning' | 'info' | 'ignored') => void
  ignoredDifferenceIds?: Set<string>
  onToggleIgnore?: (differenceId: string) => void
  targetLabel?: string
  /** Why the geometry could not be trusted, shown on approximate locations. */
  registrationNote?: string | null
}

/**
 * How confident we are about where an issue is, in words.
 *
 * This is deliberately visible rather than hidden: the engine now declines to draw
 * a marker it does not trust, so the UI has to explain the absence instead of
 * leaving an unexplained gap.
 */
const evidenceBadge = (
  diff: Difference,
): { label: string; className: string; title: string } | null => {
  const confidence = diff.evidence_confidence
  const pct = typeof confidence === 'number' ? ` (${Math.round(confidence * 100)}% confidence)` : ''

  switch (diff.evidence_provenance) {
    case 'diff_region':
      return {
        label: 'Pixel-verified location',
        className: 'bg-emerald-50 text-emerald-700 border-emerald-200',
        title: `Located by comparing the images directly${pct}`,
      }
    case 'approximate':
      return {
        label: 'Approximate location',
        className: 'bg-amber-50 text-amber-700 border-amber-200',
        title: `The design and implementation could not be aligned precisely, so this marker is a hint${pct}`,
      }
    case 'unavailable':
      return {
        label: 'Location unavailable',
        className: 'bg-gray-100 text-gray-600 border-gray-200',
        title: diff.evidence_skip_reason
          ? `Could not place this issue: ${diff.evidence_skip_reason}`
          : 'Could not determine where this issue is',
      }
    default:
      return null
  }
}

export default function DiffViewer({ differences, activeFilter, onFilterChange, ignoredDifferenceIds, onToggleIgnore, targetLabel = 'Website', registrationNote = null }: DiffViewerProps) {
  const [internalFilter, setInternalFilter] = useState<'all' | 'critical' | 'warning' | 'info' | 'ignored'>('all')
  const [typeFilter, setTypeFilter] = useState<string>('all')
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set())
  const filter = activeFilter ?? internalFilter
  const ignoredIds = ignoredDifferenceIds ?? new Set<string>()
  const activeDifferenceCount = differences.filter((diff) => !ignoredIds.has(diff.id)).length
  const ignoredDifferenceCount = differences.filter((diff) => ignoredIds.has(diff.id)).length

  useEffect(() => {
    if (filter === 'ignored' && ignoredDifferenceCount === 0) {
      setFilter('all')
    }
  }, [filter, ignoredDifferenceCount])

  const preferredTypeOrder = ['color', 'dimension', 'spacing', 'typography', 'layout', 'missing_element', 'extra_element', 'visual']

  const severityScopedDiffs = differences.filter((diff) => {
    const isIgnored = ignoredIds.has(diff.id)
    if (filter === 'ignored') return isIgnored
    if (isIgnored) return false
    if (filter === 'all') return true
    return String(diff.severity).toLowerCase() === filter
  })

  const typeCounts = severityScopedDiffs.reduce<Record<string, number>>((acc, diff) => {
    const key = String(diff.type || '').toLowerCase().trim()
    if (!key) return acc
    acc[key] = (acc[key] || 0) + 1
    return acc
  }, {})
  const typeTabs = [
    ...preferredTypeOrder.filter((type) => typeCounts[type] > 0),
    ...Object.keys(typeCounts).filter((type) => !preferredTypeOrder.includes(type)).sort(),
  ]

  const setFilter = (value: 'all' | 'critical' | 'warning' | 'info' | 'ignored') => {
    if (activeFilter === undefined) {
      setInternalFilter(value)
    }
    onFilterChange?.(value)
  }

  const filteredDiffs = differences.filter((diff) => {
    const isIgnored = ignoredIds.has(diff.id)
    if (filter === 'ignored') return isIgnored
    if (isIgnored) return false
    if (typeFilter !== 'all' && String(diff.type || '').toLowerCase() !== typeFilter) return false
    if (filter === 'all') return true
    return diff.severity === filter || diff.type === filter
  })

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }

  const getSeverityIcon = (severity: string) => {
    switch (severity) {
      case 'critical':
        return <AlertCircle className="w-5 h-5 text-red-500" />
      case 'warning':
        return <AlertTriangle className="w-5 h-5 text-yellow-500" />
      default:
        return <Info className="w-5 h-5 text-blue-500" />
    }
  }

  const getSeverityColor = (severity: string) => {
    switch (severity) {
      case 'critical':
        return 'border-l-red-500 bg-red-50'
      case 'warning':
        return 'border-l-yellow-500 bg-yellow-50'
      default:
        return 'border-l-blue-500 bg-blue-50'
    }
  }

  const getTypeBadge = (type: string) => {
    const colors: Record<string, string> = {
      color: 'bg-blue-100 text-blue-800',
      typography: 'bg-pink-100 text-pink-800',
      spacing: 'bg-green-100 text-green-800',
      dimension: 'bg-yellow-100 text-yellow-800',
      layout: 'bg-indigo-100 text-indigo-800',
      missing_element: 'bg-rose-100 text-rose-800',
      extra_element: 'bg-orange-100 text-orange-800',
      visual: 'bg-purple-100 text-purple-800',
    }

    return (
      <span className={`px-2 py-1 rounded text-xs font-semibold uppercase ${colors[type] || 'bg-gray-100 text-gray-800'}`}>
        {type}
      </span>
    )
  }

  const formatTypeLabel = (type: string): string => {
    if (type === 'all') return 'All Types'
    return type.replace(/_/g, ' ')
  }

  const getTypeTagStyle = (type: string): string => {
    const styles: Record<string, string> = {
      all: 'bg-slate-100 text-slate-800',
      color: 'bg-blue-100 text-blue-800',
      dimension: 'bg-yellow-100 text-yellow-800',
      spacing: 'bg-green-100 text-green-800',
      typography: 'bg-pink-100 text-pink-800',
      layout: 'bg-indigo-100 text-indigo-800',
      missing_element: 'bg-rose-100 text-rose-800',
      extra_element: 'bg-orange-100 text-orange-800',
      visual: 'bg-violet-100 text-violet-800',
    }
    return styles[type] || 'bg-gray-100 text-gray-800'
  }

  const getTypeSelectedButtonStyle = (type: string): string => {
    const styles: Record<string, string> = {
      all: 'border-slate-300/80 bg-slate-100/80 text-slate-800',
      color: 'border-blue-300/80 bg-blue-100/80 text-blue-800',
      dimension: 'border-yellow-300/80 bg-yellow-100/80 text-yellow-800',
      spacing: 'border-green-300/80 bg-green-100/80 text-green-800',
      typography: 'border-pink-300/80 bg-pink-100/80 text-pink-800',
      layout: 'border-indigo-300/80 bg-indigo-100/80 text-indigo-800',
      missing_element: 'border-rose-300/80 bg-rose-100/80 text-rose-800',
      extra_element: 'border-orange-300/80 bg-orange-100/80 text-orange-800',
      visual: 'border-violet-300/80 bg-violet-100/80 text-violet-800',
    }
    return styles[type] || 'border-slate-300/80 bg-slate-100/80 text-slate-800'
  }

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-6">
        <h3 className="text-xl font-bold text-gray-900">
          Detected Differences ({activeDifferenceCount})
        </h3>

        {/* Filters */}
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
          <button
            onClick={() => setFilter('info')}
            className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
              filter === 'info'
                ? 'bg-blue-600 text-white'
                : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
            }`}
          >
            Info
          </button>
          {ignoredDifferenceCount > 0 && (
            <button
              onClick={() => setFilter('ignored')}
              className={`px-3 py-1 rounded text-sm font-medium transition-colors flex items-center gap-1.5 ${
                filter === 'ignored'
                  ? 'bg-gray-700 text-white'
                  : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
              }`}
            >
              <Ban className="w-3.5 h-3.5" />
              Ignored ({ignoredDifferenceCount})
            </button>
          )}
        </div>
      </div>

      <div className="mb-5 rounded-2xl border border-white/60 bg-gradient-to-r from-white/55 via-sky-50/35 to-fuchsia-50/35 backdrop-blur-xl shadow-[0_10px_30px_-16px_rgba(59,130,246,0.35)] px-3 py-3">
        <div className="flex flex-wrap gap-2.5">
          {[
            { key: 'all', count: severityScopedDiffs.length },
            ...typeTabs.map((type) => ({ key: type, count: typeCounts[type] || 0 })),
          ].map((item) => {
            const selected = typeFilter === item.key
            return (
              <button
                key={item.key}
                onClick={() => setTypeFilter(item.key)}
                className={`group relative inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-sm font-medium transition-all ${
                  selected
                    ? `${getTypeSelectedButtonStyle(item.key)} shadow-[inset_0_1px_0_rgba(255,255,255,0.55),0_8px_20px_-16px_rgba(15,23,42,0.35)]`
                    : 'border-white/70 bg-white/55 text-slate-700 shadow-[inset_0_1px_0_rgba(255,255,255,0.5)] hover:bg-white/75 hover:border-slate-200/70'
                }`}
              >
                <span className={`rounded px-1.5 py-0.5 text-xs font-semibold uppercase ${getTypeTagStyle(item.key)}`}>
                  {formatTypeLabel(item.key)} ({item.count})
                </span>
              </button>
            )
          })}
        </div>
      </div>

      {/* Differences List */}
      <div className="space-y-3">
        {filteredDiffs.map((diff) => {
          const isExpanded = expandedIds.has(diff.id)
          const isIgnored = ignoredIds.has(diff.id)
          const figColorDisplay = diff.type === 'color' ? formatColorValue(diff.figma_value) : null
          const webColorDisplay = diff.type === 'color' ? formatColorValue(diff.website_value) : null

          return (
            <div
              key={diff.id}
              className={`border-l-4 rounded-lg p-4 transition-all ${isIgnored ? 'border-l-gray-400 bg-gray-100' : getSeverityColor(diff.severity)}`}
            >
              {/* Header */}
              <div
                className="flex items-start justify-between cursor-pointer"
                onClick={() => toggleExpand(diff.id)}
              >
                <div className="flex items-start gap-3 flex-1">
                  {isIgnored ? <Ban className="w-5 h-5 text-gray-500" /> : getSeverityIcon(diff.severity)}
                  <div className="flex-1">
                    <div className="flex items-center gap-2 mb-1 flex-wrap">
                      {getTypeBadge(diff.type)}
                      {diff.element_name && (
                        <span className="text-sm font-semibold text-gray-800 bg-white px-2 py-1 rounded border border-gray-200">
                          📍 {diff.element_name}
                        </span>
                      )}
                      {diff.coordinates && (
                        <span className="text-xs text-gray-500 bg-gray-100 px-2 py-1 rounded">
                          Position: ({diff.coordinates.x}, {diff.coordinates.y})
                        </span>
                      )}
                    </div>
                    <p className="text-gray-900 font-medium">{diff.description}</p>
                    {diff.element_selector && (
                      <code className="text-xs text-gray-600 bg-white px-2 py-1 rounded mt-1 inline-block border border-gray-200">
                        {diff.element_selector}
                      </code>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {onToggleIgnore && (
                    <button
                      type="button"
                      onClick={(event) => {
                        event.stopPropagation()
                        onToggleIgnore(diff.id)
                      }}
                      className={`px-2 py-1 rounded text-xs font-medium border transition-colors ${
                        isIgnored
                          ? 'border-gray-400 text-gray-700 bg-white hover:bg-gray-50'
                          : 'border-amber-300 text-amber-700 bg-amber-50 hover:bg-amber-100'
                      }`}
                    >
                      {isIgnored ? (
                        <span className="inline-flex items-center gap-1"><RotateCcw className="w-3 h-3" />Unignore</span>
                      ) : (
                        <span className="inline-flex items-center gap-1"><Ban className="w-3 h-3" />Ignore</span>
                      )}
                    </button>
                  )}
                  {isExpanded ? (
                    <ChevronUp className="w-5 h-5 text-gray-500" />
                  ) : (
                    <ChevronDown className="w-5 h-5 text-gray-500" />
                  )}
                </div>
              </div>

              {/* Expanded Details */}
              {isExpanded && (
                <div className="mt-4 pl-8 space-y-3">
                  {/* Element Info */}
                  {(diff.element_name || diff.element_selector) && (
                    <div className="bg-white rounded-lg p-3 border border-gray-200">
                      <p className="text-xs font-semibold text-gray-600 mb-2 uppercase">
                        Element Details
                      </p>
                      {diff.element_name && (
                        <p className="text-sm text-gray-900 mb-1">
                          <span className="font-medium">Name:</span> {diff.element_name}
                        </p>
                      )}
                      {diff.element_selector && (
                        <p className="text-sm text-gray-900 mb-1">
                          <span className="font-medium">Selector:</span>{' '}
                          <code className="bg-gray-100 px-1 rounded">{diff.element_selector}</code>
                        </p>
                      )}
                      {diff.coordinates && (
                        <p className="text-sm text-gray-900">
                          <span className="font-medium">Location:</span> x={diff.coordinates.x}, y={diff.coordinates.y}
                        </p>
                      )}
                    </div>
                  )}

                  {diff.figma_value !== null && diff.website_value !== null && (
                    <div className="grid grid-cols-2 gap-4">
                      <div className="bg-white rounded-lg p-3 border border-gray-200">
                        <p className="text-xs font-semibold text-gray-600 mb-1 uppercase">
                          Figma Design
                        </p>
                        <p className="text-sm font-mono text-gray-900 whitespace-pre-line">
                          {diff.type === 'color' && figColorDisplay
                            ? figColorDisplay.lines.join('\n')
                            : (typeof diff.figma_value === 'object'
                              ? JSON.stringify(diff.figma_value)
                              : diff.figma_value)}
                        </p>
                        {diff.type === 'color' && figColorDisplay?.swatch && (
                          <div 
                            className="w-full h-6 mt-2 rounded border border-gray-300"
                            style={{ backgroundColor: figColorDisplay.swatch }}
                          />
                        )}
                      </div>
                      <div className="bg-white rounded-lg p-3 border border-gray-200">
                        <p className="text-xs font-semibold text-gray-600 mb-1 uppercase">
                          Website Implementation
                        </p>
                        <p className="text-sm font-mono text-gray-900 whitespace-pre-line">
                          {diff.type === 'color' && webColorDisplay
                            ? webColorDisplay.lines.join('\n')
                            : (typeof diff.website_value === 'object'
                              ? JSON.stringify(diff.website_value)
                              : diff.website_value || 'Not found')}
                        </p>
                        {diff.type === 'color' && webColorDisplay?.swatch && (
                          <div 
                            className="w-full h-6 mt-2 rounded border border-gray-300"
                            style={{ backgroundColor: webColorDisplay.swatch }}
                          />
                        )}
                      </div>
                    </div>
                  )}

                  {diff.delta && (
                    <div className="bg-white rounded-lg p-3 border border-orange-200 bg-orange-50">
                      <p className="text-xs font-semibold text-orange-700 mb-1 uppercase">
                        Difference
                      </p>
                      <p className="text-sm text-orange-900 font-medium">{diff.delta}</p>
                    </div>
                  )}

                  {(diff.figma_crop_image_url || diff.website_crop_image_url || diff.figma_marker_image_url || diff.website_marker_image_url || diff.evidence_provenance === 'unavailable') && (
                    <div className="bg-white rounded-lg p-3 border border-gray-200">
                      <div className="flex items-center justify-between mb-2 gap-2 flex-wrap">
                        <p className="text-xs font-semibold text-gray-600 uppercase">Visual Evidence</p>
                        {(() => {
                          const badge = evidenceBadge(diff)
                          if (!badge) return null
                          const title = diff.evidence_provenance === 'approximate' && registrationNote
                            ? `${badge.title}. ${registrationNote}`
                            : badge.title
                          return (
                            <span
                              className={`text-[11px] px-2 py-0.5 rounded-full border ${badge.className}`}
                              title={title}
                            >
                              {badge.label}
                            </span>
                          )
                        })()}
                      </div>
                      {diff.evidence_provenance === 'unavailable' ? (
                        <div className="rounded border border-dashed border-gray-200 px-3 py-4 text-xs text-gray-500">
                          We could not pinpoint this issue on the screenshots
                          {diff.evidence_skip_reason ? `: ${diff.evidence_skip_reason}` : '.'}
                          {' '}The difference itself is still valid — only its location is unknown.
                        </div>
                      ) : (
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                          <div>
                            <p className="text-xs text-gray-500 mb-1">Figma (marked)</p>
                            {diff.figma_crop_image_url || diff.figma_marker_image_url ? (
                              <a href={diff.figma_marker_image_url || diff.figma_crop_image_url} target="_blank" rel="noreferrer">
                                <img
                                  src={diff.figma_crop_image_url || diff.figma_marker_image_url}
                                  alt="Figma issue preview"
                                  className="w-full max-h-52 object-contain rounded border border-gray-200 bg-gray-50"
                                />
                              </a>
                            ) : (
                              <div className="h-28 rounded border border-dashed border-gray-200 flex items-center justify-center text-xs text-gray-400">Not available</div>
                            )}
                          </div>
                          <div>
                            <p className="text-xs text-gray-500 mb-1">{targetLabel} (marked)</p>
                            {diff.website_crop_image_url || diff.website_marker_image_url ? (
                              <a href={diff.website_marker_image_url || diff.website_crop_image_url} target="_blank" rel="noreferrer">
                                <img
                                  src={diff.website_crop_image_url || diff.website_marker_image_url}
                                  alt="Website issue preview"
                                  className="w-full max-h-52 object-contain rounded border border-gray-200 bg-gray-50"
                                />
                              </a>
                            ) : (
                              <div className="h-28 rounded border border-dashed border-gray-200 flex items-center justify-center text-xs text-gray-400">Not available</div>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          )
        })}

        {filteredDiffs.length === 0 && (
          <div className="text-center py-12 text-gray-500">
            <Info className="w-12 h-12 mx-auto mb-3 opacity-50" />
            <p>No differences found in this category</p>
          </div>
        )}
      </div>
    </div>
  )
}
