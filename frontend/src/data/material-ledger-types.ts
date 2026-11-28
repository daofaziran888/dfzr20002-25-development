/** 物料台账类型：与后端 /api/material-ledger 返回结构一致。 */

export interface MaterialBalance {
  ok: boolean
  reason?: string
  物料ID: number
  物料名称: string
  规格型号: string
  所属展位: string
  配额数量: number
  已领用数量: number
  暂借数量: number
  报损数量: number
  可领余量: number
  可领: number
  暂借: number
  报损: number
}

export interface BorrowReceipt {
  id: number
  回执编号: string
  归还数量: number
  报损数量: number
  清点人: string
  提交时刻: string
}

export interface BorrowSettlement {
  ok: boolean
  reason?: string
  借用ID: number
  借用单号: string
  物料名称: string
  规格型号: string
  借出展位: string
  借入展位: string
  移交人: string
  接收人: string
  数量: number
  结清数量: number
  归还数量: number
  报损数量: number
  未结清数量: number
  结清: boolean
  状态: string
  回执: BorrowReceipt[]
}

export interface BorrowRow {
  id: number
  status: string
  借用单号: string
  物料名称: string
  规格型号: string
  借出展位: string
  借入展位: string
  数量: number
  移交人: string
  接收人: string
  结清数量: number
  未结清数量: number
  结清: boolean
  状态: string
}

export interface BoothLedger {
  ok: boolean
  展位编号: string
  columns: string[]
  totals: { 可领: number; 暂借: number; 报损: number; 配额: number }
  items: MaterialBalance[]
  借入: BorrowRow[]
  借出: BorrowRow[]
}

export interface RequestEligibility {
  ok: boolean
  eligible: boolean
  申请ID: number
  申请单号: string
  物料名称: string
  规格型号: string
  供料展位: string
  领用展位: string
  施工班组: string
  申请数量: number
  配额数量: number
  可领余量: number
  其他待批占用: number
  可分配余量: number
  暂借数量: number
  报损数量: number
  reason: string
}

export interface RequestRow extends RequestEligibility {
  id: number
  status: string
  领用资格: string
  资格说明: string
}

export interface NodeMaterialRow {
  节点ID: number
  节点名称: string
  状态: string
  展位编号: string
  用料名称: string
  用料规格: string
  用料数量: number
  可领: number | null
  暂借: number | null
  报损: number | null
  可推进: boolean
  门禁说明: string
}

export interface ReceiptResult {
  ok: boolean
  duplicate?: boolean
  posted?: boolean
  message?: string
  reason?: string
  settlement?: BorrowSettlement
}
