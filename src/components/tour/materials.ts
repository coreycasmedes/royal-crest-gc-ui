import * as THREE from 'three'

/** Metres covered by one repeat of each texture; geometry UVs are scaled to match. */
export const TILE = { brick: 1.2, siding: 1.2, roof: 2, wood: 2, lawn: 12, marble: 1.5, garage: 2.6 } as const

type Rand = () => number
type Draw = (ctx: CanvasRenderingContext2D, size: number, rand: Rand) => void

// Seeded so the house looks the same on every visit.
function seeded(seed: number): Rand {
  let state = seed >>> 0
  return () => {
    state = (state * 1664525 + 1013904223) >>> 0
    return state / 4294967296
  }
}

function jitter(hex: string, amount: number, rand: Rand) {
  const color = new THREE.Color(hex)
  color.offsetHSL(0, (rand() - 0.5) * amount * 0.4, (rand() - 0.5) * amount)
  return `#${color.getHexString()}`
}

function speckle(ctx: CanvasRenderingContext2D, size: number, rand: Rand, count: number, alpha: number) {
  for (let i = 0; i < count; i++) {
    const shade = rand() > 0.5 ? 255 : 0
    ctx.fillStyle = `rgba(${shade},${shade},${shade},${alpha * rand()})`
    ctx.fillRect(rand() * size, rand() * size, 1 + rand() * 1.5, 1 + rand() * 1.5)
  }
}

const drawShingles: Draw = (ctx, size, rand) => {
  const rows = 10
  const tabs = 6
  const rowH = size / rows
  const tabW = size / tabs
  for (let r = 0; r < rows; r++) {
    const y = r * rowH
    const offset = (r % 2) * (tabW / 2)
    for (let t = -1; t <= tabs; t++) {
      ctx.fillStyle = jitter('#4d544f', 0.09, rand)
      ctx.fillRect(t * tabW + offset + 1.5, y, tabW - 3, rowH)
    }
    // The course above overlaps this one and casts a soft shadow along its top edge.
    const shadow = ctx.createLinearGradient(0, y, 0, y + rowH * 0.3)
    shadow.addColorStop(0, 'rgba(10,12,10,0.55)')
    shadow.addColorStop(1, 'rgba(10,12,10,0)')
    ctx.fillStyle = shadow
    ctx.fillRect(0, y, size, rowH * 0.3)
  }
  speckle(ctx, size, rand, 9000, 0.18)
}

const drawBrick: Draw = (ctx, size, rand) => {
  const rows = 16
  const perRow = 5
  const rowH = size / rows
  const brickW = size / perRow
  const mortar = 3
  ctx.fillStyle = '#e8e3d8'
  ctx.fillRect(0, 0, size, size)
  const palette = ['#d6c7b2', '#cdbba4', '#dccfbe', '#c8b097', '#d3c2ab']
  for (let r = 0; r < rows; r++) {
    const offset = (r % 2) * (brickW / 2)
    for (let b = -1; b <= perRow; b++) {
      ctx.fillStyle = jitter(palette[Math.floor(rand() * palette.length)], 0.06, rand)
      ctx.fillRect(b * brickW + offset + mortar / 2, r * rowH + mortar / 2, brickW - mortar, rowH - mortar)
    }
  }
  speckle(ctx, size, rand, 6000, 0.12)
}

const drawSiding: Draw = (ctx, size) => {
  const boards = 8
  const boardH = size / boards
  for (let b = 0; b < boards; b++) {
    const y = b * boardH
    const face = ctx.createLinearGradient(0, y, 0, y + boardH)
    face.addColorStop(0, '#f4f2eb')
    face.addColorStop(1, '#e2dfd3')
    ctx.fillStyle = face
    ctx.fillRect(0, y, size, boardH)
    ctx.fillStyle = '#c4c0b2'
    ctx.fillRect(0, y + boardH - 3, size, 3)
  }
}

const drawPlanks: Draw = (ctx, size, rand) => {
  const rows = 12
  const rowH = size / rows
  for (let r = 0; r < rows; r++) {
    const joint = ((r * 0.37) % 1) * size
    for (const start of [joint, joint + size / 2]) {
      const color = jitter('#b8956f', 0.1, rand)
      for (const x of [start, start - size]) {
        ctx.fillStyle = color
        ctx.fillRect(x, r * rowH, size / 2 - 2, rowH - 2)
      }
    }
    for (let g = 0; g < 10; g++) {
      ctx.fillStyle = `rgba(70,45,25,${0.05 + rand() * 0.07})`
      ctx.fillRect(0, r * rowH + rand() * rowH, size, 1)
    }
  }
}

const drawLawn: Draw = (ctx, size, rand) => {
  ctx.fillStyle = '#b4bf95'
  ctx.fillRect(0, 0, size, size)
  for (let i = 0; i < 26; i++) {
    const x = rand() * size
    const y = rand() * size
    const r = 120 + rand() * 220
    for (const [dx, dy] of [[0, 0], [size, 0], [-size, 0], [0, size], [0, -size]]) {
      const blotch = ctx.createRadialGradient(x + dx, y + dy, 0, x + dx, y + dy, r)
      blotch.addColorStop(0, rand() > 0.5 ? 'rgba(150,165,115,0.16)' : 'rgba(205,210,170,0.14)')
      blotch.addColorStop(1, 'rgba(0,0,0,0)')
      ctx.fillStyle = blotch
      ctx.fillRect(x + dx - r, y + dy - r, r * 2, r * 2)
    }
  }
  speckle(ctx, size, rand, 40000, 0.1)
}

