<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button
          v-if="meta.key === 'tracking_device'"
          class="btn"
          data-testid="open-batch-recycle"
          type="button"
          @click="openBatchRecycle"
        >
          批量回收
        </button>
        <button
          v-if="meta.key === 'location_record'"
          class="btn"
          data-testid="open-backfill"
          type="button"
          @click="openBackfill"
        >
          补传登记
        </button>
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showBatch" class="modal-backdrop" data-testid="batch-modal">
      <form class="modal" @submit.prevent="submitBatch">
        <h3>批量回收（限同一外勤队）</h3>
        <label class="create-field">
          <span>所属外勤队</span>
          <input v-model="batchTeam" data-testid="batch-team" required placeholder="如：外勤一队" />
        </label>
        <label class="create-field">
          <span>设备编号（每行一个，他队设备将被拒绝）</span>
          <textarea
            v-model="batchDeviceText"
            class="batch-textarea"
            data-testid="batch-devices"
            rows="4"
            required
            placeholder="D01&#10;D03&#10;D08"
          ></textarea>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showBatch = false">取消</button>
          <button class="btn primary" data-testid="submit-batch" type="submit" :disabled="batchRunning">
            {{ batchRunning ? '提交中…' : '提交批量回收' }}
          </button>
        </div>
        <div v-if="batchReceipt" class="receipt" data-testid="batch-receipt">
          <p><strong>批次 {{ batchReceipt.batch_id }} · {{ batchReceipt.状态 }}</strong></p>
          <p>{{ batchReceipt.message }}</p>
          <table class="data-table">
            <thead>
              <tr><th>设备编号</th><th>结果</th><th>说明</th></tr>
            </thead>
            <tbody>
              <tr v-for="item in batchReceipt.items" :key="item.设备编号">
                <td>{{ item.设备编号 }}</td>
                <td>{{ item.结果 }}</td>
                <td>{{ item.说明 }}</td>
              </tr>
            </tbody>
          </table>
          <p v-if="batchReceipt.待继续回收.length">
            待继续回收：{{ batchReceipt.待继续回收.join('、') }}，核对设备编号后可重新提交批次。
          </p>
        </div>
      </form>
    </div>

    <div v-if="showBackfill" class="modal-backdrop" data-testid="backfill-modal">
      <form class="modal" @submit.prevent="submitBackfillForm">
        <h3>补传登记</h3>
        <label class="create-field">
          <span>设备编号</span>
          <input v-model="backfillDevice" data-testid="backfill-device" required placeholder="如：D03" />
        </label>
        <div v-for="(sample, index) in backfillSamples" :key="index" class="backfill-row">
          <input
            v-model="sample.记录时间"
            :data-testid="`backfill-time-${index}`"
            required
            placeholder="记录时间，如 2026-11-20 08:00"
          />
          <input v-model="sample.经纬度" :data-testid="`backfill-coord-${index}`" required placeholder="经纬度" />
          <input v-model="sample.海拔高度" :data-testid="`backfill-alt-${index}`" required placeholder="海拔高度" />
          <button
            v-if="backfillSamples.length > 1"
            class="btn ghost"
            type="button"
            @click="backfillSamples.splice(index, 1)"
          >
            删除
          </button>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" @click="addBackfillRow">添加样点</button>
          <button class="btn" type="button" @click="showBackfill = false">取消</button>
          <button class="btn primary" data-testid="submit-backfill" type="submit" :disabled="backfillRunning">
            {{ backfillRunning ? '提交中…' : '提交补传' }}
          </button>
        </div>
        <div v-if="backfillResults.length" class="receipt" data-testid="backfill-results">
          <p><strong>{{ backfillMessage }}</strong></p>
          <table class="data-table">
            <thead>
              <tr><th>记录时间</th><th>判定</th><th>说明</th><th>归属</th></tr>
            </thead>
            <tbody>
              <tr v-for="(item, index) in backfillResults" :key="index">
                <td>{{ item.记录时间 }}</td>
                <td>{{ item.判定 }}</td>
                <td>{{ item.说明 }}</td>
                <td>{{ item.归属.回收批次 || item.归属.回收方式 || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  submitBackfill,
  submitRecycleBatch,
} from '@/api/backend-service'
import type { BackfillVerdict, EntryRow, RecycleBatch } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

// 批量回收（追踪设备）：同一外勤队一批设备，回执展示逐台结算结果。
const showBatch = ref(false)
const batchRunning = ref(false)
const batchTeam = ref('')
const batchDeviceText = ref('')
const batchReceipt = ref<RecycleBatch | null>(null)

function openBatchRecycle() {
  batchTeam.value = ''
  batchDeviceText.value = ''
  batchReceipt.value = null
  errorMessage.value = ''
  showBatch.value = true
}

async function submitBatch() {
  batchRunning.value = true
  errorMessage.value = ''
  try {
    const deviceNos = batchDeviceText.value
      .split(/[\s,，、;；]+/)
      .map((item) => item.trim())
      .filter(Boolean)
    const result = await submitRecycleBatch(batchTeam.value.trim(), deviceNos)
    if (!result.ok) throw new Error(result.message)
    batchReceipt.value = result.batch
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '批量回收失败'
  } finally {
    batchRunning.value = false
  }
}

// 补传登记（位置记录）：以回收批次回执为依据判定样点可登记还是人工核对。
const showBackfill = ref(false)
const backfillRunning = ref(false)
const backfillDevice = ref('')
const backfillSamples = ref<Record<string, string>[]>([])
const backfillResults = ref<BackfillVerdict[]>([])
const backfillMessage = ref('')

function openBackfill() {
  backfillDevice.value = ''
  backfillSamples.value = [{ 记录时间: '', 经纬度: '', 海拔高度: '' }]
  backfillResults.value = []
  backfillMessage.value = ''
  errorMessage.value = ''
  showBackfill.value = true
}

function addBackfillRow() {
  backfillSamples.value.push({ 记录时间: '', 经纬度: '', 海拔高度: '' })
}

async function submitBackfillForm() {
  backfillRunning.value = true
  errorMessage.value = ''
  try {
    const result = await submitBackfill(backfillDevice.value.trim(), backfillSamples.value)
    if (!result.ok) throw new Error(result.message)
    backfillResults.value = result.results
    backfillMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补传登记失败'
  } finally {
    backfillRunning.value = false
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
