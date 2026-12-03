import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  IconArrowDownRight,
  IconArrowRight,
  IconArrowUpRight,
  IconCalendarMonth,
  IconChartBar,
  IconChevronRight,
  IconCreditCard,
  IconPlus,
  IconReceipt2,
  IconTrendingUp,
  IconWallet,
} from '@tabler/icons-react'
import { useTransactions } from '../hooks/useTransactions.js'
import { listBudgets } from '../services/api.js'
import { summarizeBudgetUsage, summarizeDashboard } from '../services/dashboardSummary.js'

const money = new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' })

function formatDate(value) {
  if (!value) return 'Sin fecha'
  const parsed = new Date(value.slice(0, 10) + 'T12:00:00')
  return new Intl.DateTimeFormat('es-MX', { day: '2-digit', month: 'short' }).format(parsed)
}

function formatMonth(value) {
  const parsed = new Date(value + '-01T12:00:00')
  return new Intl.DateTimeFormat('es-MX', { month: 'long', year: 'numeric' }).format(parsed)
}

function formatToday(value) {
  return new Intl.DateTimeFormat('es-MX', { day: '2-digit', month: 'short', year: 'numeric' }).format(value)
}

function SummaryLine({ label, amount, icon: Icon, tone, width }) {
  return (
    <div className="summary-line">
      <span className={'summary-line-icon ' + tone}><Icon size={19} stroke={1.8} /></span>
      <div className="summary-line-content">
        <div className="summary-line-heading"><span>{label}</span><strong>{money.format(amount)}</strong></div>
        <div className="summary-meter" aria-hidden="true"><span className={tone} style={{ width: width + '%' }} /></div>
      </div>
    </div>
  )
}

