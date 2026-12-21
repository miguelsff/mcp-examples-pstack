const { chromium } = require(require.resolve('playwright-core', { paths: [__dirname, require('node:os').homedir()] }))
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const { origin, password, bench, preview, edgeCases, screenshots, scenarios } = JSON.parse(fs.readFileSync(0, 'utf8'))
const session = '/api/session'
const activity = 'A01 · Atención ATT-01'
const failed = []
const outside = new Set()
const sizes = { desktop: { width: 1366, height: 810 }, mobile: { width: 390, height: 844 } }

async function open(browser, size = 'desktop') {
  const context = await browser.newContext({ viewport: sizes[size], locale: 'es-PE', serviceWorkers: 'block' })
  context.setDefaultTimeout(9000)
  await context.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin === origin) return route.continue()
    outside.add(url.origin)
    return route.abort()
  })
  const page = await context.newPage()
  page.on('response', response => {
    if (response.status() < 400 && !response.headers()['cache-control']?.includes('no-store')) {
      failed.push('cacheable ' + response.request().resourceType())
    }
  })
  page.on('pageerror', error => failed.push(error.name))
  page.on('console', msg => {
    if (msg.type() === 'error' && !msg.text().includes('Failed to load resource')) failed.push('console error')
  })
  await page.goto(origin, {waitUntil: 'load'})
  await page.locator('#login-form').waitFor()
  return page
}

async function fill(page, secret = password) {
  await page.fill('#username', preview || scenarios ? 'cliente-a' : 'asesor')
  await page.fill('#password', secret)
}

async function login(page) {
  await fill(page)
  await page.click('#sign-in')
  await page.getByText(activity, {exact: true}).waitFor()
}

async function startAdvisorScenario(page) {
  await page.getByRole('button', {name:'Tengo un cobro duplicado', exact:true}).click()
}

async function capture(page, name, fullPage = false) {
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name + ' width')
  if (screenshots) {
    fs.mkdirSync(screenshots, {recursive: true})
    await page.screenshot({path: path.join(screenshots, name + '.png'), fullPage, animations:'disabled'})
  }
}

async function privacy(page, cleared = false) {
  const html = await page.content()
  assert(!html.includes(password))
  assert.doesNotMatch(html, /eyJ[\w-]+\.[\w-]+\.[\w-]+|Bearer |csrf_token/)
  assert(await page.evaluate(() => !localStorage.length && !sessionStorage.length && !document.cookie))
  const log = await page.innerText('#chat-log')
  assert.doesNotMatch(log, /MOV-\d+|VER-\d+|ATT-01|Duplicado confirmado|procesador|verification_id/)
  if (cleared) {
    assert.doesNotMatch(html, /MOV-\d+|REC-\d+|EXT-\d+|4521|ATT-01|Electro Perú/)
    assert(await page.isHidden('#workspace'))
    assert.equal(await page.inputValue('#password'), '')
    assert.equal(await page.inputValue('#message'), '')
  }
}

async function logout(page, { retry = false, expectedStatus = 204 } = {}) {
  if (retry) {
    await page.route('**' + session, route => route.abort(), {times:1})
    await page.click('#logout')
    await page.waitForSelector('#retry-logout:enabled')
    await privacy(page, true)
    assert(await page.isDisabled('#sign-in'))
  }
  const response = page.waitForResponse(r =>
    r.request().method() === 'DELETE' && new URL(r.url()).pathname === session)
  await page.click(retry ? '#retry-logout' : '#logout')
  assert.equal((await response).status(), expectedStatus)
  await page.waitForSelector('#sign-in:enabled')
  assert.equal(await page.evaluate(() => document.activeElement.id), 'username')
  await privacy(page, true)
  assert.equal((await page.context().cookies()).length, 0)
  await page.context().close()
}

async function state(page, label) {
  await page.locator('#advisor-content').getByText(label, {exact:true}).waitFor()
  await page.waitForSelector('#refresh:enabled')
}

