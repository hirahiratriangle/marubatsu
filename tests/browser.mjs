// 画面を動かす道具。要件の D10（枠つきの携帯の画面）と D12（マウスの画面）を作る。
// 外部のパッケージは使わず、Chrome を --remote-debugging-pipe で動かす。
//
//   const server = await serve('app')                 // D10 の配り方。{ sandbox: false } で sandbox だけを外す（A12）
//   const browser = await launch()                    // Chrome がない・起動しないときは例外
//   const page = await browser.open(server.url, { screen: 'phone', random: [0, 0.5] })
//   await page.tap('#play')
//   await page.waitFor(() => document.querySelector('#status').textContent.includes('あなたの番'))
//   await browser.close(); await server.close()
import { spawn } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import { extname, join } from 'node:path'
import { inflateSync } from 'node:zlib'

const LIMIT = 30_000 // Chrome が応えないまま止まらないようにする（ミリ秒）
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png' }

// D10 の配り方。dir の中身を /a/b/ の下に置き、ほかの道は 404
export async function serve(dir, { sandbox = true } = {}) {
  const server = createServer((request, response) => {
    const origin = `http://${request.headers.host}`
    const headers = {
      'Content-Security-Policy': `${sandbox ? 'sandbox allow-scripts; ' : ''}default-src 'self' ${origin}; script-src 'self' ${origin} 'unsafe-inline'; style-src 'self' ${origin} 'unsafe-inline'; img-src 'self' ${origin} data:; connect-src 'none'; frame-ancestors 'self'`,
      'X-Content-Type-Options': 'nosniff',
      'X-Frame-Options': 'DENY',
      'Referrer-Policy': 'same-origin',
      'Cross-Origin-Opener-Policy': 'same-origin',
    }
    const { pathname } = new URL(request.url, origin) // .. は、ここで取り除かれる
    const name = pathname === '/a/b/' ? 'index.html' : pathname.startsWith('/a/b/') ? pathname.slice(5) : null
    let body = null
    try {
      if (name) body = readFileSync(join(dir, name))
    } catch { /* ないファイルは 404 */ }
    response.writeHead(body ? 200 : 404, { ...headers, 'Content-Type': (body && TYPES[extname(name)]) || 'text/plain; charset=utf-8' })
    response.end(body ?? 'not found')
  })
  await new Promise((resolve, reject) => server.once('error', reject).listen(0, '127.0.0.1', resolve))
  return {
    url: `http://127.0.0.1:${server.address().port}/a/b/`,
    close: () => new Promise((resolve) => { server.close(resolve); server.closeAllConnections() }),
  }
}

