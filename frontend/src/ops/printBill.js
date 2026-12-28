// The one way everything is printed on the 80mm receipt printer: the bill is copied into a hidden frame of this same page
// and printed from there, so no tab, popup or preview of ours opens and nothing else of the screen is on the paper.
// The browser's own print window is skipped when Edge or Chrome is started with --kiosk-printing; a website cannot skip it.
import CSS from './receipt.css?inline'

const AGAIN_MS = 3000 // the same bill asked for again this soon is a repeated click, not a second copy
let last = { html: '', until: 0 }

/** Print this receipt HTML. Returns false when it is the same bill that was just printed (repeated clicks). */
export function printBill(html) {
  if (html === last.html && Date.now() < last.until) return false
  last = { html, until: Infinity }
  const frame = document.createElement('iframe')
  try {
    frame.setAttribute('aria-hidden', 'true')
    frame.tabIndex = -1
    frame.style.cssText = 'position:fixed;left:-10000px;top:0;border:0;width:80mm;height:10px'
    document.body.appendChild(frame)
    const win = frame.contentWindow
    const doc = win.document
    doc.title = ' ' // no page title if the browser is set to add headers
    const style = doc.createElement('style')
    style.textContent = CSS
    doc.head.appendChild(style)
    const bill = doc.createElement('div')
    bill.className = 'receipt'
    bill.innerHTML = html
    doc.body.appendChild(bill)
    // One amount column for the whole bill, as wide as its longest amount, so quantities and amounts line up in every row.
    const amounts = [...bill.querySelectorAll('.it > :nth-child(3)')].map((e) => e.getBoundingClientRect().width)
    if (amounts.length) bill.style.setProperty('--amount', Math.ceil(Math.max(...amounts)) + 'px')
    win.addEventListener('afterprint', () => setTimeout(() => frame.remove(), 1000))
    win.focus()
    win.print()
    return true
  } catch (e) {
    frame.remove()
    last = { html: '', until: 0 } // it did not print: let the next click try again
    throw e
  } finally {
    if (last.html) last.until = Date.now() + AGAIN_MS // counted from when the print call came back
  }
}
