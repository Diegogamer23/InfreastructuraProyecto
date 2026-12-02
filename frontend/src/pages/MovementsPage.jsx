import { useCallback, useEffect, useRef, useState } from 'react'
import {
  confirmTransaction,
  createReceiptUpload,
  createTransaction,
  getReceiptUrl,
  uploadReceiptFile,
} from '../services/api.js'
import { useTransactions } from '../hooks/useTransactions.js'
import { consumeSharedReceipt } from '../services/sharedReceipt.js'
import { readReceiptFile } from '../services/receiptOcr.js'

const money = new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' })
const now = new Date()
const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
const categories = ['Comida', 'Vivienda', 'Transporte', 'Servicios', 'Salud', 'Escuela', 'Ropa', 'Entretenimiento', 'Ahorro', 'Otros']
const receiptTypes = new Set(['image/jpeg', 'image/png', 'application/pdf'])

function normalizeReceiptFile(file) {
  const extensionType = /\.jpe?g$/i.test(file.name) ? 'image/jpeg' : /\.png$/i.test(file.name) ? 'image/png' : /\.pdf$/i.test(file.name) ? 'application/pdf' : ''
  const type = receiptTypes.has(file.type) ? file.type : extensionType
  return type ? (file.type === type ? file : new File([file], file.name || 'ticket', { type })) : null
}

const sharedReceiptErrors = {
  size: 'El ticket compartido supera el límite de 10 MB.',
  type: 'Comparte una foto JPG o PNG, o un PDF de una página.',
  file: 'No se pudo recibir el archivo compartido. Inténtalo de nuevo.',
}

function initialReceiptError() {
  const sharedTicket = new URLSearchParams(window.location.search).get('sharedTicket')
  return sharedTicket && sharedTicket !== '1' ? (sharedReceiptErrors[sharedTicket] || sharedReceiptErrors.file) : ''
}

function amountOf(transaction) {
  const value = Number(transaction.amount)
  return Number.isFinite(value) ? value : 0
}

