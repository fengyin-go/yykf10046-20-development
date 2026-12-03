<template>
  <div class="modal-backdrop" data-testid="voucher-panel" @click.self="emit('close')">
    <div class="modal voucher-modal" role="dialog" aria-modal="true" aria-label="预测采样凭单">
      <div class="panel-head">
        <div>
          <h3 style="margin: 0">预测采样凭单</h3>
          <p class="page-desc" style="margin: 2px 0 0">
            从预测 <span class="mono">{{ prediction.登记编号 ?? prediction.id }}</span>
            定位产生它的模型版本，核对该版本实际读到的训练成员与标签版本。
          </p>
        </div>
        <button class="btn" type="button" data-testid="voucher-close" @click="emit('close')">关闭</button>
      </div>

      <p v-if="loading" class="inline-msg">正在出具/读取采样凭单…</p>
      <p v-else-if="errorMessage" class="inline-msg err" role="alert">{{ errorMessage }}</p>

      <template v-else-if="voucher">
        <div class="voucher-meta">
          <span class="meta-item">凭单编号：<strong class="mono" data-testid="voucher-no">{{ voucher.凭单编号 }}</strong></span>
          <span class="meta-item">预测编号：<span class="mono">{{ voucher.预测编号 }}</span></span>
          <span class="meta-item">模型版本：<StatusBadge :value="voucher.模型版本" tone="brand" data-testid="voucher-model" /></span>
          <span class="meta-item">出具时间：{{ voucher.出具时间 || '—' }}</span>
          <span class="meta-item">凭单状态：<StatusBadge :value="voucher.status" /></span>
          <span class="meta-item">证明成员：{{ voucher.证明成员数 ?? 0 }} / {{ voucher.采样成员数 }}</span>
        </div>
        <p class="trace-basis" data-testid="voucher-basis">追溯依据：{{ voucher.追溯依据 }}</p>

        <form class="voucher-toolbar" @submit.prevent="applyFilters">
          <label>案例编号
            <input v-model="filters.案例编号" data-testid="voucher-filter-case" placeholder="按案例编号过滤" />
          </label>
          <label>模型版本
            <input v-model="filters.模型版本" data-testid="voucher-filter-version" placeholder="如 v2 / v3" />
          </label>
          <button class="btn primary" type="submit" data-testid="voucher-query">查询成员</button>
          <button class="btn ghost" type="button" data-testid="voucher-reset" @click="resetFilters">重置</button>
        </form>

        <div class="table-scroll">
          <table class="data-table member-table">
            <thead>
              <tr>
                <th>案例身份</th>
                <th>标签身份 / 版本</th>
                <th>训练时标签值</th>
                <th>现用标签值</th>
                <th>回执 / 证明</th>
                <th>纠错状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="member in members" :key="member.member_key"
                  :data-testid="`voucher-member-row-${member.member_key}`"
                  :data-key="member.member_key">
                <td>
                  <div class="mono">{{ member.案例编号 }}</div>
                  <div style="color: var(--muted); font-size: 12px">{{ member.收集渠道 || '—' }}</div>
                </td>
                <td>
                  <div class="mono">{{ member.标签身份 }}</div>
                  <div><StatusBadge :value="member.标签版本" tone="brand" /></div>
                </td>
                <td><span class="snapshot-value" :data-testid="`snapshot-${member.member_key}`">{{ member.训练时标签值 }}</span></td>
                <td><span class="current-value">{{ member.当前标签值 ?? member.训练时标签值 }}</span></td>
                <td>
                  <StatusBadge :value="member.回执状态" />
                  <div style="margin-top: 4px">
                    <StatusBadge :value="member.读入已证明 ? '已证明读入' : '待核'"
                                 :tone="member.读入已证明 ? 'ok' : 'warn'" />
                  </div>
                </td>
                <td><StatusBadge :value="member.纠错状态" /></td>
                <td class="row-actions">
                  <div class="action-stack">
                    <button class="link" type="button"
                            :data-testid="`member-detail-${member.member_key}`"
                            @click="detailKey = member.member_key">原标签详情</button>
                    <button class="link" type="button"
                            :data-testid="`member-correct-${member.member_key}`"
                            @click="detailKey = member.member_key">
                      {{ member.读入已证明 ? '发起纠错' : '待核纠错' }}
                    </button>
                  </div>
                </td>
              </tr>
              <tr v-if="!members.length">
                <td colspan="7" class="empty-state">该凭单下没有符合过滤条件的实际训练成员</td>
              </tr>
            </tbody>
          </table>
        </div>

        <section v-if="pendingChecks.length" class="pending-section" data-testid="voucher-pending">
          <h4 class="section-title">待核入口（缺实际读入证明的纠错申请）</h4>
          <div class="table-scroll">
            <table class="data-table">
              <thead><tr><th>待核编号</th><th>成员</th><th>案例</th><th>目标标签版本</th><th>申请正确类别</th><th>状态</th><th>办理</th></tr></thead>
              <tbody>
                <tr v-for="check in pendingChecks" :key="String(check.id)" :data-testid="`voucher-check-${check.id}`">
                  <td class="mono">{{ check.待核编号 ?? check.登记编号 }}</td>
                  <td class="mono">{{ check.成员身份 }}</td>
                  <td>{{ check.案例编号 }}</td>
                  <td class="mono">{{ check.标签版本 }}</td>
                  <td>{{ check.申请正确类别 }}</td>
                  <td><StatusBadge :value="String(check.status)" /></td>
                  <td>
                    <button class="link" type="button" :data-testid="`check-process-${check.id}`"
                            :disabled="processingId === check.id" @click="processCheck(check)">
                      {{ processingId === check.id ? '办理中…' : '核对办理' }}
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-if="checkMessage" class="inline-msg" :class="checkMessageKind">{{ checkMessage }}</p>
        </section>
      </template>

      <MemberDetailModal v-if="detailKey" :member-key="detailKey"
                         @close="detailKey = null" @changed="reloadAll" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import MemberDetailModal from './MemberDetailModal.vue'
