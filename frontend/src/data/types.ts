/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

/** 批量回收批次回执与逐台结算明细。 */
export type RecycleBatchItem = {
  设备编号: string
  结果: string
  说明: string
  回收时间?: string
  回收批次?: string
  补传受理截止?: string
  可继续回收?: boolean
}

export type RecycleBatch = {
  batch_id: string
  外勤队: string
  提交时间: string
  状态: string
  设备总数: number
  本次回收: number
  此前已回收: number
  未结清: number
  待继续回收: string[]
  items: RecycleBatchItem[]
  备注?: string
  message?: string
}

export type RecycleBatchResult = {
  ok: boolean
  message: string
  batch: RecycleBatch | null
}

/** 补传样点判定结果与归属。 */
export type BackfillVerdict = {
  设备编号: string
  记录时间: string
  判定: string
  说明: string
  归属: {
    设备编号: string
    所属外勤队?: string | null
    回收方式?: string | null
    回收批次?: string | null
    回收时间?: string | null
  }
  entry_id?: number
  关联记录?: number
}

export type BackfillResult = {
  ok: boolean
  message: string
  results: BackfillVerdict[]
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
