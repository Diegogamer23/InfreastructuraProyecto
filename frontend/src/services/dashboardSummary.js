function monthKey(date) {
  const month = String(date.getMonth() + 1).padStart(2, '0')
  return String(date.getFullYear()) + '-' + month
}

function amountOf(item) {
  const amount = Number(item?.amount)
  return Number.isFinite(amount) ? amount : 0
}

export function summarizeDashboard(transactions = [], now = new Date()) {
  const rows = Array.isArray(transactions) ? transactions : []
  const currentMonth = monthKey(now)
  const monthRows = rows.filter((item) => item.date?.slice(0, 7) === currentMonth)
  const actualRows = monthRows.filter((item) => item.status !== 'planned')
  const income = actualRows
    .filter((item) => item.type === 'income')
    .reduce((total, item) => total + amountOf(item), 0)
  const expenses = actualRows
    .filter((item) => item.type !== 'income')
    .reduce((total, item) => total + amountOf(item), 0)
  const plannedExpenses = monthRows
    .filter((item) => item.status === 'planned' && item.type !== 'income')
    .reduce((total, item) => total + amountOf(item), 0)

  const categoryTotals = actualRows
    .filter((item) => item.type !== 'income')
    .reduce((totals, item) => {
      const category = item.category || 'Otros'
      totals[category] = (totals[category] || 0) + amountOf(item)
      return totals
    }, {})
  const categories = Object.entries(categoryTotals)
    .sort((first, second) => second[1] - first[1])
    .slice(0, 4)

  const previousMonths = [1, 2, 3].map((offset) => {
    const date = new Date(now.getFullYear(), now.getMonth() - offset, 1)
    const key = monthKey(date)
    const monthRowsBefore = rows.filter((item) => item.date?.startsWith(key) && item.status !== 'planned')
    return {
      key,
      income: monthRowsBefore.filter((item) => item.type === 'income').reduce((total, item) => total + amountOf(item), 0),
      expenses: monthRowsBefore.filter((item) => item.type !== 'income').reduce((total, item) => total + amountOf(item), 0),
      hasActivity: monthRowsBefore.length > 0,
    }
  }).filter((month) => month.hasActivity)

  const forecast = previousMonths.length ? {
    income: previousMonths.reduce((total, month) => total + month.income, 0) / previousMonths.length,
    expenses: previousMonths.reduce((total, month) => total + month.expenses, 0) / previousMonths.length,
  } : null

  const recent = [...rows]
    .sort((first, second) => (second.date || '').localeCompare(first.date || '')
      || (second.createdAt || '').localeCompare(first.createdAt || ''))
    .slice(0, 5)

  return {
    currentMonth,
    income,
    expenses,
    balance: income - expenses,
    plannedExpenses,
    categories,
    maxCategory: Math.max(1, ...categories.map(([, amount]) => amount)),
    previousMonths,
    forecast,
    recent,
  }
}

export function summarizeBudgetUsage(transactions = [], budgets = [], month) {
  const rows = Array.isArray(transactions) ? transactions : []
  const limits = Array.isArray(budgets) ? budgets : []
  const summaries = limits.map((budget) => {
    const category = String(budget.category || '').toLowerCase()
    const limit = Number(budget.limitAmount) || 0
    const spent = rows
      .filter((item) => item.date?.startsWith(month)
        && item.type !== 'income'
        && item.status !== 'planned'
        && String(item.category || '').toLowerCase() === category)
      .reduce((total, item) => total + amountOf(item), 0)
    return { category, limit, spent }
  })

  const limit = summaries.reduce((total, item) => total + item.limit, 0)
  const spent = summaries.reduce((total, item) => total + item.spent, 0)

  return {
    limit,
    spent,
    remaining: limit - spent,
    progress: limit > 0 ? Math.min(100, (spent / limit) * 100) : 0,
    categoryCount: summaries.length,
  }
}
