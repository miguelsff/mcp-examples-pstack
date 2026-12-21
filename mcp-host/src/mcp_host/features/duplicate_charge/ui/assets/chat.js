const log = document.querySelector('#chat-log')
const clock = new Intl.DateTimeFormat('es-PE', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })

function latest() {
  log.scrollTop = log.scrollHeight
}

export function addMessage(role, text) {
  if (!['agent', 'customer'].includes(role) || typeof text !== 'string') return
  const row = document.createElement('div')
  row.className = 'entry ' + role
  const by = document.createElement('div')
  by.className = 'byline'
  const name = document.createElement('strong')
  name.textContent = role === 'agent' ? 'Agente' : 'Clienta'
  const time = document.createElement('time')
  const now = new Date()
  time.dateTime = now.toISOString()
  time.textContent = clock.format(now)
  by.append(name, time)
  const bubble = document.createElement('p')
  bubble.className = 'bubble'
  bubble.textContent = text
  row.append(by, bubble)
  log.append(row)
  requestAnimationFrame(latest)
}

export function setTyping(active) {
  document.querySelector('#typing')?.remove()
  if (!active) return
  const typing = document.createElement('div')
  typing.id = 'typing'
  typing.textContent = 'El agente está revisando tu solicitud…'
  log.append(typing)
  requestAnimationFrame(latest)
}

export function resetChat() {
  log.replaceChildren()
  document.querySelector('#chat-error').textContent = ''
  addMessage('agent', 'Hola, ¿en qué puedo ayudarte con tus movimientos?')
}