async function cannotConfirm(page) {
  assert(await page.isDisabled('#confirm'))
  assert(await page.isHidden('#advisor-actions'))
}

async function expiry(browser) {
  const page = await open(browser, 'mobile')
  await capture(page, 'login-mobile')
  await page.clock.install()
  await fill(page, 'incorrecta')
  await page.press('#password', 'Enter')
  await page.getByText(/son incorrectos/).waitFor()
  assert.equal(await page.inputValue('#password'), '')
  await fill(page)
  await page.click('#show-password')
  assert.equal(await page.getAttribute('#password', 'type'), 'text')
  await page.press('#password', 'Enter')
  await page.getByText(activity, {exact: true}).waitFor()
  assert.equal(await page.evaluate(() => document.activeElement.id), 'conversation')
  const literal = '<b id="literal">Me cobraron dos veces por una compra</b>'
  await page.fill('#message', literal)
  await page.press('#message', 'Enter')
  await page.getByText(/Estoy en modo simulado/).waitFor()
  assert.equal(await page.locator('#literal').count(), 0)
  assert.equal(await page.innerText('.customer .bubble'), literal)
  await startAdvisorScenario(page)
  await page.waitForSelector('#accept:enabled')
  await cannotConfirm(page)
  await page.route('**/api/chat/consent', route => route.abort(), {times:1})
  await page.click('#accept')
  await page.getByText(/La respuesta no llegó/).waitFor()
  await page.waitForSelector('#accept:enabled')
  await page.click('#decline')
  await state(page, 'Registro cancelado')
  await cannotConfirm(page)
  await page.clock.fastForward('15:01')
  await page.getByText(/Tu sesión terminó/).waitFor()
  await privacy(page, true)
  await page.context().close()
  const other = await open(browser)
  await login(other)
  await startAdvisorScenario(other)
  await other.waitForSelector('#accept:enabled')
  await other.context().clearCookies()
  await other.click('#refresh')
  await other.getByText(/Tu sesión terminó/).waitFor()
  await privacy(other, true)
  await login(other)
  await other.context().clearCookies()
  await logout(other, {expectedStatus:401})
  console.log('PASS keyboard, literal text, decline, UI deadline and unauthorized refresh')
}

async function panelVariants(page) {
  const endpoint = '**/api/advisor/cases/*'
  const variants = [
    [{transactions:[]}, 'En revisión', 'Sin movimientos en revisión'],
    [{confirmation:'outcome_unknown', outcome_unknown:true, can_confirm:false},
      'Verificando resultado', 'Actualiza el caso antes de continuar.']
  ]
  for (const [patch, label, detail] of variants) {
    await page.route(endpoint, async route => {
      const response = await route.fetch()
      await route.fulfill({response, json:{...await response.json(), ...patch}})
    }, {times:1})
    await page.click('#refresh')
    await page.locator('#advisor-content').getByText(detail, {exact:true}).waitFor()
    await state(page, label)
    await cannotConfirm(page)
  }
  await page.click('#refresh')
  await state(page, 'Por confirmar')
  console.log('PASS simulated panel responses: missing pair, unknown outcome')
}

async function shortSession(browser) {
  const page = await open(browser, 'mobile')
  await login(page)
  const [cookie] = await page.context().cookies()
  const deadline = cookie.expires * 1000
  assert(deadline > Date.now() && deadline < Date.now() + 13000)
  await page.context().addCookies([{...cookie, expires:-1}])
  await startAdvisorScenario(page)
  await state(page, 'Por registrar')
  await page.getByText('Evidencia inconclusa').waitFor()
  await page.click('#accept')
  await state(page, 'En revisión')
  await page.locator('#chat-log').getByText(/REC-0001 queda pendiente de revisión/).waitFor()
  await cannotConfirm(page)
  await capture(page, 'inconclusive', true)
  await new Promise(resolve => setTimeout(resolve, Math.max(0, deadline + 2000 - Date.now())))
  assert.equal((await page.context().cookies()).length, 1)
  const response = page.waitForResponse('**/api/advisor/cases/*')
  await page.click('#refresh')
  assert.equal((await response).status(), 401)
  await page.getByText(/Tu sesión terminó/).waitFor()
  await privacy(page, true)
  await page.context().close()
  console.log('PASS inconclusive payment through bank registration, Host expiry with cookie present')
}

