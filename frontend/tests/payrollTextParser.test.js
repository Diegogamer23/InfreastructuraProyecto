import assert from 'node:assert/strict'
import test from 'node:test'
import { parsePayrollText } from '../src/services/payrollTextParser.js'

test('lee el neto y la fecha explícita de pago', () => {
  const result = parsePayrollText('Neto a pagar: $12,345.67\nFecha de pago: 30/11/2026')
  assert.equal(result.amount, '12345.67')
  assert.equal(result.date, '2026-11-30')
  assert.equal(result.category, 'nómina')
  assert.equal(result.paymentMethod, 'transfer')
})

test('interpreta formatos de moneda con coma decimal', () => {
  const result = parsePayrollText('Importe neto: $ 8.700,00 MXN\nFecha de depósito: 2026-10-31')
  assert.equal(result.amount, '8700.00')
  assert.equal(result.date, '2026-10-31')
})

test('calcula el neto solo si aparecen percepciones y deducciones', () => {
  const result = parsePayrollText('Total percepciones: $15,000.00\nTotal deducciones: $2,300.00')
  assert.equal(result.amount, '12700.00')
})

test('no confunde el sueldo bruto con el neto', () => {
  const result = parsePayrollText('Sueldo bruto: $20,000.00')
  assert.equal(result.amount, '')
})

test('no usa la fecha de emisión como fecha de pago', () => {
  const result = parsePayrollText('Fecha de emisión: 01/11/2026\nNeto pagado: $9,500.00')
  assert.equal(result.date, '')
  assert.equal(result.amount, '9500.00')
})

test('toma el final del periodo de nómina cuando no hay fecha de pago', () => {
  const result = parsePayrollText('Periodo de pago: 01/11/2026 al 15/11/2026\nTotal neto: $8,000.00')
  assert.equal(result.date, '2026-11-15')
})

test('no convierte una cantidad extranjera a pesos automáticamente', () => {
  const result = parsePayrollText('Net pay: USD 1,500.00\nPayment date: 2026-11-30')
  assert.equal(result.amount, '')
  assert.equal(result.currency, 'USD')
})

test('si la moneda no se detecta, conserva el importe para que la persona lo revise', () => {
  const result = parsePayrollText('Neto a pagar: 7,500.00\nFecha de pago: 30/11/2026')
  assert.equal(result.amount, '7500.00')
  assert.equal(result.currency, '')
})
