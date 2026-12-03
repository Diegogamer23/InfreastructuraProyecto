import test from 'node:test'
import assert from 'node:assert/strict'
import { summarizeBudgetUsage, summarizeDashboard } from '../src/services/dashboardSummary.js'

const now = new Date(2026, 11, 3, 12)
const transactions = [
  { transactionId: '1', date: '2026-12-01', type: 'income', amount: '1000', status: 'actual' },
  { transactionId: '2', date: '2026-12-02', type: 'expense', amount: '500', category: 'comida', status: 'actual' },
  { transactionId: '3', date: '2026-12-03', type: 'expense', amount: '200', category: 'vivienda', status: 'planned' },
  { transactionId: '4', date: '2026-11-02', type: 'income', amount: '900', status: 'actual' },
  { transactionId: '5', date: '2026-11-03', type: 'expense', amount: '400', category: 'comida', status: 'actual' },
  { transactionId: '6', date: '2026-10-02', type: 'income', amount: '800', status: 'actual' },
  { transactionId: '7', date: '2026-10-03', type: 'expense', amount: '300', category: 'comida', status: 'actual' },
]

test('summarizes only realized current-month income and expenses', () => {
  const summary = summarizeDashboard(transactions, now)

  assert.equal(summary.currentMonth, '2026-12')
  assert.equal(summary.income, 1000)
  assert.equal(summary.expenses, 500)
  assert.equal(summary.balance, 500)
  assert.equal(summary.plannedExpenses, 200)
  assert.deepEqual(summary.categories, [['comida', 500]])
})

test('estimates from prior months with activity and keeps the estimate labeled separately', () => {
  const summary = summarizeDashboard(transactions, now)

  assert.equal(summary.previousMonths.length, 2)
  assert.equal(summary.forecast.income, 850)
  assert.equal(summary.forecast.expenses, 350)
})

test('summarizes monthly budget use without counting planned expenses or income', () => {
  const summary = summarizeBudgetUsage(transactions, [
    { category: 'comida', limitAmount: '1000' },
    { category: 'vivienda', limitAmount: '300' },
  ], '2026-12')

  assert.equal(summary.limit, 1300)
  assert.equal(summary.spent, 500)
  assert.equal(summary.remaining, 800)
  assert.equal(summary.progress, 500 / 1300 * 100)
  assert.equal(summary.categoryCount, 2)
})

test('shows no forecast when there is no previous-month activity', () => {
  assert.equal(summarizeDashboard([], now).forecast, null)
})
