import { fetchAuthSession } from 'aws-amplify/auth'

const API_BASE_URL = import.meta.env.DEV
  ? '/api'
  : import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, '')

export async function apiRequest(path, options = {}) {
  if (!API_BASE_URL) {
    throw new Error('Falta VITE_API_BASE_URL en frontend/.env.local.')
  }

  let session
  try {
    session = await fetchAuthSession()
  } catch {
    throw new Error('No se pudo comprobar la sesión. Inicia sesión nuevamente.')
  }
  const token = session.tokens?.idToken?.toString()
  if (!token) throw new Error('La sesión venció. Inicia sesión nuevamente.')

  const headers = { Authorization: `Bearer ${token}` }
  if (options.body) headers['Content-Type'] = 'application/json'

  let response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: options.method || 'GET',
      headers,
      body: options.body,
    })
  } catch {
    throw new Error('No se pudo conectar con la API. Revisa la conexión, el despliegue y la configuración CORS.')
  }
  const payload = await response.json().catch(() => ({}))

  if (!response.ok) {
    if (response.status === 404 && path.startsWith('/receipts') && payload.message === 'Not Found') {
      throw new Error('El servicio de tickets aún no está desplegado en AWS.')
    }
    if (response.status === 401) throw new Error('La sesión venció. Inicia sesión nuevamente.')
    if (response.status === 403) throw new Error('No tienes permiso para realizar esta operación.')
    throw new Error(payload.message || `La API respondió ${response.status}.`)
  }
  return payload
}

export async function listTransactions() {
  const result = await apiRequest('/transactions')
  return Array.isArray(result.transactions) ? result.transactions : []
}

export function createTransaction(transaction) {
  return apiRequest('/transactions', {
    method: 'POST',
    body: JSON.stringify(transaction),
  })
}

export function executePlannedTransaction(transactionId) {
  return apiRequest(`/transactions/${encodeURIComponent(transactionId)}`, {
    method: 'PATCH',
  })
}

export function createReceiptUpload(file, type = 'expense') {
  return apiRequest('/receipts/upload-url', {
    method: 'POST',
    body: JSON.stringify({ contentType: file.type, fileName: file.name, type }),
  })
}

export async function uploadReceiptFile(file, upload) {
  const formData = new FormData()
  Object.entries(upload.fields || {}).forEach(([key, value]) => formData.append(key, value))
  formData.append('file', file)

  let response
  try {
    response = await fetch(upload.uploadUrl, { method: 'POST', body: formData })
  } catch {
    throw new Error('No se pudo conectar con S3. Revisa que el bucket y su configuración CORS estén desplegados.')
  }
  if (!response.ok) {
    if (response.status === 403) throw new Error('La autorización temporal de carga venció. Vuelve a elegir el ticket.')
    if (response.status === 400 || response.status === 413) throw new Error('S3 rechazó el archivo. Comprueba el formato y el límite de 10 MB.')
    throw new Error('No se pudo subir el ticket a S3.')
  }
}

export function getReceiptUrl(receiptId, { download = false, fileName = 'comprobante', type = '' } = {}) {
  const query = new URLSearchParams({ fileName })
  if (download) query.set('download', 'true')
  if (type) query.set('type', type)
  return apiRequest(`/receipts/${encodeURIComponent(receiptId)}?${query.toString()}`)
}

export function deleteReceipt(receiptId, type = '') {
  const query = type ? `?type=${encodeURIComponent(type)}` : ''
  return apiRequest(`/receipts/${encodeURIComponent(receiptId)}${query}`, { method: 'DELETE' })
}

export function createTelegramLinkCode() {
  return apiRequest('/telegram/link-code', { method: 'POST', body: JSON.stringify({}) })
}

export function getTelegramStatus() {
  return apiRequest('/telegram/status')
}

export async function listTelegramImports() {
  const result = await apiRequest('/telegram/imports')
  return Array.isArray(result.imports) ? result.imports : []
}

export function deleteTelegramImport(importId) {
  return apiRequest(`/telegram/imports/${encodeURIComponent(importId)}`, { method: 'DELETE' })
}

export function unlinkTelegramAccount() {
  return apiRequest('/telegram/link', { method: 'DELETE' })
}

export async function listBudgets(month) {
  const query = month ? `?month=${encodeURIComponent(month)}` : ''
  const result = await apiRequest(`/budgets${query}`)
  return Array.isArray(result.budgets) ? result.budgets : []
}

export function saveBudget(budget) {
  return apiRequest('/budgets', {
    method: 'POST',
    body: JSON.stringify(budget),
  })
}

export async function listCards() {
  const result = await apiRequest('/cards')
  return Array.isArray(result.cards) ? result.cards : []
}

export function saveCard(card) {
  return apiRequest('/cards', {
    method: 'POST',
    body: JSON.stringify(card),
  })
}

export function setCardActive(cardId, active) {
  return apiRequest(`/cards/${encodeURIComponent(cardId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ active }),
  })
}
