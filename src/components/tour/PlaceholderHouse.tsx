import { useLayoutEffect, useMemo, useRef } from 'react'
import * as THREE from 'three'
import { useFrame, useThree } from '@react-three/fiber'
import { CUTAWAY_STOP, type Vec3 } from '@/lib/house-tour'
import { TILE, createHouseMaterials, fadeableCopy } from './materials'
import { Block, Downspout, Gable, GableRoof, Hedge, MaterialsContext, Tree, Wall, useMaterials } from './parts'

/*
 * A stand-in house built from boxes, so the camera path can be judged before a real model
 * is bought. To swap in a .glb, render it here instead and keep the cutaway group (the roof
 * and upper floor) as a separate node so it can still lift away at the interior stop.
 */

const FOUNDATION = 0.4
const GROUND_STOREY = 3.2
const SLAB = 0.2
const UPPER_STOREY = 3
const WIDTH = 14
const DEPTH = 10
const WALL = 0.25
const ROOF_RISE = 3.6
const UPPER_BASE = FOUNDATION + GROUND_STOREY + SLAB
const EAVE = UPPER_BASE + UPPER_STOREY
const FLOOR = FOUNDATION + 0.04
const DECK = 0.38

const smoothstep = (t: number) => t * t * (3 - 2 * t)
const clamp01 = (t: number) => Math.min(1, Math.max(0, t))

export default function PlaceholderHouse({ progressRef }: { progressRef: { current: number } }) {
  const gl = useThree((state) => state.gl)
  const materials = useMemo(() => createHouseMaterials(Math.min(8, gl.capabilities.getMaxAnisotropy())), [gl])
  const upperMaterials = useMemo(() => fadeableCopy(materials), [materials])
  const root = useRef<THREE.Group>(null)
  const upper = useRef<THREE.Group>(null)
  const lastLift = useRef(-1)

  useLayoutEffect(() => {
    root.current?.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return
      object.castShadow = (object.material as THREE.Material).name !== 'glass'
      object.receiveShadow = true
    })
  }, [])

  useFrame(() => {
    const group = upper.current
    if (!group) return
    const lift = smoothstep(clamp01(1 - Math.abs(progressRef.current - CUTAWAY_STOP) * 1.6))
    if (lift === lastLift.current) return
    const wasDown = lastLift.current === 0
    lastLift.current = lift

    group.position.y = lift * 9
    const opacity = clamp01(1 - lift / 0.6)
    group.visible = opacity > 0
    for (const material of Object.values(upperMaterials)) {
      material.opacity = material.userData.baseOpacity * opacity
      material.depthWrite = opacity > 0.98
    }
    // While lifted it must not shade the rooms it has uncovered.
    if (wasDown !== (lift === 0)) {
      group.traverse((object) => {
        if (object instanceof THREE.Mesh) object.castShadow = lift === 0 && object.material.name !== 'glass'
      })
    }
  })

  return (
    <group ref={root}>
      <MaterialsContext.Provider value={materials}>
        <Site />
        <GroundFloor />
        <Interior />
        <GarageWing />
        <Porch />
        <Patio />
        <Chimney />
      </MaterialsContext.Provider>
      <MaterialsContext.Provider value={upperMaterials}>
        <group ref={upper}>
          <UpperFloor />
          <PorchRoof />
        </group>
      </MaterialsContext.Provider>
    </group>
  )
}

function Lawn() {
  const m = useMaterials()
  const geometry = useMemo(() => {
    const radius = 90
    const circle = new THREE.CircleGeometry(radius, 72)
    const uv = circle.attributes.uv
    for (let i = 0; i < uv.count; i++) uv.setXY(i, (uv.getX(i) * radius * 2) / TILE.lawn, (uv.getY(i) * radius * 2) / TILE.lawn)
    return circle
  }, [])
  return <mesh geometry={geometry} material={m.lawn} rotation={[-Math.PI / 2, 0, 0]} />
}

function Site() {
  const m = useMaterials()
  return (
    <group>
      <Lawn />
      <Block size={[5, 0.04, 26]} position={[-10, 0.02, 17]} material={m.concrete} />
      <Block size={[1.6, 0.04, 11.5]} position={[0, 0.02, 13.75]} material={m.concrete} />
      <Hedge position={[-5.25, 0, 5.8]} length={3} />
      <Hedge position={[5.25, 0, 5.8]} length={3} />
      <Hedge position={[8.4, 0, -7]} length={5} rotationY={Math.PI / 2} />
      <Tree position={[-19, 0, -9]} scale={1.1} />
      <Tree position={[15, 0, -17]} />
      <Tree position={[-23, 0, 15]} scale={1.25} dark />
      <Tree position={[21, 0, -3]} scale={0.95} dark />
      <Tree position={[-6, 0, -21]} scale={1.2} dark />
      <Tree position={[-15, 0, 24]} scale={0.85} />
    </group>
  )
}

