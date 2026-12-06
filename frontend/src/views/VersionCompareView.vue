<template>
  <section class="page" data-module="version-compare">
    <header class="page-head">
      <div>
        <h2>版本比对工作台</h2>
        <p class="page-desc">
          从释读记录选定引用稿后在此提交校勘申请；确认时按审校引用单实际写入结论。
          受理中的旧申请保留原稿快照，复审替换冲突会标出办理资格与接续责任。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="version-refresh" type="button" @click="reload">刷新引用单</button>
      </div>
    </header>

    <section v-if="picked" class="review-pick" data-testid="picked-transcript">
      <h3>已选择引用稿 #{{ picked.id }}</h3>
      <dl class="dag-detail">
        <div><dt>古籍编号</dt><dd>{{ picked.古籍编号 }}</dd></div>
        <div><dt>对照版本</dt><dd>{{ picked.对照版本 }}</dd></div>
        <div><dt>审校状态</dt><dd>{{ picked.审校状态 }}</dd></div>
        <div><dt>可引用</dt><dd>{{ picked.可引用 ? '是' : '否' }}</dd></div>
        <div><dt>原文段落</dt><dd>{{ picked.原文段落 }}</dd></div>
        <div><dt>释读结果</dt><dd>{{ picked.释读结果 }}</dd></div>
      </dl>
      <form v-if="picked.可引用" class="filter-bar" @submit.prevent="submitPicked">
        <label class="filter-item">
          <span>校勘人</span>
          <input v-model="pickedForm.校勘人" data-testid="compare-collator" required />
        </label>
        <label class="filter-item">
          <span>校勘结论</span>
          <input v-model="pickedForm.校勘结论" data-testid="compare-conclusion" placeholder="可先留空" />
        </label>
        <label class="filter-item">
          <span>申请编号</span>
          <input v-model="pickedForm.申请编号" data-testid="compare-application-no" placeholder="断线重试沿用同一编号" />
        </label>
        <button class="btn primary" data-testid="compare-submit" type="submit" :disabled="submitting">
          {{ submitting ? '提交中…' : '选择引用并提交校勘申请' }}
        </button>
      </form>
      <p v-else class="error-text" data-testid="picked-unusable">该稿已被替代或撤回，不能作为审校引用，请回释读检索选择当前有效稿。</p>
    </section>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>审校编号 / 申请编号</span>
        <input v-model="filters.keyword" data-testid="version-keyword" placeholder="留空显示全部" />
      </label>
      <label class="filter-item">
        <span>释读稿ID</span>
        <input v-model="filters.transcriptId" data-testid="version-transcript" placeholder="如 2" />
      </label>
      <label class="filter-item checkbox">
        <span>只看已完成</span>
        <input v-model="filters.completedOnly" data-testid="version-completed" type="checkbox" />
      </label>
      <button class="btn" data-testid="version-query" type="submit">查询</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>审校编号</th><th>释读稿</th><th>古籍 / 对照版本</th><th>受理状态</th>
          <th>引用稿类别</th><th>校勘结论</th><th>冲突 / 接续</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="slip in slips"
          :key="String(slip.id)"
          :data-testid="`version-row-${slip.id}`"
          :data-status="slip.状态"
        >
          <td>{{ slip.审校编号 }}</td>
          <td>#{{ slip.释读稿ID }}</td>
          <td>{{ slip.古籍编号 }} / {{ slip.对照版本 }}</td>
          <td>
            {{ slip.受理状态 || slip.状态 }}
            <span v-if="slip.冲突状态" class="badge badge-conflict" :data-testid="`conflict-${slip.id}`">
              {{ slip.冲突状态 }}
            </span>
          </td>
          <td>{{ slip.记录类别 }}</td>
          <td>
            <template v-if="slip.状态 === '已确认'">
              {{ slip.实际确认校勘结论 || slip.校勘结论 }}
            </template>
            <input
              v-else
              v-model="conclusions[slip.id]"
              :data-testid="`conclusion-${slip.id}`"
              placeholder="按引用单填写校勘结论"
            />
          </td>
          <td class="review-meta">
            <div v-if="slip.办理资格">办理资格：{{ slip.办理资格 }}</div>
            <div v-if="slip.接续责任">接续责任：{{ slip.接续责任 }}</div>
            <div v-if="slip.冲突说明" class="error-text">{{ slip.冲突说明 }}</div>
            <div v-if="!slip.办理资格 && !slip.接续责任" class="muted">—</div>
          </td>
          <td class="row-actions">
            <button
              class="link"
              type="button"
              :data-testid="`confirm-${slip.id}`"
              :disabled="slip.状态 === '已确认' || !canConfirm(slip)"
              @click="confirmSlip(slip)"
            >
              确认校勘结论
            </button>
            <button class="link" type="button" :data-testid="`view-slip-${slip.id}`" @click="openSlip(slip)">
              查看引用单
            </button>
          </td>
        </tr>
        <tr v-if="!slips.length">
          <td colspan="8" class="empty-state">暂无审校引用单，可先从释读记录选择引用稿提交校勘申请</td>
        </tr>
      </tbody>
    </table></div>

    <p v-if="message" class="review-message" data-testid="version-message">{{ message }}</p>
    <p v-if="errorMessage" class="error-text" data-testid="version-error">{{ errorMessage }}</p>

    <div v-if="activeSlip" class="modal-backdrop" data-testid="slip-detail">
      <div class="modal">
        <h3>审校引用单 {{ activeSlip.审校编号 }}</h3>
        <dl class="dag-detail">
          <div><dt>申请编号</dt><dd>{{ activeSlip.申请编号 }}</dd></div>
          <div><dt>释读稿</dt><dd>#{{ activeSlip.释读稿ID }}</dd></div>
          <div><dt>古籍 / 版本</dt><dd>{{ activeSlip.古籍编号 }} / {{ activeSlip.对照版本 }}</dd></div>
          <div><dt>状态</dt><dd>{{ activeSlip.状态 }} · {{ activeSlip.受理状态 }}</dd></div>
          <div><dt>办理资格</dt><dd>{{ activeSlip.办理资格 || '—' }}</dd></div>
          <div><dt>接续责任</dt><dd>{{ activeSlip.接续责任 || '—' }}</dd></div>
          <div><dt>实际确认结论</dt><dd>{{ activeSlip.实际确认校勘结论 || '—' }}</dd></div>
          <div><dt>确认时间</dt><dd>{{ activeSlip.确认时间 || '—' }}</dd></div>
        </dl>
        <h4>引用时稿件快照</h4>
        <pre class="slip-snapshot">{{ JSON.stringify(activeSlip.确认引用单 || activeSlip.审校引用单, null, 2) }}</pre>
        <div class="page-actions">
          <button class="btn" type="button" @click="activeSlip = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { createEntry, loadTranscriptDetail, listReviewSlips, runAction } from '@/api/backend-service'
