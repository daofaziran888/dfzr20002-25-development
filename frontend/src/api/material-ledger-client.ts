/** 物料台账 API：三栏余量、借用结清、领用资格、施工节点门禁。 */
import { request } from './client'
import type {
  BorrowRow,
  BorrowSettlement,
  BoothLedger,
  MaterialBalance,
  NodeMaterialRow,
  ReceiptResult,
  RequestEligibility,
  RequestRow,
} from '@/data/material-ledger-types'

const BASE = '/api/material-ledger'

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) {
    let detail = ''
    try {
      const payload = await response.json()
      detail = typeof payload?.detail === 'string' ? payload.detail : ''
    } catch {
      detail = ''
    }
    throw new Error(detail || `接口返回 ${response.status}，台账数据未更新`)
  }
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  if (!response.ok) {
    let detail = ''
    try {
      const payload = await response.json()
      detail = typeof payload?.detail === 'string' ? payload.detail : ''
    } catch {
      detail = ''
    }
    throw new Error(detail || `接口返回 ${response.status}，操作未生效`)
  }
  return (await response.json()) as T
}

export async function fetchBoothLedger(boothNo: string): Promise<BoothLedger> {
  return getJson<BoothLedger>(`${BASE}/booth/${encodeURIComponent(boothNo)}`)
}

export async function fetchBalances(boothNo?: string): Promise<{ items: MaterialBalance[]; totals: Record<string, number> }> {
  const query = boothNo ? `?booth_no=${encodeURIComponent(boothNo)}` : ''
  return getJson(`${BASE}/balances${query}`)
}

export async function fetchBorrows(): Promise<{ items: BorrowRow[]; total: number }> {
  return getJson(`${BASE}/borrows`)
}

export async function fetchBorrowSettlement(borrowId: number): Promise<BorrowSettlement> {
  return getJson<BorrowSettlement>(`${BASE}/borrows/${borrowId}/settlement`)
}

export async function submitReceipt(
  borrowId: number,
  payload: { 回执编号: string; 归还数量: number; 报损数量: number; 清点人: string; 备注说明?: string },
): Promise<ReceiptResult> {
  return postJson<ReceiptResult>(`${BASE}/borrows/${borrowId}/receipts`, payload)
}

export async function fetchRequests(): Promise<{ items: RequestRow[]; total: number }> {
  return getJson(`${BASE}/requests`)
}

export async function fetchEligibility(requestId: number): Promise<RequestEligibility> {
  return getJson<RequestEligibility>(`${BASE}/requests/${requestId}/eligibility`)
}

export async function issueRequest(requestId: number): Promise<{ ok: boolean; message: string }> {
  const response = await request(`${BASE}/requests/${requestId}/issue`, { method: 'POST' })
  const payload = await response.json()
  if (!response.ok) throw new Error(payload?.detail ?? payload?.message ?? '办理开工用料失败')
  return payload
}

export async function fetchNodeMaterials(boothNo: string): Promise<{ items: NodeMaterialRow[] }> {
  return getJson(`${BASE}/nodes?booth_no=${encodeURIComponent(boothNo)}`)
}

export async function verifyLedgerAndNodes(boothNo: string, nodeId?: number): Promise<Record<string, unknown>> {
  const query = nodeId ? `?node_id=${nodeId}` : ''
  return getJson(`${BASE}/verify/${encodeURIComponent(boothNo)}${query}`)
}
