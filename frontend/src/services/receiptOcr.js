import { parseReceiptText } from './receiptTextParser.js'
import { parsePayrollText } from './payrollTextParser.js'

function ocrAsset(path) {
  return new URL(`${import.meta.env.BASE_URL}ocr/${path}`, window.location.href).href
}

export function arrangePdfTextItems(items) {
  const rows = []

  for (const item of items) {
    const text = String(item.str || '').trim()
    if (!text) continue
    const x = Number(item.transform?.[4] || 0)
    const y = Number(item.transform?.[5] || 0)
    let row = rows.find((candidate) => Math.abs(candidate.y - y) < 2.5)
    if (!row) {
      row = { y, parts: [] }
      rows.push(row)
    }
    row.parts.push({ x, text })
  }

  return rows
    .sort((left, right) => right.y - left.y)
    .map((row) => row.parts.sort((left, right) => left.x - right.x).map((part) => part.text).join(' '))
    .join('\n')
}

async function recognizeImage(image, onProgress) {
  const { createWorker } = await import('tesseract.js')
  const worker = await createWorker('spa', 1, {
    workerPath: ocrAsset('worker.min.js'),
    corePath: ocrAsset('core/tesseract-core-lstm.wasm.js'),
    langPath: ocrAsset('lang'),
    gzip: true,
    logger: (status) => {
      if (status.status === 'recognizing text') onProgress(Math.round(status.progress * 100))
    },
  })

  try {
    const result = await worker.recognize(image)
    return { ...parseReceiptText(result.data.text), text: result.data.text }
  } finally {
    await worker.terminate()
  }
}

async function recognizeRawText(image, onProgress = () => {}) {
  const { createWorker } = await import('tesseract.js')
  const worker = await createWorker('spa', 1, {
    workerPath: ocrAsset('worker.min.js'),
    corePath: ocrAsset('core/tesseract-core-lstm.wasm.js'),
    langPath: ocrAsset('lang'),
    gzip: true,
    logger: (status) => {
      if (status.status === 'recognizing text') onProgress(Math.round(status.progress * 100))
    },
  })

  try {
    const result = await worker.recognize(image)
    return result.data.text
  } finally {
    await worker.terminate()
  }
}

function combineDrafts(textDraft, ocrDraft, text) {
  const items = textDraft.items?.length ? textDraft.items : (ocrDraft?.items || [])
  const merchant = textDraft.merchant || ocrDraft?.merchant || ''
  return {
    merchant,
    items,
    description: ocrDraft?.items?.length && !textDraft.items?.length
      ? ocrDraft.description
      : textDraft.description || ocrDraft?.description || merchant,
    amount: textDraft.amount || ocrDraft?.amount || '',
    tax: textDraft.tax || ocrDraft?.tax || '',
    date: textDraft.date || ocrDraft?.date || '',
    rawDate: textDraft.rawDate || ocrDraft?.rawDate || '',
    currency: textDraft.currency || ocrDraft?.currency || '',
    category: textDraft.category || ocrDraft?.category || '',
    paymentMethod: textDraft.paymentMethod || ocrDraft?.paymentMethod || '',
    text: text || ocrDraft?.text || '',
  }
}

export async function readReceiptImage(file, onProgress = () => {}) {
  return recognizeImage(file, onProgress)
}

async function renderPdfPage(page) {
  const initialViewport = page.getViewport({ scale: 1 })
  const maximumDimension = 2400
  const scale = Math.min(3, maximumDimension / Math.max(initialViewport.width, initialViewport.height))
  const viewport = page.getViewport({ scale })
  const canvas = document.createElement('canvas')
  canvas.width = Math.ceil(viewport.width)
  canvas.height = Math.ceil(viewport.height)
  const context = canvas.getContext('2d', { willReadFrequently: true })
  if (!context) throw new Error('No se pudo preparar el lector local del PDF.')

  await page.render({ canvas, canvasContext: context, viewport }).promise
  return canvas
}