import type { TranscriptDetail } from '@/api/backend-service'
import type { ActionResult } from '@/data/types'

type ReviewSlip = {
  id: number
  status: string
  审校编号: string
  申请编号: string
  释读稿ID: number
  古籍编号: string
  对照版本: string
  校勘结论: string
  实际确认校勘结论?: string | null
  状态: string
  受理状态: string
  记录类别: string
  办理资格: string
  接续责任: string
  冲突状态: string
  冲突说明: string
  新稿释读稿ID: number | null
  审校引用单: Record<string, unknown> | null
  确认引用单: Record<string, unknown> | null
  确认时间: string
}

type TranscriptDetailView = TranscriptDetail

const route = useRoute()
const router = useRouter()
const filters = reactive({ keyword: '', transcriptId: '', completedOnly: false })
const slips = ref<ReviewSlip[]>([])
const conclusions = ref<Record<number, string>>({})
const activeSlip = ref<ReviewSlip | null>(null)
const picked = ref<TranscriptDetailView | null>(null)
const pickedForm = reactive({ 校勘人: '', 校勘结论: '', 申请编号: '' })
const message = ref('')
const errorMessage = ref('')
const submitting = ref(false)

function canConfirm(slip: ReviewSlip) {
  if (slip.状态 === '已确认' || slip.status === '已撤回' || slip.冲突状态) return false
  // 普通比对记录没有受理状态，可直接按记录结论确认；绑定引用单的申请须处于受理中。
  if (slip.记录类别 === '普通比对记录' || !slip.审校编号) return true
  return slip.受理状态 === '受理中'
}

async function reload() {
  errorMessage.value = ''
  const keyword = filters.keyword.trim()
  const params: Record<string, string | number | boolean> = { include_pending: true }
  if (keyword.startsWith('APP-')) params.application_no = keyword
  else if (keyword) params.review_no = keyword
  if (filters.transcriptId) params.transcript_id = filters.transcriptId
  if (filters.completedOnly) params.include_pending = false
  try {
    slips.value = await listReviewSlips(params)
    for (const slip of slips.value) {
      if (!conclusions.value[slip.id]) conclusions.value[slip.id] = slip.校勘结论 || ''
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '引用单读取失败'
  }
}

async function loadPicked() {
  const raw = route.query.transcript
  if (!raw) return
  try {
    picked.value = await loadTranscriptDetail(Number(raw))
    filters.transcriptId = String(raw)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '引用稿详情读取失败'
  }
}

async function submitPicked() {
  if (!picked.value) return
  submitting.value = true
  errorMessage.value = ''
  message.value = ''
  try {
    const result: ActionResult = await createEntry('version_diff', {
      古籍编号: picked.value.古籍编号,
      对照版本: picked.value.对照版本,
      释读稿ID: String(picked.value.id),
      校勘人: pickedForm.校勘人,
      校勘结论: pickedForm.校勘结论,
      申请编号: pickedForm.申请编号,
    })
    if (!result.ok || !result.entry) {
      errorMessage.value = result.message
      return
    }
    const entry = result.entry
    message.value = `已生成审校引用单 ${entry.审校编号}（释读稿 #${entry.释读稿ID}，${entry.受理状态}）`
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '校勘申请提交失败'
  } finally {
    submitting.value = false
  }
}

async function confirmSlip(slip: ReviewSlip) {
  errorMessage.value = ''
  message.value = ''
  try {
    const result = await runAction('version_diff', slip.id, '确认校勘', {
      审校编号: slip.审校编号,
      校勘结论: conclusions.value[slip.id] ?? '',
    })
    if (!result.ok) {
      errorMessage.value = result.message
      // 冲突申请不能按旧稿确认，刷新后能看到办理资格与接续责任。
      await reload()
      return
    }
    message.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '确认校勘失败'
  }
}

function openSlip(slip: ReviewSlip) {
  activeSlip.value = slip
}

onMounted(async () => {
  await loadPicked()
  await reload()
})
</script>

<style scoped>
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; margin-left: 6px; }
.badge-conflict { background: #fee2e2; color: #991b1b; }
.review-meta { font-size: 12px; color: #334155; max-width: 260px; }
.muted { color: #94a3b8; }
.review-message { background: #dcfce7; border: 1px solid #bbf7d0; border-radius: 8px; padding: 10px 12px; font-size: 13px; }
.review-pick { background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 14px 16px; margin-bottom: 18px; }
.slip-snapshot { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px; font-size: 12px; max-height: 260px; overflow: auto; white-space: pre-wrap; }
.btn:disabled, .link:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