function GroundFloor() {
  const m = useMaterials()
  const sideLength = DEPTH - WALL * 2
  return (
    <group>
      <Block size={[WIDTH + 0.1, FOUNDATION, DEPTH + 0.1]} position={[0, FOUNDATION / 2, 0]} material={m.concrete} />
      <Block size={[WIDTH - WALL * 2, 0.04, DEPTH - WALL * 2]} position={[0, FOUNDATION + 0.02, 0]} tile={TILE.wood} material={m.floor} />
      <Wall
        length={WIDTH}
        height={GROUND_STOREY}
        position={[0, FOUNDATION, DEPTH / 2 - WALL / 2]}
        exterior={m.brick}
        tile={TILE.brick}
        openings={[
          { x: 0, y: 0, w: 1.15, h: 2.5, kind: 'door' },
          { x: -3, y: 0.7, w: 1.6, h: 1.9 },
          { x: 3, y: 0.7, w: 1.6, h: 1.9 },
          { x: -5.5, y: 0.7, w: 1.1, h: 1.9 },
          { x: 5.5, y: 0.7, w: 1.1, h: 1.9 },
        ]}
      />
      {/* Rotated half a turn, so local x runs along world -x */}
      <Wall
        length={WIDTH}
        height={GROUND_STOREY}
        position={[0, FOUNDATION, -DEPTH / 2 + WALL / 2]}
        rotationY={Math.PI}
        exterior={m.brick}
        tile={TILE.brick}
        openings={[
          { x: 4.7, y: 1.45, w: 1.8, h: 1.1 },
          { x: -1.5, y: 0, w: 4.2, h: 2.6, kind: 'slider' },
          { x: -5.4, y: 0.7, w: 1.1, h: 1.9 },
        ]}
      />
      <Wall
        length={sideLength}
        height={GROUND_STOREY}
        position={[WIDTH / 2 - WALL / 2, FOUNDATION, 0]}
        rotationY={Math.PI / 2}
        exterior={m.brick}
        tile={TILE.brick}
        openings={[
          { x: -3, y: 0.7, w: 1.1, h: 1.9 },
          { x: 3, y: 0.7, w: 1.1, h: 1.9 },
        ]}
      />
      <Wall
        length={sideLength}
        height={GROUND_STOREY}
        position={[-WIDTH / 2 + WALL / 2, FOUNDATION, 0]}
        rotationY={-Math.PI / 2}
        exterior={m.brick}
        tile={TILE.brick}
      />
    </group>
  )
}

function UpperFloor() {
  const m = useMaterials()
  const sideLength = DEPTH - WALL * 2
  const upperWindow = (x: number) => ({ x, y: 0.75, w: 1.3, h: 1.6 })
  const gutterZ = DEPTH / 2 + 0.12
  return (
    <group>
      <Block size={[WIDTH + 0.12, SLAB, DEPTH + 0.12]} position={[0, FOUNDATION + GROUND_STOREY + SLAB / 2, 0]} material={m.trim} />
      <Wall length={WIDTH} height={UPPER_STOREY} position={[0, UPPER_BASE, DEPTH / 2 - WALL / 2]} exterior={m.siding} tile={TILE.siding} openings={[-5.2, -2, 2, 5.2].map(upperWindow)} />
      <Wall length={WIDTH} height={UPPER_STOREY} position={[0, UPPER_BASE, -DEPTH / 2 + WALL / 2]} rotationY={Math.PI} exterior={m.siding} tile={TILE.siding} openings={[-4.5, 0, 4.5].map(upperWindow)} />
      <Wall length={sideLength} height={UPPER_STOREY} position={[WIDTH / 2 - WALL / 2, UPPER_BASE, 0]} rotationY={Math.PI / 2} exterior={m.siding} tile={TILE.siding} openings={[-2.6, 2.6].map(upperWindow)} />
      <Wall length={sideLength} height={UPPER_STOREY} position={[-WIDTH / 2 + WALL / 2, UPPER_BASE, 0]} rotationY={-Math.PI / 2} exterior={m.siding} tile={TILE.siding} openings={[-2.6, 2.6].map(upperWindow)} />
      <Gable halfSpan={DEPTH / 2} rise={ROOF_RISE} position={[WIDTH / 2 - WALL / 2, EAVE, 0]} rotationY={Math.PI / 2} material={m.siding} tile={TILE.siding} />
      <Gable halfSpan={DEPTH / 2} rise={ROOF_RISE} position={[-WIDTH / 2 + WALL / 2, EAVE, 0]} rotationY={-Math.PI / 2} material={m.siding} tile={TILE.siding} />
      <GableRoof width={WIDTH} halfDepth={DEPTH / 2} rise={ROOF_RISE} baseY={EAVE} />
      {[-1, 1].flatMap((side) => [
        <Downspout key={`f${side}`} x={side * (WIDTH / 2 - 0.2)} z={gutterZ} top={EAVE - 0.3} />,
        <Downspout key={`b${side}`} x={side * (WIDTH / 2 - 0.2)} z={-gutterZ} top={EAVE - 0.3} />,
      ])}
    </group>
  )
}

