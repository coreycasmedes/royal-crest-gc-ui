import { useEffect, useRef, useSyncExternalStore } from 'react'
import { TOUR_STOP_FRAMES, TOUR_STOPS } from '@/lib/house-tour'
import { attachChapterSnap, glideProgress } from './chapter-snap'

/*
 * Plays the house tour rendered in Blender (scripts/tour/tudor/tour_scene.py) as you scroll, full
 * screen. Wide frames are for landscape screens, tall frames for portrait ones. Frames are
 * numbered along the camera path; TOUR_STOP_FRAMES says where each stop falls. Each scroll
 * gesture glides to the next chapter (chapter-snap.ts), which plays the swoop between stops.
 */

const byName = (frames: Record<string, string>) =>
  Object.keys(frames).sort().map((path) => frames[path])
const SETS = {
  wide: byName(import.meta.glob<string>('/src/assets/tour/frames/wide/*.webp', { eager: true, query: '?url', import: 'default' })),
  tall: byName(import.meta.glob<string>('/src/assets/tour/frames/tall/*.webp', { eager: true, query: '?url', import: 'default' })),
}
type SetName = keyof typeof SETS
const FRAME_COUNT = SETS.wide.length
const LAST_STOP = TOUR_STOPS.length - 1
// The stop frames from house-tour.ts, or evenly spaced stops if the frame set does not match them.
const STOP_FRAMES: readonly number[] =
  TOUR_STOP_FRAMES.length === TOUR_STOPS.length && TOUR_STOP_FRAMES[LAST_STOP] === FRAME_COUNT - 1
    ? TOUR_STOP_FRAMES
    : TOUR_STOPS.map((_, i) => Math.round((i * (FRAME_COUNT - 1)) / LAST_STOP))
const LOADS_AT_ONCE = 6

const reducedMotionQuery = '(prefers-reduced-motion: reduce)'
const subscribeReducedMotion = (onChange: () => void) => {
  const query = window.matchMedia(reducedMotionQuery)
  query.addEventListener('change', onChange)
  return () => query.removeEventListener('change', onChange)
}
const usePrefersReducedMotion = () =>
  useSyncExternalStore(subscribeReducedMotion, () => window.matchMedia(reducedMotionQuery).matches, () => false)

/**
 * Where the reader is in the tour, as a stop index with a fraction: 2.5 is halfway between
 * the third and fourth chapters. Each chapter fills the screen, so it is current when its
 * middle crosses the middle of the viewport.
 */
function readTourPosition(chapters: HTMLElement[]) {
  const readingLine = window.innerHeight / 2
  const middles = chapters.map((chapter) => {
    const box = chapter.getBoundingClientRect()
    return box.top + box.height / 2
  })
  if (middles.length === 0 || readingLine <= middles[0]) return 0
  for (let i = 0; i < middles.length - 1; i++) {
    if (readingLine < middles[i + 1]) return i + (readingLine - middles[i]) / (middles[i + 1] - middles[i])
  }
  return middles.length - 1
}

// The frames ease the camera in and out of each stop themselves (stop_position in tour_scene.py),
// so the frame index follows the glide's time, not its distance: frames play at an even rate and
// the slow end of a swoop is many small steps rather than one or two frames held and faded.
const frameAt = (position: number) => {
  const p = Math.min(Math.max(position, 0), LAST_STOP)
  const i = Math.min(Math.floor(p), LAST_STOP - 1)
  return STOP_FRAMES[i] + glideProgress(p - i) * (STOP_FRAMES[i + 1] - STOP_FRAMES[i])
}

// Stops first, so every chapter has its picture early, then outward from where the reader is.
function loadOrder(from: number) {
  const stops = STOP_FRAMES
  const rest = Array.from({ length: FRAME_COUNT }, (_, i) => i)
    .filter((i) => !stops.includes(i))
    .sort((a, b) => Math.abs(a - from) - Math.abs(b - from))
  return [...stops, ...rest]
}

