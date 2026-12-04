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
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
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

// ── 金额账换版（AM-735）专用接口 ──────────────────────────────────────

export type LedgerVersion = {
  version: 'legacy' | 'am735'
  switch_no: string
  updated_at?: string
  operator?: string
  remark?: string
}

export type ReceiptDetail = {
  银行批次号: string
  银行凭证号: string
  原订单号: string
  原金额文本: string
  金额数值: number
  币种: string
  状态: string
  银行入账日期: string
  归属账期: string
  重复标记: boolean
}

export type ComparisonSheet = {
  id: number
  status: string
  换版批次: string
  关联工程: string
  工程名称: string
  旧账已办金额: number
  旧账金额文本: string
  待核金额: number
  重复同款金额: number
  实际可用金额: number
  历史补记日期: string
  原凭证号: string
  操作人: string
  备注说明: string
  到账明细: ReceiptDetail[]
  核销依据凭证号: string[]
}

export type Settlement = {
  关联工程: string
  工程名称: string
  关联隐患点: string
  工程状态: string
  旧账投资金额: number
  旧账到账金额: number
  实际可用金额: number
  待核金额: number
  重复同款金额: number
  银行来款: ReceiptDetail[]
}

async function ledgerRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(`/api/amount-ledger${path}`, init)
  if (!response.ok) throw new Error('金额换版接口读取失败')
  return await response.json()
}

export async function loadLedgerVersion(): Promise<LedgerVersion> {
  return ledgerRequest<LedgerVersion>('/version')
}

export async function saveLedgerVersion(
  version: 'legacy' | 'am735',
  operator: string,
): Promise<{ ok: boolean; message: string; version: LedgerVersion }> {
  const response = await request('/api/amount-ledger/version', {
    method: 'POST',
    body: JSON.stringify({ version, operator, updated_at: new Date().toISOString().slice(0, 16).replace('T', ' ') }),
  })
  return await response.json()
}

export async function loadComparisonSheet(project?: string): Promise<{
  total: number
  version: LedgerVersion
  items: ComparisonSheet[]
}> {
  const query = project ? `?project=${encodeURIComponent(project)}` : ''
  return ledgerRequest(`/sheet${query}`)
}

export async function loadSettlements(): Promise<{
  total: number
  version: LedgerVersion
  items: Settlement[]
}> {
  return ledgerRequest('/settlements')
}

export async function loadReceiptDetail(id: number): Promise<{ ok: boolean; item: EntryRow }> {
  return ledgerRequest(`/receipts/${id}`)
}