export default function DashboardPage() {
  const { transactions, loading, error, refresh } = useTransactions()
  const [budgets, setBudgets] = useState([])
  const [budgetsLoading, setBudgetsLoading] = useState(true)
  const [budgetsError, setBudgetsError] = useState('')
  const [budgetRetry, setBudgetRetry] = useState(0)
  const now = useMemo(() => new Date(), [])
  const summary = useMemo(() => summarizeDashboard(transactions, now), [transactions, now])
  const budgetUsage = useMemo(
    () => summarizeBudgetUsage(transactions, budgets, summary.currentMonth),
    [transactions, budgets, summary.currentMonth],
  )
  const largestMonthValue = Math.max(summary.income, summary.expenses, 1)
  const projectedBalance = summary.forecast ? summary.forecast.income - summary.forecast.expenses : 0

  useEffect(() => {
    let active = true
    listBudgets(summary.currentMonth)
      .then((rows) => {
        if (active) {
          setBudgets(rows)
          setBudgetsError('')
        }
      })
      .catch((requestError) => {
        if (active) setBudgetsError(requestError.message || 'No se pudieron cargar tus presupuestos.')
      })
      .finally(() => {
        if (active) setBudgetsLoading(false)
      })
    return () => { active = false }
  }, [summary.currentMonth, budgetRetry])

  function retryDashboard() {
    refresh().catch(() => {})
    setBudgetsError('')
    setBudgetsLoading(true)
    setBudgetRetry((value) => value + 1)
  }

  return (
    <div className="page-stack dashboard-page">
      <section className="dashboard-heading">
        <div>
          <span className="eyebrow">RESUMEN GENERAL</span>
          <h1>Tu panorama financiero</h1>
          <p>Una vista sencilla de tus ingresos, gastos y planes.</p>
        </div>
        <div className="dashboard-date"><IconCalendarMonth size={18} stroke={1.8} /><span>{formatToday(now)}</span></div>
      </section>

      {(error || budgetsError) && <div className="alert alert-error inline-alert" role="alert"><span>{error || budgetsError}</span><button className="text-button" type="button" onClick={retryDashboard}>Reintentar</button></div>}

      <section className="dashboard-hero-grid" aria-label="Resumen financiero del mes">
        <article className="dashboard-balance-card">
          <div className="dashboard-card-heading">
            <div><span className="dashboard-kicker">SALDO DEL MES</span><h2>{formatMonth(summary.currentMonth)}</h2></div>
            <span className="dashboard-icon-box"><IconWallet size={21} stroke={1.7} /></span>
          </div>
          <strong className="dashboard-balance-value">{loading ? '—' : money.format(summary.balance)}</strong>
          <p className="dashboard-balance-caption">Ingresos registrados menos gastos realizados</p>
          <div className="dashboard-summary-lines">
            <SummaryLine label="Ingresos" amount={summary.income} icon={IconArrowUpRight} tone="tone-income" width={Math.max(summary.income ? 5 : 0, summary.income / largestMonthValue * 100)} />
            <SummaryLine label="Gastos" amount={summary.expenses} icon={IconArrowDownRight} tone="tone-expense" width={Math.max(summary.expenses ? 5 : 0, summary.expenses / largestMonthValue * 100)} />
          </div>
        </article>

        <article className="dashboard-forecast-card">
          <div className="dashboard-card-heading">
            <div><span className="dashboard-kicker">A TENER EN CUENTA</span><h2>Estimación mensual</h2></div>
            <span className="dashboard-icon-box forecast-icon"><IconTrendingUp size={21} stroke={1.7} /></span>
          </div>
          {summary.forecast ? <>
            <p className="forecast-description">Promedio basado en los meses anteriores con actividad.</p>
            <strong className="forecast-balance">{money.format(projectedBalance)}</strong>
            <span className="forecast-label">Saldo estimado</span>
            <div className="forecast-details">
              <div><span>Ingresos</span><strong>{money.format(summary.forecast.income)}</strong></div>
              <div><span>Gastos</span><strong>{money.format(summary.forecast.expenses)}</strong></div>
            </div>
            <p className="forecast-note">Es un cálculo orientativo a partir de {summary.previousMonths.length} {summary.previousMonths.length === 1 ? 'mes' : 'meses'}; no garantiza resultados futuros.</p>
          </> : <div className="dashboard-empty-copy"><strong>Aún no hay historial suficiente</strong><p>Cuando registres movimientos en otros meses, verás aquí una estimación sencilla.</p></div>}
        </article>
      </section>

      <section className="dashboard-content-grid">
        <article className="panel dashboard-budget-card">
          <div className="panel-heading">
            <div className="heading-with-icon"><span className="panel-icon"><IconChartBar size={20} stroke={1.8} /></span><div><h2>Presupuesto</h2><p>{formatMonth(summary.currentMonth)}</p></div></div>
            <Link className="text-link" to="/app/budgets">Ver presupuesto <IconArrowRight size={16} stroke={1.8} /></Link>
          </div>
          {budgetsLoading ? <p className="dashboard-loading">Cargando presupuesto…</p> : budgetUsage.limit > 0 ? <>
            <span className="dashboard-metric-label">Gastos en categorías con límite</span>
            <div className="budget-summary-values"><strong>{money.format(budgetUsage.spent)}</strong><span>de {money.format(budgetUsage.limit)}</span><b>{Math.round(budgetUsage.progress)}%</b></div>
            <div className="progress-track dashboard-budget-track"><span className={'progress-fill ' + (budgetUsage.remaining < 0 ? 'budget-overfill' : 'budget-fill')} style={{ width: budgetUsage.progress + '%' }} /></div>
            <p className="dashboard-footnote">{budgetUsage.remaining < 0 ? 'Has rebasado el límite conjunto por ' + money.format(Math.abs(budgetUsage.remaining)) + '.' : 'Quedan ' + money.format(budgetUsage.remaining) + ' dentro de los límites que definiste.'}</p>
          </> : <div className="dashboard-empty-copy dashboard-budget-empty"><strong>Aún no tienes límites para este mes</strong><p>Define un presupuesto por categoría para comparar tus gastos.</p><Link className="text-link" to="/app/budgets">Crear presupuesto <IconChevronRight size={16} stroke={1.8} /></Link></div>}
          {summary.plannedExpenses > 0 && <div className="planned-summary"><span>Gastos previstos</span><strong>{money.format(summary.plannedExpenses)}</strong></div>}
        </article>

        <article className="panel dashboard-recent-card">
          <div className="panel-heading">
            <div className="heading-with-icon"><span className="panel-icon"><IconReceipt2 size={20} stroke={1.8} /></span><div><h2>Movimientos recientes</h2><p>Actividad de tu cuenta</p></div></div>
            <Link className="text-link" to="/app/movements">Ver todos <IconArrowRight size={16} stroke={1.8} /></Link>
          </div>
          {loading ? <p className="dashboard-loading">Cargando tus movimientos…</p> : summary.recent.length === 0 ? (
            <div className="dashboard-empty-copy"><strong>Aquí comienza tu panorama</strong><p>Registra un ingreso o gasto y aparecerá en este espacio.</p><Link className="text-link" to="/app/movements">Agregar el primero <IconChevronRight size={16} stroke={1.8} /></Link></div>
          ) : <div className="dashboard-recent-list">
            {summary.recent.map((item) => {
              const income = item.type === 'income'
              const Icon = income ? IconArrowUpRight : IconArrowDownRight
              return <div className="dashboard-recent-row" key={item.transactionId}>
                <span className={'recent-type-icon ' + (income ? 'tone-income' : 'tone-expense')}><Icon size={19} stroke={1.8} /></span>
                <span className="recent-copy"><strong>{item.description || item.category || (income ? 'Ingreso' : 'Gasto')}</strong><small>{formatDate(item.date)} · {item.category || 'Sin categoría'}</small></span>
                <span className={'recent-status ' + (item.status === 'planned' ? 'status-planned' : 'status-actual')}>{item.status === 'planned' ? 'Previsto' : 'Realizado'}</span>
                <strong className={'recent-amount ' + (income ? 'amount-income' : '')}>{income ? '+' : '−'}{money.format(Number(item.amount) || 0)}</strong>
              </div>
            })}
          </div>}
        </article>
      </section>

      <section className="dashboard-bottom-grid">
        <article className="panel dashboard-categories-card">
          <div className="panel-heading"><div className="heading-with-icon"><span className="panel-icon"><IconChartBar size={20} stroke={1.8} /></span><div><h2>Gastos por categoría</h2><p>Gastos realizados este mes</p></div></div></div>
          {loading ? <p className="dashboard-loading">Calculando…</p> : summary.categories.length === 0 ? <div className="dashboard-empty-copy"><strong>Aún no hay gastos registrados este mes</strong><p>Al capturar un gasto, aquí verás el reparto por categoría.</p></div> : <div className="dashboard-category-list">{summary.categories.map(([category, amount], index) => <div className="dashboard-category-item" key={category}>
            <div className="dashboard-category-heading"><span><i className={'dashboard-category-dot category-dot-' + index} />{category}</span><strong>{money.format(amount)}</strong></div>
            <div className="progress-track"><span className={'progress-fill category-fill-' + index} style={{ width: Math.max(5, amount / summary.maxCategory * 100) + '%' }} /></div>
          </div>)}</div>}
        </article>

        <article className="dashboard-quick-card">
          <span className="quick-card-icon"><IconReceipt2 size={25} stroke={1.7} /></span>
          <div><span className="dashboard-kicker">REGISTRA TUS MOVIMIENTOS</span><h2>Un paso sencillo para ver tus finanzas con claridad.</h2><p>Captura un ingreso o gasto y, si tienes el comprobante, adjúntalo al movimiento.</p></div>
          <div className="quick-card-actions"><Link className="button button-light" to="/app/movements"><IconPlus size={18} stroke={2} /> Registrar movimiento</Link><Link className="button button-quiet-light" to="/app/cards"><IconCreditCard size={18} stroke={1.8} /> Ver mis tarjetas</Link></div>
        </article>
      </section>

      <p className="dashboard-disclaimer">Los totales se calculan con los últimos 100 movimientos de esta cuenta. La estimación usa un promedio histórico y solo sirve como referencia.</p>
    </div>
  )
}