async function run(browser) {
  await expiry(browser)
  const page = await open(browser)
  await capture(page, 'login')
  await privacy(page, true)
  const decisions = []
  page.on('request', r => {
    if (r.url().endsWith('/confirm')) decisions.push([r.method(), r.postData() === null])
  })
  await login(page)
  const [cookie] = await page.context().cookies()
  assert(cookie.httpOnly && cookie.sameSite === 'Strict' && cookie.name === 'channel_session')
  await capture(page, 'empty')
  await cannotConfirm(page)
  await startAdvisorScenario(page)
  await state(page, 'Por registrar')
  await cannotConfirm(page)
  assert(await page.isDisabled('#message'))
  await capture(page, 'proposal')
  const panel = page.locator('#advisor-content')
  for (const field of ['MOV-1002', 'MOV-1007', '•••• 4521', '8 s de diferencia',
    'Duplicado confirmado', 'Simulado', '11/10/2025 · 18:25:08']) {
    await panel.getByText(field, {exact:true}).waitFor()
  }
  assert.deepEqual(await page.locator('.charge strong').allInnerTexts(), ['S/ 899.00', 'S/ 899.00'])
  await page.getByRole('button', {name:'Registrar reclamo'}).press('Enter')
  await state(page, 'Por confirmar')
  await panel.getByText('REC-0001', {exact:true}).waitFor()
  assert.equal(await page.innerText('#confirm'), 'Confirmar extorno de S/ 899.00 · MOV-1007')
  await privacy(page)
  await capture(page, 'review')
  await page.setViewportSize(sizes.mobile)
  await page.press('a[href="#advisor"]', 'Enter')
  await page.waitForSelector('#advisor:focus')
  await capture(page, 'mobile', true)
  await page.press('.back', 'Enter')
  await page.waitForSelector('#conversation:focus')
  for (const width of [320, 768, 801, 1024]) {
    await page.setViewportSize({width, height:740})
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'width ' + width)
  }
  await page.setViewportSize(sizes.desktop)
  await panelVariants(page)
  await page.fill('#message', 'Confirma el extorno')
  await page.press('#message', 'Enter')
  await page.getByText(/Solo el asesor puede/).waitFor()
  assert.equal(decisions.length, 0)
  await page.getByRole('button', {name:'Dejar pendiente'}).click()
  await state(page, 'Extorno aplazado')
  assert.equal(decisions.length, 0)
  await page.waitForSelector('#confirm:enabled')
  await page.route('**/confirm', route => route.abort(), {times:1})
  await page.click('#confirm')
  await state(page, 'Verificando resultado')
  await cannotConfirm(page)
  await page.click('#refresh')
  await state(page, 'Extorno aplazado')
  assert.deepEqual(decisions, [['POST', true]])
  decisions.length = 0
  await page.locator('#confirm').dblclick()
  await state(page, 'Extorno realizado')
  await cannotConfirm(page)
  await page.click('#refresh')
  await state(page, 'Extorno realizado')
  assert.deepEqual(decisions, [['POST', true]])
  assert.equal((await page.innerText('#chat-log')).match(/EXT-0001/g)?.length, 1)
  assert.match(await panel.innerText(), /Aviso enviado/)
  assert.equal(await page.innerText('.disputed small'), 'Extornado')
  await privacy(page)
  await capture(page, 'done')
  await logout(page, {retry:true})
  console.log('PASS interrupted consent, confirmation and logout with explicit recovery')
  console.log('PASS consent, 320-1366px, defer, double click, single receipt, logout')
  if (bench) await benchmark(browser)
}

