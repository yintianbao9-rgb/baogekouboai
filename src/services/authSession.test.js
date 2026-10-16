import { describe, expect, test } from 'vitest'
import { getAuthenticatedUser } from './authSession'

describe('getAuthenticatedUser', () => {
  test('accepts the Electron wrapper plus a successful Python profile', () => {
    const user = { id: 'u1' }
    expect(getAuthenticatedUser({ success: true, data: { success: true, user } })).toBe(user)
  })

  test('rejects a successful transport with an expired Python session', () => {
    expect(getAuthenticatedUser({ success: true, data: { success: false, error: 'token expired' } })).toBeNull()
  })
})