function drawCover(ctx: CanvasRenderingContext2D, image: HTMLImageElement, alpha: number) {
  const { width, height } = ctx.canvas
  const scale = Math.max(width / image.naturalWidth, height / image.naturalHeight)
  const w = image.naturalWidth * scale
  const h = image.naturalHeight * scale
  ctx.globalAlpha = alpha
  ctx.drawImage(image, (width - w) / 2, (height - h) / 2, w, h)
}

export default function TourFrames() {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const reducedMotion = usePrefersReducedMotion()

  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')
    const tour = document.getElementById('tour')
    if (!canvas || !ctx || !tour || FRAME_COUNT === 0 || SETS.tall.length !== FRAME_COUNT) return
    const chapters = Array.from(document.querySelectorAll<HTMLElement>('[data-tour-chapter]'))
    const images: Record<SetName, (HTMLImageElement | undefined)[]> = { wide: [], tall: [] }
    let active: SetName = 'wide'
    let queue: number[] = []
    let cancelled = false
    let drawn = -1
    let raf = 0
    let onScreen = true

    const targetFrame = () =>
      reducedMotion ? frameAt(Math.round(readTourPosition(chapters))) : frameAt(readTourPosition(chapters))

    const loadNext = async (): Promise<void> => {
      const index = queue.shift()
      if (index === undefined || cancelled) return
      const set = active
      if (!images[set][index]) {
        const image = new Image()
        image.decoding = 'async'
        image.src = SETS[set][index]
        try {
          await image.decode()
          images[set][index] = image
          drawn = -1
        } catch {
          // A frame that fails to load is skipped; its neighbours stand in for it.
        }
      }
      return loadNext()
    }

    // Picks the frame set for the screen's shape and (re)starts loading it when the shape changes.
    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2)
      canvas.width = Math.round(canvas.clientWidth * dpr)
      canvas.height = Math.round(canvas.clientHeight * dpr)
      drawn = -1
      const wanted: SetName = canvas.width >= canvas.height ? 'wide' : 'tall'
      if (wanted === active && queue.length + images[active].filter(Boolean).length > 0) return
      const restart = queue.length === 0
      active = wanted
      queue = loadOrder(Math.round(targetFrame()))
      if (restart) for (let i = 0; i < LOADS_AT_ONCE; i++) void loadNext()
    }

    const nearestLoaded = (frames: (HTMLImageElement | undefined)[], index: number) => {
      for (let d = 0; d < FRAME_COUNT; d++) {
        if (frames[index - d]) return index - d
        if (frames[index + d]) return index + d
      }
      return -1
    }

    const draw = () => {
      raf = requestAnimationFrame(draw)
      if (!onScreen) return
      const frames = images[active]
      const exact = targetFrame()
      const base = Math.floor(exact)
      const key = Math.round(exact * 100)
      const first = frames[base] ? base : nearestLoaded(frames, base)
      if (first < 0 || (key === drawn && first === base)) return
      drawn = key
      ctx.clearRect(0, 0, canvas.width, canvas.height)
      drawCover(ctx, frames[first]!, 1)
      // Blend towards the next frame so the motion stays smooth between rendered frames.
      const next = frames[base + 1]
      const blend = exact - base
      if (first === base && next && blend > 0.02) drawCover(ctx, next, blend)
      ctx.globalAlpha = 1
    }

    const detachSnap = reducedMotion ? () => {} : attachChapterSnap(chapters)
    resize()
    const resizer = new ResizeObserver(resize)
    resizer.observe(canvas)
    const visibility = new IntersectionObserver(([entry]) => (onScreen = entry.isIntersecting))
    visibility.observe(tour)
    raf = requestAnimationFrame(draw)
    return () => {
      cancelled = true
      detachSnap()
      cancelAnimationFrame(raf)
      resizer.disconnect()
      visibility.disconnect()
    }
  }, [reducedMotion])

  return <canvas ref={canvasRef} aria-hidden="true" className="absolute inset-0 h-full w-full" />
}
