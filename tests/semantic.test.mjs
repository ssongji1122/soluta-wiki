import {test} from 'node:test'
import assert from 'node:assert/strict'
import {EventEmitter} from 'node:events'
import {Readable} from 'node:stream'
import http from 'node:http'
import {createHash} from 'node:crypto'
import {mkdtemp,mkdir,writeFile,rm,realpath} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import processes from 'node:child_process'
import {selected} from '../Company-Wiki/hybrid.mjs'
import {lookup} from '../Company-Wiki/assistant.mjs'

const answer='기본 노트의 이름과 연결 순서를 유지합니다.'
const query='기본 노트의 이름과 연결 순서는 어떻게 하나요?'
const doc={question:query,answer,source:'결정 기록.md · 1행',approved:true,status:'active',
  wikiNote:'결정 기록.md',wikiLine:1,wikiDigest:createHash('sha256').update(answer).digest('hex')}

async function setup(t) {
  const root=await realpath(await mkdtemp(join(tmpdir(),'wiki-search-')))
  t.after(()=>rm(root,{recursive:true,force:true}))
  const base=join(root,'Company-Wiki'),note=join(root,'wiki',doc.wikiNote)
  const user={team_id:'T00000001',id:'U00000001',is_bot:false,deleted:false,is_restricted:false,is_ultra_restricted:false}
  const cfg={team:user.team_id,app:'A00000001',members:[{id:user.id,groups:['owner']}],semanticSearch:true}
  const save=()=>writeFile(join(base,'access.json'),JSON.stringify(cfg))
  const records=(rows,team=cfg.team)=>writeFile(join(base,'approved/owner.json'),JSON.stringify({team,group:'owner',records:rows}))
  await mkdir(join(base,'approved'),{recursive:true})
  await mkdir(join(root,'wiki'))
  await writeFile(note,answer)
  await save()
  await records([doc])
  return {ask:(q=query,u=user)=>lookup(base,cfg,u,q),cfg,user,save,records,note}
}

function model(t,hook=()=>{},vector=[1]) {
  const calls=[]
  t.mock.method(http,'request',(options,respond)=>{
    assert.equal(options.hostname,'127.0.0.1')
    const req=new EventEmitter()
    req.end=async body=>{
      const {input}=JSON.parse(body)
      calls.push(...input)
      await hook()
      const embeddings=input.map(()=>vector.concat(Array(1024-vector.length).fill(0)))
      const stream=Readable.from([JSON.stringify({embeddings})])
      stream.statusCode=200
      respond(stream)
    }
    return req
  })
  return calls
}

test('권한과 원문 검증에서 제외된 자료는 모델에 보내지 않습니다',async t=>{
  const {ask,user,records,note}=await setup(t)
  const calls=model(t)
  assert.match(await ask(),/출처 ·/)
  assert.doesNotMatch(await ask(answer,{...user,id:'U00000002'}),/출처 ·/)
  assert.doesNotMatch(await ask(answer,{...user,team_id:'T00000002'}),/출처 ·/)
  await records([{...doc,approved:false}])
  assert.doesNotMatch(await ask(answer),/출처 ·/)
  await records([doc])
  await writeFile(note,answer+'\n')
  assert.doesNotMatch(await ask(answer),/출처 ·/)
  await records([doc])
  await writeFile(note,answer)
  await writeFile(join(note,'..','..','Company-Wiki','access.json'),JSON.stringify({team:'T00000001',app:'A00000001',members:[]}))
  assert.doesNotMatch(await ask(answer),/출처 ·/)
  assert.equal(calls.length,0)
  await records([doc],'T00000002')
  await assert.rejects(ask(answer),/다른 회사/)
})

test('유사 질문에서 승인 원문과 출처를 반환하고 동점이면 보류합니다',async t=>{
  const {ask,records}=await setup(t)
  const calls=model(t)
  assert.equal(await ask(answer),answer+'\n\n출처 · '+doc.source)
  assert.equal(calls.length,2)
  await records([doc,{...doc,question:answer+'?'}])
  assert.doesNotMatch(await ask(answer),/출처 ·/)
})

for (const action of ['권한 회수','원문 변경','승인 철회']) {
  test('검색 도중 '+action+' 시 답을 반환하지 않습니다',async t=>{
    const {ask,cfg,save,note,records}=await setup(t)
    model(t,async()=>{
      if(action==='권한 회수'){cfg.members=[];await save()}
      if(action==='원문 변경')await writeFile(note,answer+'\n')
      if(action==='승인 철회')await records([])
    })
    assert.doesNotMatch(await ask(answer),/출처 ·/)
  })
}

