import {execFileSync as exec} from 'node:child_process'
import {writeFileSync,mkdirSync,existsSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {homedir} from 'node:os'
import {join} from 'node:path'
import {policy} from './assistant.mjs'
const root=fileURLToPath(new URL('.',import.meta.url))
process.chdir(root)
const cfg=await policy()
const name='com.companywiki.'+cfg.team+'.'+cfg.app
const domain='gui/'+process.getuid()
const dir=join(homedir(),'Library','LaunchAgents')
const dest=join(dir,name+'.plist')
const action=process.argv[2]
const agent={Label:name,ProgramArguments:[process.execPath,fileURLToPath(import.meta.url),'serve',cfg.team,cfg.app],WorkingDirectory:root,RunAtLoad:true,KeepAlive:true,ThrottleInterval:30,ProcessType:'Background'}
if(process.platform!=='darwin')throw Error('Mac에서만 실행하세요.')
const launch=(...args)=>exec('/bin/launchctl',args,{stdio:'inherit'})
if(action==='install'){
 exec(process.execPath,['assistant.mjs','check'],{stdio:'inherit'})
 mkdirSync(dir,{recursive:true})
 const plist=exec('/usr/bin/plutil',['-convert','xml1','-o','-','-'],{input:JSON.stringify(agent)})
 writeFileSync(dest,plist,{flag:'wx',mode:0o600})
 launch('bootstrap',domain,dest)
 console.log('등록했습니다. 재시작과 실제 응답은 별도로 확인하세요.')
}else if(action==='stop'){
 launch('bootout',domain,dest)
 console.log('중지했습니다. 다음 로그인에도 중지하려면 이 파일을 LaunchAgents 밖으로 옮기세요.',dest)
}else if(action==='serve'){
 if(process.argv[3]!==cfg.team||process.argv[4]!==cfg.app)throw Error('설치한 회사와 앱을 확인하세요.')
 const key=k=>exec('/usr/bin/security',['find-generic-password','-s',name,'-a',k,'-w'],{encoding:'utf8'}).trim()
 process.env.SLACK_APP_TOKEN=key('app')
 process.env.SLACK_BOT_TOKEN=key('bot')
 const {settings}=await import('./worker.mjs')
 if((await settings(root))?.billing==='api')process.env.ANTHROPIC_API_KEY=key('ai')
 const {listen}=await import('./assistant.mjs')
 await listen()
}else console.log('키체인 항목 이름',name,'\n자동 실행 설정',dest,existsSync(dest)?'등록 파일 있음':'등록 파일 없음')
