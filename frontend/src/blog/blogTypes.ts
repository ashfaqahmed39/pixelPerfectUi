export interface BlogSection {
  id: string
  title: string
  paragraphs?: string[]
  bullets?: string[]
  callout?: {
    title: string
    text: string
    illustrative?: boolean
  }
}

export interface BlogArticle {
  slug: string
  title: string
  description: string
  summary: string
  category: string
  keywords: string[]
  publishedAt: string
  modifiedAt: string
  readingMinutes: number
  featured?: boolean
  sections: BlogSection[]
  relatedSlugs: string[]
}