test('잘못된 벡터는 보류하고 기본 검색은 모델을 사용하지 않습니다',async t=>{
  const {ask,cfg,save}=await setup(t)
  const calls=model(t,()=>{},[0])
  assert.match(await ask(answer),/Ollama/)
  cfg.semanticSearch=false
  await save()
  assert.match(await ask(answer),/출처 ·/)
  assert.equal(calls.length,1)
})

function claude(t, onSelect=async()=>{}, result='1'){
  const sent=[]
  t.mock.method(processes,'execFile',(exe,args,opts,done)=>{
    const stdin=new EventEmitter()
    stdin.end=async input=>{
      if(args[0]==='auth'){
        done(null,JSON.stringify({loggedIn:true,authMethod:'claude.ai',apiProvider:'firstParty',subscriptionType:'pro'}))
      }else{
        sent.push({exe,args,env:opts.env,data:JSON.parse(input)})
        await onSelect()
        done(null,JSON.stringify({result}))
      }
    }
    return {stdin}
  })
  return sent
}

test('결합 검색은 승인한 후보 세 건만 전송하고 번호에 해당하는 원문을 반환합니다',async t=>{
  const {ask,cfg,save,records}=await setup(t)
  cfg.hybridGroup='owner'
  await save()
  await records([doc,{...doc,question:answer},{...doc,question:query+' '+answer},{...doc,question:answer+' '+query}])
  model(t)
  const sent=claude(t)
  assert.match(await ask(),/출처 ·/)
  assert.equal(sent.length,0)
  assert.equal(await ask(answer.slice(0,-1)),answer+'\n\n출처 · '+doc.source)
  assert.equal(sent.length,1)
  const {data,args,env}=sent[0]
  assert.equal(data.candidates.length,3)
  assert.deepEqual(Object.keys(data.candidates[0]),['id','title','text'])
  assert.equal(args[args.indexOf('--tools')+1],'')
  assert.equal(env.ANTHROPIC_API_KEY,undefined)
  assert.equal(env.SLACK_BOT_TOKEN,undefined)
})

test('적용 대상이 없는 질문은 제한 문장을 후보로 보내지 않습니다',async t=>{
  const {ask,cfg,save,records}=await setup(t)
  cfg.hybridGroup='owner'
  await save()
  await records([{...doc,requiredTerm:'기본 노트'}])
  model(t)
  const sent=claude(t)
  assert.doesNotMatch(await ask('이름과 연결 순서'),/출처 ·/)
  assert.equal(sent.length,0)
  assert.match(await ask(answer),/출처 ·/)
  assert.equal(sent.length,1)
})

test('후보가 나온 뒤 그룹 전송 승인을 취소하면 보내지 않습니다',async t=>{
  const {ask,cfg,save}=await setup(t)
  cfg.hybridGroup='owner'
  await save()
  model(t,async()=>{delete cfg.hybridGroup;await save()})
  const sent=claude(t)
  assert.doesNotMatch(await ask(answer),/출처 ·/)
  assert.equal(sent.length,0)
})

test('Claude가 선택하는 동안 원문이 바뀌면 답변을 중단합니다',async t=>{
  const {ask,cfg,save,note}=await setup(t)
  cfg.hybridGroup='owner'
  await save()
  model(t)
  const sent=claude(t,()=>writeFile(note,answer+'\n'))
  assert.doesNotMatch(await ask(answer),/출처 ·/)
  assert.equal(sent.length,1)
})

test('승인되지 않은 그룹은 로컬에서만 검색하고 비밀값이 있는 질문은 보내지 않습니다',async t=>{
  const {ask,cfg,save}=await setup(t)
  model(t)
  const sent=claude(t)
  cfg.hybridGroup='staff'
  await save()
  assert.match(await ask(answer),/출처 ·/)
  cfg.hybridGroup='owner'
  await save()
  assert.doesNotMatch(await ask(answer+' 비밀번호'),/출처 ·/)
  assert.equal(sent.length,0)
})

test('후보 밖의 번호나 모델이 직접 쓴 문장은 답으로 사용하지 않습니다',()=>{
  for(const value of ['0','2','4','1 '+answer,'[1]',answer,''])assert.equal(selected(value,[doc]),null)
})
