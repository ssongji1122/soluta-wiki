import {choose} from './hybrid.mjs'
import {searchMeaning} from './semantic.mjs'
import {createHash} from 'node:crypto';
import {decision} from './decisions.mjs'
import {current} from './drive.mjs'
import { readFile, lstat, realpath } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const root = fileURLToPath(new URL('.',import.meta.url));
const namePattern = /^[a-z][a-z0-9_-]{0,39}$/;
const memberId = /^[UW][A-Z0-9]{8,}$/;
const denied = '이 질문에 제공할 수 있는 자료가 없습니다. 회사 위키 관리자에게 확인해 주세요.';

async function jsonFile(path) {
  const stat = await lstat(path);
  if (!stat.isFile() || stat.size > 1048576) throw Error('파일 크기 또는 위치를 확인하세요.');
  return JSON.parse(await readFile(path,'utf8'));
}

export async function policy(base=root) {
  const config=await jsonFile(join(base,'access.json'));
  if(!/^T[A-Z0-9]{8,}$/.test(config.team) || !/^A[A-Z0-9]{8,}$/.test(config.app)) throw Error('워크스페이스 ID와 앱 ID를 확인하세요.');
  if(!Array.isArray(config.members)) throw Error('직원 목록을 확인하세요.');
  const ids=new Set();
  for(const member of config.members){
    if(!memberId.test(member.id)||ids.has(member.id)||!Array.isArray(member.groups)||
       member.groups.some(k=>!namePattern.test(k)))throw Error('직원 ID와 자료 그룹을 확인하세요. 중복 등록은 허용하지 않습니다.');
    ids.add(member.id);
  }
  if(config.assistant){
    const state=await jsonFile(resolve(base,'..','progress.json'));
    const value=k=>state[k]?.status==='확인'?state[k].note:null;
    if(value('assistant-name')!==config.assistant.name||value('assistant-role')!==config.assistant.role||
       value('assistant-access')!==(config.assistant.employees?'직원 포함':'대표')||!ids.has(config.owner))
      throw Error('변경된 비서 설정을 관리자와 확인하세요.');
  }
  return config;
}

export function grants(config, user){
  if(!user || user.team_id!==config.team || user.deleted!==false || user.is_bot!==false ||
     user.is_restricted!==false || user.is_ultra_restricted!==false || user.is_stranger ||
     user.is_app_user || user.enterprise_user?.enterprise_is_restricted)return [];
  if(config.assistant&&config.assistant.employees!==true&&user.id!==config.owner)return [];
  return config.members.find(m=>m.id===user.id)?.groups??[];
}

function terms(text){
  return [...new Set(text.normalize('NFKC').toLowerCase().replace(/카드뉴스/g,'캐러셀')
    .replace(/스마트폰|모바일/g,'휴대폰').replace(/한 줄/g,'한줄').replace(/하단/g,'끝').replace(/카피/g,'문구')
    .match(/[a-z0-9가-힣]+/g)?.map(t=>t.replace(/(에서|에는|은|는|을|를|이|가|의|에|과|와|로|랑)$/,''))
    .filter(t=>t.length>1&&!['우리','어떤','뭐야','했지','알려줘','알려','주세요'].includes(t))??[])];
}
async function approvedLine(base,doc){
  if(!Object.hasOwn(doc,"wikiNote"))return current(doc);
  try{
    if(typeof doc.wikiNote!=="string"||!doc.wikiNote.endsWith(".md")||/[\\/:]/.test(doc.wikiNote))return null;
    const file=resolve(base,"..","wiki",doc.wikiNote);
    if(await realpath(file)!==file)return null;
    const info=await lstat(file);
    if(!info.isFile()||info.nlink!==1||info.size>1048576)return null;
    const bytes=await readFile(file);
    if(createHash("sha256").update(bytes).digest("hex")!==doc.wikiDigest)return null;
    const line=bytes.toString("utf8").split(/\r?\n/)[doc.wikiLine-1]?.trim();
    return line===doc.answer?doc:null;
  }catch{return null}
}

async function loadGroup(base,team,group,verified=false){
  const parent=join(base,'approved');
  const missing=e=>{if(e.code==='ENOENT')return null;throw e};
  const folder=await lstat(parent).catch(missing);
  if(!namePattern.test(group)||folder?.isSymbolicLink())throw Error('그룹 경로를 확인하세요.');
  if(!folder||!await lstat(join(parent,group+'.json')).catch(missing))return [];
  const data=await jsonFile(join(parent,group+'.json'));
  if(data.team!==team||data.group!==group||!Array.isArray(data.records))throw Error('다른 회사 또는 다른 그룹 자료입니다.');
  for(const doc of data.records){
    if(![doc.question,doc.answer,doc.source].every(v=>typeof v==='string'&&v.trim()&&v.length<1800))throw Error('질문, 답변, 출처를 확인하세요.');
  }
  const approved=data.records.filter(d=>d.approved===true&&d.status==='active')
  return (await Promise.all(approved.map(async doc=>{
    if(verified && !doc.wikiNote && !doc.driveFile)return null
    const line=await approvedLine(base,doc)
    if(verified && line?.answer!==doc.answer)return null
    return line
  }))).filter(Boolean);
}

