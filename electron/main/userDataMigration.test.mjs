import { describe, expect, test } from 'vitest'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { migrateLegacyDbLayout } = require('./userDataMigration.js')

function tempDir() { return fs.mkdtempSync(path.join(os.tmpdir(), 'qingyu-migration-')) }

describe('userData legacy db migration', () => {
  test('restores a missing root database and retains a backup', () => {
    const root = tempDir()
    fs.mkdirSync(path.join(root, 'db'))
    fs.writeFileSync(path.join(root, 'db', 'qingyu.db'), 'legacy-data')

    const result = migrateLegacyDbLayout(root, new Date('2026-07-21T00:00:00.000Z'))

    expect(result.migrated).toEqual(['qingyu.db'])
    expect(fs.readFileSync(path.join(root, 'qingyu.db'), 'utf8')).toBe('legacy-data')
    expect(fs.readFileSync(path.join(root, 'migrations', 'legacy-db-2026-07-21T00-00-00-000Z', 'qingyu.db'), 'utf8')).toBe('legacy-data')
    fs.rmSync(root, { recursive: true, force: true })
  })

  test('never overwrites an existing root database', () => {
    const root = tempDir()
    fs.mkdirSync(path.join(root, 'db'))
    fs.writeFileSync(path.join(root, 'db', 'qingyu.db'), 'legacy-data')
    fs.writeFileSync(path.join(root, 'qingyu.db'), 'current-data')

    const result = migrateLegacyDbLayout(root, new Date('2026-07-21T00:00:00.000Z'))

    expect(result.migrated).toEqual([])
    expect(fs.readFileSync(path.join(root, 'qingyu.db'), 'utf8')).toBe('current-data')
    fs.rmSync(root, { recursive: true, force: true })
  })

  test('does not create repeated backups when the legacy file is unchanged', () => {
    const root = tempDir()
    fs.mkdirSync(path.join(root, 'db'))
    fs.writeFileSync(path.join(root, 'db', 'qingyu.db'), 'legacy-data')
    migrateLegacyDbLayout(root, new Date('2026-07-21T00:00:00.000Z'))

    const result = migrateLegacyDbLayout(root, new Date('2026-07-22T00:00:00.000Z'))

    expect(result.backedUp).toEqual([])
    expect(fs.readdirSync(path.join(root, 'migrations')).filter(name => /^legacy-db-\d{4}-/.test(name))).toHaveLength(1)
    fs.rmSync(root, { recursive: true, force: true })
  })
})
