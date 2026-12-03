const AMOUNT = /\d(?:[\d., ]*\d)?/g

const NET_LABELS = [
  /neto\s+(?:a\s+pagar|pagado|depositado|recibido)/i,
  /(?:importe|pago|deposito|dep[oó]sito|salario|sueldo)\s+neto/i,
  /total\s+(?:neto|a\s+recibir|a\s+pagar)/i,
  /liquido\s+(?:a\s+pagar|recibido)?/i,
  /net\s+pay|net\s+amount|take\s+home\s+pay|amount\s+paid/i,
  /neto/i,
]

const GROSS_LABELS = [
  /total\s+(?:de\s+)?percepciones/i,
  /percepciones\s+totales/i,
  /salario\s+bruto|sueldo\s+bruto|gross\s+(?:pay|earnings)/i,
]

const DEDUCTION_LABELS = [
  /total\s+(?:de\s+)?deducciones/i,
  /deducciones\s+totales|total\s+deductions/i,
]

function normalizeText(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLocaleLowerCase('es-MX')
}

function normalizeAmount(value) {
  let amount = String(value || '').replace(/\s/g, '')
  if (!amount) return null

  const comma = amount.lastIndexOf(',')
  const dot = amount.lastIndexOf('.')
  if (comma >= 0 && dot >= 0) {
    const decimal = comma > dot ? ',' : '.'
    const grouping = decimal === ',' ? /\./g : /,/g
    amount = amount.replace(grouping, '')
    if (decimal === ',') amount = amount.replace(',', '.')
  } else {
    const separator = comma >= 0 ? ',' : dot >= 0 ? '.' : ''
    if (separator) {
      const parts = amount.split(separator)
      const decimals = parts.at(-1).length
      if (parts.length > 2) {
        const last = parts.pop()
        amount = parts.join('') + (decimals > 0 && decimals <= 2 ? `.${last}` : last)
      } else if (decimals === 3) {
        amount = parts.join('')
      } else if (separator === ',') {
        amount = amount.replace(',', '.')
      }
    }
  }

  const parsed = Number(amount.replace(/[^\d.-]/g, ''))
  return Number.isFinite(parsed) && parsed >= 0 ? Math.round(parsed * 100) / 100 : null
}

function firstMoney(value) {
  const withoutDates = String(value || '')
    .replace(/\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b|\b\d{1,2}[-/.]\d{1,2}[-/.]\d{4}\b/g, ' ')
  for (const match of withoutDates.matchAll(AMOUNT)) {
    const parsed = normalizeAmount(match[0])
    if (parsed !== null) return parsed
  }
  return null
}

function amountForLabels(lines, patterns) {
  for (const pattern of patterns) {
    for (let index = 0; index < lines.length; index += 1) {
      const line = lines[index]
      const normalized = normalizeText(line)
      const normalizedPattern = new RegExp(pattern.source, pattern.flags)
      const match = normalizedPattern.exec(normalized)
      if (!match) continue

      const afterLabel = line.slice((match.index || 0) + match[0].length)
      const amount = firstMoney(afterLabel)
      if (amount !== null) return amount

      for (const nextLine of lines.slice(index + 1, index + 3)) {
        const nextNormalized = normalizeText(nextLine)
        if ([...NET_LABELS, ...GROSS_LABELS, ...DEDUCTION_LABELS].some((label) => label.test(nextNormalized))) break
        const nextAmount = firstMoney(nextLine)
        if (nextAmount !== null) return nextAmount
      }
    }
  }
  return null
}

function parseDateToken(token) {
  const value = String(token || '').trim()
  let year
  let month
  let day

  if (/^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}$/.test(value)) {
    [year, month, day] = value.split(/[-/.]/).map(Number)
  } else if (/^\d{1,2}[-/.]\d{1,2}[-/.]\d{4}$/.test(value)) {
    [day, month, year] = value.split(/[-/.]/).map(Number)
  } else {
    const named = value.match(/(\d{1,2})\s+(?:de\s+)?([a-záéíóú]+)\s+(?:de\s+)?(\d{4})/i)
    if (!named) return ''
    const monthNames = {
      ene: 1, enero: 1, feb: 2, febrero: 2, mar: 3, marzo: 3, abr: 4, abril: 4,
      may: 5, mayo: 5, jun: 6, junio: 6, jul: 7, julio: 7, ago: 8, agosto: 8,
      sep: 9, sept: 9, septiembre: 9, setiembre: 9, oct: 10, octubre: 10,
      nov: 11, noviembre: 11, dic: 12, diciembre: 12,
    }
    day = Number(named[1])
    month = monthNames[normalizeText(named[2])]
    year = Number(named[3])
  }

  if (!year || !month || !day) return ''
  const candidate = new Date(Date.UTC(year, month - 1, day))
  if (candidate.getUTCFullYear() !== year || candidate.getUTCMonth() !== month - 1 || candidate.getUTCDate() !== day) return ''
  return `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`
}

function datesIn(line) {
  const candidates = line.match(/\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b|\b\d{1,2}[-/.]\d{1,2}[-/.]\d{4}\b|\b\d{1,2}\s+(?:de\s+)?[a-záéíóú]+\s+(?:de\s+)?\d{4}\b/gi) || []
  return candidates.map(parseDateToken).filter(Boolean)
}

function paymentDate(lines) {
  const explicitDate = /fecha\s+(?:de\s+)?(?:pago|deposito|abono|dispersion)|payment\s+date|paid\s+on/i
  for (const line of lines) {
    if (!explicitDate.test(normalizeText(line))) continue
    const found = datesIn(line)
    if (found.length) return found.at(-1)
  }

  const periodDate = /periodo(?:\s+de\s+(?:pago|nomina))?|quincena|pay\s+period/i
  for (const line of lines) {
    if (!periodDate.test(normalizeText(line))) continue
    const found = datesIn(line)
    if (found.length) return found.at(-1)
  }
  return ''
}

export function parsePayrollText(text) {
  const lines = String(text || '').split(/\r?\n/).map((line) => line.replace(/\s+/g, ' ').trim()).filter(Boolean)
  let amount = amountForLabels(lines, NET_LABELS)

  if (amount === null) {
    const gross = amountForLabels(lines, GROSS_LABELS)
    const deductions = amountForLabels(lines, DEDUCTION_LABELS)
    if (gross !== null && deductions !== null && gross > deductions) {
      amount = Math.round((gross - deductions) * 100) / 100
    }
  }

  const currency = /\b(?:USD|US\$|DOLARES?|DÓLARES?)\b/i.test(text)
    ? 'USD'
    : /\b(?:EUR|EUROS?)\b/i.test(text)
      ? 'EUR'
      : /\b(?:MXN|M\.?N\.?|PESOS?)\b/i.test(text)
        ? 'MXN'
        : ''

  return {
    amount: amount === null || amount <= 0 || (currency && currency !== 'MXN') ? '' : amount.toFixed(2),
    tax: '',
    date: paymentDate(lines),
    category: 'nómina',
    description: 'Nómina',
    paymentMethod: 'transfer',
    currency,
  }
}
