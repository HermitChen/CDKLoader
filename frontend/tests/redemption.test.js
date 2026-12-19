import assert from 'node:assert/strict'
import test from 'node:test'
import { completeRedemption } from '../src/redemption.js'

function workflow(responses = []) {
  const calls = { requests: [], exports: [], waits: [], progress: [], stages: [] }
  const options = {
    request: async (path) => {
      calls.requests.push(path)
      assert.ok(responses.length, 'Unexpected progress request')
      return responses.shift()
    },
    startExportTask: async (path, token) => { calls.exports.push({ path, token }) },
    wait: async (milliseconds) => { calls.waits.push(milliseconds) },
    onProgress: (result) => { calls.progress.push(result.status) },
    onStage: (stage) => { calls.stages.push(stage) },
  }
  return { calls, options }
}

const initial = { id: 'first-redemption', task_token: 'first-token', status: 'processing' }

test('a slow first redemption polls every three seconds then exports the original task once', async () => {
  const { calls, options } = workflow([{ status: 'processing' }, { status: 'completed' }])
  await completeRedemption(initial, options)
  assert.deepEqual(calls.waits, [3000, 3000])
  assert.deepEqual(calls.requests, [
    '/redemptions/first-redemption?token=first-token',
    '/redemptions/first-redemption?token=first-token',
  ])
  assert.deepEqual(calls.exports, [{ path: '/redemptions/first-redemption/export', token: 'first-token' }])
  assert.deepEqual(calls.progress, ['processing', 'processing', 'completed'])
})

test('an immediately completed redemption uses the same export path without polling', async () => {
  const { calls, options } = workflow()
  await completeRedemption({ ...initial, status: 'completed' }, options)
  assert.deepEqual(calls.requests, [])
  assert.deepEqual(calls.waits, [])
  assert.deepEqual(calls.exports, [{ path: '/redemptions/first-redemption/export', token: 'first-token' }])
})

test('only an explicit redelivery response exports a redelivery', async () => {
  const { calls, options } = workflow()
  const result = await completeRedemption({
    id: 'second-request', task_token: 'second-token', delivery_type: 'redelivery', status: 'redelivery_ready',
  }, options)
  assert.equal(result.status, 'redelivery_completed')
  assert.deepEqual(calls.requests, [])
  assert.deepEqual(calls.exports, [{ path: '/redeliveries/second-request/export', token: 'second-token' }])
})

test('failed validation never exports', async () => {
  const { calls, options } = workflow([{ status: 'failed', error_message: '库存不足' }])
  await assert.rejects(completeRedemption(initial, options), /库存不足/)
  assert.deepEqual(calls.exports, [])
})

test('a timeout stops polling without submitting another redemption or exporting', async () => {
  const { calls, options } = workflow(Array.from({ length: 140 }, () => ({ status: 'processing' })))
  await assert.rejects(completeRedemption(initial, options), /任务等待超时/)
  assert.equal(calls.requests.length, 140)
  assert.ok(calls.waits.every((delay) => delay === 3000))
  assert.deepEqual(calls.exports, [])
})

test('an export failure is reported without falling back to redelivery', async () => {
  const { calls, options } = workflow([{ status: 'completed' }])
  options.startExportTask = async (path) => {
    calls.exports.push(path)
    throw new Error('导出失败')
  }
  await assert.rejects(completeRedemption(initial, options), /导出失败/)
  assert.deepEqual(calls.exports, ['/redemptions/first-redemption/export'])
  assert.equal(calls.requests.length, 1)
})