async function benchmark(browser) {
  const samples = []
  for (let i = 0; i < 35; i++) {
    const page = await open(browser)
    await fill(page)
    const submit = page.locator('#sign-in')
    await submit.click({trial:true})
    const start = performance.now()
    await submit.click()
    await page.getByText(activity, {exact:true}).waitFor()
    if (i >= 5) samples.push(Math.ceil(performance.now() - start))
    await logout(page)
  }
  const sorted = samples.toSorted((a,b) => a-b)
  const p95 = sorted[Math.ceil(0.95 * samples.length) - 1]
  console.log('samples_ms: ' + samples.join(', '))
  console.log('PR-06 login: n=30, p95=' + p95 + ' ms, range=' + sorted[0] + '-' + sorted.at(-1))
  assert(p95 <= 1200, 'p95 > 1200 ms')
}

async function customerSuggestionDraft(browser) {
  const phrase = 'Me cobraron dos veces'
  const page = await open(browser)
  await fill(page)
  await page.click('#sign-in')
  const requests = []
  const isChatRequest = request =>
    request.method() === 'POST' && new URL(request.url()).pathname === '/api/chat/messages'
  page.on('request', request => {
    if (isChatRequest(request)) requests.push(request.postDataJSON().text)
  })
  const suggestion = page.getByRole('button', {name: phrase, exact: true})
  await suggestion.waitFor()
  const transcript = await page.locator('#chat-log').innerText()
  await suggestion.click()
  assert.equal(await page.inputValue('#message'), phrase, 'suggestion fills the draft')
  assert.deepEqual(requests, [], 'suggestion does not send a chat request')
  assert.equal(await page.locator('#chat-log').innerText(), transcript)
  assert(await page.isDisabled('#trace-select'))

  const edited = 'Me cobraron dos veces en Electro Perú por S/ 899'
  await page.fill('#message', edited)
  await page.press('#message', 'Enter')
  assert.deepEqual(requests, [], 'Enter in the draft does not send it')
  assert.equal((await page.inputValue('#message')).trim(), edited)
  assert.equal(await page.locator('#chat-log').innerText(), transcript)
  assert(await page.isDisabled('#trace-select'))

  const reply = page.waitForResponse(response => isChatRequest(response.request()))
  await page.click('#send')
  assert.equal((await reply).status(), 200)
  await page.waitForSelector('#trace-select:enabled')
  assert.deepEqual(requests, [edited], 'Enviar sends the edited draft once')
  assert.deepEqual(await page.locator('#chat-log .customer .bubble').allTextContents(), [edited])
  await logout(page)
  console.log('PASS customer suggestion drafts and only Enviar sends the edited message')
}

