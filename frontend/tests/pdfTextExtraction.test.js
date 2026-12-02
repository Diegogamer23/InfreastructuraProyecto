import test from 'node:test'
import assert from 'node:assert/strict'
import { Buffer } from 'node:buffer'
import * as pdfjs from 'pdfjs-dist/legacy/build/pdf.mjs'
import { arrangePdfTextItems } from '../src/services/receiptOcr.js'
import { parseReceiptText } from '../src/services/receiptTextParser.js'

function makeReceiptPdf() {
  const stream = 'BT /F1 12 Tf 30 450 Td (CAFETERIA DEMO) Tj 0 -25 Td (Fecha: 26/11/2026) Tj 0 -25 Td (IVA $16.00) Tj 0 -25 Td (TOTAL $116.00 MXN) Tj ET'
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 500] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',
    `<< /Length ${Buffer.byteLength(stream)} >>\nstream\n${stream}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ]
  let pdf = '%PDF-1.4\n'
  const offsets = [0]

  for (const [index, object] of objects.entries()) {
    offsets.push(Buffer.byteLength(pdf))
    pdf += `${index + 1} 0 obj\n${object}\nendobj\n`
  }

  const xrefOffset = Buffer.byteLength(pdf)
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`
  for (const offset of offsets.slice(1)) pdf += `${String(offset).padStart(10, '0')} 00000 n \n`
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF`
  return new Uint8Array(Buffer.from(pdf))
}

test('extracts receipt fields from a digital one-page PDF', async () => {
  const loadingTask = pdfjs.getDocument({
    data: makeReceiptPdf(),
    useSystemFonts: true,
  })
  const document = await loadingTask.promise

  try {
    const page = await document.getPage(1)
    const content = await page.getTextContent()
    const text = arrangePdfTextItems(content.items)
    const draft = parseReceiptText(text)

    assert.equal(draft.merchant, 'CAFETERIA DEMO')
    assert.equal(draft.amount, '116.00')
    assert.equal(draft.tax, '16.00')
    assert.equal(draft.date, '2026-11-26')
    assert.equal(draft.category, 'comida')
  } finally {
    await loadingTask.destroy()
  }
})