export default function MovementsPage() {
  const { transactions, loading, error, refresh } = useTransactions()
  const [form, setForm] = useState({ type: 'expense', status: 'actual', amount: '', tax: '', category: 'comida', description: '', date: today, paymentMethod: 'debit' })
  const [formError, setFormError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)
  const [receiptId, setReceiptId] = useState('')
  const [receiptBusy, setReceiptBusy] = useState(false)
  const [receiptProgress, setReceiptProgress] = useState(0)
  const [receiptError, setReceiptError] = useState(initialReceiptError)
  const [receiptMessage, setReceiptMessage] = useState('')
  const [receiptUrls, setReceiptUrls] = useState({})
  const [confirmingId, setConfirmingId] = useState('')
  const cameraInput = useRef(null)
  const fileInput = useRef(null)
  const sharedReceiptHandled = useRef(false)
  const ordered = [...transactions].sort((a, b) => (b.date || '').localeCompare(a.date || '') || (b.createdAt || '').localeCompare(a.createdAt || ''))

  function update(field, value) {
    setForm((current) => ({ ...current, [field]: value }))
    if (field === 'type' && value === 'income' && receiptId) {
      setReceiptId('')
      setForm((current) => ({ ...current, tax: '' }))
      setReceiptMessage('El ticket no se asociará al ingreso.')
    }
  }

  const processReceiptFile = useCallback(async (file) => {
    setReceiptError('')
    setReceiptMessage('')
    setReceiptId('')
    setForm((current) => ({ ...current, tax: '' }))
    const receiptFile = normalizeReceiptFile(file)
    if (!receiptFile) {
      setReceiptError('Elige una foto JPG o PNG, o un PDF de una página.')
      return
    }
    if (receiptFile.size < 1 || receiptFile.size > 10 * 1024 * 1024) {
      setReceiptError('El archivo debe pesar 10 MB o menos.')
      return
    }

    setReceiptBusy(true)
    setReceiptProgress(0)
    let draft = null
    let readError = ''
    try {
      const isPdf = receiptFile.type === 'application/pdf'
      setReceiptMessage(isPdf ? 'Leyendo el PDF en este dispositivo…' : 'Leyendo la foto en este dispositivo…')
      try {
        draft = await readReceiptFile(receiptFile, setReceiptProgress)
      } catch (requestError) {
        readError = requestError.message || `No pude leer el texto del ${isPdf ? 'PDF' : 'ticket'}.`
      }

      setReceiptMessage('Guardando el ticket en tu espacio privado…')
      let uploaded = false
      try {
        const upload = await createReceiptUpload(receiptFile)
        await uploadReceiptFile(receiptFile, upload)
        setReceiptId(upload.receiptId)
        uploaded = true
      } catch (uploadError) {
        setReceiptError(`${uploadError.message || 'No se pudo guardar el ticket.'}${draft?.amount ? ' La sugerencia leída sigue en el formulario; puedes guardar el gasto sin adjunto.' : ''}`)
      }

      setForm((current) => ({
        ...current,
        type: 'expense',
        status: 'actual',
        amount: draft?.currency && draft.currency !== 'MXN' ? '' : (draft?.amount || ''),
        tax: draft?.currency && draft.currency !== 'MXN' ? '' : (draft?.tax || ''),
        category: draft?.category || '',
        description: draft?.description || draft?.merchant || '',
        date: draft?.date || '',
        paymentMethod: draft?.paymentMethod || '',
      }))

      if (readError) {
        setReceiptMessage(`${readError} ${uploaded ? 'El ticket quedó adjunto.' : 'No se pudo adjuntar el archivo.'}`)
      } else {
        const amountNote = draft?.amount ? ` Total sugerido: ${money.format(Number(draft.amount))}.` : ' No identifiqué el total; captura el monto manualmente.'
        const currencyNote = draft?.currency && draft.currency !== 'MXN' ? ` Detecté ${draft.currency}; no hice conversión, captura el equivalente en MXN.` : draft?.amount && !draft.currency ? ' Confirma que el importe esté en MXN.' : ''
        const uploadNote = uploaded ? ' El ticket quedó adjunto.' : ' El archivo no se guardó como adjunto.'
        const detected = [draft?.merchant && 'comercio', draft?.items?.length && 'productos', draft?.amount && 'monto', draft?.tax && 'impuesto', draft?.date && 'fecha', draft?.category && 'categoría', draft?.paymentMethod && 'forma de pago'].filter(Boolean)
        const fieldsNote = detected.length ? ` Identifiqué: ${detected.join(', ')}.` : ' No pude identificar campos con claridad.'
        const paymentLabel = { cash: 'efectivo', debit: 'débito', credit: 'crédito' }[draft?.paymentMethod]
        const paymentNote = paymentLabel ? ` Sugiero ${paymentLabel}; confirma que coincida con tu pago.` : ' Elige manualmente efectivo, débito o crédito.'
        setReceiptMessage(`Lectura terminada en este dispositivo.${fieldsNote}${amountNote}${currencyNote}${uploadNote} Revisa los datos.${paymentNote}`)
      }
    } finally {
      setReceiptBusy(false)
      setReceiptProgress(0)
    }
  }, [])

  useEffect(() => {
    if (sharedReceiptHandled.current) return
    const url = new URL(window.location.href)
    const sharedTicket = url.searchParams.get('sharedTicket')
    if (!sharedTicket) return

    sharedReceiptHandled.current = true
    url.searchParams.delete('sharedTicket')
    window.history.replaceState(window.history.state, '', url)
    if (sharedTicket !== '1') return

    consumeSharedReceipt()
      .then((file) => {
        if (file) return processReceiptFile(file)
        setReceiptError('No se encontró el ticket compartido. Vuelve a compartirlo desde tu dispositivo.')
      })
      .catch((requestError) => setReceiptError(requestError.message || 'No se pudo recibir el ticket compartido.'))
  }, [processReceiptFile])

  function handleReceiptChange(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (file) processReceiptFile(file)
  }

  async function openReceipt(id) {
    const previewWindow = window.open('about:blank', '_blank')
    if (previewWindow) previewWindow.opener = null
    try {
      const result = await getReceiptUrl(id)
      if (previewWindow) {
        previewWindow.location.replace(result.url)
      } else {
        setReceiptUrls((current) => ({ ...current, [id]: result.url }))
      }
    } catch (requestError) {
      if (previewWindow) previewWindow.close()
      setReceiptError(requestError.message || 'No se pudo abrir el ticket.')
    }
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setFormError('')
    setNotice('')
    const amount = Number(form.amount)
    if (!Number.isFinite(amount) || amount <= 0) {
      setFormError('Escribe un monto mayor que cero.')
      return
    }
    const tax = form.tax.trim() ? Number(form.tax) : null
    if (tax !== null && (!Number.isFinite(tax) || tax < 0)) {
      setFormError('Escribe un impuesto válido de cero o más.')
      return
    }
    setSaving(true)
    try {
      await createTransaction({
        ...form,
        amount: amount.toFixed(2),
        ...(tax !== null ? { tax: tax.toFixed(2) } : {}),
        ...(receiptId ? { receiptId } : {}),
      })
      await refresh()
      setNotice(receiptId ? 'Gasto guardado con su ticket.' : 'Movimiento guardado y consultado desde tu cuenta.')
      setForm((current) => ({ ...current, amount: '', tax: '', description: '', date: today }))
      setReceiptId('')
      setReceiptMessage('')
    } catch (requestError) {
      setFormError(requestError.message || 'No se pudo guardar el movimiento.')
    } finally {
      setSaving(false)
    }
  }

  async function handleConfirm(item) {
    const current = Number(item.amount)
    const promptAmount = window.prompt('Monto real al confirmar (deja igual para no cambiarlo):', Number.isFinite(current) ? current.toFixed(2) : '')
    if (promptAmount === null) return
    const promptDate = window.prompt('Fecha real (YYYY-MM-DD, deja igual para no cambiarla):', item.date || today)
    if (promptDate === null) return

    const changes = {}
    const trimmedAmount = promptAmount.trim()
    if (trimmedAmount && trimmedAmount !== String(item.amount)) {
      const parsed = Number(trimmedAmount)
      if (!Number.isFinite(parsed) || parsed <= 0) {
        setFormError('El monto real debe ser mayor que cero.')
        return
      }
      changes.amount = parsed.toFixed(2)
    }
    const trimmedDate = promptDate.trim()
    if (trimmedDate && trimmedDate !== item.date) {
      changes.date = trimmedDate
    }

    setConfirmingId(item.transactionId)
    setFormError('')
    setNotice('')
    try {
      await confirmTransaction(item.transactionId, changes)
      await refresh()
      setNotice('Movimiento confirmado como realizado.')
    } catch (requestError) {
      setFormError(requestError.message || 'No se pudo confirmar el movimiento.')
    } finally {
      setConfirmingId('')
    }
  }

  return (
    <div className="page-stack">
      <section className="page-title-row">
        <div><span className="eyebrow">INGRESOS Y GASTOS</span><h1>Movimientos</h1><p>Registra lo que ya pasó o lo que tienes previsto.</p></div>
        <span className="count-pill">{transactions.length} registrados</span>
      </section>

      <section className="movement-layout">
        <article className="panel movement-form-panel">
          <div className="panel-heading"><div><h2>Nuevo movimiento</h2><p>Tu información queda asociada a tu cuenta.</p></div><span className="panel-spark">＋</span></div>
          {formError && <div className="alert alert-error" role="alert">{formError}</div>}
          {notice && <div className="alert alert-success" role="status">{notice}</div>}
          <div className="receipt-capture">
            <div className="field">
              <span>Agregar ticket <small>(opcional)</small></span>
              <div className="receipt-actions">
                <input
                  ref={cameraInput}
                  className="receipt-file-input"
                  type="file"
                  accept="image/jpeg,image/png"
                  capture="environment"
                  onChange={handleReceiptChange}
                  disabled={receiptBusy || saving}
                  tabIndex={-1}
                  aria-hidden="true"
                />
                <input
                  ref={fileInput}
                  className="receipt-file-input"
                  type="file"
                  accept="image/jpeg,image/png,application/pdf"
                  onChange={handleReceiptChange}
                  disabled={receiptBusy || saving}
                  tabIndex={-1}
                  aria-hidden="true"
                />
                <button className="button receipt-action-button" type="button" onClick={() => cameraInput.current?.click()} disabled={receiptBusy || saving} aria-describedby="receipt-help" aria-label="Tomar una foto del ticket">
                  Tomar foto
                </button>
                <button className="button receipt-action-button" type="button" onClick={() => fileInput.current?.click()} disabled={receiptBusy || saving} aria-describedby="receipt-help" aria-label="Elegir una foto o PDF del ticket">
                  Elegir archivo
                </button>
              </div>
            </div>
            <small id="receipt-help" className="receipt-help">Toma una foto, elige una imagen o PDF de una página (hasta 10 MB), o comparte el archivo desde otra app. Las fotos y los PDF se leen en este dispositivo. Revisa el comercio, monto, impuesto, fecha y categoría; la forma de pago se elige manualmente. Para compartir desde otra app, instala Finanzas Claras desde el navegador. El ticket se guarda en privado y se elimina después de 30 días.</small>
            {receiptBusy && <p className="receipt-status" role="status">{receiptProgress > 0 ? `Leyendo ticket: ${receiptProgress}%…` : 'Leyendo el ticket en este dispositivo y guardándolo…'}</p>}
            {receiptError && <div className="alert alert-error" role="alert">{receiptError}</div>}
            {receiptMessage && <div className="alert alert-success" role="status">{receiptMessage}</div>}
          </div>
          <form className="form-stack" onSubmit={handleSubmit}>
            <div className="segmented-control" role="group" aria-label="Tipo de movimiento">
              <button className={form.type === 'expense' ? 'selected expense-choice' : ''} type="button" onClick={() => update('type', 'expense')}>− Gasto</button>
            <button className={form.type === 'income' ? 'selected income-choice' : ''} type="button" onClick={() => update('type', 'income')} disabled={receiptBusy}>＋ Ingreso</button>
            </div>
            <label className="field"><span>Monto (MXN)</span><div className="input-prefix"><span>$</span><input inputMode="decimal" min="0.01" step="0.01" type="number" value={form.amount} onChange={(event) => update('amount', event.target.value)} placeholder="0.00" required /></div></label>
            <label className="field"><span>Impuestos (MXN, opcional)</span><div className="input-prefix"><span>$</span><input inputMode="decimal" min="0" step="0.01" type="number" value={form.tax} onChange={(event) => update('tax', event.target.value)} placeholder="Sugerencia del ticket" /></div></label>
            <div className="form-two-columns">
              <label className="field"><span>Categoría</span><select value={form.category} onChange={(event) => update('category', event.target.value)} required><option value="">Selecciona una categoría</option>{categories.map((category) => <option key={category} value={category.toLowerCase()}>{category}</option>)}</select></label>
              <label className="field"><span>Fecha</span><input type="date" value={form.date} onChange={(event) => update('date', event.target.value)} required /></label>
            </div>
            <div className="form-two-columns">
              <label className="field"><span>Estado</span><select value={form.status} onChange={(event) => update('status', event.target.value)}><option value="actual">Realizado</option><option value="planned">Previsto</option></select></label>
              <label className="field"><span>Forma de pago</span><select value={form.paymentMethod} onChange={(event) => update('paymentMethod', event.target.value)} required><option value="">Selecciona una forma de pago</option><option value="cash">Efectivo</option><option value="debit">Débito</option><option value="credit">Crédito</option></select></label>
            </div>
            <label className="field"><span>Descripción <small>(opcional)</small></span><input maxLength="200" value={form.description} onChange={(event) => update('description', event.target.value)} placeholder="Ej. Supermercado de la semana" /></label>
            <button className="button button-primary button-full" type="submit" disabled={saving || receiptBusy}>{saving ? 'Guardando…' : receiptBusy ? 'Leyendo ticket…' : 'Guardar movimiento'}</button>
          </form>
        </article>

        <article className="panel movement-history-panel">
          <div className="panel-heading"><div><h2>Historial</h2><p>Hasta los últimos 100 movimientos</p></div><button className="icon-button" type="button" onClick={() => refresh().catch(() => {})} aria-label="Actualizar historial">↻</button></div>
          {error && <div className="alert alert-error" role="alert">{error}</div>}
          {loading ? <p className="empty-state">Cargando movimientos…</p> : ordered.length === 0 ? <div className="empty-state"><div className="empty-mark">↕</div><strong>Aún no hay movimientos</strong><p>Usa el formulario para registrar tu primera entrada o gasto.</p></div> : <div className="table-scroll"><table className="movement-table"><thead><tr><th>Movimiento</th><th>Fecha</th><th>Estado</th><th className="number-cell">Monto</th></tr></thead><tbody>{ordered.map((item) => <tr key={item.transactionId}>
            <td><div className="table-description"><span className={`transaction-mark small-mark ${item.type === 'income' ? 'mark-income' : 'mark-expense'}`}>{item.type === 'income' ? '＋' : '−'}</span><span><strong>{item.description || item.category || 'Movimiento'}</strong><small>{item.category || 'Sin categoría'} · {item.paymentMethod || 'pago'}</small>{item.receiptId && (receiptUrls[item.receiptId] ? <a className="text-button receipt-view-link" href={receiptUrls[item.receiptId]} target="_blank" rel="noreferrer">Abrir ticket</a> : <button className="text-button receipt-view-link" type="button" onClick={() => openReceipt(item.receiptId)}>Ver ticket</button>)}</span></div></td>
            <td>{item.date || '—'}</td><td><span className={`status-pill ${item.status === 'planned' ? 'status-planned' : 'status-actual'}`}>{item.status === 'planned' ? 'Previsto' : 'Realizado'}</span>{item.status === 'planned' && <button className="text-button confirm-planned-button" type="button" onClick={() => handleConfirm(item)} disabled={confirmingId === item.transactionId}>{confirmingId === item.transactionId ? 'Confirmando…' : 'Confirmar'}</button>}</td><td className={`number-cell ${item.type === 'income' ? 'amount-income' : ''}`}>{item.type === 'income' ? '+' : '−'}{money.format(amountOf(item))}</td>
          </tr>)}</tbody></table></div>}
        </article>
      </section>
    </div>
  )
}
