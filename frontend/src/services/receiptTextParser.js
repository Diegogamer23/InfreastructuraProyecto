const TOTAL_LABEL = /\b(?:total(?:\s+(?:a\s+pagar|por\s+pagar|de\s+la\s+compra|de\s+compra))?|importe\s+total|gran\s+total|a\s+pagar|amount\s+due|total\s+due)\b/i
const MONEY_TOKEN = /(?:MXN|M\.?N\.?|USD|US\$|EUR|\$)?\s*(\d[\d.,]*\d|\d)/gi
const MONTHS = {
  ene: 1, enero: 1, feb: 2, febrero: 2, mar: 3, marzo: 3, abr: 4, abril: 4,
  may: 5, mayo: 5, jun: 6, junio: 6, jul: 7, julio: 7, ago: 8, agosto: 8,
  sep: 9, sept: 9, septiembre: 9, setiembre: 9, oct: 10, octubre: 10,
  nov: 11, noviembre: 11, dic: 12, diciembre: 12,
}

const CATEGORY_PATTERNS = [
  ['comida', /\b(restaurante|taquer[ií]a|caf[eé]ter[ií]a|caf[eé]|comida|alimentos|supermercado|supermarket|grocery|walmart|soriana|chedraui|costco|heb|oxxo|7.?eleven|pizza|tacos)\b/i],
  ['transporte', /\b(uber|didi|taxi|gasolina|combustible|gasolinera|estacionamiento|parking|autob[uú]s|metro|transporte|peaje|caseta)\b/i],
  ['salud', /\b(farmacia|medicamento|hospital|cl[ií]nica|consultorio|laboratorio|salud|doctor|m[eé]dico)\b/i],
  ['servicios', /\b(cfe|electricidad|luz|agua potable|internet|telefon[ií]a|telcel|movistar|at&t|izzi|megacable|totalplay|servicio telef[oó]nico)\b/i],
  ['vivienda', /\b(renta|alquiler|arrendamiento|hipoteca|mantenimiento del hogar|ferreter[ií]a|materiales de construcci[oó]n)\b/i],
  ['escuela', /\b(escuela|colegio|universidad|colegiatura|inscripci[oó]n|libros escolares|papeler[ií]a escolar)\b/i],
  ['ropa', /\b(ropa|zapater[ií]a|calzado|vestido|camisa|pantal[oó]n|zara|liverpool|suburbia)\b/i],
  ['entretenimiento', /\b(cine|cinemex|cinepolis|concierto|teatro|museo|netflix|spotify|videojuego|entretenimiento)\b/i],
]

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
    const namedMonth = line.match(/\b(\d{1,2})\s*(?:de\s+)?([a-záéíóú.]+)\s*(?:de\s+)?(\d{4})\b/i)
    let year
    let month
    let day
    let rawDate

    if (match) {
      [year, month, day] = match[1]
        ? [Number(match[1]), Number(match[2]), Number(match[3])]
        : [Number(match[6]), Number(match[5]), Number(match[4])]
      rawDate = match[0]
    } else if (namedMonth) {
      const monthName = namedMonth[2].replace(/\.$/, '').toLocaleLowerCase('es-MX')
      month = MONTHS[monthName]
        || MONTHS[monthName.slice(0, 4)]
        || MONTHS[monthName.slice(0, 3)]
      if (!month) continue
      day = Number(namedMonth[1])
      year = Number(namedMonth[3])
      rawDate = namedMonth[0]
    } else {
      continue
    }

    const candidate = new Date(Date.UTC(year, month - 1, day))
    if (candidate.getUTCFullYear() !== year || candidate.getUTCMonth() !== month - 1 || candidate.getUTCDate() !== day) continue
    return { date: `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`, rawDate }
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

function categoryFrom(text) {
  const normalized = String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '')
  return CATEGORY_PATTERNS.find(([, pattern]) => pattern.test(normalized))?.[0] || ''
}

function paymentMethodFrom(text) {
  const normalized = String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '')
  if (/\b(?:tarjeta\s+de\s+)?credito\b|\bcredit\s+card\b/i.test(normalized)) return 'credit'
  if (/\b(?:tarjeta\s+de\s+)?debito\b|\bdebit\s+card\b/i.test(normalized)) return 'debit'
  if (/\b(?:efectivo|cash)\b/i.test(normalized)) return 'cash'
  return ''
}

function receiptItemsFrom(lines) {
  return lines.flatMap((line) => {
    const match = line.match(/^\s*\d+(?:[.,]\d{1,3})?\s+(.+?)\s+\$?\s*\d[\d,]*\.\d{2}\s+\$?\s*\d[\d,]*\.\d{2}\s+[A-Z]\s*$/i)
    return match ? [match[1].trim()] : []
  })
}

function descriptionFrom(merchant, items) {
  if (!items.length) return merchant.slice(0, 200)

  const visibleItems = []
  for (const item of items) {
    const candidateItems = [...visibleItems, item]
    const remaining = items.length - candidateItems.length
    const summary = `${merchant}: ${candidateItems.join(', ')}${remaining ? `, y ${remaining} productos más` : ''}`
    if (summary.length > 200) break
    visibleItems.push(item)
  }

  const remaining = items.length - visibleItems.length
  const summary = `${merchant}: ${visibleItems.join(', ')}${remaining ? `, y ${remaining} productos más` : ''}`
  return summary.length > 200 ? summary.slice(0, 197).trimEnd() + '...' : summary
}

export function parseReceiptText(text) {
  const lines = String(text || '').split(/\r?\n/).map((line) => line.replace(/\s+/g, ' ').trim()).filter(Boolean)
  let total = null

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]
    if (/\btotal\s+de\s+art[ií]culos?\s+vendidos?\b/i.test(line)) continue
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
      const rate = line.match(/\b(?:iva|tax)\s*(\d+(?:[.,]\d+)?)\s*%/i)
      if (rate && Number(normalizeMoney(rate[1])) === 0) continue
      tax = extractMoney(line)?.amount || tax
    }
  }

  const date = parseDate(lines)
  const merchant = merchantFrom(lines)
  const items = receiptItemsFrom(lines)
  const currency = /\b(?:USD|US\$|DOLARES?|DÓLARES?|EUR|EUROS?)\b/i.test(text)
    ? (/\bEUR|EUROS?\b/i.test(text) ? 'EUR' : 'USD')
    : /\b(?:MXN|M\.?N\.?|PESOS?)\b/i.test(text) ? 'MXN' : ''

  return {
    merchant,
    items,
    description: descriptionFrom(merchant, items),
    category: categoryFrom(text),
    paymentMethod: paymentMethodFrom(text),
    amount: total?.amount || '',
    rawTotal: total?.raw || '',
    date: date.date,
    rawDate: date.rawDate,
    tax,
    currency,
  }
}
