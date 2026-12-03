<template>
  <section class="page" data-testid="voucher-view">
    <header class="page-head">
      <div>
        <h2>预测采样凭单</h2>
        <p class="page-desc">
          按预测采样凭单查询模型版本实际读到的训练成员：可用案例编号与模型版本过滤，
          定位原标签详情；纠错只对凭单实际证明的成员开放。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="voucher-refresh" @click="reloadAll">刷新</button>
        <button class="btn ghost" type="button" data-testid="reset-scenario" @click="resetScenario">
          重置演示场景
        </button>
      </div>
    </header>

    <p v-if="pageError" class="inline-msg err" role="alert">{{ pageError }}</p>
    <p v-if="actionMessage" class="inline-msg" :class="actionKind">{{ actionMessage }}</p>

    <h3 class="section-title" style="margin-top: 4px">采样凭单清单（追溯依据来自产生预测的模型版本）</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>凭单编号</th><th>预测编号</th><th>模型版本</th><th>出具时间</th>
            <th>成员数</th><th>证明数</th><th>核验状态</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="voucher in vouchers" :key="String(voucher.id)" :data-testid="`voucher-list-row-${voucher.id}`">
            <td class="mono">{{ voucher.凭单编号 }}</td>
            <td class="mono">{{ voucher.预测编号 }}</td>
            <td><StatusBadge :value="String(voucher.模型版本)" tone="brand" /></td>
            <td>{{ voucher.出具时间 || '—' }}</td>
            <td>{{ voucher.采样成员数 ?? (voucher.成员?.length ?? 0) }}</td>
            <td>{{ voucher.证明成员数 ?? 0 }}</td>
            <td><StatusBadge :value="String(voucher.status)" /></td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`voucher-browse-${voucher.id}`"
                      @click="browseVoucher(voucher)">查询该凭单成员</button>
              <RouterLink class="link" :to="`/prediction`">回预测结果页</RouterLink>
            </td>
          </tr>
          <tr v-if="!vouchers.length">
            <td colspan="8" class="empty-state">暂无采样凭单，可在预测结果页点击「采样凭单」出具</td>
          </tr>
        </tbody>
      </table>
    </div>

    <h3 class="section-title">实际训练成员查询</h3>
    <form class="filter-bar" @submit.prevent="queryMembers">
      <label class="filter-item">
        <span>凭单编号</span>
        <input v-model="filters.凭单编号" data-testid="member-filter-凭单编号" placeholder="按凭单编号" />
      </label>
      <label class="filter-item">
        <span>案例编号</span>
        <input v-model="filters.案例编号" data-testid="member-filter-案例编号" placeholder="如 CASE-JIA-0001" />
      </label>
      <label class="filter-item">
        <span>模型版本</span>
        <input v-model="filters.模型版本" data-testid="member-filter-模型版本" placeholder="如 v2 / v3" />
      </label>
      <label class="filter-item">
        <span>核验状态</span>
        <select v-model="filters.核验状态" data-testid="member-filter-核验状态">
          <option value="">全部</option>
          <option value="待核">待核</option>
          <option value="已核对">已核对</option>
          <option value="已驳回">已驳回</option>
        </select>
      </label>
      <button class="btn primary" type="submit" data-testid="member-query">查询</button>
      <button class="btn ghost" type="button" data-testid="member-reset" @click="resetMemberFilters">重置条件</button>
    </form>

    <div class="table-scroll">
      <table class="data-table member-table">
        <thead>
          <tr>
            <th>凭单 / 模型</th><th>案例身份</th><th>标签身份 / 版本</th>
            <th>训练时标签值</th><th>现用标签值</th><th>回执 / 证明</th><th>纠错状态</th><th>原标签详情</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="member in members" :key="member.member_key"
              :data-testid="`member-row-${member.member_key}`">
            <td>
              <div class="mono">{{ member.voucher_no ?? member.凭单编号 }}</div>
              <div><StatusBadge :value="member.模型版本" tone="brand" /></div>
            </td>
            <td>
              <div class="mono">{{ member.案例编号 }}</div>
              <div style="color: var(--muted); font-size: 12px">{{ member.收集渠道 || '—' }}</div>
            </td>
            <td>
              <div class="mono">{{ member.标签身份 }}</div>
              <div><StatusBadge :value="member.标签版本" tone="brand" /></div>
            </td>
            <td><span class="snapshot-value">{{ member.训练时标签值 }}</span></td>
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
              <RouterLink class="link" :to="`/voucher/member/${encodeURIComponent(member.member_key)}`"
                          :data-testid="`member-detail-link-${member.member_key}`">
                原标签详情页
              </RouterLink>
            </td>
          </tr>
          <tr v-if="!members.length">
            <td colspan="8" class="empty-state">没有符合条件的凭单实际成员</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p class="page-foot"><span>共 {{ members.length }} 个实际训练成员</span></p>

    <section v-if="pendingChecks.length" data-testid="voucher-view-pending">
      <h3 class="section-title">待核队列入口</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead><tr><th>待核编号</th><th>凭单</th><th>模型</th><th>案例</th><th>标签版本</th><th>申请正确类别</th><th>状态</th><th>办理</th></tr></thead>
          <tbody>
            <tr v-for="check in pendingChecks" :key="String(check.id)" :data-testid="`view-check-${check.id}`">
              <td class="mono">{{ check.待核编号 ?? check.登记编号 }}</td>
              <td class="mono">{{ check.凭单编号 }}</td>
              <td>{{ check.模型版本 }}</td>
              <td>{{ check.案例编号 }}</td>
              <td class="mono">{{ check.标签版本 }}</td>
              <td>{{ check.申请正确类别 }}</td>
              <td><StatusBadge :value="String(check.status)" /></td>
              <td>
                <button class="link" type="button" :data-testid="`view-check-process-${check.id}`"
                        :disabled="processingId === check.id" @click="processCheck(check)">核对办理</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import StatusBadge from '@/components/StatusBadge.vue'
