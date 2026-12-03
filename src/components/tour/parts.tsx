import { createContext, useContext, useMemo } from 'react'
import * as THREE from 'three'
import type { ThreeElements } from '@react-three/fiber'
import type { Vec3 } from '@/lib/house-tour'
import { TILE, type HouseMaterials } from './materials'

export const MaterialsContext = createContext<HouseMaterials | null>(null)

export function useMaterials() {
  const materials = useContext(MaterialsContext)
  if (!materials) throw new Error('House parts must be rendered inside MaterialsContext')
  return materials
}

// BoxGeometry face order: +x, -x, +y, -y, +z, -z. Each pair lists the face's [u, v] extent.
const faceExtents = (w: number, h: number, d: number) => [[d, h], [d, h], [w, d], [w, d], [w, h], [w, h]]

/** A box whose UVs are in metres / tile, so textures keep their real-world scale on any size. */
function tiledBox(w: number, h: number, d: number, tile: number, offsetU: number, offsetV: number) {
  const geometry = new THREE.BoxGeometry(w, h, d)
  const uv = geometry.attributes.uv
  faceExtents(w, h, d).forEach(([extentU, extentV], face) => {
    const isFrontOrBack = face >= 4
    const isSide = face <= 1
    for (let corner = 0; corner < 4; corner++) {
      const i = face * 4 + corner
      const u = (uv.getX(i) * extentU + (isFrontOrBack ? offsetU : 0)) / tile
      const v = (uv.getY(i) * extentV + (isFrontOrBack || isSide ? offsetV : 0)) / tile
      uv.setXY(i, u, v)
    }
  })
  return geometry
}

type MeshProps = Omit<ThreeElements['mesh'], 'args'>

export function Block({
  size: [w, h, d],
  tile = 1,
  uvOffset: [offsetU, offsetV] = [0, 0],
  ...mesh
}: MeshProps & { size: Vec3; tile?: number; uvOffset?: [number, number] }) {
  const geometry = useMemo(() => tiledBox(w, h, d, tile, offsetU, offsetV), [w, h, d, tile, offsetU, offsetV])
  return <mesh geometry={geometry} {...mesh} />
}

export interface Opening {
  /** Centre along the wall, measured from the wall's middle */
  x: number
  /** Bottom, measured from the wall's base */
  y: number
  w: number
  h: number
  kind?: 'window' | 'door' | 'slider'
}

/** Splits a wall into solid boxes around its openings (openings must not overlap along x). */
function wallPieces(length: number, height: number, openings: Opening[]) {
  const pieces: { x0: number; x1: number; y0: number; y1: number }[] = []
  let cursor = -length / 2
  for (const o of [...openings].sort((a, b) => a.x - b.x)) {
    const left = o.x - o.w / 2
    const right = o.x + o.w / 2
    if (left > cursor) pieces.push({ x0: cursor, x1: left, y0: 0, y1: height })
    if (o.y > 0) pieces.push({ x0: left, x1: right, y0: 0, y1: o.y })
    if (o.y + o.h < height) pieces.push({ x0: left, x1: right, y0: o.y + o.h, y1: height })
    cursor = right
  }
  if (cursor < length / 2) pieces.push({ x0: cursor, x1: length / 2, y0: 0, y1: height })
  return pieces
}

/**
 * A wall along local x, with its base at y = 0 and its outside face towards +z.
 * Rotate the group to place it; the inside face is plastered.
 */
export function Wall({
  length,
  height,
  thickness = 0.25,
  openings = [],
  exterior,
  tile,
  position,
  rotationY = 0,
}: {
  length: number
  height: number
  thickness?: number
  openings?: Opening[]
  exterior: THREE.Material
  tile: number
  position: Vec3
  rotationY?: number
}) {
  const m = useMaterials()
  const faces = useMemo(() => [exterior, exterior, exterior, exterior, exterior, m.plaster], [exterior, m.plaster])
  return (
    <group position={position} rotation={[0, rotationY, 0]}>
      {wallPieces(length, height, openings).map(({ x0, x1, y0, y1 }) => (
        <Block
          key={`${x0}:${y0}`}
          size={[x1 - x0, y1 - y0, thickness]}
          position={[(x0 + x1) / 2, (y0 + y1) / 2, 0]}
          tile={tile}
          uvOffset={[x0 + length / 2, y0]}
          material={faces}
        />
      ))}
      {openings.map((opening) => (
        <OpeningFill key={`${opening.x}:${opening.y}`} opening={opening} thickness={thickness} />
      ))}
    </group>
  )
}

function OpeningFill({ opening: o, thickness }: { opening: Opening; thickness: number }) {
  const m = useMaterials()
  const kind = o.kind ?? 'window'
  const face = thickness / 2
  const cy = o.y + o.h / 2
  const frame = 0.08
  const frameZ = face + 0.02
  return (
    <group>
      {kind === 'door' ? (
        <>
          <Block size={[o.w, o.h, 0.06]} position={[o.x, cy, 0]} material={m.door} />
          <mesh position={[o.x + o.w * 0.36, o.y + 1.05, 0.06]} material={m.brass}>
            <sphereGeometry args={[0.04, 12, 8]} />
          </mesh>
        </>
      ) : (
        <Block size={[o.w, o.h, 0.02]} position={[o.x, cy, 0]} material={m.glass} />
      )}
      <Block size={[o.w + frame * 2, frame, 0.1]} position={[o.x, o.y + o.h + frame / 2, frameZ]} material={m.trim} />
      <Block size={[frame, o.h, 0.1]} position={[o.x - o.w / 2 - frame / 2, cy, frameZ]} material={m.trim} />
      <Block size={[frame, o.h, 0.1]} position={[o.x + o.w / 2 + frame / 2, cy, frameZ]} material={m.trim} />
      {kind === 'window' && (
        <>
          <Block size={[o.w + 0.3, 0.07, 0.22]} position={[o.x, o.y - 0.035, face + 0.06]} material={m.trim} />
          <Block size={[0.045, o.h, 0.05]} position={[o.x, cy, 0.03]} material={m.trim} />
          <Block size={[o.w, 0.045, 0.05]} position={[o.x, cy, 0.03]} material={m.trim} />
        </>
      )}
      {kind === 'slider' && <Block size={[0.07, o.h, 0.06]} position={[o.x, cy, 0.03]} material={m.trim} />}
    </group>
  )
}

