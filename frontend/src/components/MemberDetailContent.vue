<template>
  <div class="member-detail-content" data-testid="member-detail-content">
    <p v-if="loading" class="inline-msg">正在读取凭单成员详情…</p>
    <p v-else-if="loadError" class="inline-msg err" role="alert">{{ loadError }}</p>

    <template v-else-if="detail">
      <!-- 两个身份分开呈现：案例身份 vs 标签身份 -->
      <div class="identity-grid">
        <section class="identity-card" data-testid="identity-case">
          <h4>案例身份（按案例编号区分）</h4>
          <div class="identity-row"><span class="k">案例编号</span><span class="v mono">{{ detail.案例编号 }}</span></div>
          <div class="identity-row">
            <span class="k">收集渠道</span>
            <span class="v"><StatusBadge :value="detail.收集渠道 as string" tone="brand" /></span>
          </div>
          <div class="identity-row"><span class="k">同文组</span><span class="v mono">{{ detail.同文组 || '—' }}</span></div>
          <div class="identity-row"><span class="k">登记状态</span><span class="v">{{ detail.case?.status ?? '—' }}</span></div>
          <div v-if="detail.案例文本" class="quote-text" style="margin-top: 8px">{{ detail.案例文本 }}</div>
        </section>

        <section class="identity-card" data-testid="identity-label">
          <h4>标签身份（按标签身份 + 版本区分）</h4>
          <div class="identity-row"><span class="k">标签身份</span><span class="v mono">{{ detail.标签身份 }}</span></div>
          <div class="identity-row">
            <span class="k">凭单训练版本</span>
            <span class="v"><StatusBadge :value="detail.标签版本" tone="brand" />
              <span class="badge badge-warn" style="margin-left: 6px">训练时读到</span>
            </span>
          </div>
          <div class="identity-row">
            <span class="k">训练时标签值</span>
            <span class="v snapshot-value" data-testid="snapshot-label-value">{{ detail.训练时标签值 }}</span>
          </div>
          <div class="identity-row">
            <span class="k">现用标签值</span>
            <span class="v">
              <span class="current-value" data-testid="current-label-value">{{ detail.当前标签值 }}</span>
              <span v-if="detail.当前标签版本 && detail.当前标签版本 !== detail.标签版本" class="mono" style="margin-left: 6px; color: var(--muted)">
                （{{ detail.当前标签版本 }}）
              </span>
            </span>
          </div>
          <p v-if="detail.训练时标签值 !== detail.当前标签值" class="inline-msg warn" style="margin: 8px 0 0">
            现用标签已修订：凭单保留的是模型训练时点的「{{ detail.训练时标签值 }}」，
            当前为「{{ detail.当前标签值 }}」，两个标签版本不可混同。
          </p>
        </section>
      </div>

      <!-- 证据链：领取 → 回执 → 读入证明 → 核对采用 -->
      <h4 class="section-title">训练读入证据链（追溯依据：{{ detail.voucher.模型版本 }} / {{ detail.voucher.凭单编号 }}）</h4>
      <ul class="chain-list" data-testid="evidence-chain">
        <li :class="detail.领取状态 === '已领取' ? 'done' : 'pending'">
          <strong>训练端领取成员</strong>
          <StatusBadge :value="detail.领取状态" />
          <span v-if="detail.领取时间" class="chain-time">{{ detail.领取时间 }}</span>
        </li>
        <li :class="detail.回执状态 === '已送达' ? 'done' : 'pending'" data-testid="receipt-chain">
          <strong>结案回执回包</strong>
          <StatusBadge :value="detail.回执状态" />
          <span v-if="detail.回执时间" class="chain-time">{{ detail.回执时间 }}</span>
          <div v-if="detail.回执说明" style="color: var(--muted); margin-top: 2px">{{ detail.回执说明 }}</div>
        </li>
        <li :class="detail.读入已证明 ? 'done' : 'pending'">
          <strong>实际读入证明</strong>
          <StatusBadge :value="detail.读入已证明 ? '已证明实际读入' : '缺读入证明（待核）'"
                       :tone="detail.读入已证明 ? 'ok' : 'warn'" />
        </li>
        <li :class="detail.核验状态 === '已核对' ? 'done' : 'pending'">
          <strong>核对旧标签是否被采用</strong>
          <StatusBadge :value="detail.核验状态" />
          <StatusBadge :value="detail.采用状态" style="margin-left: 6px" />
        </li>
      </ul>

      <!-- 场景驱动控制：领取/暂停/恢复/迟到回执/核对 -->
      <div class="control-group" data-testid="receipt-controls">
        <button class="btn" type="button" data-testid="ctrl-claim" :disabled="acting === '领取成员'"
                @click="runAction('领取成员')">训练端领取</button>
        <button class="btn" type="button" data-testid="ctrl-pause" :disabled="acting === '暂停回包'"
                @click="runAction('暂停回包')">暂停回包</button>
        <button class="btn" type="button" data-testid="ctrl-resume" :disabled="acting === '恢复回包'"
                @click="runAction('恢复回包')">恢复回包</button>
        <button class="btn primary" type="button" data-testid="ctrl-receipt" :disabled="acting === '送达回执'"
                @click="runAction('送达回执')">送达迟到回执</button>
        <button class="btn" type="button" data-testid="ctrl-verify" :disabled="acting === '核对采用'"
                @click="runAction('核对采用')">核对采用</button>
        <button v-if="openChecks.length" class="btn" type="button" data-testid="ctrl-process-check"
                :disabled="acting === '办理待核'" @click="processOpenCheck">
          办理待核（{{ openChecks.length }}）
        </button>
      </div>

      <p v-if="actionMsg" class="inline-msg" :class="actionMsg.kind" role="status" data-testid="member-action-msg">
        {{ actionMsg.text }}
      </p>

      <!-- 标签版本历史（原标签详情） -->
      <h4 class="section-title">标签版本历史（标签身份 {{ detail.标签身份 }}）</h4>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>标签版本</th><th>标签值</th><th>来源</th><th>操作人</th><th>生效时间</th><th>说明</th></tr>
          </thead>
          <tbody>
            <tr v-for="(ver, idx) in detail.label_versions" :key="idx"
                :data-testid="`label-version-${ver.标签版本}`"
                :data-current-training="ver.标签版本 === detail.标签版本">
              <td><span class="mono">{{ ver.标签版本 }}</span>
                <span v-if="ver.标签版本 === detail.标签版本" class="badge badge-warn" style="margin-left: 6px">本凭单训练值</span>
              </td>
              <td>{{ ver.标签值 }}</td>
              <td>{{ ver.来源 || '—' }}</td>
              <td>{{ ver.操作人 || '—' }}</td>
              <td>{{ ver.生效时间 || '—' }}</td>
              <td>{{ ver.说明 || (ver.更正前值 ? `更正前：${ver.更正前值}` : '—') }}</td>
            </tr>
            <tr v-if="!detail.label_versions.length">
              <td colspan="6" class="empty-state">暂无标签版本历史</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 待核与已发起纠错记录 -->
      <h4 class="section-title">本成员的待核入口与纠错记录</h4>
      <div v-if="detail.checks.length || detail.corrections.length" class="table-scroll">
        <table class="data-table">
          <thead><tr><th>编号</th><th>类型</th><th>状态</th><th>目标版本</th><th>申请正确类别</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="check in detail.checks" :key="`c-${check.id}`" :data-testid="`detail-check-${check.id}`">
              <td class="mono">{{ check.待核编号 ?? check.登记编号 }}</td>
              <td>待核申请</td>
              <td><StatusBadge :value="String(check.status)" /></td>
              <td class="mono">{{ check.标签版本 ?? '—' }}</td>
              <td>{{ check.申请正确类别 ?? '—' }}</td>
              <td>{{ check.申请时间 ?? '—' }}</td>
            </tr>
            <tr v-for="fb in detail.corrections" :key="`f-${fb.id}`" :data-testid="`detail-correction-${fb.id}`">
              <td class="mono">{{ fb.登记编号 }}</td>
              <td>正式纠错</td>
              <td><StatusBadge :value="String(fb.status)" /></td>
              <td class="mono">{{ fb.目标标签版本 ?? '—' }}（原「{{ fb.被纠正标签值 ?? detail.训练时标签值 }}」）</td>
              <td>{{ fb.正确类别 ?? '—' }}</td>
              <td>{{ fb.纠正日期 ?? '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="inline-msg">该成员暂无待核或纠错记录。</p>

      <!-- 人工纠错新操作：只针对凭单实际证明的旧成员 -->
      <form class="correct-form" data-testid="correct-form" @submit.prevent="submitCorrect">
        <h4 class="section-title" style="margin-top: 0">发起人工纠错（仅针对本凭单证明的成员）</h4>
        <p style="font-size: 12.5px; color: var(--muted); margin: 0 0 4px">
          办理范围已锁定：{{ detail.案例编号 }}（{{ detail.收集渠道 }}） ×
          {{ detail.标签身份 }}@{{ detail.标签版本 }}（训练值「{{ detail.训练时标签值 }}」） ×
          模型 {{ detail.模型版本 }}。同文的其他案例不在此范围。
        </p>
        <label for="correct-category">正确类别 *</label>
        <input id="correct-category" v-model="form.正确类别" data-testid="correct-category"
               placeholder="例如：设施报修" required />
        <label for="correct-reason">错误说明</label>
        <textarea id="correct-reason" v-model="form.错误说明" data-testid="correct-reason"
                  placeholder="核对依据、为何旧标签与文本不符"></textarea>
        <div class="page-actions" style="margin-top: 10px">
          <button class="btn primary" type="submit" data-testid="submit-correct" :disabled="submitting">
            {{ submitting ? '提交中…' : '发起纠错' }}
          </button>
          <StatusBadge v-if="!detail.读入已证明" value="当前缺读入证明：提交后仅登记待核入口" tone="warn" />
          <StatusBadge v-else value="回执已证明：提交后生成正式纠错反馈" tone="ok" />
        </div>
      </form>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import StatusBadge from './StatusBadge.vue'
import { getMemberDetail, memberAction, type MemberDetail } from '@/api/voucher'

const props = defineProps<{ memberKey: string }>()
const emit = defineEmits<{ changed: [] }>()

const detail = ref<MemberDetail | null>(null)
const loading = ref(true)
const loadError = ref('')
const acting = ref<string | null>(null)
const submitting = ref(false)
const actionMsg = ref<{ kind: 'ok' | 'warn' | 'err'; text: string } | null>(null)
const form = ref({ 正确类别: '', 错误说明: '' })

const openChecks = computed(() =>
  (detail.value?.checks ?? []).filter((c) => ['待核', '已可办理'].includes(String(c.status))),
)

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    detail.value = await getMemberDetail(props.memberKey)
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '成员详情读取失败'
  } finally {
    loading.value = false
  }
}

