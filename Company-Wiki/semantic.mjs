// 승인한 질문과 답을 이 컴퓨터의 Ollama로만 비교합니다. 원문 자체는 저장하지 않습니다.
import http from 'node:http'
import {createHash} from 'node:crypto'
import {pathToFileURL} from 'node:url'

const dimensions = 1024
const batchSize = 12
const cache = new Map()
const maxEntries = 1000
const minScore = 0.63
const minGap = 0.08
const unavailable = '로컬 의미 검색을 확인하지 못했습니다. 관리자에게 Ollama와 bge-m3 실행 상태를 확인해 달라고 요청하세요.'

function normalize(row) {
  if (!Array.isArray(row) || row.length !== dimensions || !row.every(Number.isFinite)) throw Error(unavailable)
  const length = Math.hypot(...row)
  if (!Number.isFinite(length) || length === 0) throw Error(unavailable)
  return Float32Array.from(row, x => x / length)
}

async function embed(input, signal) {
  const data = await new Promise((resolve, reject) => {
    const req = http.request({hostname:'127.0.0.1', port:11434, path:'/api/embed', method:'POST',
      agent:false, signal, headers:{'Content-Type':'application/json'}}, res => {
      if (res.statusCode !== 200) { res.destroy(); reject(Error(unavailable)); return }
      let body = ''
      res.setEncoding('utf8')
      res.on('error', reject)
      res.on('data', part => {
        body += part
        if (body.length > 1048576) res.destroy(Error(unavailable))
      })
      res.on('end', () => resolve(body))
    })
    req.on('error', reject)
    req.end(JSON.stringify({model:'bge-m3', input, truncate:false}))
  })
  const rows = JSON.parse(data).embeddings
  if (!Array.isArray(rows) || rows.length !== input.length) throw Error(unavailable)
  return rows.map(normalize)
}

export async function searchMeaning(scope, query, entries, select) {
  if (!entries.length || query.length > 300 || entries.length > maxEntries) return null
  if (/비밀번호|인증키|토큰|연락처|금액|가격|수강료|https?:|xox[baprs]-|sk-|@/i.test(query)) return null
  if (!select && query.includes("결제")) return null
  const signal = AbortSignal.timeout(15000)
  const vectors = new Map()
  const rows = entries.map(({doc,group}) => {
    const text = doc.question + ' ' + doc.answer
    const key = createHash('sha256').update(JSON.stringify([scope,group,doc.source,text])).digest('hex')
    if (cache.has(key)) vectors.set(key,cache.get(key))
    return {key,text}
  })
  try {
    const normalized = query.replace(/맨\s*(아래|밑)|하단/g,'끝부분')
    const [needle] = await embed([normalized],signal)
    const missing = rows.filter(row => !vectors.has(row.key))
    for (let i=0; i<missing.length; i+=batchSize) {
      const batch = missing.slice(i,i+batchSize)
      const result = await embed(batch.map(row => row.text),signal)
      batch.forEach(({key},j) => {
        vectors.set(key,result[j])
        cache.set(key,result[j])
        if (cache.size > maxEntries) cache.delete(cache.keys().next().value)
      })
    }
    const ranked = rows.map(({key},i) => ({
      score:vectors.get(key).reduce((sum,x,j) => sum+x*needle[j],0), entry:entries[i]
    })).sort((a,b) => b.score-a.score)
    if(select)return await select(ranked.slice(0,3).map(row=>row.entry))
    const [best,second] = ranked
    if (best.score < minScore || (second && best.score-second.score < minGap)) return null
    return best.entry
  } catch { return {error:unavailable} }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  try {
    await embed(['회사 위키'],AbortSignal.timeout(20000))
    console.log('로컬 의미 검색 모델의 응답을 확인했습니다.')
  } catch { console.error(unavailable); process.exitCode=1 }
}
