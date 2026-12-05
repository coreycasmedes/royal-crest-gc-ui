/**
 * The chapters of the scroll tour on /preview-3d/, in page order. Each chapter carries
 * data-tour-chapter, and the picture rests on that chapter's stop while it is centred.
 * The camera position for each stop is set in scripts/tour/tudor/tour_scene.py (STOPS), which
 * renders the frames in src/assets/tour/frames/; keep the two lists the same length.
 */
export const TOUR_STOPS = [
  { id: 'overview' },
  { id: 'roofing' },
  { id: 'exterior' },
  { id: 'interior' },
  { id: 'outdoor' },
  { id: 'quote' },
] as const

export type TourStopId = (typeof TOUR_STOPS)[number]['id']
