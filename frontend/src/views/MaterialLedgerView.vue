<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h2>搭建用料余量</h2>
        <p class="page-desc">
          物料登记配额只是上限；现场按「可领 / 暂借 / 报损」三栏核算，借用结清与开工用料都入台账。
        </p>
      </div>
      <div class="page-actions">
        <label class="inline-field">
          <span>展位编号</span>
          <input v-model="boothNo" data-testid="ledger-booth" placeholder="BOOT-A01" />
        </label>
        <button class="btn primary" data-testid="ledger-refresh" type="button" @click="refresh">
          刷新台账
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="ledger-error">{{ errorMessage }}</p>
    <p v-if="noticeMessage" class="notice-text" data-testid="ledger-notice">{{ noticeMessage }}</p>

    <!-- 三栏余量 -->
    <div class="stat-row" data-testid="ledger-totals">
      <article class="stat-card column-available">
        <span class="stat-label">可领</span>
        <strong class="stat-value" data-testid="total-available">{{ ledger?.totals?.可领 ?? 0 }}</strong>
      </article>
      <article class="stat-card column-borrowed">
        <span class="stat-label">暂借</span>
        <strong class="stat-value" data-testid="total-borrowed">{{ ledger?.totals?.暂借 ?? 0 }}</strong>
      </article>
      <article class="stat-card column-damaged">
        <span class="stat-label">报损</span>
        <strong class="stat-value" data-testid="total-damaged">{{ ledger?.totals?.报损 ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">登记配额</span>
        <strong class="stat-value">{{ ledger?.totals?.配额 ?? 0 }}</strong>
      </article>
    </div>

    <table class="data-table" data-testid="ledger-table">
      <thead>
        <tr>
          <th>物料名称</th><th>规格型号</th><th>登记配额</th><th>已领用</th>
          <th>可领</th><th>暂借</th><th>报损</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in ledger?.items ?? []" :key="item.物料ID">
          <td>{{ item.物料名称 }}</td>
          <td>{{ item.规格型号 }}</td>
          <td>{{ item.配额数量 }}</td>
          <td>{{ item.已领用数量 }}</td>
          <td>
            <span :class="item.可领 > 0 ? 'pill pill-available' : 'pill pill-empty'">{{ item.可领 }}</span>
          </td>
          <td><span class="pill pill-borrowed">{{ item.暂借 }}</span></td>
          <td><span class="pill pill-damaged">{{ item.报损 }}</span></td>
        </tr>
        <tr v-if="!ledger?.items?.length">
          <td colspan="7" class="empty-state">该展位暂无可核算的搭建物料</td>
        </tr>
      </tbody>
    </table>

    <!-- 施工节点门禁 -->
    <section class="panel" data-testid="ledger-nodes">
      <h4>施工节点：只有收到有效领用才能推进</h4>
      <table class="data-table">
        <thead>
          <tr><th>节点</th><th>状态</th><th>用料</th><th>可领</th><th>暂借</th><th>报损</th><th>领用门禁</th></tr>
        </thead>
        <tbody>
          <tr v-for="node in nodes" :key="node.节点ID" :data-testid="`node-${node.节点ID}`">
            <td>{{ node.节点名称 }}</td>
            <td>{{ node.状态 }}</td>
            <td>
              <template v-if="node.用料名称">{{ node.用料名称 }} {{ node.用料数量 }} 根</template>
              <span v-else class="muted">—</span>
            </td>
            <td>{{ node.可领 ?? '—' }}</td>
            <td>{{ node.暂借 ?? '—' }}</td>
            <td>{{ node.报损 ?? '—' }}</td>
            <td>
              <span :class="node.可推进 ? 'text-success' : 'text-danger'">
                {{ node.可推进 ? '可推进' : '未收到有效领用' }}
              </span>
              <span v-if="!node.可推进" class="muted">（{{ node.门禁说明 }}）</span>
            </td>
          </tr>
          <tr v-if="!nodes.length">
            <td colspan="7" class="empty-state">该展位暂无进度节点</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 领用申请资格 -->
    <section class="panel" data-testid="ledger-requests">
      <h4>领用资格：可领余量扣除同规格其他待批申请</h4>
      <table class="data-table">
        <thead>
          <tr>
            <th>申请单号</th><th>物料</th><th>供料/领用展位</th><th>班组</th>
            <th>申请</th><th>可领余量</th><th>其他待批占用</th><th>资格</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="request in requests" :key="request.id" :data-testid="`request-${request.id}`">
            <td>{{ request.申请单号 }}</td>
            <td>{{ request.物料名称 }} {{ request.规格型号 }}</td>
            <td>{{ request.供料展位 }} → {{ request.领用展位 }}</td>
            <td>{{ request.施工班组 }}</td>
            <td>{{ request.申请数量 }}</td>
            <td>{{ request.可领余量 }}</td>
            <td>{{ request.其他待批占用 }}</td>
            <td>
              <span :class="request.eligible ? 'text-success' : 'text-danger'">
                {{ request.eligible ? '具备' : '不具备' }}
              </span>
              <div class="muted small">{{ request.reason }}</div>
            </td>
            <td>
              <button
                class="link"
                type="button"
                :disabled="!request.eligible"
                :data-testid="`issue-${request.id}`"
                @click="issue(request.id)"
              >
                办理开工用料
              </button>
            </td>
          </tr>
          <tr v-if="!requests.length">
            <td colspan="9" class="empty-state">暂无领用申请</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 借用与清点 -->
    <section class="panel" data-testid="ledger-borrows">
      <h4>跨展位借用与清点回执</h4>
      <table class="data-table">
        <thead>
          <tr>
            <th>借用单号</th><th>物料</th><th>借出→借入</th><th>移交人</th><th>接收人</th>
            <th>数量</th><th>已结清</th><th>未结清</th><th>状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="borrow in borrows" :key="borrow.id" :data-testid="`borrow-${borrow.id}`">
            <td>{{ borrow.借用单号 }}</td>
            <td>{{ borrow.物料名称 }} {{ borrow.规格型号 }}</td>
            <td>{{ borrow.借出展位 }} → {{ borrow.借入展位 }}</td>
            <td>{{ borrow.移交人 }}</td>
            <td>{{ borrow.接收人 }}</td>
            <td>{{ borrow.数量 }}</td>
            <td>{{ borrow.结清数量 }}</td>
            <td>{{ borrow.未结清数量 }}</td>
            <td>{{ borrow.状态 }}</td>
          </tr>
          <tr v-if="!borrows.length">
            <td colspan="9" class="empty-state">暂无借用单</td>
          </tr>
        </tbody>
      </table>

      <form class="receipt-form" @submit.prevent="submitCountReceipt">
        <label class="filter-item">
          <span>借用单</span>
          <select v-model.number="receiptForm.borrowId" data-testid="receipt-borrow">
            <option v-for="borrow in borrows" :key="borrow.id" :value="borrow.id">
              {{ borrow.借用单号 }}（未结清 {{ borrow.未结清数量 }}）
            </option>
          </select>
        </label>
        <label class="filter-item">
          <span>回执编号</span>
          <input v-model="receiptForm.receiptNo" data-testid="receipt-no" placeholder="CNTR-0001" />
        </label>
        <label class="filter-item">
          <span>归还数量</span>
          <input v-model.number="receiptForm.returned" type="number" min="0" data-testid="receipt-returned" />
        </label>
        <label class="filter-item">
          <span>报损数量</span>
          <input v-model.number="receiptForm.damaged" type="number" min="0" data-testid="receipt-damaged" />
        </label>
        <label class="filter-item">
          <span>清点人</span>
          <input v-model="receiptForm.inspector" data-testid="receipt-inspector" />
        </label>
        <button class="btn primary" data-testid="receipt-submit" type="submit" :disabled="submitting">
          {{ submitting ? '入账中…' : '提交清点回执' }}
        </button>
      </form>

      <div v-if="lastSettlement" class="settlement" data-testid="settlement-result">
        <strong>借用结清数：</strong>
        {{ lastSettlement.借用单号 }} 归还 {{ lastSettlement.归还数量 }} 根、报损 {{ lastSettlement.报损数量 }} 根，
        已结清 {{ lastSettlement.结清数量 }}/{{ lastSettlement.数量 }} 根，
        未结清 {{ lastSettlement.未结清数量 }} 根（{{ lastSettlement.状态 }}）。
        <span v-if="duplicateNotice" class="text-danger">{{ duplicateNotice }}</span>
      </div>

      <button class="btn ghost" type="button" data-testid="verify-ledger" @click="verify">
        核对库存台账与施工节点
      </button>
      <div v-if="verifyResult" class="settlement" data-testid="verify-result">
        <strong>核对结果：</strong>
        台账可领 {{ verifyTotals?.可领 }}、暂借 {{ verifyTotals?.暂借 }}、报损 {{ verifyTotals?.报损 }}；
        施工节点可推进 {{ verifyProgressable }} 个。
      </div>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import {
  fetchBoothLedger,
  fetchBorrows,
  fetchNodeMaterials,
  fetchRequests,
  issueRequest,
  submitReceipt,
  verifyLedgerAndNodes,
} from '@/api/material-ledger-client'
import type {
  BorrowRow,
  BorrowSettlement,
  BoothLedger,
  NodeMaterialRow,
  RequestRow,
} from '@/data/material-ledger-types'

const boothNo = ref('BOOT-A01')
const ledger = ref<BoothLedger | null>(null)
const nodes = ref<NodeMaterialRow[]>([])
const requests = ref<RequestRow[]>([])
const borrows = ref<BorrowRow[]>([])
const errorMessage = ref('')
const noticeMessage = ref('')
const submitting = ref(false)
const lastSettlement = ref<BorrowSettlement | null>(null)
const duplicateNotice = ref('')
const verifyResult = ref<Record<string, unknown> | null>(null)

const receiptForm = reactive({
  borrowId: 0,
  receiptNo: '',
  returned: 0,
  damaged: 0,
  inspector: '',
})

const verifyTotals = computed(() => {
  const ledgerPart = verifyResult.value?.ledger as { totals?: Record<string, number> } | undefined
  return ledgerPart?.totals ?? {}
})
const verifyProgressable = computed(() => {
  const nodePart = verifyResult.value?.node as { 可推进数量?: number; 可推进?: boolean } | undefined
  if (nodePart?.可推进数量 !== undefined) return nodePart.可推进数量
  return nodePart?.可推进 ? 1 : 0
})

async function refresh() {
  errorMessage.value = ''
  try {
    const [ledgerPayload, nodePayload, requestPayload, borrowPayload] = await Promise.all([
      fetchBoothLedger(boothNo.value),
      fetchNodeMaterials(boothNo.value),
      fetchRequests(),
      fetchBorrows(),
    ])
    ledger.value = ledgerPayload
    nodes.value = nodePayload.items
    requests.value = requestPayload.items
    borrows.value = borrowPayload.items
    if (!receiptForm.borrowId && borrows.value.length) {
      receiptForm.borrowId = borrows.value[0].id
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '台账读取失败'
  }
}

async function issue(requestId: number) {
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const result = await issueRequest(requestId)
    noticeMessage.value = result.message
    await refresh()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办理开工用料失败'
  }
}

async function submitCountReceipt() {
  if (!receiptForm.borrowId) {
    errorMessage.value = '请选择借用单'
    return
  }
  submitting.value = true
  errorMessage.value = ''
  noticeMessage.value = ''
  duplicateNotice.value = ''
  try {
    const result = await submitReceipt(receiptForm.borrowId, {
      回执编号: receiptForm.receiptNo.trim(),
      归还数量: Number(receiptForm.returned) || 0,
      报损数量: Number(receiptForm.damaged) || 0,
      清点人: receiptForm.inspector.trim(),
    })
    lastSettlement.value = result.settlement ?? null
    if (result.duplicate) {
      duplicateNotice.value = '该回执已入账，本次为重复提交，库存台账未再变动。'
    } else {
      noticeMessage.value = result.message ?? '清点回执已入账'
    }
    await refresh()
    await verify()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '清点回执提交失败'
  } finally {
    submitting.value = false
  }
}

async function verify() {
  try {
    verifyResult.value = await verifyLedgerAndNodes(boothNo.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核对失败'
  }
}

onMounted(refresh)
</script>

<style scoped>
.inline-field { display: flex; gap: 6px; align-items: center; font-size: 12px; color: var(--muted); }
.inline-field input { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; }
.panel { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 12px; margin-top: 16px; }
.panel h4 { margin: 0 0 10px; }
.pill { padding: 2px 8px; border-radius: 10px; font-size: 12px; }
.pill-available { background: #ecfdf3; color: #15803d; }
.pill-empty { background: #fef2f2; color: #b91c1c; }
.pill-borrowed { background: #fff7e6; color: #b45309; }
.pill-damaged { background: #fef2f2; color: #b91c1c; }
.column-available .stat-value { color: #15803d; }
.column-borrowed .stat-value { color: #b45309; }
.column-damaged .stat-value { color: #b91c1c; }
.receipt-form { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin-top: 12px; }
.receipt-form input, .receipt-form select { padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; }
.settlement { margin-top: 10px; padding: 10px; background: #f8fafc; border-radius: 6px; font-size: 13px; }
.notice-text { color: #15803d; }
.muted { color: var(--muted); }
.small { font-size: 11px; margin-top: 2px; }
.text-success { color: #15803d; }
.text-danger { color: #b91c1c; }
</style>