export function applies(question,term){
  const normalize=s=>s.normalize('NFKC').toLowerCase().replace(/\s+/gu,'')
  return typeof term==='string' && !!normalize(term) && normalize(question).includes(normalize(term))
}

function sameRecord(a,b){
  return ['source','question','answer','wikiNote','wikiDigest','wikiLine','driveFile','requiredTerm'].every(key=>a[key]===b[key])
}

export async function lookup(base,config,user,query){
  const groups=grants(config,user);
  if(groups.length && config.assistant && ["도움말","역할"].includes(query.trim())){
    const fresh=await policy(base);
    if(fresh.team!==config.team||fresh.app!==config.app||!grants(fresh,user).length||!fresh.assistant)return denied;
    return fresh.assistant.name+" · "+fresh.assistant.role+"\n허용된 위키 답변과 출처만 안내합니다.";
  }
  const question=query.replace(/\s+\*다음을 사용하여 보냄\*\s+<@[A-Z0-9]+(?:\|ChatGPT)?>\s*$/u,'').trim();
  const keys=terms(question);
  if(!groups.length||!keys.length)return denied;
  const semantic=config.semanticSearch===true
  const entries=[]
  const candidates=[];
  for(const group of new Set(groups)){
    for(const doc of await loadGroup(base,config.team,group,semantic)){
      if(doc.requiredTerm!=null && !applies(question,doc.requiredTerm))continue
      if(semantic){entries.push({doc,group});continue}
      const words=terms(doc.question+' '+doc.answer);
      const score=keys.filter(k=>words.some(w=>w===k||w.startsWith(k))).length;
      if(score>=Math.max(1,Math.ceil(keys.length/2))){
        const pairs=keys.slice(1).filter((k,i)=>words.some((w,j)=>w===k&&words[j-1]===keys[i])).length;
        candidates.push({doc,score:score+pairs/(keys.length+1),group});
      }
    }
  }
  if(semantic){
    const active=await policy(base)
    const allowed=grants(active,user)
    if(active.team!==config.team || active.app!==config.app || active.semanticSearch!==true ||
       groups.some(group=>!allowed.includes(group)))return denied
    const exact=entries.filter(({doc})=>doc.question.trim()===question)
    if(exact.length>1)return '자료가 여러 개입니다. 업무 이름이나 제품명을 추가해 주세요.'
    if(!exact.length && keys.length<2)return denied
    const group=config.hybridGroup
    const hybrid=['owner','staff'].includes(group) && groups.includes(group)
    const select=hybrid ? async shortlist=>{
      if(shortlist.some(item=>item.group!==group))return null
      const recheck=async()=>{
        const current=await policy(base)
        if(current.team!==config.team || current.app!==config.app || current.semanticSearch!==true ||
           current.hybridGroup!==group || !grants(current,user).includes(group))return false
        const docs=await loadGroup(base,current.team,group,true)
        return shortlist.every(({doc})=>docs.some(row=>sameRecord(doc,row)))
      }
      return choose(base,question,shortlist,recheck)
    } : undefined
    const pool=hybrid ? entries.filter(item=>item.group===group) : entries
    const found=exact[0]??await searchMeaning([base,config.team,config.app],question,pool,select)
    if(found?.error)return found.error
    if(!found)return denied
    candidates.push({...found,score:1})
  }
  candidates.sort((a,b)=>b.score-a.score);
  if(!candidates.length)return denied;
  if(candidates[0].score===candidates[1]?.score)return '자료가 여러 개입니다. 업무 이름이나 제품명을 추가해 주세요.';
  const {doc,group}=candidates[0];
  const fresh=await policy(base);
  if(fresh.team!==config.team||fresh.app!==config.app||!grants(fresh,user).includes(group))return denied;
  if(semantic && (fresh.semanticSearch!==true || fresh.hybridGroup!==config.hybridGroup))return denied
  const latest=await loadGroup(base,fresh.team,group,semantic);
  if(!latest.some(v=>sameRecord(v,doc)))return denied;
  return doc.answer+'\n\n출처 · '+doc.source;
}