export async function launch() {
  const profile = mkdtempSync(join(tmpdir(), 'marubatsu-chrome-'))
  const chrome = spawn(process.env.CHROME || process.env.CHROME_BIN || 'google-chrome', [
    '--headless=new', '--no-sandbox', '--remote-debugging-pipe', `--user-data-dir=${profile}`,
    '--no-first-run', '--disable-background-networking', '--disable-dev-shm-usage', '--force-color-profile=srgb',
    // D12 の (hover: hover) を true にする。携帯の扱いの画面では false のまま
    '--blink-settings=primaryHoverType=2,availableHoverTypes=2,primaryPointerType=4,availablePointerTypes=4',
  ], { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] })

  const waiting = new Map()
  const listeners = new Set()
  let lastId = 0
  let gone = null
  const fail = (why) => {
    gone ??= new Error(why)
    for (const { reject } of waiting.values()) reject(gone)
    waiting.clear()
  }
  const exited = new Promise((resolve) => {
    chrome.once('error', (error) => { fail(`Chrome を起動できない：${error.message}`); resolve() })
    chrome.once('exit', (code) => { fail(`Chrome が終わった（${code}）`); resolve() })
  })
  const [, , , toChrome, fromChrome] = chrome.stdio
  toChrome.on('error', () => {})
  fromChrome.on('error', () => {})

  let rest = Buffer.alloc(0)
  fromChrome.on('data', (chunk) => {
    rest = Buffer.concat([rest, chunk])
    for (let end; (end = rest.indexOf(0)) >= 0; rest = rest.subarray(end + 1)) {
      const message = JSON.parse(rest.subarray(0, end).toString())
      if (!message.id) { for (const listen of listeners) listen(message); continue }
      const call = waiting.get(message.id)
      waiting.delete(message.id)
      if (message.error) call?.reject(new Error(`${call.method}：${message.error.message}`))
      else call?.resolve(message.result)
    }
  })

  const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
    if (gone) return reject(gone)
    const id = ++lastId
    const timer = setTimeout(() => { waiting.delete(id); reject(new Error(`${method} の応えがない`)) }, LIMIT)
    const done = (settle) => (value) => { clearTimeout(timer); settle(value) }
    waiting.set(id, { method, resolve: done(resolve), reject: done(reject) })
    toChrome.write(`${JSON.stringify({ id, method, params, sessionId })}\0`)
  })

  const close = async () => {
    chrome.kill('SIGKILL')
    await exited
    rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 })
  }
  try {
    await send('Browser.getVersion')
  } catch (error) {
    await close()
    throw error
  }
  return { open: (url, options) => open({ send, listeners }, url, options), close }
}

