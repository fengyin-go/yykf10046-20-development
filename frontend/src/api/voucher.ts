/** 预测采样凭单接口封装与领域类型：从预测定位凭单、查询实际训练成员、
 *  查看原标签身份/版本、送达回执与发起受证明约束的纠错。 */
import { request } from './client'
import type { EntryRow } from '@/data/types'

export type VoucherMember = {
  member_key: string
  成员序号?: number
  模型版本: string
  模型登记编号?: string
  凭单编号?: string
  预测编号?: string
  案例id?: number | null
  案例编号: string
  案例身份?: string
  收集渠道?: string
  同文组?: string
  案例文本?: string
  标注记录id?: number | null
  标签身份: string
  标签版本: string
  训练时标签值: string
  标签值快照说明?: string
  标注人员?: string
  领取状态: string
  领取时间?: string | null
  回执状态: string
  回执说明?: string
  回执时间?: string | null
  读入证明: boolean
  核验状态: string
  采用状态: string
  纠错状态: string
  待核编号?: string | null
  纠错编号?: string | null
  // 后端查询时补齐的上下文
  voucher_id?: number
  voucher_no?: string
  prediction_id?: number
  prediction_no?: string
  voucher_status?: string
  当前标签值?: string
  当前标签版本?: string
  读入已证明?: boolean
  [key: string]: unknown
}

export type Voucher = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  凭单编号: string
  预测编号: string
  预测id?: number
  模型版本: string
  模型登记编号?: string
  出具时间?: string
  采样成员数: number
  核验状态: string
  证明成员数?: number
  追溯依据?: string
  成员: VoucherMember[]
  [key: string]: unknown
}

export type LabelVersion = {
  标签版本: string
  标签值: string
  来源?: string
  操作人?: string
  生效时间?: string
  说明?: string
  更正前值?: string
}

export type MemberDetail = VoucherMember & {
  voucher: {
    id: number
    凭单编号: string
    预测编号: string
    模型版本: string
    模型登记编号?: string
    追溯依据?: string
    status: string
  }
  case: EntryRow | null
  annotation: (EntryRow & { 标签历史?: LabelVersion[] }) | null
  label_versions: LabelVersion[]
  checks: EntryRow[]
  corrections: EntryRow[]
}

export type MemberActionResult = {
  ok: boolean
  message: string
  entry?: unknown
  stage?: string
  correction_issued?: boolean
}

export type VoucherListResult = { items: VoucherMember[]; total: number; page?: number; size?: number }

async function parseJson<T>(response: Response): Promise<T> {
  const text = await response.text()
  const data = text ? (JSON.parse(text) as T) : ({} as T)
  if (!response.ok) {
    const detail = (data as { detail?: string }).detail
    throw new Error(detail || `接口返回 ${response.status}`)
  }
  return data
}

export function getVoucherByPrediction(ref: number | string): Promise<Voucher> {
  return request(`/api/voucher/by-prediction/${encodeURIComponent(String(ref))}`).then(parseJson<Voucher>)
}

export function issueVoucher(body: {
  预测id?: number
  预测编号?: string
  模型版本?: string
}): Promise<MemberActionResult & { entry?: Voucher }> {
  return request('/api/voucher/issue', {
    method: 'POST',
    body: JSON.stringify(body),
  }).then((response) => parseJson<MemberActionResult & { entry?: Voucher }>(response))
}

export function queryVoucherMembers(params: Record<string, string> = {}): Promise<VoucherListResult> {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value && value.trim()) query.set(key, value.trim())
  })
  const suffix = query.toString()
  return request(`/api/voucher/members${suffix ? `?${suffix}` : ''}`).then(parseJson<VoucherListResult>)
}

export function getMemberDetail(memberKey: string): Promise<MemberDetail> {
  return request(`/api/voucher/member/${encodeURIComponent(memberKey)}`).then(parseJson<MemberDetail>)
}

export function memberAction(
  memberKey: string,
  action: string,
  values: Record<string, unknown> = {},
  operator?: string,
): Promise<MemberActionResult> {
  return request(`/api/voucher/member/${encodeURIComponent(memberKey)}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values, operator }),
  }).then(parseJson<MemberActionResult>)
}

export function reviseAnnotationLabel(
  entryId: number,
  values: { 新标签: string; 原因?: string; 操作人?: string },
): Promise<{ ok: boolean; message: string; entry?: EntryRow }> {
  return request(`/api/annotation/${entryId}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action: '更正标签', values }),
  }).then((response) => parseJson<{ ok: boolean; message: string; entry?: EntryRow }>(response))
}

export function resetVoucherScenario(): Promise<MemberActionResult> {
  return request('/api/voucher/scenario/reset', { method: 'POST' }).then((response) =>
    parseJson<MemberActionResult>(response),
  )
}
