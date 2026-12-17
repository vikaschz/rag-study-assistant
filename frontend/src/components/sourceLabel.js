export function unit(source) {
  const suffix = (source.filename || source.document_name || '').split('.').pop().toLowerCase()
  return source.label_kind || ({ pptx: 'slide', docx: 'section', txt: 'section' }[suffix] || 'page')
}

export function label(source, compact = false) {
  const kind = unit(source)
  const name = compact && kind === 'page' ? 'p.' : kind[0].toUpperCase() + kind.slice(1)
  return `${name} ${source.page_number}`
}

export function splitSource(content, source) {
  const { start_char: start, end_char: end, excerpt } = source
  if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end <= start) return [content]
  const chars = Array.from(content)
  const match = chars.slice(start, end).join('')
  if (!match || match !== excerpt) return [content]
  return [chars.slice(0, start).join(''), match, chars.slice(end).join('')]
}
