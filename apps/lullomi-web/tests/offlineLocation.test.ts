import { expect, it } from 'vitest'
import { offlineCopyLocation } from '../src/features/account/offlineLocation'
import type { Copy, PaperCache } from '../src/shared/session'

const cache = { book: 'book-id' } as PaperCache
const copy = {
  key: 'copy-id',
  path: '/projects/book-id/branches/branch-id/chapters/chapter-id',
} as Copy

it('opens a device copy through the book route and preserves its exact key', () => {
  expect(offlineCopyLocation(cache, copy)).toEqual({
    path: '/book/book-id/write/chapter-id',
    query: { copy: 'copy-id' },
  })
})

it('opens an unsynced offline chapter through the book route', () => {
  expect(offlineCopyLocation(cache, {
    ...copy,
    newChapter: { id: 'local-chapter-id', title: '本机新章', volume: null },
  })).toEqual({
    path: '/book/book-id/write/local-chapter-id',
    query: { copy: 'copy-id' },
  })
})
