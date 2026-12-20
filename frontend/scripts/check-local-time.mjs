// Fails when a source file reads the browser's local clock directly.
//
// Every date and time a person reads is the agency's (src/utils/agencyTime.js).
// getHours / getMinutes / toLocaleTimeString answer in the browser's zone, so
// they are allowed only inside agencyTime.js, where the wall-clock bridge for
// react-big-calendar lives. Anywhere else, go through clock(), agencyParts()
// or wallClock().
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const SRC = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../src')
const HOME = path.join('utils', 'agencyTime.js')

// file (relative to src, with this OS's separators) -> reason it may read the local clock.
const ALLOWED = new Map([
  // e.g. [path.join('pages', 'Example.jsx'), 'why this one is a calendar wall Date'],
])

const PATTERN = /\.getHours\(|\.getMinutes\(|toLocaleTimeString\(/

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name)
    return e.isDirectory() ? walk(p) : [p]
  })
}

const problems = []
let scanned = 0
for (const file of walk(SRC).filter((f) => /\.jsx?$/.test(f))) {
  const rel = path.relative(SRC, file)
  if (rel === HOME || ALLOWED.has(rel)) continue
  scanned++
  fs.readFileSync(file, 'utf8').split('\n').forEach((line, i) => {
    if (PATTERN.test(line)) problems.push(`${rel}:${i + 1}: ${line.trim()}`)
  })
}

if (problems.length) {
  console.error(problems.join('\n'))
  console.error(`\nlocal-time check FAILED: ${problems.length} read(s) of the browser's clock outside utils/agencyTime.js`)
  process.exit(1)
}
console.log(`local-time check ok: ${scanned} files, none read the browser's clock`)