// screen：'phone'（D10）か 'mouse'（D12）。random：Math.random が順に返す値（使い切ったら例外）。書かなければ差し替えない
async function open({ send: sendAny, listeners }, url, { screen = 'phone', random = null, javascript = true } = {}) {
  // 同じ窓に並べると、裏に回った画面でタップが進まないので、窓を分ける
  const { targetId } = await sendAny('Target.createTarget', { url: 'about:blank', newWindow: true })
  const { sessionId } = await sendAny('Target.attachToTarget', { targetId, flatten: true })
  const send = (method, params) => sendAny(method, params, sessionId)

  const errors = [] // 画面のエラーと例外（/favicon.ico がないことは数えない。A1）
  const requests = [] // 要求したあて先（A12）
  const listen = (message) => {
    if (message.sessionId !== sessionId) return
    const { method, params } = message
    if (method === 'Runtime.exceptionThrown') errors.push(params.exceptionDetails.exception?.description ?? params.exceptionDetails.text)
    if (method === 'Runtime.consoleAPICalled' && params.type === 'error') errors.push(params.args.map((arg) => arg.value ?? arg.description).join(' '))
    if (method === 'Log.entryAdded' && params.entry.level === 'error' && !params.entry.url?.endsWith('/favicon.ico')) errors.push(`${params.entry.text} ${params.entry.url ?? ''}`)
    if (method === 'Network.requestWillBeSent') requests.push(params.request.url)
  }
  listeners.add(listen)
  const event = (name) => new Promise((resolve, reject) => {
    const timer = setTimeout(() => { listeners.delete(once); reject(new Error(`${name} が来ない`)) }, LIMIT)
    const once = (message) => {
      if (message.sessionId !== sessionId || message.method !== name) return
      clearTimeout(timer)
      listeners.delete(once)
      resolve(message.params)
    }
    listeners.add(once)
  })

  for (const domain of ['Page', 'Runtime', 'Log', 'Network']) await send(`${domain}.enable`)
  const phone = screen === 'phone'
  await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 640, deviceScaleFactor: 1, mobile: phone })
  await send('Emulation.setTouchEmulationEnabled', { enabled: phone })
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `
    window.__test = { violations: [], randomCalls: 0 }
    document.addEventListener('securitypolicyviolation', (e) => __test.violations.push(e.violatedDirective + ' ' + e.blockedURI))
    {
      const values = ${JSON.stringify(random)}
      const original = Math.random
      Math.random = () => {
        const n = __test.randomCalls++
        if (!values) return original()
        if (n >= values.length) throw new Error('用意した乱数を使い切った')
        return values[n]
      }
    }` })
  if (!javascript) await send('Emulation.setScriptExecutionDisabled', { value: true }) // A23
  const loaded = event('Page.loadEventFired')
  const { errorText } = await send('Page.navigate', { url })
  if (errorText) throw new Error(`${url} を開けない：${errorText}`)
  await loaded

  // 画面の中で関数を動かし、値を受け取る
  const evaluate = async (fn, ...args) => {
    const { result, exceptionDetails } = await send('Runtime.evaluate', { expression: `(${fn})(...${JSON.stringify(args)})`, returnByValue: true, awaitPromise: true })
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text)
    return result.value
  }
  if (await evaluate(() => matchMedia('(hover: hover)').matches) === phone) throw new Error(`(hover: hover) が ${screen} の画面と合わない`)

  const box = (selector) => evaluate((s) => {
    const { x, y, width, height } = document.querySelector(s).getBoundingClientRect()
    return { x, y, width, height }
  }, selector)
  const center = async (selector) => {
    const { x, y, width, height } = await box(selector)
    return { x: x + width / 2, y: y + height / 2 }
  }

  const touchStart = async (selector) => send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [await center(selector)] })
  const touchEnd = () => send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  const mouse = async (type, selector, button, buttons) => send('Input.dispatchMouseEvent', { type, ...(await center(selector)), button, ...(buttons !== undefined && { buttons }), clickCount: button === 'none' ? 0 : 1 })
  const KEYS = { Tab: ['Tab', 9], Enter: ['Enter', 13, '\r'], ' ': ['Space', 32, ' '], ArrowLeft: ['ArrowLeft', 37], ArrowRight: ['ArrowRight', 39] }
  const key = (type, name, more) => {
    const [code, windowsVirtualKeyCode, text] = KEYS[name]
    return send('Input.dispatchKeyEvent', { type, key: name, code, windowsVirtualKeyCode, ...(type === 'keyDown' && text ? { text } : {}), ...more })
  }

  return {
    evaluate, box, errors, requests,
    text: (selector) => evaluate((s) => document.querySelector(s).innerText, selector),
    violations: () => evaluate(() => __test.violations),
    randomCalls: () => evaluate(() => __test.randomCalls),
    reload: async () => {
      const again = event('Page.loadEventFired')
      await send('Page.reload')
      await again
    },
    // 決めた秒数ではなく、画面がそうなるまで待つ
    waitFor: async (fn, ...args) => {
      const end = Date.now() + LIMIT
      while (!(await evaluate(fn, ...args))) {
        if (Date.now() > end) throw new Error(`待っても、こうならない：${fn}`)
        await new Promise((resolve) => setTimeout(resolve, 10))
      }
    },
    // 指（phone）
    touchStart, touchEnd,
    // 押している指を selector の上までずらして離す（click にならない）
    touchDragAway: async (selector) => {
      await send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [await center(selector)] })
      await touchEnd()
    },
    tap: async (selector) => { await touchStart(selector); await touchEnd() },
    // 続けて何か所も押す。応えを待たずに順に送るので、一つずつ tap するより速い（コンピューターの番のあいだに押し終えるため）
    taps: async (selectors) => {
      const points = await Promise.all(selectors.map(center))
      await Promise.all(points.flatMap((point) => [
        send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [point] }),
        send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }),
      ]))
    },
    // マウス（mouse）。mouseUp は、押し始めたのと同じ要素を渡す
    mouseMove: (selector) => mouse('mouseMoved', selector, 'none'),
    // ボタンを重ねて押すときは、button（'left'・'right'）と、そのあと押されている buttons（左 1・右 2 の和）も渡す
    mouseDown: (selector, button = 'left', buttons) => mouse('mousePressed', selector, button, buttons),
    mouseUp: (selector, button = 'left', buttons) => mouse('mouseReleased', selector, button, buttons),
    // 画面の上の点 { x, y } で押し始め、点で離す（指かマウスかは screen で決まる）。四角の隅などを押すときに使う
    pressAt: async (point) => {
      if (phone) return send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [point] })
      await send('Input.dispatchMouseEvent', { type: 'mouseMoved', ...point, button: 'none' })
      await send('Input.dispatchMouseEvent', { type: 'mousePressed', ...point, button: 'left', clickCount: 1 })
    },
    releaseAt: async (point) => {
      if (phone) return touchEnd() // 指は、押し始めた点で離れる
      await send('Input.dispatchMouseEvent', { type: 'mouseMoved', ...point, button: 'left', buttons: 1 })
      await send('Input.dispatchMouseEvent', { type: 'mouseReleased', ...point, button: 'left', clickCount: 1 })
    },
    // キー：'Tab'・'Enter'・' '・'ArrowLeft'・'ArrowRight'。Shift は { modifiers: 8 }。押したままの繰り返しは keyDown(名前, { autoRepeat: true })
    keyDown: (name, more) => key('keyDown', name, more),
    keyUp: (name, more) => key('keyUp', name, more),
    // 画面全体か、一つの要素の画像。読み方は decodePng。同じ画面で同時に何枚も撮ると、画像がずれる
    shot: async (selector) => {
      const clip = selector && { ...(await box(selector)), scale: 1 }
      const { data } = await send('Page.captureScreenshot', { format: 'png', ...(clip && { clip }) })
      return decodePng(Buffer.from(data, 'base64'))
    },
    // 読み上げの木
    accessibility: async () => (await send('Accessibility.getFullAXTree')).nodes,
    // 仮想の時間で ms だけ進める。このあと画面の時計は止まるので、続けて遊ばない（画像と文は読める）
    advance: async (ms) => {
      const expired = event('Emulation.virtualTimeBudgetExpired')
      await send('Emulation.setVirtualTimePolicy', { policy: 'advance', budget: ms })
      await expired
    },
    close: async () => { listeners.delete(listen); await sendAny('Target.closeTarget', { targetId }) },
  }
}

