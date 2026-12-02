import test from 'node:test'
import assert from 'node:assert/strict'
import { parseReceiptText } from '../src/services/receiptTextParser.js'
import { arrangePdfTextItems } from '../src/services/receiptOcr.js'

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
  assert.equal(draft.category, 'comida')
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

test('reads a Spanish month name and suggests a category from the receipt', () => {
  const draft = parseReceiptText('CAFETERIA LA PLAZA\nFecha: 26 de noviembre de 2026\nIVA 16% $16.00\nTOTAL $116.00 MXN')

  assert.equal(draft.merchant, 'CAFETERIA LA PLAZA')
  assert.equal(draft.amount, '116.00')
  assert.equal(draft.tax, '16.00')
  assert.equal(draft.date, '2026-11-26')
  assert.equal(draft.category, 'comida')
})

test('reads Chedraui digital-ticket total, tax, date, products, category, and debit payment', () => {
  const draft = parseReceiptText(`
TIENDAS CHEDRAUI SA DE CV
CANT. ARTICULO PRECIO TOTAL
1.000 Tortilla De Harina 22.50 22.50 A
1.000 Pan Bimbo Blanco 6 58.00 58.00 A
1.000 MayonMcCoLigFra790 83.00 83.00 A
2.000 CCL 1.75 Light 32.00 64.00 B
1.000 Huevo Blanco 30 pz 64.00 64.00 A
0.514 Chuleta Cerdo Natu 89.90 46.20 A
0.508 Chuleta Cerdo Natu 89.90 45.66 A
0.464 Milanesa de Cerdo 99.90 46.35 A
0.634 Milanesa de Cerdo 99.90 63.33 A
0.092 Chile Habanero Nar 118.50 10.90 A
0.858 Aguacate Hass Kg 39.90 34.23 A
0.520 Limon S/Semilla Kg 34.90 18.14 A
0.904 Tortillas Blanca k 12.70 11.48 A
1.034 Tortillas Blanca k 12.70 13.13 A
** ** TOTAL M.N. $ 580.92
VF DEBITO PROSA 580.92
**IVA 0% A = 516.92
**IVA 16% B = 8.83
TOTAL DE ARTICULOS VENDIDOS = 15
20/11/2026 14:14 SUC.0274 TER.71 TRA.65
`)

  assert.equal(draft.merchant, 'TIENDAS CHEDRAUI SA DE CV')
  assert.equal(draft.amount, '580.92')
  assert.equal(draft.tax, '8.83')
  assert.equal(draft.date, '2026-11-20')
  assert.equal(draft.category, 'comida')
  assert.equal(draft.paymentMethod, 'debit')
  assert.equal(draft.items.length, 14)
  assert.deepEqual(draft.items.slice(0, 3), ['Tortilla De Harina', 'Pan Bimbo Blanco 6', 'MayonMcCoLigFra790'])
  assert.match(draft.description, /TIENDAS CHEDRAUI.*Tortilla De Harina/)
  assert.ok(draft.description.length <= 200)
  assert.match(draft.description, /productos más$/)
})

test('suggests health for a pharmacy receipt', () => {
  assert.equal(parseReceiptText('FARMACIA DEL SOL\nTOTAL $85.00 MXN').category, 'salud')
})

test('orders extracted PDF text by page position', () => {
  const items = [
    { str: '$150.00', transform: [1, 0, 0, 1, 220, 700] },
    { str: 'TOTAL', transform: [1, 0, 0, 1, 30, 700] },
    { str: 'CAFETERIA', transform: [1, 0, 0, 1, 30, 760] },
    { str: 'Fecha: 26/11/2026', transform: [1, 0, 0, 1, 30, 730] },
  ]

  assert.equal(arrangePdfTextItems(items), 'CAFETERIA\nFecha: 26/11/2026\nTOTAL $150.00')
})
