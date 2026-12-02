import { parseReceiptText } from './receiptTextParser.js'

function ocrAsset(path) {
  return new URL(`${import.meta.env.BASE_URL}ocr/${path}`, window.location.href).href
}

export async function readReceiptImage(file, onProgress = () => {}) {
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
    const result = await worker.recognize(file)
    return { ...parseReceiptText(result.data.text), text: result.data.text }
  } finally {
    await worker.terminate()
  }
}
