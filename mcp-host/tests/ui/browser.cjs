const { chromium } = require(require.resolve('playwright-core', { paths: [__dirname, require('node:os').homedir()] }))
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const { origin, password, readPassword, preview, screenshots, scenarios, testGatewayRejection } = JSON.parse(fs.readFileSync(0, 'utf8'))
const session = '/api/session'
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

async function fill(page, username = "cliente-a") {
  await page.fill('#username', username)
  await page.fill('#password', username === 'cliente-a' ? password : readPassword)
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
  assert(!html.includes(password) && !html.includes(readPassword))
  assert.doesNotMatch(html, /eyJ[\w-]+\.[\w-]+\.[\w-]+|Bearer |csrf_token/)
  assert(await page.evaluate(() => !localStorage.length && !sessionStorage.length && !document.cookie))
  const log = await page.innerText('#chat-log')
  assert.doesNotMatch(log, /MOV-\d+|VER-\d+|ATT-01|Duplicado confirmado|procesador|verification_id/)
  if (cleared) {
    assert.doesNotMatch(html, /MOV-\d+|REC-\d+|4521|ATT-01|Electro Perú/)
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

async function customerDemo(browser) {
  for (const [name, size] of [['cliente-a', 'desktop'], ['cliente-b', 'mobile']]) {
    const page = await open(browser, size)
    await fill(page, name)
    await page.click('#sign-in')
    await page.getByRole('button', {name:'Tengo un cobro duplicado', exact:true}).click()
    if (name === 'cliente-a') {
      await page.click('#accept')
      await page.locator('#chat-log').getByText(/REC-0001.*en revisión/).waitFor()
    } else {
      await page.locator('#chat-log').getByText(/¿Puedes indicar/).waitFor()
      await page.fill('#message', 'S/ 35')
      await page.click('#send')
      await page.locator('#chat-log').getByText(/distintas/).waitFor()
    }
    assert(await page.isHidden('#consent'))
    await page.waitForSelector('#trace-select:enabled')
    await privacy(page)
    await capture(page, name, true)
    await logout(page, {retry: name === 'cliente-b'})
    console.log('PASS ' + name)
  }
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
    assert(await page.isHidden('#consent'))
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
  assert.doesNotMatch(await page.innerText('#chat-log'), /REC-/)
  assert(await page.isHidden('#consent'))
  assert.equal(attempts, 1)
  await logout(page)
  console.log('PASS no automatic retry after a lost customer reply')
}

async function gatewayRejection(browser) {
  const page = await open(browser)
  await fill(page)
  await page.click('#sign-in')
  await page.getByRole('button', {name: 'Tengo un cobro duplicado', exact: true}).click()
  await page.waitForSelector('#chat-error:visible')
  assert.equal(await page.innerText('#trace-end'),
    'Último paso: Gateway · Límite de tamaño de la petición · detect_duplicates · Denegado')
  assert.match(await page.innerText('#trace-id'), /^[a-f0-9]{32}$/)
  const steps = await page.innerText('#trace-steps')
  assert.match(steps, /Ejecución · get_transactions/)
  assert.doesNotMatch(steps, /Ejecución · detect_duplicates|MOV-1002|Electro Perú/)
  await privacy(page)
  await logout(page)
  console.log('PASS real Gateway body limit ends the trace before detection')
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
    if (testGatewayRejection) await gatewayRejection(browser)
    else if (scenarios) await scenarioStarts(browser)
    else await customerDemo(browser)
    assert.equal(outside.size, 0, 'external origins')
    assert.deepEqual(failed, [])
    console.log('PASS customer chat')
  } finally {
    await browser.close()
  }
}

main().catch(error => {
  console.error(String(error.stack || error).replaceAll(password, '[redacted]').replaceAll(readPassword, '[redacted]').split('\n').slice(0, 14).join('\n'))
  process.exitCode = 1
})