function GarageWing() {
  const m = useMaterials()
  const x = -10
  return (
    <group>
      <Block size={[6.2, FOUNDATION, 8.2]} position={[x, FOUNDATION / 2, 0]} material={m.concrete} />
      <Block size={[6, GROUND_STOREY, 8]} position={[x, FOUNDATION + GROUND_STOREY / 2, 0]} tile={TILE.brick} material={m.brick} />
      <Block size={[4.4, 2.5, 0.06]} position={[x, FOUNDATION + 1.25, 4.03]} tile={TILE.garage} material={m.garage} />
      <Block size={[4.64, 0.12, 0.1]} position={[x, FOUNDATION + 2.56, 4.05]} material={m.trim} />
      <Block size={[0.12, 2.5, 0.1]} position={[x - 2.26, FOUNDATION + 1.25, 4.05]} material={m.trim} />
      <Block size={[0.12, 2.5, 0.1]} position={[x + 2.26, FOUNDATION + 1.25, 4.05]} material={m.trim} />
      <Gable halfSpan={4} rise={2.2} position={[-12.875, FOUNDATION + GROUND_STOREY, 0]} rotationY={-Math.PI / 2} material={m.siding} tile={TILE.siding} />
      {/* Stops at the main wall's outer face so it does not poke into the kitchen */}
      <GableRoof width={5.55} halfDepth={4} rise={2.2} baseY={FOUNDATION + GROUND_STOREY} centerX={-10.225} />
      <Downspout x={-12.8} z={4.5} top={FOUNDATION + GROUND_STOREY - 0.3} />
    </group>
  )
}

function Porch() {
  const m = useMaterials()
  return (
    <group>
      <Block size={[6.4, FOUNDATION, 2.6]} position={[0, FOUNDATION / 2, 6.3]} material={m.concrete} />
      <Block size={[2.4, 0.26, 0.4]} position={[0, 0.13, 7.8]} material={m.concrete} />
      {[-2.9, 2.9].map((x) => (
        <group key={x}>
          <Block size={[0.34, 0.3, 0.34]} position={[x, FOUNDATION + 0.15, 7.25]} material={m.trim} />
          <mesh position={[x, FOUNDATION + 1.45, 7.25]} material={m.trim}>
            <cylinderGeometry args={[0.12, 0.14, 2.5, 18]} />
          </mesh>
        </group>
      ))}
    </group>
  )
}

// Part of the cutaway group: from above it would hide the front of the rooms.
function PorchRoof() {
  const m = useMaterials()
  const roofTop = 3.85
  const roofDrop = 0.52
  const run = 2.75
  const pitch = Math.atan2(roofDrop, run)
  const roofLength = Math.hypot(run, roofDrop) + 0.3
  return (
    <group>
      <Block size={[6.4, 0.26, 0.3]} position={[0, 3.18, 7.25]} material={m.trim} />
      <Block
        size={[6.9, 0.12, roofLength]}
        position={[0, roofTop - Math.sin(pitch) * (roofLength / 2) + 0.06, DEPTH / 2 + Math.cos(pitch) * (roofLength / 2)]}
        rotation={[pitch, 0, 0]}
        tile={TILE.roof}
        material={m.roof}
      />
    </group>
  )
}

