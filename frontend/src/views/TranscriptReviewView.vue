<template>
  <section class="page" data-module="transcript-review">
    <header class="page-head">
      <div>
        <h2>释读记录审校检索</h2>
        <p class="page-desc">
          关键词仍支持模糊匹配；按古籍、对照版本和原文段落定位审校稿，选定引用稿加入待提交结果，
          再到版本比对工作台选择引用并提交校勘申请。
        </p>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="search">
      <label class="filter-item">
        <span>关键词</span>
        <input v-model="criteria.keyword" data-testid="review-keyword" placeholder="原文、释读结果或释读人" />
      </label>
      <label class="filter-item">
        <span>古籍编号</span>
        <input v-model="criteria.book" data-testid="review-book" placeholder="如 BK-0002" />
      </label>
      <label class="filter-item">
        <span>对照版本</span>
        <input v-model="criteria.version" data-testid="review-version" placeholder="如 版本A" />
      </label>
      <label class="filter-item">
        <span>原文段落</span>
        <input v-model="criteria.paragraph" data-testid="review-paragraph" placeholder="原文片段" />
      </label>
      <button class="btn primary" data-testid="review-search" type="submit" :disabled="searching">
        {{ searching ? '检索中…' : '检索释读稿' }}
      </button>
      <button class="btn ghost" type="button" @click="reset">重置</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>释读稿</th><th>古籍编号</th><th>对照版本</th><th>原文段落</th><th>释读结果</th>
          <th>审校状态</th><th>相关度</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in hits"
          :key="String(row.id)"
          :data-testid="`review-row-${row.id}`"
          :data-review-state="row.审校状态"
        >
          <td>{{ row.id }}</td>
          <td>{{ row.古籍编号 }}</td>
          <td>{{ row.对照版本 }}</td>
          <td>{{ row.原文段落 }}</td>
          <td>{{ row.释读结果 }}</td>
          <td>
            <span class="badge" :class="reviewBadge(row.审校状态)" :data-testid="`review-state-${row.id}`">
              {{ row.审校状态 }}
            </span>
          </td>
          <td>{{ row._relevance }}</td>
          <td class="row-actions">
            <button
              class="link"
              type="button"
              :data-testid="`pick-${row.id}`"
              :disabled="!row.可引用 || blockedReason(row) !== ''"
              :title="blockedReason(row)"
              @click="pick(row)"
            >
              {{ pendingIds.has(Number(row.id)) ? '已加入' : '加入待提交' }}
            </button>
            <button class="link" type="button" :data-testid="`detail-${row.id}`" @click="openDetail(row.id)">
              查看详情
            </button>
          </td>
        </tr>
        <tr v-if="!hits.length">
          <td colspan="8" class="empty-state">没有匹配的释读稿，可调整关键词或按古籍/对照版本定位</td>
        </tr>
      </tbody>
    </table></div>

    <p v-if="selectionMessage" class="review-result" data-testid="selection-message">{{ selectionMessage }}</p>
    <p v-if="errorMessage" class="error-text" data-testid="review-error">{{ errorMessage }}</p>

    <section class="review-pending" data-testid="pending-list">
      <h3>待提交结果</h3>
      <p class="page-desc">
        同一册书同一原文段落只保留一个版本；已选版本A后，版本B的同名原文不能加入待提交结果。
      </p>
      <div class="table-scroll" v-if="pending.length"><table class="data-table">
        <thead>
          <tr><th>释读稿</th><th>古籍编号</th><th>对照版本</th><th>审校状态</th><th>校勘结论</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in pending" :key="String(row.id)" :data-testid="`pending-row-${row.id}`">
            <td>#{{ row.id }}</td>
            <td>{{ row.古籍编号 }}</td>
            <td>{{ row.对照版本 }}</td>
            <td>{{ row.审校状态 }}</td>
            <td>
              <input v-model="pendingConclusions[row.id]" :data-testid="`pending-conclusion-${row.id}`" placeholder="可先留空" />
            </td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`remove-${row.id}`" @click="removeFromPending(row.id)">移出</button>
              <RouterLink class="link" :to="`/version_diff/compare?transcript=${row.id}`" :data-testid="`to-workbench-${row.id}`">
                在版本比对工作台选择引用
              </RouterLink>
            </td>
          </tr>
        </tbody>
      </table></div>
      <p v-else class="empty-state">还没有待提交的引用稿，请先检索并加入。</p>

      <form v-if="pending.length" class="filter-bar" @submit.prevent="submitPending">
        <label class="filter-item">
          <span>校勘人</span>
          <input v-model="applicant" data-testid="pending-applicant" required />
        </label>
        <label class="filter-item">
          <span>申请编号</span>
          <input v-model="applicationNo" data-testid="pending-application-no" placeholder="断线重试时沿用同一编号" />
        </label>
        <button class="btn primary" data-testid="submit-pending" type="submit" :disabled="submitting">
          {{ submitting ? '提交中…' : '提交待提交结果的校勘申请' }}
        </button>
      </form>
    </section>

    <div v-if="detail" class="modal-backdrop" data-testid="transcript-detail">
      <div class="modal">
        <h3>释读稿 #{{ detail.id }} 详情</h3>
        <dl class="dag-detail">
          <div><dt>古籍编号</dt><dd>{{ detail.古籍编号 }}</dd></div>
          <div><dt>对照版本</dt><dd>{{ detail.对照版本 }}</dd></div>
          <div><dt>审校状态</dt><dd>{{ detail.审校状态 }}</dd></div>
          <div><dt>可引用</dt><dd>{{ detail.可引用 ? '是' : '否' }}</dd></div>
          <div><dt>原文段落</dt><dd>{{ detail.原文段落 }}</dd></div>
          <div><dt>释读结果</dt><dd>{{ detail.释读结果 }}</dd></div>
          <div><dt>释读人 / 审校人</dt><dd>{{ detail.释读人 || '—' }} / {{ detail.审校人 || '—' }}</dd></div>
          <div><dt>备注</dt><dd>{{ detail.备注 || '—' }}</dd></div>
        </dl>
        <div class="page-actions">
          <button class="btn" type="button" @click="detail = null">关闭</button>
          <RouterLink
            v-if="detail.可引用"
            class="btn primary"
            :to="`/version_diff/compare?transcript=${detail.id}`"
            data-testid="detail-to-workbench"
          >
            在版本比对工作台选择引用并提交
          </RouterLink>
        </div>
      </div>
    </div>

    <div v-if="receipts.length" class="modal-backdrop" data-testid="application-receipt">
      <div class="modal">
        <h3>校勘登记窗</h3>
        <p class="page-desc">申请已生成审校引用单；受理中的申请暂时还没有校勘结论。</p>
        <div class="table-scroll"><table class="data-table">
          <thead><tr><th>审校编号</th><th>释读稿</th><th>登记窗状态</th><th>校勘结论</th></tr></thead>
          <tbody>
            <tr v-for="item in receipts" :key="String(item.审校编号)" :data-testid="`receipt-${item.审校编号}`">
              <td>{{ item.审校编号 }}</td>
              <td>#{{ item.释读稿ID }}</td>
              <td>{{ item.受理状态 }}</td>
              <td>{{ item.校勘结论 || '待确认' }}</td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-actions">
          <button class="btn primary" type="button" data-testid="close-receipt" @click="receipts = []">知道了</button>
        </div>
      </div>
    </div>

    <section class="review-lookup">
      <h3>按原审校引用查回稿件</h3>
      <form class="filter-bar" @submit.prevent="lookupSlip">
        <label class="filter-item">
          <span>审校编号 / 申请编号</span>
          <input v-model="lookupKeyword" data-testid="lookup-keyword" placeholder="如 SJ-20260815-0003" />
        </label>
        <button class="btn" data-testid="lookup-slip" type="submit">查回引用单</button>
      </form>
      <div v-if="slips.length" class="table-scroll"><table class="data-table">
        <thead>
          <tr><th>审校编号</th><th>释读稿</th><th>对照版本</th><th>状态</th><th>实际结论</th><th>办理资格</th><th>接续责任</th></tr>
        </thead>
        <tbody>
          <tr v-for="slip in slips" :key="String(slip.id)" :data-testid="`slip-row-${slip.id}`">
            <td>{{ slip.审校编号 }}</td>
            <td>#{{ slip.释读稿ID }} · {{ slip.古籍编号 }}</td>
            <td>{{ slip.对照版本 }}</td>
            <td>{{ slip.状态 }}{{ slip.冲突状态 ? ` / ${slip.冲突状态}` : '' }}</td>
            <td>{{ slip.实际确认校勘结论 || '—' }}</td>
            <td>{{ slip.办理资格 || '—' }}</td>
            <td>{{ slip.接续责任 || '—' }}</td>
          </tr>
        </tbody>
      </table></div>
      <p v-else-if="lookupDone" class="empty-state">没有查到对应审校引用单</p>
    </section>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { RouterLink } from 'vue-router'