async function slack(method,token,params={}){
  const result=await fetch('https://slack.com/api/'+method,{
    method:'POST',headers:{Authorization:'Bearer '+token},body:new URLSearchParams(params),
    signal:AbortSignal.timeout(12000),redirect:'error'
  });
  const reply=await result.json();
  if(!reply.ok)throw Error('Slack 요청을 확인하세요. '+String(reply.error).replace(/[^a-z_]/g,''));
  return reply;
}
export function accepts(config,payload,botId){
  const event=payload?.event;
  return payload?.team_id===config.team && payload.api_app_id===config.app &&
    payload.type==='event_callback' && event?.type==='message' && event.channel_type==='im' &&
    /^D[A-Z0-9]{8,}$/.test(event.channel) && memberId.test(event.user) && event.user!==botId &&
    (!event.team||event.team===config.team) && !payload.is_ext_shared_channel &&
    !event.bot_id && !event.subtype && typeof event.text==='string' && event.text.length<=1000;
}
export async function directReply(base,config,user,event){
  const authorize=async()=>{
    const fresh=await policy(base)
    return fresh.team===config.team && fresh.app===config.app && fresh.owner===event.user &&
      user.id===event.user && grants(fresh,user).includes('owner') ? fresh.team+':'+fresh.app : null
  }
  const result=await decision(base,event,authorize)
  if(result===null)return lookup(base,config,user,event.text)
  return await authorize() ? result : null
}

const received=new Set();
async function handle(payload,bot,team){
  const config=await policy();
  if(config.team!==team.team_id||!accepts(config,payload,team.user_id)||!payload.event_id||received.has(payload.event_id))return;
  received.add(payload.event_id);
  if(received.size>1000)received.delete(received.values().next().value);
  const e=payload.event;
  if(!config.members.some(m=>m.id===e.user))return;
  const profile=await slack('users.info',bot,{user:e.user});
  if(profile.user?.id!==e.user)return;
  const answer=await directReply(root,config,profile.user,e);
  if(answer===null)return;
  await slack('chat.postMessage',bot,{channel:e.channel,text:answer,mrkdwn:'false',
    unfurl_links:'false',unfurl_media:'false'});
}

export async function listen(){
  const config=await policy();
  const bot=process.env.SLACK_BOT_TOKEN,app=process.env.SLACK_APP_TOKEN;
  if(!bot?.startsWith('xoxb-')||!app?.startsWith('xapp-'))throw Error('토큰은 실행 환경에 설정하세요.');
  const team=await slack('auth.test',bot);
  if(team.team_id!==config.team)throw Error('워크스페이스가 다릅니다.');
  // worker.json이 있을 때만 채널에서 일하는 직원을 함께 켭니다. 같은 앱에 프로그램을 둘 띄우면 메시지가 나뉩니다.
  const {createWorker}=await import('./worker.mjs');
  const worker=await createWorker({base:root,policy,grants,slack,bot});
  while(true){
    const connection=await slack('apps.connections.open',app);
    const url=new URL(connection.url);
    if(url.protocol!=='wss:'||!url.hostname.endsWith('.slack.com'))throw Error('연결 주소를 확인하세요.');
    await new Promise(resolve=>{
      const socket=new WebSocket(url);
      socket.onclose=resolve;
      socket.onerror=()=>socket.close();
      socket.onmessage=({data})=>{
        try{
          const packet=JSON.parse(data); if(packet.type==='hello'&&packet.connection_info.app_id===config.app)console.log('ready');
          if(packet.type==='disconnect'){socket.close();return}
          if(packet.envelope_id)socket.send(JSON.stringify({envelope_id:packet.envelope_id}));
          if(packet.type==='events_api'&&packet.payload?.event?.type==='app_mention')
            worker?.mention(packet.payload).catch(()=>console.error('호출 처리 보류. 설정을 확인하세요.'));
          else if(packet.type==='events_api')handle(packet.payload,bot,team).catch(()=>console.error('응답 보류. 권한과 자료를 확인하세요.'));
        }catch{console.error('이벤트 확인 필요');}
      };
    });
    await delay(4000);
  }
}

// 바로가기 경로로 실행해도 같은 파일로 봅니다.
if(process.argv[1]&&await realpath(process.argv[1]).catch(()=>'')===await realpath(fileURLToPath(import.meta.url))){
  try{
    const config=await policy();
    if(process.argv[2]==='start')await listen();
    else{
      const {check}=await import('./worker.mjs');
      const ready=await check(root);
      if(ready)console.log(ready.text);
      const groups=new Set(config.members.flatMap(m=>m.groups));
      if(!groups.size)throw Error('직원과 자료를 먼저 지정하세요.');
      let count=0;
      for(const group of groups){
        const rows=await loadGroup(root,config.team,group);
        count+=rows.length;
        if(!config.assistant&&!rows.length&&!ready?.groups.includes(group))throw Error('승인된 답변이 없는 그룹입니다.');
      }
      if(!count&&!ready)throw Error('승인된 답변이 없습니다.');
      console.log('로컬 설정 확인 완료. 직원 '+config.members.length+'명, 그룹 '+groups.size+'개. Slack 실계정 시험은 별도입니다.');
    }
  }catch(error){console.error(error.message);process.exitCode=1}
}