/** Triangular gable end in the local x/y plane, centred on x = 0, base at y = 0. */
export function Gable({
  halfSpan,
  rise,
  thickness = 0.25,
  material,
  tile,
  position,
  rotationY = 0,
}: {
  halfSpan: number
  rise: number
  thickness?: number
  material: THREE.Material
  tile: number
  position: Vec3
  rotationY?: number
}) {
  const geometry = useMemo(() => {
    const shape = new THREE.Shape()
    shape.moveTo(-halfSpan, 0)
    shape.lineTo(halfSpan, 0)
    shape.lineTo(0, rise)
    shape.closePath()
    const extruded = new THREE.ExtrudeGeometry(shape, { depth: thickness, bevelEnabled: false })
    extruded.translate(0, 0, -thickness / 2)
    const uv = extruded.attributes.uv
    for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) / tile, uv.getY(i) / tile)
    return extruded
  }, [halfSpan, rise, thickness, tile])
  return <mesh geometry={geometry} material={material} position={position} rotation={[0, rotationY, 0]} />
}

/** Two shingled planes meeting at a ridge along x, with copper gutters on both eaves. */
export function GableRoof({
  width,
  halfDepth,
  rise,
  baseY,
  centerX = 0,
  overhang = 0.55,
  sideOverhang = 0.45,
}: {
  width: number
  halfDepth: number
  rise: number
  baseY: number
  centerX?: number
  overhang?: number
  sideOverhang?: number
}) {
  const m = useMaterials()
  const pitch = Math.atan2(rise, halfDepth)
  const slope = Math.hypot(halfDepth, rise) + overhang
  const thickness = 0.16
  const span = width + sideOverhang * 2
  const ridgeY = baseY + rise
  return (
    <group>
      {[1, -1].map((side) => {
        const down: Vec3 = [0, -Math.sin(pitch), side * Math.cos(pitch)]
        const up: Vec3 = [0, Math.cos(pitch), side * Math.sin(pitch)]
        const centre: Vec3 = [
          centerX,
          ridgeY + down[1] * (slope / 2) + up[1] * (thickness / 2),
          down[2] * (slope / 2) + up[2] * (thickness / 2),
        ]
        const eaveY = ridgeY + down[1] * slope
        const eaveZ = down[2] * slope
        return (
          <group key={side}>
            <Block
              size={[span, thickness, slope]}
              position={centre}
              rotation={[side * pitch, 0, 0]}
              tile={TILE.roof}
              material={m.roof}
            />
            <mesh position={[centerX, eaveY - 0.08, eaveZ + side * 0.08]} rotation={[0, 0, Math.PI / 2]} material={m.copper}>
              <cylinderGeometry args={[0.1, 0.1, span, 14]} />
            </mesh>
          </group>
        )
      })}
      <Block size={[span, 0.1, 0.34]} position={[centerX, ridgeY + 0.14, 0]} material={m.charcoal} />
    </group>
  )
}

export function Downspout({ x, z, top, bottom = 0.1 }: { x: number; z: number; top: number; bottom?: number }) {
  const m = useMaterials()
  return (
    <mesh position={[x, (top + bottom) / 2, z]} material={m.copper}>
      <cylinderGeometry args={[0.06, 0.06, top - bottom, 10]} />
    </mesh>
  )
}

const CANOPY: [number, number, number, number][] = [
  [0, 4.4, 0, 2],
  [1.1, 3.7, 0.6, 1.45],
  [-1, 3.9, -0.5, 1.55],
  [0.3, 5.6, -0.3, 1.35],
  [-0.4, 3.6, 1, 1.2],
]

export function Tree({ position, scale = 1, dark = false }: { position: Vec3; scale?: number; dark?: boolean }) {
  const m = useMaterials()
  return (
    <group position={position} scale={scale}>
      <mesh position={[0, 1.6, 0]} material={m.trunk}>
        <cylinderGeometry args={[0.15, 0.24, 3.2, 10]} />
      </mesh>
      {CANOPY.map(([x, y, z, r]) => (
        <mesh key={`${x}:${y}`} position={[x, y, z]} material={dark ? m.foliageDark : m.foliage}>
          <icosahedronGeometry args={[r, 1]} />
        </mesh>
      ))}
    </group>
  )
}

/** A row of overlapping shrubs along local x, centred on its position. */
export function Hedge({ position, length, rotationY = 0 }: { position: Vec3; length: number; rotationY?: number }) {
  const m = useMaterials()
  const count = Math.max(2, Math.round(length / 0.65))
  return (
    <group position={position} rotation={[0, rotationY, 0]}>
      {Array.from({ length: count }, (_, i) => {
        const x = -length / 2 + (i * length) / (count - 1)
        const r = 0.5 + ((i * 7) % 3) * 0.06
        return (
          <mesh key={i} position={[x, r * 0.55, ((i * 5) % 3) * 0.05]} scale={[1, 0.85, 0.9]} material={i % 2 ? m.foliage : m.foliageDark}>
            <icosahedronGeometry args={[r, 1]} />
          </mesh>
        )
      })}
    </group>
  )
}