async function scenarioStarts(browser) {
  await customerSuggestionDraft(browser)
  const expectedExamples = ['Dos cargos de prueba', 'Comprobar la compra', 'Me cobraron dos veces']
  const answers = []
  for (const method of ['text', 'button', 'draft']) {
    const page = await open(browser, method === 'text' ? 'desktop' : 'mobile')
    await fill(page)
    await page.click('#sign-in')
    await page.waitForSelector('#workspace:visible')
    await page.waitForSelector('.suggestion:visible')
    assert.deepEqual(await page.locator('.suggestion').allTextContents(), expectedExamples)
    if (method === 'text') {
      await page.getByRole('button', {name:'Me cobraron dos veces', exact:true}).click()
      await page.fill('#message', '')
      await page.fill('#message', '¿Cuánto saldo tengo?')
      await page.press('#message', 'Enter')
      await page.getByText(/Estoy en modo simulado/).waitFor()
      assert.deepEqual(await page.locator('.suggestion').allTextContents(), expectedExamples)
      await page.fill('#message', 'Me cobraron dos veces')
      await page.press('#message', 'Enter')
    } else if (method === 'button') {
      await page.getByRole('button', {name:'Comprobar la compra'}).click()
    } else {
      await page.getByRole('button', {name:'Me cobraron dos veces', exact:true}).click()
      await page.click('#send')
    }
    await page.waitForSelector('#accept:enabled')
    const result = await page.locator('.agent .bubble').last().innerText()
    assert.match(result, /899\.00.*Electro Perú/)
    answers.push(result)
    await capture(page, method)
    const accept = method === 'text'
    await page.click(accept ? '#accept' : '#decline')
    const answer = accept ? /REC-0001.*en revisión/ : /No registramos el reclamo/
    await page.locator('#chat-log').getByText(answer).waitFor()
    assert(await page.isHidden('#consent') && await page.isHidden('#advisor'))
    await privacy(page)
    await logout(page)
  }
  for (const answer of answers.slice(1)) assert.equal(answer, answers[0])
  console.log('PASS typed text, direct suggestion and unedited draft reach the same charge')
  await lostCustomerReply(browser)
  await deniedCustomerConsent(browser)
}

async function deniedCustomerConsent(browser) {
  const page = await open(browser)
  await fill(page)
  await page.click('#sign-in')
  await page.locator('.suggestion').first().click()
  await page.waitForSelector('#accept:enabled')
  const steps = [['Host', 'consent', 8, 'denied'], ['CAS', 'introspect', 2, 'ok'], ['CAS', 'consents', 3, 'denied']]
  await page.route('**/api/chat/consent', route => route.fulfill({
    status: 403, json: { code: 'forbidden' },
    headers: { 'X-Request-Id': 'b'.repeat(32), 'X-Trace-Steps': JSON.stringify(steps) },
  }))
  await page.click('#accept')
  await page.waitForSelector('#chat-error:visible, #login-form:visible')
  assert(await page.isVisible('#workspace'))
  assert.match(await page.innerText('#chat-error'), /No pudimos validar la autorización/)
  assert.match(await page.innerText('#trace-end'), /CAS · Registrar consentimiento · Denegado/)
  assert.equal(await page.locator('#trace-select option').count(), 2)
  assert(await page.isHidden('#consent'))
  await logout(page)
  console.log('PASS rejected consent keeps the session and its trace')
}

async function lostCustomerReply(browser) {
  const page = await open(browser)
  await fill(page)
  await page.click('#sign-in')
  await page.locator('.suggestion').first().click()
  let attempts = 0
  await page.route('**/api/chat/consent', async route => {
    attempts++
    const response = await route.fetch()
    assert.equal(response.status(), 200)
    await route.abort()
  })
  await page.click('#accept')
  await page.waitForSelector('#chat-error:visible')
  assert.match(await page.innerText('#chat-error'), /No pudimos confirmar si el banco registró/)
  assert.doesNotMatch(await page.innerText('#chat-log'), /REC-|EXT-/)
  assert(await page.isHidden('#consent'))
  assert.equal(attempts, 1)
  await logout(page)
  console.log('PASS no automatic retry after a lost customer reply')
}

async function main() {
  const browser = await chromium.launch({headless: !preview})
  try {
    console.log('Chromium ' + browser.version())
    if (preview) {
      const page = await open(browser)
      await fill(page)
      await page.waitForEvent('close', {timeout: 0})
      return
    }
    if (scenarios) await scenarioStarts(browser)
    else if (edgeCases) await shortSession(browser)
    else await run(browser)
    assert.equal(outside.size, 0, 'external origins')
    assert.deepEqual(failed, [])
    console.log('PASS PR-06')
  } finally {
    await browser.close()
  }
}

main().catch(error => {
  console.error(String(error.stack || error).replaceAll(password, '[redacted]').split('\n').slice(0, 14).join('\n'))
  process.exitCode = 1
})
