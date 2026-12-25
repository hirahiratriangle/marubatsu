'use strict'
// 場面、操作、画面の書き換え。設計は docs/design/5-tic-tac-toe.md
;(() => {
  const THINK_MS = 600
  const MARK = { o: '○', x: '×' }
  const NAME = { you: 'あなた', computer: 'コンピューター' }
  const SVG_NS = 'http://www.w3.org/2000/svg'

  // 状態。場面の文や結果は持たずに、ここから計算する
  let scene = 'before' // before・you・computer・over
  let board = Array(9).fill(null)
  let nextFirst = 'you' // 次に始まるゲームの先手
  const you = 'o' // 反復 1 は ○ のまま
  const cpu = you === 'o' ? 'x' : 'o'

  const element = (tag, attrs = {}) => {
    const node = document.createElement(tag)
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value)
    return node
  }

  const status = element('div', { id: 'status', role: 'status' })
  const lines = [element('p'), element('p')]
  status.append(...lines)

  const boardView = element('div', { id: 'board' })
  const cells = Array.from({ length: 9 }, (_, i) => {
    const cell = element('button', { type: 'button', id: `cell-${Math.floor(i / 3) + 1}-${(i % 3) + 1}`, class: 'cell' })
    cell.addEventListener('click', (e) => {
      if (!startedUnusable(cell, e)) put('you', i)
    })
    return cell
  })
  boardView.append(...cells)

  const play = element('button', { type: 'button', id: 'play' })
  play.addEventListener('click', (e) => {
    if (!startedUnusable(play, e)) start()
  })

  // ---- 番をまたいで離した操作（B5）----
  // 使えない時（コンピューターの番など）に押し始めた操作は、使えるようになってから離しても捨てる。
  // 押し始めは、押されたボタンと結び付けて覚え、次の click で使い切る。押し始めの分からない click
  // （読み上げソフトが直接押すものなど）は通して、届いた時の場面で決める。
  // click の pointerId は押し始めと同じとは限らないので使わない
  // 指・マウス：押し始めを pointerId ごとに覚え、同じボタンの上で離した時に、そのボタンの印にする。
  // 指とマウスの押し始めが重なっても、click を出すのは離したもの自身の押し始めで決まる
  const starts = new Map() // pointerId → { button, dead }
  const deadPresses = new Set() // 直前に離した押し始めが、使えない時だったボタン
  const keyStarts = new Map() // ボタン → Enter・スペースで押し始めた時に、使えなかったか
  const unusable = (button) => button.getAttribute('aria-disabled') === 'true'

  // ほかのボタンを押したままの主ボタンは、押しても離しても pointermove（button が 0）で届き、
  // pointerdown と pointerup は出ないので、三つとも同じ所で拾う
  const mainButton = (e) => {
    if (e.button !== 0) return // 右ボタンなどは click にならないので、覚えない。ただの移動は -1
    const button = e.target.closest?.('button')
    if (e.type === 'pointerdown' || (e.type === 'pointermove' && e.buttons & 1)) { // 押し始め
      if (button) starts.set(e.pointerId, { button, dead: unusable(button) })
      else starts.delete(e.pointerId)
      return
    }
    const start = starts.get(e.pointerId)
    starts.delete(e.pointerId)
    if (!start || button !== start.button) return // click にならない
    if (start.dead) deadPresses.add(start.button)
    else deadPresses.delete(start.button)
  }
  for (const type of ['pointerdown', 'pointermove', 'pointerup']) document.addEventListener(type, mainButton, true)
  document.addEventListener('pointercancel', (e) => starts.delete(e.pointerId), true)
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' && e.key !== ' ') return
    // Enter を押したままの繰り返しでは、ボタンを押さない（スペースは離した時に一度だけ押される）
    if (e.repeat) {
      if (e.key === 'Enter') e.preventDefault()
      return
    }
    const button = e.target.closest?.('button')
    if (button) keyStarts.set(button, unusable(button))
  }, true)
  // 押したままフォーカスが移ると、離しても click は来ない。残った記録で、次の click を捨てない
  document.addEventListener('focusout', (e) => keyStarts.delete(e.target))

  function startedUnusable(button, click) {
    // キーボードや読み上げソフトの click は detail が 0
    if (click.detail === 0) {
      const dead = keyStarts.get(button) === true
      keyStarts.delete(button)
      return dead
    }
    // 記録を引くのは、押し始めから来た click だけ。スクリプトが作った click（isTrusted が偽）と、
    // 指やマウスを使わない click（pointerType が空）は、残った記録があっても、届いた時の場面で決める。
    // pointerType のないブラウザ（click が MouseEvent）では、押し始めから来たものと見る
    if (!click.isTrusted || click.pointerType === '') return false
    return deadPresses.delete(button)
  }

  // ---- 場面を変える入り口は、この二つだけ ----
  function start() {
    if (scene !== 'before' && scene !== 'over') return
    board = Array(9).fill(null)
    const first = nextFirst
    nextFirst = first === 'you' ? 'computer' : 'you'
    enter(first)
  }

  function put(who, i) {
    if (scene !== who || board[i] !== null) return
    board[i] = who === 'you' ? you : cpu
    const over = Rules.judge(board).result !== 'playing'
    enter(over ? 'over' : who === 'you' ? 'computer' : 'you')
  }

  function enter(next) {
    scene = next
    render()
    if (scene === 'computer') setTimeout(think, THINK_MS)
  }

  function think() {
    put('computer', Rules.move(board, cpu, 'weak', Math.random()))
  }

  // ---- 画面 ----
  function markSvg(mark) {
    const svg = document.createElementNS(SVG_NS, 'svg')
    svg.setAttribute('viewBox', '0 0 100 100')
    svg.setAttribute('class', 'mark')
    svg.setAttribute('aria-hidden', 'true')
    const shape = (tag, attrs) => {
      const node = document.createElementNS(SVG_NS, tag)
      for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value)
      svg.append(node)
    }
    if (mark === 'o') shape('circle', { cx: 50, cy: 50, r: 30 })
    else {
      shape('line', { x1: 24, y1: 24, x2: 76, y2: 76 })
      shape('line', { x1: 76, y1: 24, x2: 24, y2: 76 })
    }
    return svg
  }

  function messages(result) {
    if (scene === 'before') return [`次の先手：${NAME[nextFirst]}`, '']
    if (scene === 'you') return [`あなたの番（${MARK[you]}）`, '']
    if (scene === 'computer') return [`コンピューターの番（${MARK[cpu]}）`, '']
    const outcome = result === 'draw' ? '引き分け' : result === you ? 'あなたの勝ち' : 'あなたの負け'
    return [outcome, `次の先手：${NAME[nextFirst]}`]
  }

  function render() {
    const { result, lines: won } = Rules.judge(board)
    const marked = new Set(won.flat())
    const text = messages(result)
    lines.forEach((p, i) => { if (p.textContent !== text[i]) p.textContent = text[i] })
    cells.forEach((cell, i) => {
      const mark = board[i]
      // 名前（行・列・中身）が変わったマスだけ、印を描き直す
      const label = `${Math.floor(i / 3) + 1}行${(i % 3) + 1}列 ${mark === null ? '空き' : MARK[mark]}`
      if (cell.getAttribute('aria-label') !== label) {
        cell.setAttribute('aria-label', label)
        cell.replaceChildren(...(mark === null ? [] : [markSvg(mark)]))
      }
      cell.classList.toggle('win', marked.has(i))
      cell.setAttribute('aria-disabled', String(!(scene === 'you' && mark === null)))
    })
    play.textContent = scene === 'before' ? 'はじめる' : 'もう一度遊ぶ'
    play.setAttribute('aria-disabled', String(!(scene === 'before' || scene === 'over')))
  }

  // 組み立てと最初の描画が全部済んでから、文書に付ける（途中で失敗したら、押せないボタンを見せない）
  const view = document.createDocumentFragment()
  view.append(status, boardView, play)
  render()
  document.getElementById('game').append(view)
})()
