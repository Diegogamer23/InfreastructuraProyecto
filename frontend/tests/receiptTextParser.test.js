import test from 'node:test'
import assert from 'node:assert/strict'
import { parseReceiptText } from '../src/services/receiptTextParser.js'

test('reads a labeled total, tax, date, and store from a Mexican receipt', () => {
  const draft = parseReceiptText(`
SUPERMERCADO DEL CENTRO
RFC ABC123
Fecha: 21/03/2026
Subtotal $1,000.00
IVA 16% $160.00
TOTAL $1,160.00 MXN
`)

  assert.equal(draft.merchant, 'SUPERMERCADO DEL CENTRO')
  assert.equal(draft.amount, '1160.00')
  assert.equal(draft.tax, '160.00')
  assert.equal(draft.date, '2026-03-21')
  assert.equal(draft.currency, 'MXN')
})

test('reads an amount on the line after the total label', () => {
  assert.equal(parseReceiptText('TIENDA\nTOTAL A PAGAR\n$249.50').amount, '249.50')
})

test('does not treat a subtotal as a total', () => {
  assert.equal(parseReceiptText('TIENDA\nSUBTOTAL $500.00').amount, '')
})

test('leaves a total blank when OCR appears to have dropped its first digit', () => {
  assert.equal(parseReceiptText('TIENDA\nTOTAL ,160.00 MXN').amount, '')
})

test('normalizes decimal comma and thousands separators', () => {
  assert.equal(parseReceiptText('TOTAL 1.234,50 MXN').amount, '1234.50')
})

test('flags foreign currency for manual conversion', () => {
  const draft = parseReceiptText('STORE\nTOTAL USD $42.10')
  assert.equal(draft.amount, '42.10')
  assert.equal(draft.currency, 'USD')
})

test('ignores an invalid calendar date', () => {
  assert.equal(parseReceiptText('TIENDA\nTOTAL $20.00\nFecha 31/02/2026').date, '')
})
