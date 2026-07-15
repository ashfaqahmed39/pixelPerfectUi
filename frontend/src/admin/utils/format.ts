export const formatDate = (dateValue?: string): string => {
  if (!dateValue) return 'N/A'
  const date = new Date(dateValue)
  if (Number.isNaN(date.getTime())) return 'N/A'
  return date.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

export const getRemainingComparisons = (limit: number, used: number): number => {
  return Math.max(limit - used, 0)
}