// PNG（8 ビットの RGB か RGBA、インターレースなし。Chrome の画像はこの形）を読む。at(x, y) は [赤, 緑, 青]
export function decodePng(png) {
  const width = png.readUInt32BE(16)
  const height = png.readUInt32BE(20)
  const channels = { 2: 3, 6: 4 }[png[25]]
  if (png[24] !== 8 || !channels || png[28] !== 0) throw new Error('読めない形の PNG')
  const parts = []
  for (let at = 8; at < png.length;) {
    const size = png.readUInt32BE(at)
    if (png.toString('latin1', at + 4, at + 8) === 'IDAT') parts.push(png.subarray(at + 8, at + 8 + size))
    at += size + 12
  }
  const raw = inflateSync(Buffer.concat(parts))
  const stride = width * channels
  const data = Buffer.alloc(stride * height)
  for (let y = 0; y < height; y++) {
    const filter = raw[y * (stride + 1)]
    for (let i = 0; i < stride; i++) {
      const at = y * stride + i
      const left = i >= channels ? data[at - channels] : 0
      const up = y > 0 ? data[at - stride] : 0
      const upLeft = i >= channels && y > 0 ? data[at - stride - channels] : 0
      let guess = 0
      if (filter === 1) guess = left
      else if (filter === 2) guess = up
      else if (filter === 3) guess = (left + up) >> 1
      else if (filter === 4) {
        const [a, b, c] = [left, up, upLeft].map((v) => Math.abs(left + up - upLeft - v))
        guess = a <= b && a <= c ? left : b <= c ? up : upLeft
      }
      data[at] = raw[y * (stride + 1) + 1 + i] + guess
    }
  }
  return { width, height, data, at: (x, y) => [...data.subarray(y * stride + x * channels, y * stride + x * channels + 3)] }
}
