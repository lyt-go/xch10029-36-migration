<template>
  <section class="page amount-ledger" data-testid="amount-ledger">
    <header class="page-head">
      <div>
        <h2>金额账换版（AM-735）</h2>
        <p class="page-desc">
          工程资金金额存量保存原币种、原 CSV 金额文本与可核验金额；工程治理凭「工程金额换版对照单」确认实际可用金额，
          待核项与重复同款不能成为本次核销依据。
        </p>
      </div>
      <div class="page-actions">
        <article class="version-card" data-testid="version-card">
          <span class="stat-label">当前金额账版本</span>
          <strong :class="['version-badge', isAm735 ? 'am735' : 'legacy']" data-testid="version-badge">
            {{ isAm735 ? '换版后金额账 AM-735' : '旧金额账（原查询）' }}
          </strong>
          <span v-if="version.updated_at" class="version-meta">更新于 {{ version.updated_at }}</span>
        </article>
        <button
          class="btn primary"
          data-testid="switch-am735"
          type="button"
          :disabled="isAm735 || busy"
          @click="changeVersion('am735')"
        >
          切换 AM-735
        </button>
        <button
          class="btn"
          data-testid="rollback-legacy"
          type="button"
          :disabled="!hasSwitched || busy"
          @click="changeVersion('legacy')"
        >
          回切旧金额账
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="ledger-error">{{ errorMessage }}</p>

    <!-- 工程金额换版对照单 -->
    <h3 class="section-title">工程金额换版对照单</h3>
    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">对照工程</span>
        <strong class="stat-value">{{ sheets.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待核金额合计</span>
        <strong class="stat-value warn">{{ formatMoney(totalPending) }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">重复同款合计</span>
        <strong class="stat-value warn">{{ formatMoney(totalDuplicate) }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">实际可用金额合计</span>
        <strong class="stat-value ok">{{ formatMoney(totalUsable) }}</strong>
      </article>
    </div>

    <div v-for="sheet in sheets" :key="sheet.id" class="sheet-card" :data-testid="`sheet-${sheet.id}`">
      <header class="sheet-head">
        <div>
          <strong>{{ sheet.工程名称 }}</strong>
          <span class="sheet-ref">{{ sheet.关联工程 }} · {{ sheet.换版批次 }} · 状态：{{ sheet.status }}</span>
        </div>
        <div class="sheet-amounts">
          <span>旧账已办：<b>{{ sheet.旧账金额文本 }}</b>（{{ formatMoney(sheet.旧账已办金额) }}）</span>
          <span class="warn">待核：{{ formatMoney(sheet.待核金额) }}</span>
          <span class="warn">重复同款：{{ formatMoney(sheet.重复同款金额) }}</span>
          <span class="ok">实际可用：<b data-testid="usable-amount">{{ formatMoney(sheet.实际可用金额) }}</b></span>
        </div>
      </header>
      <p class="sheet-note">
        历史补记日期：{{ sheet.历史补记日期 || '—' }} ｜ 核销依据凭证：
        <template v-if="sheet.核销依据凭证号.length">
          <span v-for="voucher in sheet.核销依据凭证号" :key="voucher" class="voucher-tag">{{ voucher }}</span>
        </template>
        <template v-else>—</template>
      </p>

      <div class="table-scroll">
        <table class="data-table receipt-table">
          <thead>
            <tr>
              <th>银行批次</th>
              <th>银行凭证号</th>
              <th>原订单号</th>
              <th>原金额文本（到账详情显示原值）</th>
              <th>币种</th>
              <th>可核验金额</th>
              <th>银行入账日期</th>
              <th>归属账期</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="receipt in sheet.到账明细"
              :key="receipt.银行批次号"
              :data-testid="`receipt-${receipt.银行批次号}`"
              :data-status="receipt.状态"
              :class="{ dup: receipt.重复标记, pending: receipt.状态 === '待核' }"
            >
              <td>{{ receipt.银行批次号 }}</td>
              <td>{{ receipt.银行凭证号 }}</td>
              <td>{{ receipt.原订单号 }}</td>
              <td class="raw-text">{{ receipt.原金额文本 }}</td>
              <td>{{ receipt.币种 }}</td>
              <td>{{ formatMoney(receipt.金额数值) }}</td>
              <td>{{ receipt.银行入账日期 }}</td>
              <td>{{ receipt.归属账期 }}</td>
              <td>
                <span :class="['status-pill', statusClass(receipt.状态)]">{{ receipt.状态 }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 工程结算列表：关联同一银行来款 -->
    <h3 class="section-title">工程结算列表（关联同一银行来款）</h3>
    <div class="table-scroll">
      <table class="data-table" data-testid="settlement-table">
        <thead>
          <tr>
            <th>关联工程</th>
            <th>隐患点</th>
            <th>工程状态</th>
            <th>旧账到账金额</th>
            <th>实际可用金额</th>
            <th>待核金额</th>
            <th>重复同款</th>
            <th>关联银行来款</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in settlements" :key="item.关联工程" :data-testid="`settle-${item.关联工程}`">
            <td>{{ item.关联工程 }}</td>
            <td>{{ item.关联隐患点 }}</td>
            <td>{{ item.工程状态 }}</td>
            <td>{{ formatMoney(item.旧账到账金额) }}</td>
            <td class="ok"><b>{{ formatMoney(item.实际可用金额) }}</b></td>
            <td class="warn">{{ formatMoney(item.待核金额) }}</td>
            <td class="warn">{{ formatMoney(item.重复同款金额) }}</td>
            <td>
              <span v-for="r in item.银行来款" :key="r.银行批次号" class="receipt-chip" :data-status="r.状态">
                {{ r.银行批次号 }}（{{ r.原金额文本 }}）
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  loadComparisonSheet,
  loadLedgerVersion,
  loadSettlements,
  saveLedgerVersion,
  type ComparisonSheet,
  type LedgerVersion,
  type Settlement,
} from '@/api/backend-service'

const version = ref<LedgerVersion>({ version: 'legacy', switch_no: 'AM-735' })
const sheets = ref<ComparisonSheet[]>([])
const settlements = ref<Settlement[]>([])
const errorMessage = ref('')
const busy = ref(false)
// 是否曾切换到换版后金额账：决定回切按钮是否可用，回切后仍保留为 true。
const hasSwitched = ref(false)

const isAm735 = computed(() => version.value.version === 'am735')
const totalPending = computed(() => sheets.value.reduce((sum, s) => sum + Number(s.待核金额 || 0), 0))
const totalDuplicate = computed(() => sheets.value.reduce((sum, s) => sum + Number(s.重复同款金额 || 0), 0))
const totalUsable = computed(() => sheets.value.reduce((sum, s) => sum + Number(s.实际可用金额 || 0), 0))

function formatMoney(value: number | string | undefined): string {
  const num = Number(value ?? 0)
  if (!Number.isFinite(num)) return String(value ?? '—')
  return num.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function statusClass(status: string): string {
  if (status === '已确认') return 'ok'
  if (status === '重复同款') return 'dup'
  return 'pending'
}

async function reload() {
  errorMessage.value = ''
  try {
    const [sheetPayload, settlementPayload, versionPayload] = await Promise.all([
      loadComparisonSheet(),
      loadSettlements(),
      loadLedgerVersion(),
    ])
    sheets.value = sheetPayload.items
    settlements.value = settlementPayload.items
    version.value = versionPayload
    if (versionPayload.version === 'am735') hasSwitched.value = true
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '金额换版数据读取失败'
  }
}

async function changeVersion(target: 'legacy' | 'am735') {
  if (busy.value) return
  const operator = window.prompt(target === 'am735' ? '请输入切换操作人' : '请输入回切操作人', '马指挥')
  if (operator === null) return
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await saveLedgerVersion(target, operator || '经办人')
    if (!result.ok) throw new Error(result.message)
    if (target === 'am735') hasSwitched.value = true
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '版本切换失败'
  } finally {
    busy.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.amount-ledger .page-actions {
  align-items: flex-start;
  gap: 12px;
}
.version-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 16px;
  border: 1px solid var(--border-color, #d9dee7);
  border-radius: 10px;
  background: #fff;
}
.version-badge {
  font-size: 16px;
}
.version-badge.am735 {
  color: #b45309;
}
.version-badge.legacy {
  color: #1d4ed8;
}
.version-meta {
  font-size: 12px;
  color: #6b7280;
}
.section-title {
  margin: 24px 0 12px;
  font-size: 17px;
}
.sheet-card {
  border: 1px solid var(--border-color, #d9dee7);
  border-radius: 12px;
  padding: 16px;
  margin-bottom: 18px;
  background: #fff;
}
.sheet-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.sheet-ref {
  margin-left: 10px;
  color: #6b7280;
  font-size: 13px;
}
.sheet-amounts {
  display: flex;
  gap: 18px;
  flex-wrap: wrap;
  font-size: 14px;
}
.sheet-note {
  color: #374151;
  font-size: 13px;
}
.voucher-tag {
  display: inline-block;
  margin-left: 6px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #ecfdf5;
  color: #047857;
  font-size: 12px;
}
.raw-text {
  font-variant-numeric: tabular-nums;
}
.status-pill {
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
}
.status-pill.ok {
  background: #ecfdf5;
  color: #047857;
}
.status-pill.pending {
  background: #fffbeb;
  color: #b45309;
}
.status-pill.dup {
  background: #fef2f2;
  color: #b91c1c;
}
.receipt-table tr.dup {
  background: #fef9f9;
}
.receipt-table tr.pending {
  background: #fffdf5;
}
.receipt-chip {
  display: inline-block;
  margin: 2px 6px 2px 0;
  padding: 2px 8px;
  border-radius: 8px;
  background: #f3f4f6;
  font-size: 12px;
}
.receipt-chip[data-status='已确认'] {
  background: #ecfdf5;
  color: #047857;
}
.receipt-chip[data-status='待核'] {
  background: #fffbeb;
  color: #b45309;
}
.receipt-chip[data-status='重复同款'] {
  background: #fef2f2;
  color: #b91c1c;
}
.warn {
  color: #b45309;
}
.ok {
  color: #047857;
}
</style>