async function runAction(action: string, extraValues: Record<string, unknown> = {}) {
  acting.value = action
  actionMsg.value = null
  try {
    const result = await memberAction(props.memberKey, action, extraValues)
    if (result.ok) {
      actionMsg.value = { kind: 'ok', text: result.message }
    } else if (result.stage === '待核') {
      actionMsg.value = { kind: 'warn', text: result.message }
    } else {
      actionMsg.value = { kind: 'err', text: result.message }
    }
    await load()
    emit('changed')
  } catch (error) {
    actionMsg.value = { kind: 'err', text: error instanceof Error ? error.message : '动作失败' }
  } finally {
    acting.value = null
  }
}

async function submitCorrect() {
  if (!form.value.正确类别.trim()) return
  submitting.value = true
  try {
    const result = await memberAction(props.memberKey, '发起纠错', {
      正确类别: form.value.正确类别.trim(),
      错误说明: form.value.错误说明.trim(),
    })
    if (result.ok) {
      actionMsg.value = { kind: 'ok', text: result.message }
      form.value = { 正确类别: '', 错误说明: '' }
    } else if (result.stage === '待核') {
      actionMsg.value = { kind: 'warn', text: result.message }
    } else {
      actionMsg.value = { kind: 'err', text: result.message }
    }
    await load()
    emit('changed')
  } catch (error) {
    actionMsg.value = { kind: 'err', text: error instanceof Error ? error.message : '纠错提交失败' }
  } finally {
    submitting.value = false
  }
}

function processOpenCheck() {
  void runAction('办理待核')
}

onMounted(load)

defineExpose({ reload: load })
</script>
