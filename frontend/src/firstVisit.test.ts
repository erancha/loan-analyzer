import { beforeEach, describe, expect, it } from 'vitest'
import { isFirstVisit, recordVisit } from './firstVisit.ts'

describe('recordVisit', () => {
  beforeEach(() => localStorage.clear())

  it('is a first visit once, and a later one from then on', () => {
    expect([1, 2, 3].map(() => recordVisit(localStorage))).toEqual([true, false, false])
  })
})

describe('isFirstVisit', () => {
  it('decides once per page load, however often the landing page renders', () => {
    localStorage.clear()

    expect([isFirstVisit(), isFirstVisit()]).toEqual([true, true])
    expect(localStorage.getItem('landing-visited')).toBe('1')
  })
})