export async function readReceiptPdf(file, onProgress = () => {}) {
  const pdfjs = await import('pdfjs-dist/legacy/build/pdf.mjs')
  pdfjs.GlobalWorkerOptions.workerSrc = ocrAsset('pdf.worker.min.mjs')
  const data = new Uint8Array(await file.arrayBuffer())
  const loadingTask = pdfjs.getDocument({ data, standardFontDataUrl: ocrAsset('pdf-fonts/') })
  const pdf = await loadingTask.promise

  try {
    if (pdf.numPages !== 1) {
      throw new Error('El ticket debe tener una sola página para poder revisarlo completo.')
    }

    const page = await pdf.getPage(1)
    const content = await page.getTextContent()
    const text = arrangePdfTextItems(content.items)
    const textDraft = parseReceiptText(text)
    const needsImageOcr = !text.trim()
      || !textDraft.amount
      || !textDraft.tax
      || !textDraft.date
      || !textDraft.merchant
      || !textDraft.category
      || !textDraft.paymentMethod
      || !textDraft.items?.length

    if (!needsImageOcr) return { ...textDraft, text }

    const canvas = await renderPdfPage(page)
    try {
      const ocrDraft = await recognizeImage(canvas, onProgress)
      return combineDrafts(textDraft, ocrDraft, text)
    } finally {
      canvas.width = 0
      canvas.height = 0
    }
  } finally {
    await loadingTask.destroy()
  }
}

export async function readReceiptFile(file, onProgress = () => {}) {
  return file.type === 'application/pdf'
    ? readReceiptPdf(file, onProgress)
    : readReceiptImage(file, onProgress)
}

export async function readPayrollFile(file, onProgress = () => {}) {
  let text

  if (file.type === 'application/pdf') {
    const pdfjs = await import('pdfjs-dist/legacy/build/pdf.mjs')
    pdfjs.GlobalWorkerOptions.workerSrc = ocrAsset('pdf.worker.min.mjs')
    const data = new Uint8Array(await file.arrayBuffer())
    const loadingTask = pdfjs.getDocument({ data, standardFontDataUrl: ocrAsset('pdf-fonts/') })
    const pdf = await loadingTask.promise

    try {
      if (pdf.numPages < 1 || pdf.numPages > 3) {
        throw new Error('El comprobante de nómina debe tener entre 1 y 3 páginas.')
      }

      const pages = []
      const pageCount = pdf.numPages
      for (let pageNumber = 1; pageNumber <= pageCount; pageNumber += 1) {
        const page = await pdf.getPage(pageNumber)
        const content = await page.getTextContent()
        const pageText = arrangePdfTextItems(content.items)
        pages.push(pageText)
      }
      text = pages.join('\n')

      if (parsePayrollText(text).amount || text.trim().length >= 100) {
        return { ...parsePayrollText(text), text }
      }

      let currentPage = 0
      const worker = await (async () => {
        const { createWorker } = await import('tesseract.js')
        return createWorker('spa', 1, {
          workerPath: ocrAsset('worker.min.js'),
          corePath: ocrAsset('core/tesseract-core-lstm.wasm.js'),
          langPath: ocrAsset('lang'),
          gzip: true,
          logger: (status) => {
            if (status.status === 'recognizing text') {
              onProgress(Math.round(((currentPage + status.progress) / pageCount) * 100))
            }
          },
        })
      })()

      try {
        const scannedPages = []
        for (let pageNumber = 1; pageNumber <= pageCount; pageNumber += 1) {
          currentPage = pageNumber - 1
          const page = await pdf.getPage(pageNumber)
          const canvas = await renderPdfPage(page)
          try {
            const result = await worker.recognize(canvas)
            scannedPages.push(result.data.text)
            onProgress(Math.round((pageNumber / pageCount) * 100))
          } finally {
            canvas.width = 0
            canvas.height = 0
          }
        }
        text = scannedPages.join('\n')
      } finally {
        await worker.terminate()
      }
    } finally {
      await loadingTask.destroy()
    }
  } else {
    text = await recognizeRawText(file, onProgress)
  }

  return { ...parsePayrollText(text), text }
}
