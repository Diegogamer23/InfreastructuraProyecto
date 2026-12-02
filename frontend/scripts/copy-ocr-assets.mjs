import { copyFile, cp, mkdir } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const assetRoot = path.join(frontendRoot, 'public', 'ocr')
const coreRoot = path.join(assetRoot, 'core')
const languageRoot = path.join(assetRoot, 'lang')
const pdfFontRoot = path.join(assetRoot, 'pdf-fonts')

await Promise.all([
  mkdir(coreRoot, { recursive: true }),
  mkdir(languageRoot, { recursive: true }),
  mkdir(pdfFontRoot, { recursive: true }),
])

const copies = [
  ['node_modules/tesseract.js/dist/worker.min.js', 'public/ocr/worker.min.js'],
  ['node_modules/tesseract.js/dist/worker.min.js.LICENSE.txt', 'public/ocr/worker.min.js.LICENSE.txt'],
  ['node_modules/tesseract.js/LICENSE.md', 'public/ocr/LICENSE.tesseract.js.md'],
  ['node_modules/tesseract.js-core/tesseract-core-lstm.wasm.js', 'public/ocr/core/tesseract-core-lstm.wasm.js'],
  ['node_modules/tesseract.js-core/tesseract-core-lstm.wasm', 'public/ocr/core/tesseract-core-lstm.wasm'],
  ['node_modules/tesseract.js-core/LICENSE', 'public/ocr/core/LICENSE'],
  ['node_modules/@tesseract.js-data/spa/4.0.0_best_int/spa.traineddata.gz', 'public/ocr/lang/spa.traineddata.gz'],
  ['node_modules/pdfjs-dist/legacy/build/pdf.worker.min.mjs', 'public/ocr/pdf.worker.min.mjs'],
  ['node_modules/pdfjs-dist/LICENSE', 'public/ocr/LICENSE.pdfjs.txt'],
]

await Promise.all([
  ...copies.map(([source, target]) => copyFile(
    path.join(frontendRoot, source),
    path.join(frontendRoot, target),
  )),
  cp(path.join(frontendRoot, 'node_modules/pdfjs-dist/standard_fonts'), pdfFontRoot, { recursive: true }),
])
