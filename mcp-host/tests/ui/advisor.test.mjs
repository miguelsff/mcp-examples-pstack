import assert from 'node:assert/strict'
import test from 'node:test'
import { canConfirm, status } from '../../src/mcp_host/features/duplicate_charge/ui/assets/advisor.js'

const panel = {
  status: 'awaiting_confirmation', claim_id: 'REC-0020', can_confirm: true,
  verdict: 'confirmed', amount: '123.45', currency: 'PEN', masked_card: '•••• 0021',
  merchant_name: 'Comercio', pair: { original_id: 'a', disputed_id: 'b' },
  transactions: [
    { transaction_id: 'a', posted_at: '2025-10-11T18:25:00' },
    { transaction_id: 'b', posted_at: '2025-10-11T18:25:08' }
  ]
}

test('el aplazamiento conserva la confirmación privada', () => {
  assert(canConfirm(panel))
  assert.equal(status(panel)[1], 'Por confirmar')
  const deferred = { ...panel, deferred: true }
  assert(canConfirm(deferred))
  assert.equal(status(deferred)[1], 'Extorno aplazado')
})

test('un resultado incierto, resuelto o sin evidencia impide confirmar', () => {
  for (const patch of [
    { confirmation: 'in_flight' }, { confirmation: 'stale' }, { outcome_unknown: true },
    { can_confirm: false }, { verdict: 'inconclusive' }, { verdict: 'distinct' },
    { claim_id: null }, { pair: null }, { transactions: panel.transactions.slice(1) },
    { amount: '0.00' }, { masked_card: '••••' }, { reversal_id: 'EXT-1234' },
    { status: 'proposed' }, { status: 'reversed' }
  ]) assert.equal(canConfirm({ ...panel, ...patch }), false, JSON.stringify(patch))
})

test('la constancia se distingue del estado del aviso', () => {
  for (const [notification_status, text] of [
    ['sent', 'Aviso enviado'], ['failed', 'Aviso no enviado'], ['outcome_unknown', 'Aviso por verificar']
  ]) {
    const result = status({ status: 'reversed', reversal_id: 'EXT-1234', notification_status })
    assert.deepEqual(result.slice(1), ['Extorno realizado', 'EXT-1234 · ' + text])
  }
})