function Chimney() {
  const m = useMaterials()
  return (
    <group>
      <Block size={[0.9, 11.4, 1.6]} position={[7.45, 5.7, 0]} tile={TILE.brick} material={m.brick} />
      <Block size={[1.1, 0.2, 1.8]} position={[7.45, 11.5, 0]} material={m.concrete} />
      <mesh position={[7.45, 11.8, 0.3]} material={m.charcoal}>
        <cylinderGeometry args={[0.14, 0.14, 0.4, 12]} />
      </mesh>
    </group>
  )
}

function Interior() {
  const m = useMaterials()
  const on = (y: number) => FLOOR + y
  return (
    <group>
      {/* Kitchen: back run under the window, side run with wall cabinets, pantry, island */}
      <Block size={[3.8, 0.88, 0.62]} position={[-4.75, on(0.44), -4.44]} material={m.cabinet} />
      <Block size={[3.86, 0.04, 0.66]} position={[-4.75, on(0.9), -4.43]} tile={TILE.marble} material={m.marble} />
      <Block size={[0.7, 0.02, 0.4]} position={[-4.7, on(0.925), -4.45]} material={m.charcoal} />
      <Block size={[0.62, 0.88, 3.4]} position={[-6.44, on(0.44), -2.4]} material={m.cabinet} />
      <Block size={[0.66, 0.04, 3.4]} position={[-6.43, on(0.9), -2.4]} tile={TILE.marble} material={m.marble} />
      <Block size={[0.38, 0.8, 3.4]} position={[-6.56, on(1.95), -2.4]} material={m.cabinet} />
      <Block size={[0.66, 2.3, 0.9]} position={[-6.42, on(1.15), 0.05]} material={m.cabinet} />
      <Block size={[2.6, 0.88, 1.1]} position={[-3.9, on(0.44), -1.6]} material={m.cabinet} />
      <Block size={[2.78, 0.05, 1.26]} position={[-3.9, on(0.905), -1.55]} tile={TILE.marble} material={m.marble} />
      {[-4.7, -3.9, -3.1].map((x) => (
        <group key={x} position={[x, FLOOR, -0.72]}>
          <mesh position={[0, 0.33, 0]} material={m.brass}>
            <cylinderGeometry args={[0.03, 0.03, 0.62, 8]} />
          </mesh>
          <mesh position={[0, 0.66, 0]} material={m.walnut}>
            <cylinderGeometry args={[0.2, 0.2, 0.06, 18]} />
          </mesh>
        </group>
      ))}

      {/* Dining */}
      <Block size={[2.2, 0.05, 1]} position={[0.3, on(0.75), 1.6]} material={m.walnut} />
      {[[-0.6, 1.25], [1.2, 1.25], [-0.6, 1.95], [1.2, 1.95]].map(([x, z]) => (
        <Block key={`${x}:${z}`} size={[0.07, 0.72, 0.07]} position={[x, on(0.36), z]} material={m.walnut} />
      ))}
      {[-0.5, 0.3, 1.1].flatMap((x) =>
        [-1, 1].map((side) => (
          <group key={`${x}:${side}`} position={[x, FLOOR, 1.6 + side * 0.78]}>
            <Block size={[0.44, 0.46, 0.44]} position={[0, 0.23, 0]} material={m.fabric} />
            <Block size={[0.44, 0.5, 0.06]} position={[0, 0.7, side * 0.19]} material={m.fabric} />
          </group>
        )),
      )}

      {/* Living: rug, sofa facing the fireplace, armchairs, lamp, plant */}
      <Block size={[3.8, 0.02, 3]} position={[4.3, on(0.01), 0]} material={m.rug} />
      <Block size={[0.35, 1.3, 1.9]} position={[6.58, on(0.65), 0]} tile={TILE.marble} material={m.marble} />
      <Block size={[0.05, 0.62, 0.8]} position={[6.4, on(0.4), 0]} material={m.charcoal} />
      <Block size={[0.45, 0.08, 2.2]} position={[6.53, on(1.34), 0]} material={m.walnut} />
      <Block size={[0.95, 0.42, 2.6]} position={[2.45, on(0.21), 0]} material={m.fabric} />
      <Block size={[0.25, 0.45, 2.6]} position={[2.07, on(0.62), 0]} material={m.fabric} />
      {[-1.2, 1.2].map((z) => (
        <Block key={z} size={[0.95, 0.25, 0.2]} position={[2.45, on(0.53), z]} material={m.fabric} />
      ))}
      <Block size={[0.7, 0.38, 1.2]} position={[3.9, on(0.19), 0]} material={m.walnut} />
      {[-1, 1].map((side) => (
        <group key={side} position={[4.9, FLOOR, side * 1.55]}>
          <Block size={[0.8, 0.42, 0.8]} position={[0, 0.21, 0]} material={m.fabric} />
          <Block size={[0.8, 0.45, 0.2]} position={[0, 0.62, side * 0.3]} material={m.fabric} />
        </group>
      ))}
      <group position={[2.3, FLOOR, -1.7]}>
        <mesh position={[0, 0.75, 0]} material={m.brass}>
          <cylinderGeometry args={[0.02, 0.02, 1.5, 8]} />
        </mesh>
        <mesh position={[0, 1.55, 0]} material={m.lampShade}>
          <cylinderGeometry args={[0.16, 0.22, 0.3, 20, 1, true]} />
        </mesh>
      </group>
      <Planter position={[6.2, FLOOR, 3.9]} />
    </group>
  )
}

