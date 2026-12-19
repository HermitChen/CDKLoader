import { ApiError } from './api.js'

const POLL_INTERVAL_MS = 3000
const POLL_ATTEMPTS = 140

export async function completeRedemption(result, {
  request,
  startExportTask,
  onProgress,
  onStage,
  wait = (milliseconds) => new Promise((resolve) => window.setTimeout(resolve, milliseconds)),
}) {
  onProgress(result)
  if (result.delivery_type === 'redelivery') {
    onStage(result.message || 'CDK 已兑换，正在准备补发导出')
    await startExportTask(`/redeliveries/${result.id}/export`, result.task_token)
    const completed = { ...result, status: 'redelivery_completed' }
    onProgress(completed)
    return completed
  }

  const { id, task_token: token } = result
  if (result.status !== 'completed' && result.status !== 'failed') {
    onStage('正在验活并补位')
    for (let attempt = 0; attempt < POLL_ATTEMPTS; attempt += 1) {
      await wait(POLL_INTERVAL_MS)
      result = await request(`/redemptions/${id}?token=${encodeURIComponent(token)}`)
      onProgress(result)
      if (result.status === 'completed' || result.status === 'failed') break
    }
  }
  if (result.status === 'failed') throw new ApiError(result.error_message || '兑换失败')
  if (result.status !== 'completed') throw new ApiError('任务等待超时，请稍后使用原任务凭证查询。')

  await startExportTask(`/redemptions/${id}/export`, token)
  return result
}