import { listEntries, runAction } from '@/api/backend-service'
import {
  queryVoucherMembers,
  resetVoucherScenario,
  type Voucher,
  type VoucherMember,
} from '@/api/voucher'
import type { EntryRow } from '@/data/types'

const router = useRouter()

const vouchers = ref<Voucher[]>([])
const members = ref<VoucherMember[]>([])
const checks = ref<EntryRow[]>([])
const pageError = ref('')
const actionMessage = ref('')
const actionKind = ref<'ok' | 'err'>('ok')
const processingId = ref<number | null>(null)
const filters = ref<Record<string, string>>({
  凭单编号: '',
  案例编号: '',
  模型版本: '',
  核验状态: '',
})

const pendingChecks = computed(() =>
  checks.value.filter((c) => ['待核', '已可办理'].includes(String(c.status))),
)

async function loadVouchers() {
  const page = await listEntries('voucher', {})
  vouchers.value = page.items as unknown as Voucher[]
}

async function loadChecks() {
  const page = await listEntries('check_queue', {})
  checks.value = page.items
}

async function queryMembers() {
  pageError.value = ''
  try {
    const result = await queryVoucherMembers(filters.value)
    members.value = result.items
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '成员查询失败'
  }
}

function resetMemberFilters() {
  filters.value = { 凭单编号: '', 案例编号: '', 模型版本: '', 核验状态: '' }
  void queryMembers()
}

function browseVoucher(voucher: Voucher) {
  filters.value = {
    凭单编号: String(voucher.凭单编号 ?? ''),
    案例编号: '',
    模型版本: String(voucher.模型版本 ?? ''),
    核验状态: '',
  }
  void queryMembers()
}

async function processCheck(check: EntryRow) {
  processingId.value = Number(check.id)
  actionMessage.value = ''
  try {
    const result = await runAction('check_queue', Number(check.id), '核对办理')
    actionKind.value = result.ok ? 'ok' : 'err'
    actionMessage.value = result.message
    await reloadAll()
  } catch (error) {
    actionKind.value = 'err'
    actionMessage.value = error instanceof Error ? error.message : '待核办理失败'
  } finally {
    processingId.value = null
  }
}

async function resetScenario() {
  if (!window.confirm('将把预测采样凭单场景恢复到初始状态（清空待核/纠错过程数据），确认？')) return
  try {
    const result = await resetVoucherScenario()
    actionKind.value = result.ok ? 'ok' : 'err'
    actionMessage.value = result.message
    await reloadAll()
  } catch (error) {
    actionKind.value = 'err'
    actionMessage.value = error instanceof Error ? error.message : '场景重置失败'
  }
}

async function reloadAll() {
  await Promise.all([loadVouchers(), loadChecks(), queryMembers()])
}

onMounted(reloadAll)
</script>
