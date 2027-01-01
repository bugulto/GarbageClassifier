import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

afterEach(cleanup)

// Browser APIs used by previews and the responsive history table.
Object.defineProperties(URL, {
  createObjectURL: { configurable: true, value: vi.fn(() => 'blob:test-preview') },
  revokeObjectURL: { configurable: true, value: vi.fn() },
})

Object.defineProperty(window, 'matchMedia', {
  configurable: true,
  value: vi.fn((query) => ({
    matches: false,
    media: query,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  })),
})

