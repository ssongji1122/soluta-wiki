// 실제 슬랙과 유료 AI 없이 일하는 직원의 차단과 기록을 검사합니다.
import assert from 'node:assert/strict'
import {spawn,spawnSync} from 'node:child_process'
import {mkdtemp,mkdir,writeFile,readFile,realpath,rm,symlink,readdir} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createWorker,settings,snapshot,shortlist,pieces,check} from './Company-Wiki/worker.mjs'
import {policy,grants,lookup} from './Company-Wiki/assistant.mjs'

// 이 파일이 가짜 AI 역할도 합니다. 받은 옵션과 보이는 파일을 그대로 돌려줍니다.
if(process.argv[2]==='fake'){
  const args=process.argv.slice(3)
  if(args[0]==='--help'){console.log('--bare --safe-mode --restricted --max-budget-usd');process.exit()}
  let prompt='';for await(const d of process.stdin)prompt+=d
  if(prompt.includes('깨진 결과')){console.log('오류');process.exit(1)}
  if(prompt.includes('한도 시험')&&!process.env.LIMIT_OVER){console.log(JSON.stringify({subtype:'success',is_error:true,result:"You've hit your session limit"}));process.exit(1)}
  const files=(await readdir('.',{recursive:true})).filter(f=>f.endsWith('.md')||f.endsWith('.json')).map(f=>f.replaceAll('\\','/')).sort()
  console.log(JSON.stringify({subtype:'success',is_error:false,total_cost_usd:0.1,
    result:JSON.stringify({args,files,prompt,env:Object.keys(process.env)})}))
  process.exit()
}

