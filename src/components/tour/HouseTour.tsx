import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import * as THREE from 'three'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import { TOUR_STOPS } from '@/lib/house-tour'
import { cn } from '@/lib/utils'
import PlaceholderHouse from './PlaceholderHouse'

const SKY = '#ecede3'
const LAST_STOP = TOUR_STOPS.length - 1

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
 * the third and fourth chapters. A chapter counts as current when its middle reaches the
 * middle of the space left for text (beside the model on desktop, below it on phones).
 */
function readTourPosition(chapters: HTMLElement[], frame: HTMLElement) {
  const frameBox = frame.getBoundingClientRect()
  const modelIsAbove = frameBox.width > window.innerWidth * 0.8
  const readingLine = modelIsAbove ? (frameBox.bottom + window.innerHeight) / 2 : window.innerHeight / 2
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

// Rests at each stop for part of the scroll, then swoops to the next with an ease in and out.
function pathParameter(position: number) {
  const stop = Math.min(Math.floor(position), LAST_STOP - 1)
  const t = Math.min(1, Math.max(0, (position - stop - 0.12) / 0.76))
  const eased = t * t * t * (t * (t * 6 - 15) + 10)
  return (stop + eased) / LAST_STOP
}

function CameraRig({
  progressRef,
  frameRef,
  reducedMotion,
}: {
  progressRef: { current: number }
  frameRef: { current: HTMLElement | null }
  reducedMotion: boolean
}) {
  const path = useMemo(
    () => ({
      position: new THREE.CatmullRomCurve3(TOUR_STOPS.map((s) => new THREE.Vector3(...s.camera.position)), false, 'centripetal'),
      target: new THREE.CatmullRomCurve3(TOUR_STOPS.map((s) => new THREE.Vector3(...s.camera.target)), false, 'centripetal'),
    }),
    [],
  )
  const chapters = useRef<HTMLElement[]>([])
  const scratchRef = useRef({ position: new THREE.Vector3(), target: new THREE.Vector3(), lookAt: new THREE.Vector3() })
  const placedRef = useRef(false)

  useEffect(() => {
    chapters.current = Array.from(document.querySelectorAll<HTMLElement>('[data-tour-chapter]'))
  }, [])

  useFrame((state, delta) => {
    if (!frameRef.current) return
    const camera = state.camera as THREE.PerspectiveCamera
    const scratch = scratchRef.current
    const exact = readTourPosition(chapters.current, frameRef.current)
    // Under reduced motion the view cuts between stops instead of flying.
    const position = reducedMotion ? Math.round(exact) : exact
    progressRef.current = position

    const u = pathParameter(position)
    path.position.getPoint(u, scratch.position)
    path.target.getPoint(u, scratch.target)
    const follow = reducedMotion || !placedRef.current ? 1 : 1 - Math.exp(-delta * 4.5)
    camera.position.lerp(scratch.position, follow)
    scratch.lookAt.lerp(scratch.target, follow)
    camera.lookAt(scratch.lookAt)
    placedRef.current = true

    const fov = camera.aspect < 0.9 ? 54 : 38
    if (camera.fov !== fov) {
      camera.fov = fov
      camera.updateProjectionMatrix()
    }
  })
  return null
}

// Soft studio reflections generated in the browser, so no HDR file is downloaded.
function StudioLighting() {
  const get = useThree((state) => state.get)
  useEffect(() => {
    const { gl, scene } = get()
    const generator = new THREE.PMREMGenerator(gl)
    const environment = generator.fromScene(new RoomEnvironment(), 0.04)
    scene.environment = environment.texture
    scene.environmentIntensity = 0.45
    return () => {
      scene.environment = null
      environment.dispose()
      generator.dispose()
    }
  }, [get])

  const shadowSize = typeof window !== 'undefined' && window.innerWidth < 768 ? 1024 : 2048
  return (
    <>
      <hemisphereLight args={['#fbfaf4', '#a7a88d', 0.85]} />
      <directionalLight
        position={[18, 28, 14]}
        intensity={2.6}
        color="#fff4e2"
        castShadow
        shadow-mapSize={[shadowSize, shadowSize]}
        shadow-camera-left={-26}
        shadow-camera-right={26}
        shadow-camera-top={26}
        shadow-camera-bottom={-26}
        shadow-camera-near={1}
        shadow-camera-far={90}
        shadow-bias={-0.0004}
        shadow-normalBias={0.03}
      />
    </>
  )
}

export default function HouseTour() {
  const frameRef = useRef<HTMLDivElement>(null)
  const progressRef = useRef(0)
  const [onScreen, setOnScreen] = useState(true)
  const [ready, setReady] = useState(false)
  const reducedMotion = usePrefersReducedMotion()

  // Stop rendering once the tour has scrolled away.
  useEffect(() => {
    const tour = document.getElementById('tour')
    if (!tour) return
    const observer = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting))
    observer.observe(tour)
    return () => observer.disconnect()
  }, [])

  return (
    <div
      ref={frameRef}
      role="img"
      aria-label="3D model of a two-storey home. As you scroll, the view moves to the part of the house each section describes."
      className={cn(
        'h-full w-full transition-opacity duration-700 motion-reduce:transition-none',
        ready ? 'opacity-100' : 'opacity-0',
      )}
    >
      <Canvas
        shadows={{ type: THREE.PCFShadowMap }}
        dpr={[1, 1.75]}
        frameloop={onScreen ? 'always' : 'never'}
        camera={{ fov: 38, near: 0.1, far: 300, position: TOUR_STOPS[0].camera.position }}
        gl={{ antialias: true, powerPreference: 'high-performance' }}
        onCreated={() => setReady(true)}
      >
        <color attach="background" args={[SKY]} />
        <fog attach="fog" args={[SKY, 55, 140]} />
        <StudioLighting />
        <CameraRig progressRef={progressRef} frameRef={frameRef} reducedMotion={reducedMotion} />
        <PlaceholderHouse progressRef={progressRef} />
      </Canvas>
    </div>
  )
}
