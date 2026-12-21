import { claimId, nonempty } from './api.js'

const sources = new Map([
  ['mock', 'Simulado'], ['template', 'Plantilla'], ['ollama', 'Ollama'], ['foundry', 'Foundry']
])

function node(tag, cls, text) {
  const el = document.createElement(tag)
  el.className = cls
  if (text != null) el.textContent = String(text)
  return el
}

function icon(name) {
  const ns = 'http://www.w3.org/2000/svg'
  const svg = document.createElementNS(ns, 'svg')
  svg.classList.add('icon')
  svg.setAttribute('aria-hidden', 'true')
  const use = document.createElementNS(ns, 'use')
  use.setAttribute('href', '#i-' + name)
  svg.append(use)
  return svg
}

function labeled(tag, cls, symbol, text) {
  const field = node(tag, cls)
  field.append(icon(symbol), document.createTextNode(text))
  return field
}

function money(panel) {
  return (panel.currency === 'PEN' ? 'S/' : panel.currency) + ' ' + panel.amount
}

function charges(panel) {
  if (!panel?.pair || !Array.isArray(panel.transactions) || panel.transactions.length !== 2) return []
  const ids = [panel.pair.original_id, panel.pair.disputed_id]
  if (ids[0] === ids[1] || ids.some(id => typeof id !== 'string' || !id.trim())) return []
  const entries = ids.map(id => panel.transactions.find(tx => tx?.transaction_id === id))
  return entries.every(tx => typeof tx?.posted_at === 'string' &&
    /^\d{4}-\d{2}-\d{2}T\d\d:\d\d:\d\d/.test(tx.posted_at)) ? entries : []
}

export function canConfirm(panel) {
  return panel?.status === 'awaiting_confirmation' && panel.can_confirm === true &&
    panel.verdict === 'confirmed' && !panel.outcome_unknown && !panel.confirmation &&
    !panel.reversal_id && claimId(panel.claim_id) && charges(panel).length === 2 &&
    /^[A-Z]{3}$/.test(panel.currency) && /^\d+\.\d{2}$/.test(panel.amount) &&
    Number(panel.amount) > 0 && nonempty(panel.merchant_name) && /^•••• \d{4}$/.test(panel.masked_card)
}

export function status(panel) {
  if (panel.outcome_unknown || ['in_flight', 'outcome_unknown'].includes(panel.confirmation) ||
      ['registering', 'registration_unknown'].includes(panel.status)) {
    return ['warn', 'Verificando resultado', 'Actualiza el caso antes de continuar.']
  }
  if (panel.confirmation === 'stale') return ['warn', 'Requiere revisión', 'Verifica el estado actual del reclamo.']
  if (panel.status === 'reversed') {
    const notice = {sent: 'Aviso enviado', failed: 'Aviso no enviado', outcome_unknown: 'Aviso por verificar'}
    return ['done', 'Extorno realizado', [panel.reversal_id, notice[panel.notification_status]].filter(Boolean).join(' · ')]
  }
  if (panel.status === 'resolved_no_duplicate') return ['done', 'Compras distintas', 'Reclamo cerrado sin extorno.']
  if (panel.status === 'expired') return ['warn', 'Propuesta vencida', 'Envía otro mensaje para revisar los cargos.']
  if (panel.status === 'declined') return ['quiet-state', 'Registro cancelado', 'La clienta no aceptó el registro.']
  if (panel.status === 'proposed') return ['wait', 'Por registrar', 'Falta la aceptación de la clienta.']
  if (canConfirm(panel)) return ['warn', panel.deferred ? 'Extorno aplazado' : 'Por confirmar', 'Revisa el segundo cargo antes de confirmar.']
  return ['quiet-state', 'En revisión', 'Sin autorización de extorno.']
}

function showEmpty(content, message) {
  const blank = node('div', 'empty')
  const preview = node('span', 'preview')
  preview.append(icon('list'), icon('check'))
  blank.append(preview, node('h3', '', 'Sin movimientos en revisión'), node('p', '', message))
  content.append(blank)
}

function showPayments(content, panel, entries) {
  const payment = node('div', 'payment')
  const merchant = node('div', 'merchant')
  const title = node('div', 'merchant-title')
  title.append(node('h3', '', panel.merchant_name), labeled('span', 'card', 'card', panel.masked_card))
  const avatar = node('span', 'merchant-icon')
  avatar.append(icon('store'))
  merchant.append(avatar, title)
  if (Number.isFinite(panel.seconds_apart)) {
    merchant.append(labeled('span', 'elapsed', 'timer', panel.seconds_apart + ' s de diferencia'))
  }
  payment.append(merchant)
  entries.forEach((tx, index) => {
    const date = tx.posted_at.slice(0, 10).split('-').reverse().join('/')
    const row = node('div', 'charge' + (index === 1 ? ' disputed' : ''))
    const data = node('div', 'charge-label')
    const secondary = panel.status === 'reversed' ? 'Extornado' : 'En disputa'
    data.append(node('b', '', tx.transaction_id), node('small', '', index ? secondary : 'Original'))
    const time = node('time', '', date + ' · ' + tx.posted_at.slice(11, 19))
    time.dateTime = tx.posted_at
    row.append(data, time, node('strong', '', money(panel)))
    payment.append(row)
  })
  content.append(payment)
}

export function renderAdvisor(panel, busy = false) {
  const content = document.querySelector('#advisor-content')
  const actions = document.querySelector('#advisor-actions')
  const confirm = document.querySelector('#confirm')
  const defer = document.querySelector('#defer')
  const eligible = canConfirm(panel)
  actions.hidden = !eligible
  confirm.disabled = busy || !eligible
  defer.disabled = busy || !eligible || Boolean(panel?.deferred)
  confirm.textContent = eligible ? 'Confirmar extorno de ' + money(panel) + ' · ' + panel.pair.disputed_id : ''
  defer.textContent = panel?.deferred ? 'Pendiente' : 'Dejar pendiente'
  content.replaceChildren()
  if (!panel) return showEmpty(content, 'Cuando la clienta envíe un mensaje, verás aquí los cargos y la evidencia de pago.')
  const [tone, label, detail] = status(panel)
  const meta = node('div', 'case-state')
  const state = node('span', 'state ' + tone, label)
  const info = node('div', 'state-info')
  info.append(state)
  if (panel.claim_id) info.append(node('strong', '', panel.claim_id))
  meta.append(info)
  if (detail) meta.append(node('p', '', detail))
  content.append(meta)
  const entries = charges(panel)
  if (!entries.length) {
    if (!panel.outcome_unknown) showEmpty(content, panel.status === 'needs_amount'
      ? 'Indica el comercio, la fecha o el importe en el chat.' : 'No hay un par de cargos para comparar.')
    return
  }
  showPayments(content, panel, entries)
  const proof = node('div', 'proof')
  const verdict = panel.verdict === 'confirmed' ? ['done', 'check', 'Duplicado confirmado']
    : panel.verdict === 'distinct' ? ['quiet-state', 'info', 'Compras distintas']
    : ['warn', 'clock', 'Evidencia inconclusa']
  proof.append(node('span', '', 'Evidencia de pago'), labeled('strong', verdict[0], verdict[1], verdict[2]))
  content.append(proof)
  if (panel.summary) {
    const summary = node('div', 'summary')
    const title = labeled('h3', '', 'spark', panel.status === 'reversed' ? 'Resumen inicial' : 'Resumen del caso')
    title.append(node('small', 'source', sources.get(panel.source) ?? 'Sin origen'))
    summary.append(title, node('p', '', panel.summary))
    content.append(summary)
  }
}
