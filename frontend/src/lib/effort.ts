import type { Effort } from '../api/types'

export const EFFORTS: Effort[] = ['low', 'medium', 'high']
export const EFFORT_LABEL: Record<Effort, string> = { low: 'Low', medium: 'Medium', high: 'High' }
export const EFFORT_HINT: Record<Effort, string> = {
  low: 'Fastest. 3 sources, short answer.',
  medium: 'Balanced. 5 sources.',
  high: 'Most thorough. 8 sources, detailed answer.',
}
const EFFORT_KEY = 'cv.effort'

/** Last effort the user picked (ADR-025), Medium by default. */
export const readEffort = (): Effort => {
  const v = localStorage.getItem(EFFORT_KEY)
  return v === 'low' || v === 'high' ? v : 'medium'
}

export const saveEffort = (e: Effort): void => localStorage.setItem(EFFORT_KEY, e)