import {
  createEntry,
  loadTranscriptDetail,
  listReviewSlips,
  searchTranscripts,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import type { TranscriptDetail } from '@/api/backend-service'

type TranscriptHit = EntryRow & {
  审校状态: string
  可引用: boolean
  是否已确认: boolean
  _relevance: number
}

type Receipt = {
  审校编号: string
  释读稿ID: number
  受理状态: string
  校勘结论: string
}

const criteria = reactive({ keyword: '', book: '', version: '', paragraph: '' })
const hits = ref<TranscriptHit[]>([])
const pending = ref<TranscriptHit[]>([])
const pendingIds = ref(new Set<number>())
const pendingConclusions = ref<Record<number, string>>({})
const detail = ref<TranscriptDetail | null>(null)
const applicant = ref('')
const applicationNo = ref('')
const receipts = ref<Receipt[]>([])
const selectionMessage = ref('')
const errorMessage = ref('')
const searching = ref(false)
const submitting = ref(false)

const lookupKeyword = ref('')
const slips = ref<Array<Record<string, unknown> & { id: number; 审校编号?: string; 释读稿ID?: number; 古籍编号?: string; 对照版本?: string; 状态?: string; 冲突状态?: string; 实际确认校勘结论?: string | null; 办理资格?: string; 接续责任?: string }>>([])
const lookupDone = ref(false)

function reviewBadge(state: string) {
  if (state === '已确认') return 'badge-confirmed'
  if (state === '待审核') return 'badge-pending'
  if (state === '已替代') return 'badge-superseded'
  return 'badge-withdrawn'
}

function sameParagraph(row: TranscriptHit) {
  return pending.value.find(
    (item) => item.古籍编号 === row.古籍编号 && item.原文段落 === row.原文段落,
  )
}

function blockedReason(row: TranscriptHit) {
  if (!row.可引用) return '该稿不可引用'
  if (pendingIds.value.has(Number(row.id))) return ''
  const existing = sameParagraph(row)
  if (existing && existing.对照版本 !== row.对照版本) {
    return `同一原文已选择${existing.对照版本}的稿，不能再把${row.对照版本}的同名原文加入待提交结果`
  }
  return ''
}

async function search() {
  searching.value = true
  errorMessage.value = ''
  try {
    const active = pending.value[pending.value.length - 1]
    hits.value = await searchTranscripts({
      q: criteria.keyword,
      book: criteria.book,
      version: criteria.version,
      paragraph: criteria.paragraph,
      selected_id: active?.id ?? '',
      include_superseded: false,
    })
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '检索失败'
  } finally {
    searching.value = false
  }
}

function pick(row: TranscriptHit) {
  if (!row.可引用) return
  if (pendingIds.value.has(Number(row.id))) {
    selectionMessage.value = `释读稿 #${row.id} 已在待提交结果中，不会重复加入`
    return
  }
  const reason = blockedReason(row)
  if (reason) {
    selectionMessage.value = reason
    return
  }
  pending.value = [...pending.value, row]
  pendingIds.value = new Set([...pendingIds.value, Number(row.id)])
  selectionMessage.value = `已将 #${row.id}（${row.对照版本}）加入待提交结果`
  void search()
}

function removeFromPending(id: number) {
  pending.value = pending.value.filter((row) => Number(row.id) !== id)
  pendingIds.value = new Set([...pendingIds.value].filter((value) => value !== id))
  void search()
}

async function submitPending() {
  submitting.value = true
  errorMessage.value = ''
  receipts.value = []
  try {
    for (const row of pending.value) {
      const result = await createEntry('version_diff', {
        古籍编号: String(row.古籍编号),
        对照版本: String(row.对照版本),
        释读稿ID: String(row.id),
        审校人: String(row.审校人 || ''),
        校勘人: applicant.value,
        校勘结论: pendingConclusions.value[row.id] || '',
        申请编号: applicationNo.value,
      })
      if (!result.ok || !result.entry) {
        selectionMessage.value = `#${row.id} 提交未完成：${result.message}`
        continue
      }
      receipts.value = [...receipts.value, {
        审校编号: String(result.entry.审校编号 || ''),
        释读稿ID: Number(result.entry.释读稿ID || row.id),
        受理状态: String(result.entry.受理状态 || '受理中'),
        校勘结论: String(result.entry.校勘结论 || ''),
      }]
    }
    pending.value = []
    pendingIds.value = new Set()
    pendingConclusions.value = {}
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '申请提交失败'
  } finally {
    submitting.value = false
  }
}

async function openDetail(id: number) {
  errorMessage.value = ''
  try {
    detail.value = await loadTranscriptDetail(id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '详情读取失败'
  }
}

async function lookupSlip() {
  lookupDone.value = false
  errorMessage.value = ''
  const keyword = lookupKeyword.value.trim()
  if (!keyword) return
  try {
    slips.value = keyword.startsWith('APP-')
      ? await listReviewSlips({ application_no: keyword })
      : await listReviewSlips({ review_no: keyword })
    lookupDone.value = true
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '引用单读取失败'
  }
}

function reset() {
  criteria.keyword = ''
  criteria.book = ''
  criteria.version = ''
  criteria.paragraph = ''
  void search()
}

onMounted(search)
</script>

<style scoped>
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; }
.badge-confirmed { background: #dcfce7; color: #166534; }
.badge-pending { background: #fef3c7; color: #92400e; }
.badge-superseded { background: #e2e8f0; color: #475569; }
.badge-withdrawn { background: #fee2e2; color: #991b1b; }
.review-result { background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; padding: 10px 12px; font-size: 13px; }
.review-pending, .review-lookup { margin-top: 20px; background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 14px 16px; }
.btn:disabled, .link:disabled { opacity: 0.45; cursor: not-allowed; }
.link { display: inline-block; }
</style>