const box=await realpath(await mkdtemp(join(tmpdir(),'worker-test-')))
try{
  const base=join(box,'Company-Wiki'),team=join(box,'team'),owner=join(box,'owner')
  for(const d of [base,team,owner])await mkdir(d)
  await writeFile(join(team,'기준.md'),'직원 기준')
  await writeFile(join(team,'설정.json'),'{}')
  await writeFile(join(team,'.숨김.md'),'숨김')
  await writeFile(join(owner,'대표.md'),'대표 기준')
  if(process.platform!=='win32')await symlink(join(owner,'대표.md'),join(team,'연결.md'))
  const T='T00000001',A='A00000001',STAFF='U00000001',BOSS='U00000002',OTHER='U00000003',ROOM='C00000001',PRIVATE='C00000002'
  const roster={team:T,app:A,members:[{id:STAFF,groups:['team']},{id:BOSS,groups:['team','owner']}]}
  const config={name:'시험 직원',voice:'정중하게 씁니다.',claude:process.execPath,model:'sonnet',billing:'api',perJobUsd:0.5,monthlyUsd:1,
    channels:{[ROOM]:['team'],[PRIVATE]:['owner','team']},folders:{team:[team],owner:[owner]}}
  const put=(name,v)=>writeFile(join(base,name),JSON.stringify(v))
  await put('access.json',roster);await put('worker.json',config)

  let sent=[],calls=0,onRun=()=>{},profile={}
  const slack=async(method,_token,p)=>{
    if(method==='users.info')return {user:{id:p.user,team_id:T,deleted:false,is_bot:false,is_restricted:false,is_ultra_restricted:false,...profile}}
    sent.push(p);return {}
  }
  const self=fileURLToPath(import.meta.url)
  const launch=(_file,args,opts)=>{calls++;onRun();return spawn(process.execPath,[self,'fake',...args],opts)}
  let clock=new Date('2027-01-10T00:00:00Z')
  let extra={},pause=async()=>{}
  const open=(key='시험용')=>createWorker({base,policy,grants,slack,bot:'xoxb-비밀',key,launch,extra,now:()=>clock,pause:()=>pause()})
  let worker=await open(),n=0
  const call=(user=STAFF,channel=ROOM,text='<@U00000009> 기준 알려줘',more={},outer={})=>({type:'event_callback',team_id:T,api_app_id:A,...outer,
    event:{type:'app_mention',user,channel,text,ts:`1700000000.${String(++n).padStart(6,'0')}`,...more}})
  const run=async payload=>{sent=[];await worker.mention(payload);return sent}
  const reply=list=>JSON.parse(list.at(-1).text.replaceAll('&lt;','<').replaceAll('&gt;','>').replaceAll('&amp;','&'))

  // 정상 호출: 같은 스레드에 접수와 답이 순서대로 올라갑니다.
  const first=call(),ok=await run(first)
  assert.equal(ok.length,2);assert.match(ok[0].text,/^받았습니다/)
  assert.ok(ok.every(m=>m.thread_ts===first.event.ts&&m.channel===ROOM))
  const seen=reply(ok)
  assert.deepEqual(seen.files,['team/1/기준.md'])
  for(const flag of ['--bare','--restricted','--strict-mcp-config','dontAsk','Read'])assert.ok(seen.args.includes(flag),flag)
  assert.ok(!seen.args.some(a=>a.includes('bypass')))
  assert.ok(!seen.env.some(k=>k.startsWith('SLACK')))
  assert.ok(!seen.prompt.includes('U00000009'))

  // 조사가 붙은 요청도 본문이 맞는 파일을 먼저 건넵니다.
  assert.ok(seen.prompt.includes('team/1/기준.md | 직원 기준'))
  const find=join(box,'find');await mkdir(find)
  await writeFile(join(find,'가.md'),'휴무는 월요일입니다.');await writeFile(join(find,'나.md'),'제목\n반품 접수는 7일입니다.')
  assert.match(await shortlist(find,'반품은 며칠 안에 하나요'),/^나\.md \| 반품 접수는 7일입니다\.\n가\.md$/)

  // 차단: 아래 호출은 AI를 부르지 않고 아무 글도 올리지 않습니다.
  const quiet=async(payload,why)=>{const before=calls;assert.deepEqual(await run(payload),[],why);assert.equal(calls,before,why)}
  await quiet(first,'같은 메시지')
  await quiet(call(OTHER),'명단에 없는 사람')
  await quiet(call(STAFF,'C00000009'),'지정하지 않은 채널')
  await quiet(call(STAFF,ROOM,'질문',{bot_id:'B00000001'}),'다른 봇')
  await quiet(call(STAFF,ROOM,'질문',{}, {is_ext_shared_channel:true}),'외부 공유 채널')
  await quiet(call(STAFF,ROOM,'질문',{}, {team_id:'T00000009'}),'다른 회사')
  profile={is_restricted:true};await quiet(call(),'게스트 계정')
  profile={deleted:true};await quiet(call(),'퇴사 계정');profile={}

  // 대표가 불러도 직원 채널에는 직원 자료만, 직원이 대표 채널에서 불러도 직원 자료만 씁니다.
  clock=new Date('2027-02-10T00:00:00Z')
  assert.deepEqual(reply(await run(call(BOSS,ROOM))).files,['team/1/기준.md'])
  assert.deepEqual(reply(await run(call(STAFF,PRIVATE))).files,['team/1/기준.md'])
  assert.deepEqual(reply(await run(call(BOSS,PRIVATE))).files,['owner/1/대표.md','team/1/기준.md'])

  // 같은 스레드에서는 앞 대화를 잇고, 권한이 다른 사람의 대화는 잇지 않습니다.
  clock=new Date('2027-03-10T00:00:00Z')
  const thread=call(BOSS,PRIVATE,'비공개 안건');await run(thread)
  const follow={thread_ts:thread.event.ts}
  assert.ok(reply(await run(call(BOSS,PRIVATE,'더 짧게',follow))).prompt.includes('비공개 안건'))
  assert.ok(!reply(await run(call(STAFF,PRIVATE,'더 짧게',follow))).prompt.includes('비공개 안건'))

  // 다시 켜도 중복을 막고 월 한도를 지킵니다.
  clock=new Date('2027-04-10T00:00:00Z')
  const once=call();await run(once);worker=await open();await quiet(once,'재시작 뒤 같은 메시지')
  await put('worker-state.json',{seen:{},spend:{'2027-04':0.6}});worker=await open()
  const before=calls
  assert.match((await run(call())).at(-1).text,/한도에 도달/);assert.equal(calls,before)
  // 비용을 받지 못한 실패는 한 건 한도만큼 쓴 것으로 적습니다.
  clock=new Date('2027-05-10T00:00:00Z')
  assert.match((await run(call(STAFF,ROOM,'깨진 결과'))).at(-1).text,/끝내지 못했습니다/)
  assert.equal(JSON.parse(await readFile(join(base,'worker-state.json'),'utf8')).spend['2027-05'],0.5)

  // 처리 중 권한을 빼면 답을 보내지 않습니다.
  clock=new Date('2027-06-10T00:00:00Z')
  onRun=()=>{profile={deleted:true}}
  assert.match((await run(call())).at(-1).text,/권한이 바뀌어/)
  onRun=()=>{};profile={}

  // 줄 세우기와 중간 종료 안내입니다.
  clock=new Date('2027-07-10T00:00:00Z');sent=[]
  await Promise.all([worker.mention(call()),worker.mention(call())])
  assert.ok(sent.some(m=>m.text.includes('앞에 1건')))
  await put('worker-state.json',{seen:{a:{channel:ROOM,thread:'1.1',at:clock.getTime(),done:false}},spend:{}})
  sent=[];worker=await open();assert.match(sent[0].text,/중간에 꺼져/)
  sent=[];await open();assert.deepEqual(sent,[])
  const record=await readFile(join(base,'worker-state.json'),'utf8')
  assert.ok(!record.includes('기준')&&!record.includes('시험용')&&!record.includes('비밀'))

  // 로그인 방식은 API 키와 금액 한도 없이 돌고, 사용 한도에 걸리면 기다렸다 이어 합니다.
  const {perJobUsd,monthlyUsd,billing,...login}=config
  await put('worker.json',login);worker=await open(null)
  const mine=reply(await run(call()))
  assert.ok(mine.args.includes('--safe-mode')&&mine.args.includes('--restricted')&&mine.args.includes('dontAsk'))
  assert.ok(!mine.args.includes('--bare')&&!mine.args.includes('--max-budget-usd'))
  assert.ok(!mine.env.includes('ANTHROPIC_API_KEY')&&!mine.env.some(k=>k.startsWith('SLACK')))
  await put('worker.json',{...login,dailyJobs:1});clock=new Date('2027-08-10T00:00:00Z')
  await run(call());const used=calls
  assert.match((await run(call())).at(-1).text,/건수를 모두/);assert.equal(calls,used)
  await put('worker.json',login)
  let waits=0;pause=async()=>{if(++waits===2)extra.LIMIT_OVER='1'}
  const late=await run(call(STAFF,ROOM,'한도 시험'))
  assert.equal(waits,2);assert.equal(late.filter(m=>m.text.includes('한도에 걸렸습니다')).length,1);assert.equal(late.length,3)
  delete extra.LIMIT_OVER;waits=0;pause=async()=>{waits++}
  assert.match((await run(call(STAFF,ROOM,'한도 시험'))).at(-1).text,/끝내지 못했습니다/);assert.equal(waits,12)
  assert.match((await check(base,launch)).text,/로그인된 Claude/)
  await put('worker.json',config);await assert.rejects(open(null),/API 키/)

  // 전체 호출 무력화와 설정 검사입니다.
  assert.equal(pieces('<!channel> 확인')[0],'&lt;!channel&gt; 확인')
  assert.equal(pieces('가'.repeat(20000)).length,5)
  assert.match((await check(base,launch)).text,/시험 직원/)
  for(const bad of [{claude:'claude'},{perJobUsd:0},{perJobUsd:2},{channels:{[ROOM]:['없음']}},{folders:{team:['상대/경로']}},{name:''},{billing:'무료'},{billing:undefined},{dailyJobs:0}]){
    await put('worker.json',{...config,...bad});await assert.rejects(settings(base),undefined,JSON.stringify(bad))
  }
  for(const folder of [box,base])await assert.rejects(snapshot(base,{folders:{team:[folder]}},['team'],join(box,'out')),/비서 프로그램/)
  if(process.platform!=='win32'){
    await symlink(owner,join(box,'link'))
    await assert.rejects(snapshot(base,{folders:{team:[join(box,'link')]}},['team'],join(box,'out')),/실제 폴더/)
  }
  // 바로가기 경로에서 점검해도 말없이 끝나지 않습니다.
  await symlink(fileURLToPath(new URL('./Company-Wiki',import.meta.url)),join(box,'shortcut'),'junction')
  const direct=spawnSync(process.execPath,[join(box,'shortcut','assistant.mjs'),'check'],{encoding:'utf8'})
  assert.equal(direct.status,1);assert.match(direct.stderr,/워크스페이스 ID/)
  // worker.json이 없으면 기존 비서만 켜지고, 승인 문답이 없는 그룹은 자료 없음으로 답합니다.
  await rm(join(base,'worker.json'));assert.equal(await open(),null)
  const user={id:STAFF,team_id:T,deleted:false,is_bot:false,is_restricted:false,is_ultra_restricted:false}
  assert.match(await lookup(base,roster,user,'반품 기준'),/자료가 없습니다/)
  console.log('일하는 직원의 명단, 채널, 폴더, 중복, 한도, 중단 처리를 확인했습니다.')
}finally{await rm(box,{recursive:true,force:true})}
