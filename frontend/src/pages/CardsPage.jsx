import { useCallback, useEffect, useMemo, useState } from 'react'
import { IconArrowUpRight, IconCircleCheck, IconCreditCard, IconCreditCardPay, IconPlus, IconRefresh } from '@tabler/icons-react'
import { listCards, saveCard, setCardActive } from '../services/api.js'
import { useTransactions } from '../hooks/useTransactions.js'

const money = new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' })
const initialForm = {
  type: 'credit',
  name: '',
  issuer: '',
  creditLimit: '',
  currentBalance: '0',
  cutoffDay: '',
  paymentDueDay: '',
}

function amountOf(value) {
  const amount = Number(value)
  return Number.isFinite(amount) ? amount : 0
}

function currentMonthValue() {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

export default function CardsPage() {
  const { transactions, loading: transactionsLoading, error: transactionsError } = useTransactions()
  const [cards, setCards] = useState([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [editingCardId, setEditingCardId] = useState('')
  const [updatingCardId, setUpdatingCardId] = useState('')
  const [form, setForm] = useState(initialForm)
  const [reportMonth, setReportMonth] = useState(currentMonthValue)

  const refreshCards = useCallback(async (showLoading = true) => {
    if (showLoading) setLoading(true)
    setError('')
    try {
      setCards(await listCards())
    } catch (requestError) {
      setError(requestError.message || 'No se pudieron cargar tus tarjetas.')
    } finally {
      if (showLoading) setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    listCards()
      .then((rows) => {
        if (active) setCards(rows)
      })
      .catch((requestError) => {
        if (active) setError(requestError.message || 'No se pudieron cargar tus tarjetas.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const cardsWithDates = useMemo(() => cards
    .map((card) => {
      const type = card.type || 'credit'
      return { ...card, type, active: card.active !== false }
    })
    .sort((first, second) => Number(second.active) - Number(first.active) || first.name.localeCompare(second.name)), [cards])

  const activeCreditCards = cardsWithDates.filter((card) => card.active && card.type === 'credit')
  const totalLimit = activeCreditCards.reduce((total, card) => total + amountOf(card.creditLimit), 0)
  const totalBalance = activeCreditCards.reduce((total, card) => total + amountOf(card.currentBalance), 0)
  const activeCardCount = cardsWithDates.filter((card) => card.active).length
  const cardReports = cards.map((card) => {
    const rows = transactions.filter((item) => item.cardId === card.cardId
      && item.status !== 'planned'
      && item.date?.startsWith(reportMonth))
    const income = rows.filter((item) => item.type === 'income').reduce((total, item) => total + amountOf(item.amount), 0)
    const expenses = rows.filter((item) => item.type !== 'income').reduce((total, item) => total + amountOf(item.amount), 0)
    return { card, income, expenses, balance: income - expenses, count: rows.length }
  })

  function updateField(event) {
    const { name, value } = event.target
    setForm((current) => ({ ...current, [name]: value }))
  }

  function resetForm() {
    setForm(initialForm)
    setEditingCardId('')
  }

  function startEditing(card) {
    setEditingCardId(card.cardId)
    setForm({
      type: card.type || 'credit',
      name: card.name || '',
      issuer: card.issuer || '',
      creditLimit: String(card.creditLimit ?? ''),
      currentBalance: String(card.currentBalance ?? '0'),
      cutoffDay: String(card.cutoffDay ?? ''),
      paymentDueDay: String(card.paymentDueDay ?? ''),
    })
    setNotice('')
    setError('')
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    setNotice('')

    const creditLimit = Number(form.creditLimit)
    const currentBalance = Number(form.currentBalance)
    const cutoffDay = Number(form.cutoffDay)
    const paymentDueDay = Number(form.paymentDueDay)

    if (!Number.isFinite(currentBalance) || currentBalance < 0) {
      setError(form.type === 'credit' ? 'El saldo utilizado no puede ser negativo.' : 'El saldo aproximado no puede ser negativo.')
      return
    }
    if (form.type === 'credit') {
      if (!Number.isFinite(creditLimit) || creditLimit <= 0) {
        setError('El límite de crédito debe ser mayor que cero.')
        return
      }
      if (![cutoffDay, paymentDueDay].every((day) => Number.isInteger(day) && day >= 1 && day <= 31)) {
        setError('Las fechas de corte y pago deben ser días del mes entre 1 y 31.')
        return
      }
    }

    setSaving(true)
    try {
      await saveCard({
        ...(editingCardId ? { cardId: editingCardId } : {}),
        type: form.type,
        name: form.name.trim(),
        issuer: form.issuer.trim(),
        currentBalance: currentBalance.toFixed(2),
        ...(form.type === 'credit' ? {
          creditLimit: creditLimit.toFixed(2),
          cutoffDay,
          paymentDueDay,
        } : {}),
      })
      await refreshCards(false)
      resetForm()
      setNotice(editingCardId ? 'Tarjeta actualizada.' : 'Tarjeta guardada.')
    } catch (requestError) {
      setError(requestError.message || 'No se pudo guardar la tarjeta.')
    } finally {
      setSaving(false)
    }
  }

  async function toggleCardActive(card) {
    const active = card.active === false
    setUpdatingCardId(card.cardId)
    setError('')
    setNotice('')
    try {
      await setCardActive(card.cardId, active)
      await refreshCards(false)
      setNotice(active ? 'Tarjeta reactivada.' : 'Tarjeta desactivada. Se conservan sus movimientos anteriores.')
    } catch (requestError) {
      setError(requestError.message || 'No se pudo actualizar el estado de la tarjeta.')
    } finally {
      setUpdatingCardId('')
    }
  }

  return (
    <div className="page-stack">
      <section className="page-title-row">
        <div>
          <span className="eyebrow">ORGANIZA TUS TARJETAS</span>
          <h1>Tarjetas</h1>
          <p>Registra tarjetas de crédito o débito y decide cuáles sigues usando.</p>
        </div>
        <span className="count-pill">{cards.length} {cards.length === 1 ? 'tarjeta' : 'tarjetas'}</span>
      </section>

      {(error || notice) && <div className={`alert ${error ? 'alert-error' : 'alert-success'}`} role={error ? 'alert' : 'status'}>{error || notice}</div>}

      <section className="metric-grid cards-metrics" aria-label="Resumen de tarjetas">
        <article className="metric-card metric-featured">
          <div className="metric-heading"><span>Límite total</span><span className="metric-icon icon-purple"><IconCreditCard size={17} stroke={1.8} /></span></div>
          <strong className="metric-value">{money.format(totalLimit)}</strong>
          <span className="metric-footnote">Suma de los límites registrados</span>
        </article>
        <article className="metric-card">
          <div className="metric-heading"><span>Saldo utilizado</span><span className="metric-icon icon-orange"><IconArrowUpRight size={17} stroke={1.8} /></span></div>
          <strong className="metric-value">{money.format(totalBalance)}</strong>
          <span className="metric-footnote">Actualiza el saldo después de cada pago</span>
        </article>
        <article className="metric-card">
          <div className="metric-heading"><span>Crédito disponible</span><span className="metric-icon icon-green"><IconCircleCheck size={17} stroke={1.8} /></span></div>
          <strong className="metric-value">{money.format(totalLimit - totalBalance)}</strong>
          <span className="metric-footnote">Límite total menos saldo utilizado</span>
        </article>
        <article className="metric-card">
          <div className="metric-heading"><span>Tarjetas activas</span><span className="metric-icon"><IconCreditCard size={17} stroke={1.8} /></span></div>
          <strong className="metric-value">{activeCardCount}</strong>
          <span className="metric-footnote">Solo estas se ofrecen al registrar movimientos</span>
        </article>
      </section>

      <section className="panel card-report-panel">
        <div className="panel-heading">
          <div><h2>Reporte mensual por tarjeta</h2><p>Solo incluye movimientos realizados que tengan una tarjeta asociada.</p></div>
          <label className="month-picker"><span>Mes del reporte</span><input type="month" value={reportMonth} onChange={(event) => setReportMonth(event.target.value)} /></label>
        </div>
        {transactionsError && <div className="alert alert-error" role="alert">{transactionsError}</div>}
        {transactionsLoading ? <p className="empty-state">Calculando el reporte…</p> : cards.length === 0 ? <p className="empty-state">Registra una tarjeta para preparar el reporte.</p> : <div className="table-scroll"><table className="movement-table"><thead><tr><th>Tarjeta</th><th>Movimientos</th><th className="number-cell">Ingresos</th><th className="number-cell">Gastos</th><th className="number-cell">Neto</th></tr></thead><tbody>{cardReports.map(({ card, income, expenses, balance, count }) => <tr key={card.cardId}><td><strong>{card.name}</strong><small> · {card.issuer}</small></td><td>{count}</td><td className="number-cell amount-income">{money.format(income)}</td><td className="number-cell">{money.format(expenses)}</td><td className="number-cell">{money.format(balance)}</td></tr>)}</tbody></table>{!cardReports.some((item) => item.count) && <p className="empty-state">No hay movimientos asociados a tus tarjetas en este mes. Al registrar un gasto o ingreso, selecciónala en el formulario.</p>}</div>}
        <p className="data-note">El historial disponible para este reporte comprende los últimos 100 movimientos de la cuenta.</p>
      </section>

      <section className="cards-layout">
        <article className="panel card-form-panel">
          <div className="panel-heading">
            <div><h2>{editingCardId ? 'Editar tarjeta' : 'Registrar tarjeta'}</h2><p>Captura los datos manualmente.</p></div>
            <span className="panel-spark"><IconPlus size={18} stroke={1.8} /></span>
          </div>
          <form className="form-stack" onSubmit={handleSubmit}>
            <label className="field"><span>Tipo de tarjeta</span><select name="type" onChange={updateField} value={form.type}><option value="credit">Crédito</option><option value="debit">Débito</option></select></label>
            <label className="field"><span>Nombre para identificarla</span><input autoComplete="off" maxLength="80" name="name" onChange={updateField} placeholder="Ej. Tarjeta principal" required value={form.name} /></label>
            <label className="field"><span>Banco o emisor</span><input autoComplete="off" maxLength="60" name="issuer" onChange={updateField} placeholder="Ej. Banco" required value={form.issuer} /></label>
            <div className="form-two-columns">
              {form.type === 'credit' && <label className="field"><span>Límite de crédito</span><div className="input-prefix"><span>$</span><input inputMode="decimal" min="0.01" name="creditLimit" onChange={updateField} placeholder="0.00" required step="0.01" type="number" value={form.creditLimit} /></div></label>}
              <label className="field"><span>{form.type === 'credit' ? 'Saldo utilizado' : 'Saldo aproximado (manual)'}</span><div className="input-prefix"><span>$</span><input inputMode="decimal" min="0" name="currentBalance" onChange={updateField} required step="0.01" type="number" value={form.currentBalance} /></div></label>
            </div>
            {form.type === 'credit' && <div className="form-two-columns">
              <label className="field"><span>Día de corte</span><input inputMode="numeric" max="31" min="1" name="cutoffDay" onChange={updateField} placeholder="1–31" required type="number" value={form.cutoffDay} /></label>
              <label className="field"><span>Día límite de pago</span><input inputMode="numeric" max="31" min="1" name="paymentDueDay" onChange={updateField} placeholder="1–31" required type="number" value={form.paymentDueDay} /></label>
            </div>}
            <button className="button button-primary button-full" disabled={saving} type="submit">{saving ? 'Guardando…' : editingCardId ? 'Guardar cambios' : 'Guardar tarjeta'}</button>
            {editingCardId && <button className="button button-secondary button-full" onClick={resetForm} type="button">Cancelar edición</button>}
          </form>
          <div className="budget-form-note"><span>i</span><p>Son datos manuales para organizarte. La app no se conecta con bancos ni guarda números de tarjeta o CVV.</p></div>
        </article>

        <article className="panel cards-list-panel">
          <div className="panel-heading">
            <div><h2>Tus tarjetas</h2><p>Desactiva las que ya no uses; sus movimientos anteriores se conservan.</p></div>
            <button aria-label="Actualizar tarjetas" className="icon-button" onClick={() => refreshCards()} type="button"><IconRefresh size={18} stroke={1.8} /></button>
          </div>
          {loading ? <p className="empty-state">Cargando tarjetas…</p> : cardsWithDates.length === 0 ? (
            <div className="empty-state"><div className="empty-mark"><IconCreditCard size={20} stroke={1.8} /></div><strong>Aún no registras tarjetas</strong><p>Agrega una tarjeta para consultar su saldo utilizado y la próxima fecha límite de pago.</p></div>
          ) : (
            <div className="cards-grid">
              {cardsWithDates.map((card, index) => {
                const limit = amountOf(card.creditLimit)
                const balance = amountOf(card.currentBalance)
                const available = limit - balance
                const utilization = limit > 0 ? (balance / limit) * 100 : 0
                const overLimit = utilization > 100
                const isCredit = card.type === 'credit'
                return (
                  <article className={`credit-card${index % 2 ? ' credit-card-alt' : ''}${card.active ? '' : ' credit-card-inactive'}`} key={card.cardId}>
                    <div className="credit-card-top"><span className="credit-card-brand">{card.issuer}</span><span className="credit-card-chip" aria-hidden="true"><IconCreditCardPay size={21} stroke={1.8} /></span></div>
                    <h3>{card.name}</h3>
                    <div className="credit-card-dates"><span>{isCredit ? 'Crédito' : 'Débito'}</span><strong>{card.active ? 'Activa' : 'Desactivada'}</strong></div>
                    <div className="credit-card-balance"><span>{isCredit ? 'Saldo utilizado' : 'Saldo aproximado'}</span><strong>{money.format(balance)}</strong></div>
                    {isCredit && <>
                      <div className="progress-track card-progress"><span className={`progress-fill card-progress-fill${overLimit ? ' card-progress-over' : ''}`} style={{ width: `${Math.min(100, Math.max(balance > 0 ? 4 : 0, utilization))}%` }} /></div>
                      <div className="credit-card-meta"><span>Disponible<strong className={available < 0 ? 'card-negative' : ''}>{money.format(available)}</strong></span><span>Límite<strong>{money.format(limit)}</strong></span></div>
                      <div className="credit-card-dates"><span>Día de corte</span><strong>{card.cutoffDay}</strong></div>
                      <div className="credit-card-dates"><span>Día límite de pago</span><strong>{card.paymentDueDay}</strong></div>
                      {overLimit && <p className="card-warning">El saldo supera el límite registrado.</p>}
                    </>}
                    {!isCredit && <p className="card-warning">Saldo capturado manualmente; no se consulta al banco.</p>}
                    <div className="receipt-link-actions">
                      <button className="card-edit-button" onClick={() => startEditing(card)} type="button">Editar datos</button>
                      <button className="card-edit-button" onClick={() => toggleCardActive(card)} type="button" disabled={updatingCardId === card.cardId}>{updatingCardId === card.cardId ? 'Actualizando…' : card.active ? 'Desactivar' : 'Reactivar'}</button>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </article>
      </section>
    </div>
  )
}
