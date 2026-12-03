import { useCallback, useEffect, useRef, useState } from 'react'
import { IconArrowDownRight, IconArrowUpRight, IconArrowsExchange, IconPaperclip, IconPlus, IconRefresh } from '@tabler/icons-react'
import {
  createReceiptUpload,
  createTransaction,
  deleteReceipt,
  executePlannedTransaction,
  getReceiptUrl,
  listCards,
  uploadReceiptFile,
} from '../services/api.js'
import { useTransactions } from '../hooks/useTransactions.js'
import { consumeSharedReceipt } from '../services/sharedReceipt.js'
import { readPayrollFile, readReceiptFile } from '../services/receiptOcr.js'

const money = new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' })
const now = new Date()
const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
const categories = ['Comida', 'Vivienda', 'Transporte', 'Servicios', 'Salud', 'Escuela', 'Ropa', 'Entretenimiento', 'Ahorro', 'Otros']
const incomeCategories = ['Nómina', 'Trabajo independiente', 'Inversiones', 'Apoyo', 'Otros ingresos']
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
  const [receiptFileName, setReceiptFileName] = useState('')
  const [receiptBusy, setReceiptBusy] = useState(false)
  const [receiptProgress, setReceiptProgress] = useState(0)
  const [receiptError, setReceiptError] = useState(initialReceiptError)
  const [receiptMessage, setReceiptMessage] = useState('')
  const [cards, setCards] = useState([])
  const [cardsError, setCardsError] = useState('')
  const [executingId, setExecutingId] = useState('')
  const cameraInput = useRef(null)
  const fileInput = useRef(null)
  const sharedReceiptHandled = useRef(false)
  const ordered = [...transactions].sort((a, b) => (b.date || '').localeCompare(a.date || '') || (b.createdAt || '').localeCompare(a.createdAt || ''))
  const visibleCategories = form.type === 'income' ? incomeCategories : categories

  function update(field, value) {
    setForm((current) => {
      if (field !== 'type') return { ...current, [field]: value }
      const options = value === 'income' ? incomeCategories : categories
      const categoryStillValid = options.some((category) => category.toLowerCase() === current.category)
      return {
        ...current,
        type: value,
        category: categoryStillValid ? current.category : (value === 'income' ? 'nómina' : 'comida'),
        paymentMethod: value === 'income' && current.paymentMethod !== 'transfer' ? 'transfer' : current.paymentMethod,
      }
    })
  }

  const processReceiptFile = useCallback(async (file, documentType = form.type) => {
    setReceiptError('')
    setReceiptMessage('')
    setReceiptId('')
    setReceiptFileName('')
    const receiptFile = normalizeReceiptFile(file)
    if (!receiptFile) {
      setReceiptError('Elige una foto JPG o PNG, o un archivo PDF.')
      return false
    }
    if (receiptFile.size < 1 || receiptFile.size > 10 * 1024 * 1024) {
      setReceiptError('El archivo debe pesar 10 MB o menos.')
      return false
    }

    setReceiptBusy(true)
    setReceiptProgress(0)
    let draft = null
    let readError = ''
    let uploaded = false
    try {
      if (documentType === 'expense' || documentType === 'income') {
        const isPdf = receiptFile.type === 'application/pdf'
        const label = documentType === 'income' ? 'la nómina' : (isPdf ? 'el PDF' : 'la foto')
        setReceiptMessage(`Leyendo ${label} en este dispositivo…`)
        try {
          draft = documentType === 'income'
            ? await readPayrollFile(receiptFile, setReceiptProgress)
            : await readReceiptFile(receiptFile, setReceiptProgress)
        } catch (requestError) {
          readError = requestError.message || `No pude leer el texto de ${documentType === 'income' ? 'la nómina' : (isPdf ? 'el PDF' : 'el ticket')}.`
        }
      }

      setReceiptMessage(documentType === 'income' ? 'Guardando el comprobante en tu espacio privado…' : 'Guardando el ticket en tu espacio privado…')
      try {
        const upload = await createReceiptUpload(receiptFile, documentType)
        await uploadReceiptFile(receiptFile, upload)
        setReceiptId(upload.receiptId)
        setReceiptFileName(upload.fileName || receiptFile.name)
        uploaded = true
      } catch (uploadError) {
        setReceiptError(`${uploadError.message || 'No se pudo guardar el archivo.'}${draft?.amount ? ` La sugerencia leída sigue en el formulario; puedes guardar ${documentType === 'income' ? 'el ingreso' : 'el gasto'} sin adjunto.` : ''}`)
      }

      setForm((current) => documentType === 'income'
        ? {
          ...current,
          type: 'income',
          status: 'actual',
          amount: draft?.currency && draft.currency !== 'MXN' ? '' : (draft?.amount || ''),
          tax: '',
          category: draft?.category || 'nómina',
          description: draft?.description || 'Nómina',
          date: draft?.date || '',
          paymentMethod: 'transfer',
          cardId: '',
        }
        : {
          ...current,
          type: 'expense',
          status: 'actual',
          amount: draft?.currency && draft.currency !== 'MXN' ? '' : (draft?.amount || ''),
          tax: draft?.currency && draft.currency !== 'MXN' ? '' : (draft?.tax || ''),
          category: draft?.category || '',
          description: draft?.description || draft?.merchant || '',
          date: draft?.date || '',
          paymentMethod: draft?.paymentMethod || '',
        })

      if (documentType === 'income') {
        if (readError) {
          setReceiptMessage(`No pude leer la nómina. ${uploaded ? 'Quedó adjunta; captura el monto y la fecha manualmente.' : 'Captura el monto y la fecha manualmente.'}`)
        } else {
          const result = draft?.amount
            ? 'Nómina leída. Revisa el monto y la fecha antes de guardar.'
            : 'No identifiqué el sueldo neto; completa el monto y la fecha.'
          const currencyNote = draft?.currency && draft.currency !== 'MXN'
            ? ` Detecté ${draft.currency}; convierte el neto a MXN antes de capturarlo.`
            : draft?.amount && !draft.currency
              ? ' No apareció la moneda; confirma que el importe sea MXN.'
              : ''
          setReceiptMessage(`${result}${currencyNote}${uploaded ? ' Comprobante adjunto.' : ''}`)
        }
      } else if (readError) {
        setReceiptMessage(`No pude leer el ticket. ${uploaded ? 'Quedó adjunto; captura los datos.' : 'Captura los datos manualmente.'}`)
      } else {
        const currencyNote = draft?.currency && draft.currency !== 'MXN' ? ` Detecté ${draft.currency}; escribe el equivalente en MXN.` : ''
        const result = draft?.amount ? 'Ticket leído. Confirma monto y fecha.' : 'No identifiqué el total; captura el monto.'
        setReceiptMessage(`${result}${currencyNote}${uploaded ? ' Ticket adjunto.' : ''}`)
      }
    } finally {
      setReceiptBusy(false)
      setReceiptProgress(0)
    }
    return uploaded
  }, [form.type])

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

  useEffect(() => {
    let active = true
    listCards()
      .then((rows) => {
        if (active) setCards(rows)
      })
      .catch((requestError) => {
        if (active) setCardsError(requestError.message || 'No se pudieron cargar tus tarjetas.')
      })
    return () => { active = false }
  }, [])

  function handleReceiptChange(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (file) processReceiptFile(file, form.type)
  }

  async function openReceipt(id, { download = false, fileName = 'comprobante', type = '' } = {}) {
    const previewWindow = window.open('about:blank', '_blank')
    if (previewWindow) previewWindow.opener = null
    try {
      const result = await getReceiptUrl(id, { download, fileName, type })
      if (download) {
        if (previewWindow) previewWindow.close()
        const link = document.createElement('a')
        link.href = result.url
        link.rel = 'noreferrer'
        link.download = fileName || 'comprobante'
        document.body.appendChild(link)
        link.click()
        link.remove()
      } else if (previewWindow) {
        previewWindow.location.replace(result.url)
      } else {
        window.location.assign(result.url)
      }
    } catch (requestError) {
      if (previewWindow) previewWindow.close()
      setReceiptError(requestError.message || 'No se pudo abrir el ticket.')
    }
  }

  async function removeReceipt(id, type = '') {
    if (!window.confirm('¿Quieres quitar este archivo? El movimiento se conservará.')) return
    try {
      await deleteReceipt(id, type)
      if (receiptId === id) {
        setReceiptId('')
        setReceiptFileName('')
        setReceiptMessage('Archivo quitado. El movimiento se guardará sin adjunto.')
      }
      await refresh()
    } catch (requestError) {
      setReceiptError(requestError.message || 'No se pudo quitar el archivo.')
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
        ...(form.cardId ? { cardId: form.cardId } : {}),
        ...(receiptId ? { receiptId } : {}),
        ...(receiptId && receiptFileName ? { receiptFileName } : {}),
      })
      await refresh()
      setNotice(receiptId
        ? `${form.type === 'income' ? 'Ingreso guardado con su comprobante.' : 'Gasto guardado con su ticket.'}`
        : 'Movimiento guardado y consultado desde tu cuenta.')
      setForm((current) => ({ ...current, amount: '', tax: '', description: '', date: today, cardId: '' }))
      setReceiptId('')
      setReceiptFileName('')
      setReceiptMessage('')
    } catch (requestError) {
      setFormError(requestError.message || 'No se pudo guardar el movimiento.')
    } finally {
      setSaving(false)
    }
  }

  async function markAsExecuted(transaction) {
    if (!window.confirm(`¿Marcar “${transaction.description || transaction.category || 'este movimiento'}” como realizado?`)) return
    setExecutingId(transaction.transactionId)
    setFormError('')
    setNotice('')
    try {
      await executePlannedTransaction(transaction.transactionId)
      await refresh()
      setNotice('Movimiento marcado como realizado.')
    } catch (requestError) {
      setFormError(requestError.message || 'No se pudo actualizar el movimiento previsto.')
    } finally {
      setExecutingId('')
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
          <div className="panel-heading"><div><h2>Nuevo movimiento</h2><p>Tu información queda asociada a tu cuenta.</p></div><span className="panel-spark"><IconPlus size={18} stroke={1.8} /></span></div>
          {formError && <div className="alert alert-error" role="alert">{formError}</div>}
          {notice && <div className="alert alert-success" role="status">{notice}</div>}
          <div className="segmented-control" role="group" aria-label="Tipo de movimiento">
            <button className={form.type === 'expense' ? 'selected expense-choice' : ''} type="button" onClick={() => update('type', 'expense')} disabled={receiptBusy || saving}><IconArrowDownRight size={16} stroke={1.8} /> Gasto</button>
            <button className={form.type === 'income' ? 'selected income-choice' : ''} type="button" onClick={() => update('type', 'income')} disabled={receiptBusy || saving}><IconArrowUpRight size={16} stroke={1.8} /> Ingreso</button>
          </div>
          <div className="receipt-capture">
            <div className="field">
              <span>{form.type === 'income' ? 'Adjuntar comprobante de ingreso' : 'Agregar ticket'} <small>(opcional)</small></span>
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
                <button className="button receipt-action-button" type="button" onClick={() => cameraInput.current?.click()} disabled={receiptBusy || saving} aria-label={form.type === 'income' ? 'Tomar una foto del comprobante de ingreso' : 'Tomar una foto del ticket'}>
                  Tomar foto
                </button>
                <button className="button receipt-action-button" type="button" onClick={() => fileInput.current?.click()} disabled={receiptBusy || saving} aria-label={form.type === 'income' ? 'Elegir el comprobante de ingreso' : 'Elegir una foto o PDF del ticket'}>
                  Elegir archivo
                </button>
              </div>
            </div>
            {receiptId && <div className="receipt-file-summary" role="status"><span className="receipt-file-chip" title={receiptFileName || 'Comprobante adjunto'}><IconPaperclip size={14} stroke={1.8} /><span>{receiptFileName || 'Comprobante'}</span></span><span className="receipt-file-state">Adjunto</span><span className="sr-only">Guarda el movimiento para conservar el comprobante.</span></div>}
            {receiptBusy && <p className="receipt-status" role="status">{receiptProgress > 0 ? `Leyendo ${form.type === 'income' ? 'la nómina' : 'el ticket'}: ${receiptProgress}%…` : receiptMessage || 'Preparando el archivo…'}</p>}
            {receiptError && <div className="alert alert-error" role="alert">{receiptError}</div>}
            {receiptMessage && <div className="alert alert-success" role="status">{receiptMessage}</div>}
          </div>
          <form className="form-stack movement-form-stack" onSubmit={handleSubmit}>
            <div className="form-two-columns movement-amount-columns">
              <label className="field"><span>Monto (MXN)</span><div className="input-prefix"><span>$</span><input inputMode="decimal" min="0.01" step="0.01" type="number" value={form.amount} onChange={(event) => update('amount', event.target.value)} placeholder="0.00" required /></div></label>
              <label className="field"><span>Impuestos (MXN, opcional)</span><div className="input-prefix"><span>$</span><input inputMode="decimal" min="0" step="0.01" type="number" value={form.tax} onChange={(event) => update('tax', event.target.value)} placeholder="Sugerencia del ticket" /></div></label>
            </div>
            <div className="form-two-columns">
              <label className="field"><span>Categoría</span><select value={form.category} onChange={(event) => update('category', event.target.value)} required><option value="">Selecciona una categoría</option>{visibleCategories.map((category) => <option key={category} value={category.toLowerCase()}>{category}</option>)}</select></label>
              <label className="field"><span>Fecha</span><input type="date" value={form.date} onChange={(event) => update('date', event.target.value)} required /></label>
            </div>
            <div className="form-two-columns">
              <label className="field"><span>Estado</span><select value={form.status} onChange={(event) => update('status', event.target.value)}><option value="actual">Realizado</option><option value="planned">Previsto</option></select></label>
              <label className="field"><span>Forma de pago</span><select value={form.paymentMethod} onChange={(event) => update('paymentMethod', event.target.value)} required><option value="">Selecciona una forma de pago</option><option value="cash">Efectivo</option><option value="debit">Débito</option><option value="credit">Crédito</option><option value="transfer">Transferencia</option></select></label>
            </div>
            <label className="field"><span>Tarjeta relacionada <small>(opcional)</small></span><select value={form.cardId || ''} onChange={(event) => update('cardId', event.target.value)}><option value="">Sin tarjeta asociada</option>{cards.filter((card) => card.active !== false).map((card) => <option key={card.cardId} value={card.cardId}>{card.name} · {card.type === 'debit' ? 'Débito' : 'Crédito'} · {card.issuer}</option>)}</select></label>
            {cardsError && <p className="receipt-help">{cardsError} Puedes registrar el movimiento sin asociar tarjeta.</p>}
            <label className="field"><span>Descripción <small>(opcional)</small></span><input maxLength="200" value={form.description} onChange={(event) => update('description', event.target.value)} placeholder="Ej. Supermercado de la semana" /></label>
            <button className="button button-primary button-full" type="submit" disabled={saving || receiptBusy}>{saving ? 'Guardando…' : receiptBusy ? form.type === 'income' ? 'Guardando comprobante…' : 'Leyendo ticket…' : 'Guardar movimiento'}</button>
          </form>
        </article>

        <article className="panel movement-history-panel">
          <div className="panel-heading"><div><h2>Historial</h2><p>{loading ? 'Cargando movimientos…' : `${transactions.length} ${transactions.length === 1 ? 'movimiento' : 'movimientos'} recientes · máximo 100`}</p></div><button className="icon-button" type="button" onClick={() => refresh().catch(() => {})} aria-label="Actualizar historial"><IconRefresh size={18} stroke={1.8} /></button></div>
          {error && <div className="alert alert-error" role="alert">{error}</div>}
          {loading ? <p className="empty-state">Cargando movimientos…</p> : ordered.length === 0 ? <div className="empty-state"><div className="empty-mark"><IconArrowsExchange size={21} stroke={1.8} /></div><strong>Aún no hay movimientos</strong><p>Usa el formulario para registrar tu primera entrada o gasto.</p></div> : <div className="table-scroll"><table className="movement-table"><thead><tr><th>Movimiento</th><th>Fecha</th><th>Estado</th><th className="number-cell">Monto</th><th>Acción</th></tr></thead><tbody>{ordered.map((item) => <tr key={item.transactionId}>
            <td><div className="table-description"><span className={`transaction-mark small-mark ${item.type === 'income' ? 'mark-income' : 'mark-expense'}`}>{item.type === 'income' ? <IconArrowUpRight size={15} stroke={1.8} /> : <IconArrowDownRight size={15} stroke={1.8} />}</span><span><strong>{item.description || item.category || 'Movimiento'}</strong><small>{item.category || 'Sin categoría'} · {item.paymentMethod || 'pago'}{item.cardId ? ` · ${cards.find((card) => card.cardId === item.cardId)?.name || 'Tarjeta'}` : ''}</small>{item.receiptId && <span className="receipt-link-actions"><button className="text-button receipt-view-link" type="button" onClick={() => openReceipt(item.receiptId, { fileName: item.receiptFileName || 'comprobante', type: item.receiptType || item.type })}>Abrir archivo</button><button className="text-button receipt-view-link" type="button" onClick={() => openReceipt(item.receiptId, { download: true, fileName: item.receiptFileName || 'comprobante', type: item.receiptType || item.type })}>Descargar</button><button className="text-button receipt-view-link" type="button" onClick={() => removeReceipt(item.receiptId, item.receiptType || item.type)}>Quitar</button></span>}</span></div></td>
            <td>{item.date || '—'}</td><td><span className={`status-pill ${item.status === 'planned' ? 'status-planned' : 'status-actual'}`}>{item.status === 'planned' ? 'Previsto' : 'Realizado'}</span></td><td className={`number-cell ${item.type === 'income' ? 'amount-income' : ''}`}>{item.type === 'income' ? '+' : '−'}{money.format(amountOf(item))}</td><td>{item.status === 'planned' ? <div><button className="text-button" type="button" onClick={() => markAsExecuted(item)} disabled={Boolean(executingId)}>{executingId === item.transactionId ? 'Actualizando…' : 'Marcar realizado'}</button>{item.cardId && <small>{cards.find((card) => card.cardId === item.cardId)?.name || 'Tarjeta'}</small>}</div> : item.cardId ? cards.find((card) => card.cardId === item.cardId)?.name || 'Tarjeta' : '—'}</td>
          </tr>)}</tbody></table></div>}
        </article>
      </section>
    </div>
  )
}
