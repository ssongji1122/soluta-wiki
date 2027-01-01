import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mkdtemp, mkdir, writeFile, readFile, readdir, rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {directReply} from '../Company-Wiki/assistant.mjs'

async function company(t) {
  const dir=await mkdtemp(join(tmpdir(),'decision-'))
  t.after(()=>rm(dir,{recursive:true,force:true}))
  const base=join(dir,'Company-Wiki'), wiki=join(dir,'wiki')
  await mkdir(base)
  await mkdir(wiki)
  const owner='U00000001', staff='U00000002'
  const config={owner,team:'T00000001',app:'A00000001',members:[{id:owner,groups:['owner']},{id:staff,groups:['staff']}]}
  const save=()=>writeFile(join(base,'access.json'),JSON.stringify(config))
  await save()
  const ask=(text,id=owner)=>directReply(base,config,
    {id,team_id:config.team,deleted:false,is_bot:false,is_restricted:false,is_ultra_restricted:false},
    {user:id,text,ts:'1798818811.275469',channel:'D00000001',channel_type:'im'})
  return {dir,wiki,ask,staff,save,config}
}
const text='기본 노트의 이름과 연결 순서를 유지합니다.'
const code=s=>s.match(/승인 ([a-f0-9]{12})/)[1]
test('승인 전에는 보이지 않으며 회사와 직원의 접근을 구분합니다',async t=>{
  const a=await company(t),b=await company(t)
  const first=await a.ask('결정: '+text), id=code(first)
  assert.equal(await a.ask('후보 확인'),first)
  assert.equal(await a.ask('후보 확인',a.staff),null)
  assert.equal(await a.ask('승인 '+id,a.staff),null)
  assert.match(await b.ask('승인 '+id),/다릅니다/)
  assert.match(await a.ask('결정 검색 노트'),/찾지 못/)
  assert.deepEqual(await readdir(a.wiki),[])
  const replies=await Promise.all([a.ask('승인 '+id),a.ask('승인 '+id)])
  assert.equal(replies.filter(s=>s.includes('기록했습니다')).length,1)
  const files=await readdir(a.wiki)
  assert.equal(files.length,1)
  assert.match(await a.ask('결정 검색 노트'),/출처 · wiki\//)
  assert.equal(await a.ask('결정 검색 노트',a.staff),null)
  assert.match(await b.ask('결정 검색 노트'),/찾지 못/)
  await writeFile(join(a.wiki,files[0]),text)
  assert.match(await a.ask('결정 검색 노트'),/찾지 못/)
})
test('취소, 권한 회수, 외부 위키 연결 뒤에는 쓰지 않습니다',async t=>{
  const a=await company(t)
  const id=code(await a.ask('결정: '+text))
  assert.match(await a.ask('취소 '+id),/취소했습니다/)
  assert.match(await a.ask('승인 '+id),/다릅니다/)
  const next=code(await a.ask('결정: '+text))
  await mkdir(join(a.dir,'.ax'))
  await writeFile(join(a.dir,'.ax','existing.json'),JSON.stringify({notes:['wiki']}))
  assert.match(await a.ask('승인 '+next),/기존 위키/)
  a.config.members=[]
  await a.save()
  assert.equal(await a.ask('승인 '+next),null)
  assert.deepEqual(await readdir(a.wiki),[])
})
