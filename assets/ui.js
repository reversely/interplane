export const $ = id => document.getElementById(id)
export const tones = ['#76e5c6', '#b5acff', '#ffc481']
const paths = {
  plus:'M12 5v14M5 12h14', minus:'M5 12h14', x:'m5 5 14 14M19 5 5 19',
  check:'M12 2 3 6v6q0 6 9 10 9-4 9-10V6ZM8 12l3 3 5-6',
  clock:'M3 12a9 9 0 1 0 2-6L3 8M3 3v5h5M12 7v5l4 2',
  edit:'m15 5 4 4M4 20l5-1L21 7l-4-4L5 15Z',
  note:'M4 3h16v13l-5 5H4ZM15 21v-6h5M8 8h8M8 12h5',
  download:'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',save:'M4 3h13l4 4v14H3V3ZM8 3v6h8V3M7 21v-8h10v8',
  columns:'M3 4h18v16H3ZM9 4v16M15 4v16',square:'M3 4h18v16H3Z',
  move:'M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3M19 9l3 3-3 3',
  line:'M7 17 17 7M3 17h4v4H3ZM17 3h4v4h-4Z',
  undo:'M4 10h10a6 6 0 0 1 0 12M9 5l-5 5 5 5',
  fit:'M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6',
  layers:'M2 8 12 3 22 8 12 13ZM2 12l10 5 10-5M2 16l10 5 10-5',
  sliders:'M3 7h5m4 0h9M3 17h10m4 0h4M8 5h4v4H8ZM13 15h4v4h-4Z',
  link:'m10 14 4-4M8 11l-3 3a4 4 0 0 0 6 6l3-3M16 13l3-3a4 4 0 0 0-6-6l-3 3',
  left:'m15 5-7 7 7 7',right:'m9 5 7 7-7 7',trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7',
  expand:'M14 3h7v7M21 3l-7 7M10 21H3v-7M3 21l7-7',
}

export function icon(button, name) {
  button.insertAdjacentHTML('afterbegin', `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[name]}"/></svg>`)
  if (button.title) button.setAttribute('aria-label', button.title)
}
document.querySelectorAll('[data-i]').forEach(b => icon(b, b.dataset.i))

export function el(tag, text, parent) {
  const node = document.createElement(tag)
  node.textContent = text
  parent.append(node)
  return node
}

export function panel(title) {
  $('panelTitle').textContent = title
  $('content').replaceChildren()
  $('panel').showModal()
  return $('content')
}
$('close').onclick = () => $('panel').close()

let timer
export function notify(message) {
  clearTimeout(timer)
  $('message').hidden = false
  $('message').textContent = message
  timer = setTimeout(() => $('message').hidden = true, 5500)
}

export async function api(url, body, signal) {
  const form = body instanceof FormData
  const response = await fetch(url, body ? {
    signal, method: 'POST', headers: {'X-NOMAD':'microscopy', ...(!form && {'Content-Type':'application/json'})},
    body: form ? body : JSON.stringify(body)
  } : {cache:'no-store'})
  const result = await response.json()
  if (!response.ok) throw Error(result.error || 'Workspace unavailable')
  return result
}

export function metadata(parent, values) {
  const list = el('dl', '', parent)
  for (const [name, value] of Object.entries(values)) {
    el('dt', name, list)
    el('dd', value, list)
  }
}

export function upload() {
  const body = panel('Import collection')
  body.append($('upload').content.cloneNode(true))
  const form = body.querySelector('form')
  const current = $('collections').selectedOptions[0]
  if (current) form.elements.parent.add(new Option('Copy images from '+current.textContent,current.value))
  const files = form.elements.files
  const kind = form.elements.kind
  kind.onchange = () => form.elements.step.parentElement.hidden = kind.value !== 'SBF-SEM'
  files.onchange = () => {
    const list = form.querySelector('ol')
    list.replaceChildren()
    for (const file of files.files) el('li', file.name, list)
  }
  form.onsubmit = async event => {
    event.preventDefault()
    const submit = form.querySelector('button')
    submit.disabled = true
    submit.textContent = 'Reading pixels…'
    try {
      const data = await api('/interplane/api/collections', new FormData(form))
      location.assign('/interplane/microscopy/?collection='+data.id)
    } catch (error) {
      form.querySelector('.error').textContent = error.message
      submit.disabled = false
      submit.textContent = 'Import collection'
    }
  }
}
