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
  // 指・マウス：使えない時の押し始めだけを覚える。ボタン → { pointer: pointerId, released: 離した時刻 }
  const deadPresses = new Map()
  const CLICK_WAIT_MS = 500 // 離してからこれを過ぎた click は、その押し始めのものではない
  const keyStarts = new Map() // ボタン → Enter・スペースで押し始めた時に、使えなかったか
  const unusable = (button) => button.getAttribute('aria-disabled') === 'true'

  document.addEventListener('pointerdown', (e) => {
    const button = e.target.closest?.('button')
    if (!button || e.button !== 0) return // 右ボタンなどは click にならないので、覚えない
    if (unusable(button)) deadPresses.set(button, { pointer: e.pointerId, released: null })
    else deadPresses.delete(button)
  }, true)
  // click が来ないと分かったものは消す：打ち切られた操作と、ボタンの外で離したマウス
  // （指は、少し外で離しても click が来るので、場所では決めない）
  function release(e) {
    for (const [button, press] of deadPresses) {
      if (press.pointer !== e.pointerId) continue
      if (e.type === 'pointercancel' || (e.pointerType === 'mouse' && !button.contains(e.target))) deadPresses.delete(button)
      else press.released = e.timeStamp
    }
  }
  document.addEventListener('pointerup', release, true)
  document.addEventListener('pointercancel', release, true)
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
    const press = deadPresses.get(button)
    // まだ離していない押し始めは、この click のものではない
    if (!press || press.released === null) return false
    deadPresses.delete(button)
    return click.timeStamp - press.released < CLICK_WAIT_MS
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
