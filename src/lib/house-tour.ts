export type Vec3 = [number, number, number]

/**
 * The stops of the scroll tour, in page order. Each chapter on /preview-3d/ carries
 * data-tour-chapter, and the camera rests at the matching stop while that chapter is centred.
 * Units are metres; the house faces +z, the garage wing is on -x, the patio on -z.
 */
export const TOUR_STOPS = [
  { id: 'overview', camera: { position: [24, 13, 28], target: [-1, 3.5, 0] } },
  { id: 'roofing', camera: { position: [12, 14, 14], target: [0.5, 8, 1.5] } },
  { id: 'exterior', camera: { position: [-5.5, 2.4, 14], target: [-1, 3.2, 5] } },
  { id: 'interior', camera: { position: [3, 15, 9.5], target: [0, 0.4, -0.6] } },
  { id: 'outdoor', camera: { position: [9, 4.5, -18], target: [-1.5, 1, -7.5] } },
  { id: 'quote', camera: { position: [30, 18, 8], target: [0, 4, 0] } },
] as const satisfies readonly { id: string; camera: { position: Vec3; target: Vec3 } }[]

export type TourStopId = (typeof TOUR_STOPS)[number]['id']

/** At this stop the roof and upper floor lift away so the camera can look into the rooms. */
export const CUTAWAY_STOP = TOUR_STOPS.findIndex((stop) => stop.id === 'interior')
