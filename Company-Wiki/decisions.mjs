// 개인 메시지에서 대표가 승인한 문장만 회사 위키에 기록합니다.
import {randomBytes, createHash} from 'node:crypto'
import {join, resolve} from 'node:path'
import {lstat, mkdir, readFile, readdir, writeFile, unlink} from 'node:fs/promises'

const digest = text => createHash('sha256').update(text).digest('hex')
const unavailable = '이 회사의 대표만 결정 기록을 사용할 수 있습니다.'
const stale = '현재 대기 중인 후보와 번호가 다릅니다. 후보 확인을 다시 요청하세요.'
const queues = new Map()

async function stat(path) {
  try { return await lstat(path) }
  catch (err) { if (err.code !== 'ENOENT') throw err }
}

async function read(path) {
  const info = await stat(path)
  if (!info) return null
  if (!info.isFile() || info.nlink !== 1 || info.size > 16384) throw Error('파일 확인')
  return readFile(path, 'utf8')
}

function preview(item) {
  return '결정 후보 · ' + item.text + '\n승인하면 회사 wiki 폴더에 기록됩니다. 폴더 열람자도 볼 수 있습니다.\n승인 ' + item.id + ' 또는 취소 ' + item.id
}

async function processDecision(base, event, match, authorize) {
  const identity = await authorize()
  if (!identity) return unavailable
  const dir = join(base, '.decisions')
  const wiki = resolve(base, '..', 'wiki')
  const scope = digest(JSON.stringify([identity, event.user, event.channel]))
  const path = join(dir, scope + '.json')
  const command = match[1]
  const value = match[2]?.trim() || ''
  if (await stat(dir)) {
    if (!(await lstat(dir)).isDirectory()) throw Error('후보 폴더 확인')
  } else if (command === '결정') await mkdir(dir, {mode:0o700})
  const raw = await read(path)
  const item = raw === null ? null : JSON.parse(raw)
  if (item && (!/^[a-f0-9]{12}$/.test(item.id) || item.scope !== scope)) throw Error('후보 확인')
  if (command === '후보 확인') return item ? preview(item) : '대기 중인 후보가 없습니다.'
  if (command === '결정') {
    if (item) return '기존 후보를 먼저 처리하세요.\n' + preview(item)
    if (!value || value.length > 500 || /[\r\n<>\x00-\x1f]|\[\[|!\[|https?:|xox[baprs]-|sk-|비밀번호|인증키|토큰|[\w.-]+@[\w.-]+\.|01[016789][- ]?\d{3,4}[- ]?\d{4}/i.test(value))
      return '개인정보, 비밀값, 링크를 제외한 결정 한 줄만 500자 이내로 입력하세요.'
    const candidate = {scope, id:randomBytes(6).toString('hex'), text:value, ts:event.ts}
    await writeFile(path, JSON.stringify(candidate), {flag:'wx',mode:0o600})
    return preview(candidate)
  }
  if (command === '결정 검색') {
    if (!value) return '결정 검색 뒤에 찾을 말을 적어 주세요.'
    if (!(await stat(wiki))?.isDirectory()) return '회사 위키 폴더를 확인하세요.'
    const hits = []
    for (const name of (await readdir(dir).catch(err => { if(err.code==='ENOENT') return []; throw err }))) {
      if (!name.startsWith(scope + '-') || !/^[a-f0-9]{64}-[a-f0-9]{12}\.approved$/.test(name)) continue
      const id = name.slice(65,77)
      const file = '결정-' + id + '.md'
      const note = await read(join(wiki,file))
      if (note && digest(note) === await read(join(dir,name)) && note.split('\n')[2].includes(value))
        hits.push(note.split('\n')[2] + '\n출처 · wiki/' + file + ' · 3행')
      if (hits.length === 3) break
    }
    return hits.join('\n\n') || '승인된 결정에서 찾지 못했습니다.'
  }
  if (!item || item.id !== value) return stale
  if (command === '취소') {
    await unlink(path)
    return '후보를 취소했습니다.'
  }
  if (await stat(resolve(base,'..','.ax')) && !(await lstat(resolve(base,'..','.ax'))).isDirectory())
    throw Error('기존 위키 경로 확인')
  const kept = await read(resolve(base,'..','.ax','existing.json'))
  if (kept !== null && JSON.parse(kept)?.notes?.length !== 0)
    return '기존 위키를 사용 중입니다. 자동으로 기록하지 않았습니다. 승인할 위치를 관리자와 확인하세요.'
  if (!(await stat(wiki))?.isDirectory()) return '회사 위키를 먼저 준비하세요. 후보는 유지됩니다.'
  if (await authorize() !== identity) return unavailable
  const file = '결정-' + item.id + '.md'
  const note = '# 결정 기록\n\n' + item.text + '\n\n출처 · Slack 개인 메시지 ' + item.ts + '\n\n[[결정 기록]]\n'
  const target = join(wiki,file)
  const receipt = join(dir, scope + '-' + item.id + '.approved')
  if (await read(target) !== note) await writeFile(target,note,{flag:'wx',mode:0o600})
  if (await read(receipt) !== digest(note)) await writeFile(receipt,digest(note),{flag:'wx',mode:0o600})
  await unlink(path)
  return '승인한 결정을 기록했습니다.\n출처 · wiki/' + file + ' · 3행'
}

export async function decision(base, event, authorize) {
  const match = event.text.trim().match(/^(결정(?=\s*[:：])|후보 확인$|결정 검색(?=\s|$)|승인(?=\s|$)|취소(?=\s|$))(?:\s*[:：]?\s*([\s\S]*))?$/)
  if (!match) return null
  if (event.channel_type !== 'im' || !/^D[A-Z0-9]{8,}$/.test(event.channel) || !/^\d+\.\d+$/.test(event.ts)) return unavailable
  const job = (queues.get(base) || Promise.resolve()).then(() => processDecision(base,event,match,authorize))
    .catch(() => '결정 기록 상태를 확인할 수 없습니다. 관리자에게 후보와 위키 파일 확인을 요청하세요.')
  queues.set(base,job)
  try {return await job} finally {if (queues.get(base)===job) queues.delete(base)}
}