function Planter({ position, size = 0.5 }: { position: Vec3; size?: number }) {
  const m = useMaterials()
  return (
    <group position={position}>
      <mesh position={[0, size / 2, 0]} material={m.concrete}>
        <cylinderGeometry args={[size * 0.5, size * 0.4, size, 16]} />
      </mesh>
      <mesh position={[0, size * 1.75, 0]} material={m.foliage}>
        <icosahedronGeometry args={[size * 0.95, 1]} />
      </mesh>
    </group>
  )
}

function Patio() {
  const m = useMaterials()
  const posts: [number, number][] = [[-5.8, -5.6], [3.8, -5.6], [-5.8, -10.6], [3.8, -10.6]]
  const rafters = Array.from({ length: 18 }, (_, i) => -5.8 + (i * 9.6) / 17)
  return (
    <group>
      <Block size={[10.4, DECK, 6]} position={[-1, DECK / 2, -8]} tile={TILE.wood} material={m.deck} />
      <Block size={[3, DECK / 2, 0.5]} position={[-1, DECK / 4, -11.25]} tile={TILE.wood} material={m.deck} />

      {posts.map(([x, z]) => (
        <Block key={`${x}:${z}`} size={[0.16, 2.8, 0.16]} position={[x, DECK + 1.4, z]} material={m.trim} />
      ))}
      {[-5.6, -10.6].map((z) => (
        <Block key={z} size={[10.2, 0.24, 0.12]} position={[-1, DECK + 2.9, z]} material={m.trim} />
      ))}
      {rafters.map((x) => (
        <Block key={x} size={[0.06, 0.18, 5.8]} position={[x, DECK + 3.11, -8.1]} material={m.trim} />
      ))}

      {/* L-shaped outdoor sofa around a fire table */}
      <Block size={[2.6, 0.38, 0.85]} position={[-3.6, DECK + 0.19, -10]} material={m.outdoorFabric} />
      <Block size={[2.6, 0.4, 0.2]} position={[-3.6, DECK + 0.58, -10.33]} material={m.outdoorFabric} />
      <Block size={[0.85, 0.38, 1.6]} position={[-4.475, DECK + 0.19, -8.78]} material={m.outdoorFabric} />
      <Block size={[0.2, 0.4, 1.6]} position={[-4.8, DECK + 0.58, -8.78]} material={m.outdoorFabric} />
      <Block size={[1.3, 0.42, 0.8]} position={[-2.4, DECK + 0.21, -8.4]} material={m.concrete} />
      <Block size={[0.8, 0.05, 0.22]} position={[-2.4, DECK + 0.45, -8.4]} material={m.flame} />

      {/* Dining */}
      <mesh position={[1.6, DECK + 0.36, -8.6]} material={m.charcoal}>
        <cylinderGeometry args={[0.06, 0.12, 0.72, 10]} />
      </mesh>
      <mesh position={[1.6, DECK + 0.74, -8.6]} material={m.walnut}>
        <cylinderGeometry args={[0.6, 0.6, 0.05, 32]} />
      </mesh>
      {[0, 1, 2, 3].map((i) => {
        const angle = (i * Math.PI) / 2 + Math.PI / 4
        return (
          <Block
            key={i}
            size={[0.45, 0.45, 0.45]}
            position={[1.6 + Math.cos(angle) * 0.9, DECK + 0.225, -8.6 + Math.sin(angle) * 0.9]}
            rotation={[0, -angle, 0]}
            material={m.charcoal}
          />
        )
      })}

      <Planter position={[-6.7, 0, -11.5]} size={0.7} />
      <Planter position={[4.7, 0, -5.6]} size={0.7} />
    </group>
  )
}
