export const SERVICES = {
  roofing: { name: 'Roofing', path: 'roofing-dallas/', formOption: 'Roofing' },
  exterior: { name: 'Exterior Renovation', path: 'exterior-renovation-dallas/', formOption: 'Exterior Renovation' },
  interiors: { name: 'Interior Remodeling', path: 'interior-remodeling-dallas/', formOption: 'Interior Remodeling' },
} as const

export type ServiceKey = keyof typeof SERVICES
export const SERVICE_KEYS = Object.keys(SERVICES) as [ServiceKey, ...ServiceKey[]]
