import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, unknown> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

export type TranscriptHit = EntryRow & {
  审校状态: string
  可引用: boolean
  是否已确认: boolean
  _relevance: number
}

export type TranscriptDetail = {
  id: number
  古籍编号: string
  对照版本: string
  原文段落: string
  释读结果: string
  审校状态: string
  可引用: boolean
  是否已确认: boolean
  释读人?: string
  审校人?: string
  备注?: string
}

export type ReviewSlip = {
  id: number
  status: string
  审校编号: string
  申请编号: string
  释读稿ID: number
  古籍编号: string
  对照版本: string
  校勘结论: string
  实际确认校勘结论?: string | null
  状态: string
  受理状态: string
  记录类别: string
  办理资格: string
  接续责任: string
  冲突状态: string
  冲突说明: string
  新稿释读稿ID: number | null
  审校引用单: Record<string, unknown> | null
  确认引用单: Record<string, unknown> | null
  确认时间: string
}

/** 释读记录检索：关键词模糊匹配，可按古籍/对照版本/原文段落定位。 */
export async function searchTranscripts(
  params: Record<string, string | number | boolean>,
): Promise<TranscriptHit[]> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && String(value) !== '') query.set(key, String(value))
  }
  const response = await request(`/api/cross/search/transcript?${query}`)
  if (!response.ok) throw new Error('释读记录检索失败')
  return await response.json()
}

/** 释读稿详情：带审校分类与可引用判断。 */
export async function loadTranscriptDetail(id: number): Promise<TranscriptDetail> {
  const response = await request(`/api/cross/transcript/${id}`)
  if (!response.ok) throw new Error('释读稿详情读取失败')
  return await response.json()
}

/** 按原审校编号/申请编号/释读稿查回审校引用单。 */
export async function listReviewSlips(
  params: Record<string, string | number | boolean>,
): Promise<ReviewSlip[]> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && String(value) !== '') query.set(key, String(value))
  }
  const response = await request(`/api/cross/review-slips?${query}`)
  if (!response.ok) throw new Error('审校引用单读取失败')
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
