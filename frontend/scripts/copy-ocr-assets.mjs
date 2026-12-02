import { copyFile, mkdir } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const assetRoot = path.join(frontendRoot, 'public', 'ocr')
const coreRoot = path.join(assetRoot, 'core')
const languageRoot = path.join(assetRoot, 'lang')

await Promise.all([mkdir(coreRoot, { recursive: true }), mkdir(languageRoot, { recursive: true })])

const copies = [
  ['node_modules/tesseract.js/dist/worker.min.js', 'public/ocr/worker.min.js'],
  ['node_modules/tesseract.js/dist/worker.min.js.LICENSE.txt', 'public/ocr/worker.min.js.LICENSE.txt'],
  ['node_modules/tesseract.js/LICENSE.md', 'public/ocr/LICENSE.tesseract.js.md'],
  ['node_modules/tesseract.js-core/tesseract-core-lstm.wasm.js', 'public/ocr/core/tesseract-core-lstm.wasm.js'],
  ['node_modules/tesseract.js-core/tesseract-core-lstm.wasm', 'public/ocr/core/tesseract-core-lstm.wasm'],
  ['node_modules/tesseract.js-core/LICENSE', 'public/ocr/core/LICENSE'],
  ['node_modules/@tesseract.js-data/spa/4.0.0_best_int/spa.traineddata.gz', 'public/ocr/lang/spa.traineddata.gz'],
]

await Promise.all(copies.map(([source, target]) => copyFile(
  path.join(frontendRoot, source),
  path.join(frontendRoot, target),
)))