const drawMarble: Draw = (ctx, size, rand) => {
  ctx.fillStyle = '#f2f0ea'
  ctx.fillRect(0, 0, size, size)
  for (let v = 0; v < 7; v++) {
    ctx.strokeStyle = `rgba(120,118,110,${0.08 + rand() * 0.12})`
    ctx.lineWidth = 0.6 + rand() * 2
    ctx.beginPath()
    ctx.moveTo(rand() * size, 0)
    ctx.bezierCurveTo(rand() * size, size * 0.3, rand() * size, size * 0.7, rand() * size, size)
    ctx.stroke()
  }
}

const drawGarage: Draw = (ctx, size) => {
  ctx.fillStyle = '#ebe9e0'
  ctx.fillRect(0, 0, size, size)
  const panels = 4
  for (let p = 0; p < panels; p++) {
    const y = (p * size) / panels
    ctx.fillStyle = '#c9c6ba'
    ctx.fillRect(0, y, size, 4)
    ctx.fillStyle = '#f7f6f0'
    ctx.fillRect(0, y + 4, size, 2)
  }
}

function canvasTexture(size: number, seed: number, draw: Draw, anisotropy: number) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = size
  const ctx = canvas.getContext('2d')
  if (ctx) draw(ctx, size, seeded(seed))
  const texture = new THREE.CanvasTexture(canvas)
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = anisotropy
  return texture
}

export function createHouseMaterials(anisotropy: number) {
  const tex = {
    roof: canvasTexture(1024, 1, drawShingles, anisotropy),
    brick: canvasTexture(1024, 2, drawBrick, anisotropy),
    siding: canvasTexture(512, 3, drawSiding, anisotropy),
    wood: canvasTexture(1024, 4, drawPlanks, anisotropy),
    lawn: canvasTexture(1024, 5, drawLawn, anisotropy),
    marble: canvasTexture(512, 6, drawMarble, anisotropy),
    garage: canvasTexture(512, 7, drawGarage, anisotropy),
  }
  const std = (params: THREE.MeshStandardMaterialParameters) => new THREE.MeshStandardMaterial(params)
  return {
    roof: std({ map: tex.roof, roughness: 0.86 }),
    brick: std({ map: tex.brick, roughness: 0.93 }),
    siding: std({ map: tex.siding, roughness: 0.75 }),
    trim: std({ color: '#f5f3ec', roughness: 0.55 }),
    plaster: std({ color: '#efede5', roughness: 0.95 }),
    glass: std({ name: 'glass', color: '#25302c', roughness: 0.04, metalness: 0.85, transparent: true, opacity: 0.5 }),
    door: std({ color: '#5f6e51', roughness: 0.45 }),
    copper: std({ color: '#b8743f', metalness: 1, roughness: 0.32 }),
    brass: std({ color: '#b8955a', metalness: 1, roughness: 0.3 }),
    concrete: std({ color: '#dcdad1', roughness: 0.95 }),
    floor: std({ map: tex.wood, roughness: 0.55 }),
    deck: std({ map: tex.wood, color: '#d6c3a6', roughness: 0.8 }),
    lawn: std({ map: tex.lawn, roughness: 1 }),
    marble: std({ map: tex.marble, roughness: 0.18 }),
    garage: std({ map: tex.garage, roughness: 0.6 }),
    cabinet: std({ color: '#899878', roughness: 0.5 }),
    fabric: std({ color: '#d9d3c3', roughness: 1 }),
    outdoorFabric: std({ color: '#e7e3d7', roughness: 1 }),
    rug: std({ color: '#c7bfa8', roughness: 1 }),
    walnut: std({ color: '#6e523c', roughness: 0.55 }),
    charcoal: std({ color: '#2b2d2a', roughness: 0.7 }),
    lampShade: std({ color: '#f3e8d2', emissive: '#f2d29a', emissiveIntensity: 0.4, roughness: 0.9 }),
    flame: std({ color: '#f0a04b', emissive: '#f08a2c', emissiveIntensity: 1.6 }),
    foliage: std({ color: '#86966f', roughness: 0.9, flatShading: true }),
    foliageDark: std({ color: '#6f7e5c', roughness: 0.9, flatShading: true }),
    trunk: std({ color: '#6b5a48', roughness: 0.9 }),
  }
}

export type HouseMaterials = ReturnType<typeof createHouseMaterials>

/** Copies of the materials that can fade out, for the parts that lift away in the cutaway. */
export function fadeableCopy(materials: HouseMaterials): HouseMaterials {
  const copy = { ...materials }
  for (const key of Object.keys(copy) as (keyof HouseMaterials)[]) {
    const material = materials[key].clone()
    material.userData.baseOpacity = material.opacity
    material.transparent = true
    copy[key] = material
  }
  return copy
}
