const TOTAL_LABEL = /\b(?:total(?:\s+(?:a\s+pagar|por\s+pagar|de\s+la\s+compra|de\s+compra))?|importe\s+total|gran\s+total|a\s+pagar|amount\s+due|total\s+due)\b/i
const MONEY_TOKEN = /(?:MXN|M\.?N\.?|USD|US\$|EUR|\$)?\s*(\d[\d.,]*\d|\d)/gi

function normalizeMoney(value) {
  let number = String(value || '').replace(/[^\d.,]/g, '')
  if (!number || !/\d/.test(number)) return ''

  const comma = number.lastIndexOf(',')
  const dot = number.lastIndexOf('.')
  if (comma >= 0 && dot >= 0) {
    const decimalSeparator = comma > dot ? ',' : '.'
    const thousandsSeparator = decimalSeparator === ',' ? '.' : ','
    const decimalDigits = number.length - number.lastIndexOf(decimalSeparator) - 1
    number = number.replaceAll(thousandsSeparator, '')
    if (decimalDigits > 2 || decimalDigits === 0) number = number.replaceAll(decimalSeparator, '')
    else number = number.replace(decimalSeparator, '.')
  } else {
    const separator = comma >= 0 ? ',' : dot >= 0 ? '.' : ''
    if (separator) {
      const decimalDigits = number.length - number.lastIndexOf(separator) - 1
      const separators = number.split(separator).length - 1
      if (decimalDigits === 1 || decimalDigits === 2) {
        number = number.replaceAll(separator, '')
        number = `${number.slice(0, -decimalDigits)}.${number.slice(-decimalDigits)}`
      } else if (separators > 1 || decimalDigits > 2 || decimalDigits === 0) {
        number = number.replaceAll(separator, '')
      }
    }
  }

  const amount = Number(number)
  return Number.isFinite(amount) && amount > 0 ? amount.toFixed(2) : ''
}

function extractMoney(line) {
  if (/^\s*[,.:]\s*\d/.test(line)) return null
  const matches = [...line.matchAll(new RegExp(MONEY_TOKEN.source, 'gi'))]
  for (const match of matches) {
    const end = (match.index || 0) + match[0].length
    if (line.slice(end).trimStart().startsWith('%')) continue
    const amount = normalizeMoney(match[1])
    if (amount) return { amount, raw: match[1] }
  }
  return null
}

function parseDate(lines) {
  for (const line of lines) {
    const match = line.match(/\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b|\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b/)
    if (!match) continue
    const parts = match[1]
      ? [Number(match[1]), Number(match[2]), Number(match[3])]
      : [Number(match[6]), Number(match[5]), Number(match[4])]
    const [year, month, day] = parts
    const candidate = new Date(Date.UTC(year, month - 1, day))
    if (candidate.getUTCFullYear() !== year || candidate.getUTCMonth() !== month - 1 || candidate.getUTCDate() !== day) continue
    return { date: `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`, rawDate: match[0] }
  }
  return { date: '', rawDate: '' }
}

function merchantFrom(lines) {
  return lines.find((line) => {
    const normalized = line.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    return line.length >= 3
      && !TOTAL_LABEL.test(line)
      && !/\b(subtotal|iva|impuesto|tax|fecha|date|rfc|ticket|factura|telefono|tel\.?|mesa|caja)\b/i.test(normalized)
      && !/\d{2,}/.test(line)
  }) || ''
}

export function parseReceiptText(text) {
  const lines = String(text || '').split(/\r?\n/).map((line) => line.replace(/\s+/g, ' ').trim()).filter(Boolean)
  let total = null

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]
    const label = TOTAL_LABEL.exec(line)
    if (!label) continue
    const afterLabel = line.slice((label.index || 0) + label[0].length)
    total = extractMoney(afterLabel)
      || extractMoney(lines[index + 1] || '')
      || extractMoney(lines[index + 2] || '')
      || total
  }

  let tax = ''
  for (const line of lines) {
    if (/\b(?:iva|impuestos?|tax|total\s+tax)\b/i.test(line)) {
      tax = extractMoney(line)?.amount || tax
    }
  }

  const date = parseDate(lines)
  const currency = /\b(?:USD|US\$|DOLARES?|DÓLARES?|EUR|EUROS?)\b/i.test(text)
    ? (/\bEUR|EUROS?\b/i.test(text) ? 'EUR' : 'USD')
    : /\b(?:MXN|M\.?N\.?|PESOS?)\b/i.test(text) ? 'MXN' : ''

  return {
    merchant: merchantFrom(lines),
    amount: total?.amount || '',
    rawTotal: total?.raw || '',
    date: date.date,
    rawDate: date.rawDate,
    tax,
    currency,
  }
}