import StatusBadge from './StatusBadge.vue'
import { listEntries, runAction } from '@/api/backend-service'
import {
  getVoucherByPrediction,
  issueVoucher,
  queryVoucherMembers,
  type Voucher,
  type VoucherMember,
} from '@/api/voucher'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ prediction: EntryRow }>()
const emit = defineEmits<{ close: [] }>()

const voucher = ref<Voucher | null>(null)
const members = ref<VoucherMember[]>([])
const checks = ref<EntryRow[]>([])
const loading = ref(true)
const errorMessage = ref('')
const detailKey = ref<string | null>(null)
const processingId = ref<number | null>(null)
const checkMessage = ref('')
const checkMessageKind = ref<'ok' | 'err'>('ok')
const filters = ref<{ 案例编号: string; 模型版本: string }>({
  案例编号: '',
  模型版本: String(props.prediction.模型版本 ?? ''),
})

const pendingChecks = computed(() =>
  checks.value.filter((c) => ['待核', '已可办理'].includes(String(c.status))),
)

async function ensureVoucher() {
  try {
    voucher.value = await getVoucherByPrediction(props.prediction.id)
  } catch {
    const issued = await issueVoucher({ 预测id: Number(props.prediction.id) })
    if (!issued.ok || !issued.entry) throw new Error(issued.message || '采样凭单出具失败')
    voucher.value = issued.entry as Voucher
  }
}

async function loadMembers() {
  if (!voucher.value) return
  const result = await queryVoucherMembers({
    凭单编号: voucher.value.凭单编号,
    案例编号: filters.value.案例编号,
    模型版本: filters.value.模型版本,
  })
  members.value = result.items
}

async function loadChecks() {
  if (!voucher.value) return
  const page = await listEntries('check_queue', { 凭单编号: voucher.value.凭单编号 })
  checks.value = page.items
}

async function reloadAll() {
  await Promise.all([ensureVoucher(), loadMembers(), loadChecks()])
}

function applyFilters() {
  void loadMembers()
}

function resetFilters() {
  filters.value = { 案例编号: '', 模型版本: String(props.prediction.模型版本 ?? '') }
  void loadMembers()
}

async function processCheck(check: EntryRow) {
  processingId.value = Number(check.id)
  checkMessage.value = ''
  try {
    const result = await runAction('check_queue', Number(check.id), '核对办理')
    checkMessageKind.value = result.ok ? 'ok' : 'err'
    checkMessage.value = result.message
    await reloadAll()
  } catch (error) {
    checkMessageKind.value = 'err'
    checkMessage.value = error instanceof Error ? error.message : '待核办理失败'
  } finally {
    processingId.value = null
  }
}

onMounted(async () => {
  try {
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '采样凭单读取失败'
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.panel-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.voucher-meta { display: flex; flex-wrap: wrap; gap: 8px 18px; margin: 12px 0 6px; font-size: 13px; color: #344e40; }
.meta-item { display: inline-flex; align-items: center; gap: 6px; }
.trace-basis { background: #eef4f0; border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; font-size: 12.5px; line-height: 1.7; color: #33503f; margin: 6px 0 0; }
.pending-section { margin-top: 16px; }
</style>
