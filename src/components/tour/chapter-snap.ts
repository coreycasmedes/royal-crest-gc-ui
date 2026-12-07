/*
 * Turns the tour into one-chapter-per-gesture scrolling: any wheel turn, swipe or arrow key
 * inside the tour glides the page to the next or previous chapter, and the frame player plays
 * the camera swoop as the page moves. Past the last chapter the page scrolls normally again.
 *
 * Wheel, touch and key events, not scroll events, so the page itself still scrolls natively:
 * anchor links, the scrollbar and focus scrolling keep working.
 */

const GLIDE_MS = 1700
// A trackpad keeps sending wheel events for about a second after a swipe; a new gesture only
// counts after this much quiet, or when it pushes harder than the one before.
const WHEEL_QUIET_MS = 220
const SWIPE_PX = 24
const EPSILON = 2

// A sine ease: a steeper one (cubic) spends its last few hundred milliseconds crawling over the
// last frame or two, which reads as stutter because each rendered frame is a visible step.
const easeInOut = (t: number) => (1 - Math.cos(Math.PI * t)) / 2

/**
 * How far through a glide the page is (0 to 1 in time) when it has covered this fraction of the
 * distance: the inverse of the glide's ease. The tour frames already ease the camera into each
 * stop, so the frame player steps through them by this, at an even rate during a glide.
 */
export const glideProgress = (distance: number) =>
  Math.acos(1 - 2 * Math.min(Math.max(distance, 0), 1)) / Math.PI

export function attachChapterSnap(chapters: HTMLElement[]) {
  let gliding = false
  let raf = 0
  let lastWheelAt = 0
  let lastWheelDelta = 0
  let touchStartY: number | null = null
  let touchHandled = false

  const tops = () => chapters.map((chapter) => chapter.getBoundingClientRect().top + window.scrollY)

  /** The chapter to glide to for a gesture in this direction, or null to let the page scroll. */
  const targetFor = (direction: 1 | -1) => {
    const y = window.scrollY
    const starts = tops()
    const first = starts[0]
    const last = starts[starts.length - 1]
    if (direction > 0) {
      if (y < first - EPSILON || y >= last - EPSILON) return null
      return starts.findIndex((top) => top > y + EPSILON)
    }
    // Upwards from the top of the section below the tour lands on the last chapter.
    if (y <= first + EPSILON || y > last + window.innerHeight) return null
    for (let i = starts.length - 1; i >= 0; i--) if (starts[i] < y - EPSILON) return i
    return null
  }

  const glideTo = (index: number) => {
    const from = window.scrollY
    const to = tops()[index]
    const started = performance.now()
    gliding = true
    const step = (now: number) => {
      const t = Math.min(1, (now - started) / GLIDE_MS)
      // 'instant', or the stylesheet's smooth scrolling would animate every step again.
      window.scrollTo({ top: from + (to - from) * easeInOut(t), behavior: 'instant' })
      if (t < 1) raf = requestAnimationFrame(step)
      else gliding = false
    }
    raf = requestAnimationFrame(step)
  }

  const onWheel = (event: WheelEvent) => {
    if (event.ctrlKey || Math.abs(event.deltaY) < Math.abs(event.deltaX)) return // pinch zoom, sideways
    const direction = event.deltaY > 0 ? 1 : -1
    const now = performance.now()
    const fresh = now - lastWheelAt > WHEEL_QUIET_MS || Math.abs(event.deltaY) > lastWheelDelta * 1.5 + 4
    lastWheelAt = now
    lastWheelDelta = Math.abs(event.deltaY)
    if (gliding) return event.preventDefault()
    const target = targetFor(direction)
    if (target === null) return
    event.preventDefault()
    if (fresh) glideTo(target)
  }

  const onTouchStart = (event: TouchEvent) => {
    touchStartY = event.touches.length === 1 ? event.touches[0].clientY : null
    touchHandled = false
  }

  const onTouchMove = (event: TouchEvent) => {
    if (touchStartY === null || event.touches.length !== 1) return
    // Hold the page from the first move: once the browser starts scrolling it can't be stopped.
    const hold = () => event.cancelable && event.preventDefault()
    if (gliding || touchHandled) return hold()
    const dy = touchStartY - event.touches[0].clientY
    if (dy === 0) return
    const target = targetFor(dy > 0 ? 1 : -1)
    if (target === null) {
      touchStartY = null // let this swipe scroll the page
      return
    }
    hold()
    if (Math.abs(dy) < SWIPE_PX) return
    touchHandled = true
    glideTo(target)
  }

  const onKey = (event: KeyboardEvent) => {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return
    const field = (event.target as HTMLElement | null)?.closest('input, textarea, select, [contenteditable]')
    if (field) return
    const down = event.key === 'ArrowDown' || event.key === 'PageDown' || (event.key === ' ' && !event.shiftKey)
    const up = event.key === 'ArrowUp' || event.key === 'PageUp' || (event.key === ' ' && event.shiftKey)
    if (!down && !up) return
    if (gliding) return event.preventDefault()
    const target = targetFor(down ? 1 : -1)
    if (target === null) return
    event.preventDefault()
    glideTo(target)
  }

  window.addEventListener('wheel', onWheel, { passive: false })
  window.addEventListener('touchstart', onTouchStart, { passive: true })
  window.addEventListener('touchmove', onTouchMove, { passive: false })
  window.addEventListener('keydown', onKey)
  return () => {
    cancelAnimationFrame(raf)
    window.removeEventListener('wheel', onWheel)
    window.removeEventListener('touchstart', onTouchStart)
    window.removeEventListener('touchmove', onTouchMove)
    window.removeEventListener('keydown', onKey)
  }
}
