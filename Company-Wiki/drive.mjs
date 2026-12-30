import {open,realpath} from 'node:fs/promises'
import {constants} from 'node:fs'
import {resolve,isAbsolute,basename} from 'node:path'

// 관리자 전용 목록이 지정한 파일만 읽습니다.
export async function current(d){
 if(!Object.hasOwn(d,'driveFile'))return d
 try{
  const path=d.driveFile
  if(!isAbsolute(path)||resolve(path)!==await realpath(path)||!basename(path).endsWith('.md'))return null
  const f=await open(path,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK)
  try{
   const st=await f.stat()
   if(!st.isFile()||st.size>65536)return null
   const s=(await f.readFile('utf8')).replace(/\r\n/g,'\n')
   const field=k=>{
    const hits=s.split('\n').filter(l=>l.startsWith(k+':'))
    if(hits.length!==1)throw Error()
    return hits[0].slice(k.length+1).trim()
   }
   if(!s.startsWith('---\n')||field('format')!=='second-brain-record-1'||field('scope')!=='team'||
    field('status')!=='active'||field('상태')!=='확정'||field('출처')!==d.source||
    JSON.parse(field('title'))!==d.question)return null
   const answer=field('결정')
   if(!answer||answer.length>1799||answer.includes('\uFFFD'))return null
   return {...d,answer}
  }finally{await f.close()}
 }catch{return null}
}
