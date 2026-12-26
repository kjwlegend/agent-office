// Offline fixtures simulate platform responses. Chrome decodes the real silent test clip.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {chromium} = require('playwright');
const {readYouTube,douyin} = require('../scripts/video/public-media.cjs');
const publicPost = {aweme_id:'123456',video_control:{allow_download:false},
  video:{play_addr:{url_list:['public']},download_addr:{url_list:['platform']}}};
const projected = douyin(publicPost,'123456');
assert.equal(projected.video_control.allow_download,false);
assert.deepEqual(projected.video.play_addr,publicPost.video.play_addr);
assert(!Object.hasOwn(projected.video,'download_addr'));
assert.deepEqual(douyin(publicPost,'other'),{});
assert.deepEqual(douyin({...publicPost,is_paid_video:true},'123456'),{restricted:true});
assert.deepEqual(douyin({...publicPost,status:{is_private:true}},'123456'),{restricted:true});
assert.deepEqual(douyin({...publicPost,video:{...publicPost.video,is_drm:true}},'123456'),{restricted:true});
const camelPost={awemeId:'123456',videoControl:{allowDownload:false},
  video:{playAddr:[{src:'public'}],downloadAddr:[{src:'platform'}]}};
const camelResult=douyin(camelPost,'123456');
assert.equal(camelResult.video_control.allow_download,false);
assert.deepEqual(camelResult.video.play_addr,camelPost.video.playAddr);
assert(!Object.hasOwn(camelResult.video,'download_addr'));
for(const change of [{video:{drm:true}},{video:{isEncrypted:true}},{status:{isDelete:true}},
  {videoControl:{allowPlay:false}},{isPaidVideo:true}]) {
  assert.deepEqual(douyin({...camelPost,...change},'123456'),{restricted:true});
}
assert.deepEqual(douyin({...publicPost,video_control:{allow_download:true}},'123456').video.download_addr,
  publicPost.video.download_addr);
const {publicPage,eligibleDownload} = require('../scripts/video/yoink.cjs');
const blobId = '4af5da7c-6c12-4fd8-b7cd-89d8e686c970';
assert(publicPage('https://yoink.tools/'));
assert(publicPage('https://i.ytimg.com/image.jpg'));
assert(eligibleDownload('https://yoink.tools/video','film.mp4'));
assert(eligibleDownload('blob:https://yoink.tools/'+blobId,'film.mp4'));
for (const url of ['https://127.0.0.1/', 'http://yoink.tools/', 'https://yoink.tools.evil.example/',
  'https://example.com@yoink.tools/', 'https://yoink.tools:8080/', 'file:///tmp/file',
  'blob:https://example.com/'+blobId, 'blob:https://yoink.tools/../fake']) {
  assert(!publicPage(url));
  assert(!eligibleDownload(url,'film.mp4'));
}
assert(!eligibleDownload('https://i.ytimg.com/movie','film.mp4'));
for(const name of ['movie.mp4.exe','../film.mp4','movie.webm','bad\nname.mp4']) {
  assert(!eligibleDownload('https://yoink.tools/video',name));
}
const root = path.join(__dirname,'..');
const fixture = JSON.parse(execFileSync(process.env.PYTHON || 'python3',['-m','tests.render_browser_fixture'],{
  cwd:root, maxBuffer:32*1024**2, env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'}
}));
const clip = fs.readFileSync(path.join(root,'dashboard/assets/playback-check.mp4'));
const observed = [];
let destination=null, cancelPick=true;
const localFile='/api/video/stream/'+'z'.repeat(32);
const streamPath='/api/video/stream/'+'x'.repeat(32);
const media = (source,kind,height,codec='avc1.640028')=>({
  source,kind,height,width:height?Math.round(height*16/9):0,codec,
  url:'https://media.example/'+source+'.mp4?sample=private'
});
const server = http.createServer((req,res) => {
  const json = data => {res.setHeader('Content-Type','application/json');res.end(JSON.stringify(data));};
  if(req.url === '/api/usage-refresh') return json({edit_token:'unit-token'});
  if(req.url === '/api/agents') return json(fixture.graph);
  if(req.url === '/api/video/playback-check.mp4' || req.url === streamPath || req.url === localFile) {
    res.writeHead(200,{'Content-Type':'video/mp4','Content-Length':clip.length});res.end(clip);return;
  }
  if(req.url.startsWith('/codex-usage-report.html')) {
    res.setHeader('Content-Type','text/html; charset=utf-8');res.end(fixture.html);return;
  }
  if(req.method!=='POST' || !req.url.startsWith('/api/video/')){res.writeHead(404);res.end();return;}
  let body='';
  req.on('data',part=>body+=part);
  req.on('end',()=>{
    const data=JSON.parse(body), action=req.url.split('/').pop();
    observed.push({action,token:req.headers['x-workspace-token'],data});
    if(action==='folder'){
      if(cancelPick){cancelPick=false;return json({cancelled:true});}
      destination={id:'test-folder',path:'/Downloads/Codex Office'};
      return json({destination});
    }
    if(action==='relay')return json({path:streamPath});
    if(action==='probe'){
      if(data.source==='denied')return json({ok:false,http:403,error:'denied'});
      return json({ok:true,size:clip.length,http:206,hops:1,type:'video/mp4',
        url:'https://final.example/'+data.source+'.mp4?sample=private'});
    }
    if(action==='download'){
      res.writeHead(200,{'Content-Type':'application/x-ndjson','Connection':'close'});
      res.write('{"stage":"video","done":20,"to');
      res.write('tal":100}\n{"stage":"verify"}\n');
      if(data.provider==='yoink'){
        if(data.quality===480)return res.end(JSON.stringify({stage:'error',error:'resolution_mismatch',requested:480,actual:360})+'\n');
        return res.end(JSON.stringify({stage:'saved',path:'/Downloads/Codex Office/test.mp4',quality:data.quality,
          provider:'yoink',local:streamPath,width:data.quality===720?1280:1920,height:data.quality,duration:2.1,
          size:clip.length,video:'h264',audio:'aac'})+'\n');
      }
      if(data.source==='720')return; // cancelled in the UI
      if(data.source==='480')return res.end('{"stage":"error","error":"incomplete"}\n');
      return res.end(JSON.stringify({stage:'saved',local:localFile,path:'/Downloads/Codex Office/样例.mp4',
        width:1920,height:1080,duration:2.1,size:clip.length,video:'h264',audio:'aac'})+'\n');
    }
    const reply = (platform,status,sources=[])=>json({platform,status,destination,page_url:data.url||'https://example.com',
      title:'<img src=x onerror="window.unsafe=true">',sources});
    if(data.sample) return reply('sample','resolved',[media('flower','video',540)]);
    if(body.includes('weixin.qq.com'))return reply('wechat','preview');
    if(body.includes('tiktok.com'))return reply('tiktok','download_disabled');
    if(body.includes('douyin.com/video/123456'))return json({platform:'douyin',destination,status:'resolved',page_url:data.url,
      platform_download_allowed:false,title:'Public example',sources:[media('player','video',1080),media('alternate','video',720)]});
    if(body.includes('douyin.com/video/654321'))return reply('douyin','download_disabled');
    if(body.includes('douyin.com/video/24680'))return json({platform:'douyin',status:'restricted',page_url:data.url,
      platform_download_allowed:false,sources:[]});
    if(body.includes('douyin.com/video/13579'))return json({platform:'douyin',status:'browser',page_url:data.url,
      platform_download_allowed:false,sources:[]});
    if(body.includes('youtu.be/')){
      const id=new URL(data.url).pathname.slice(1);
      return json({platform:'youtube',destination,id,title:'Example film',page_url:data.url,sources:[],
        status:'guest_check',metadata_available:true,provider:{name:'yoink',offer:'demo-offer',saved:[]}});
    }
    if(body.includes('youtube.com'))return reply('youtube','login');
    if(body.includes('bad.example')){res.statusCode=400;return json({error:'unsupported'});}
    if(body.includes('bilibili'))return reply('bilibili','resolved',[
      media('b-video','silent',1080),media('b-audio','audio',0,'mp4a.40.2'),media('b-single','video',360)
    ]);
    if(body.includes('xhslink'))return reply('xiaohongshu','resolved',[media('playlist','hls',0,'')]);
    return reply('douyin','resolved',[media('720','video',720),{...media('denied','video',1080,'hevc'),size:512000},
      {...media('high-copy','video',1080,'avc1'),bitrate:800000,size:600000},
      {...media('265-720','video',720,'hevc'),size:340000},
      media('480','video',480),{...media('1080','video',1080),bitrate:1000000}]);
  });
});

async function checkPublicPage(browser) {
  const id='AbCdEf_23-4';
  const page=await browser.newPage();
  try {
    const url='https://v.googlevideo.com/';
    const publicTracks=[480,720,1080].map(height=>({height,url:url+height,mimeType:'video/mp4'}));
    let response={playabilityStatus:{status:'OK'},videoDetails:{videoId:id,title:'Experiment'},
      streamingData:{adaptiveFormats:[...publicTracks,
        {url:url+'dub',mimeType:'audio/mp4',audioTrack:{audioIsDefault:false}},
        {url:url+'restricted',drmFamilies:['protected']},{signatureCipher:'opaque'}]}};
    await page.route('**/*',route=>{
      const u=new URL(route.request().url());
      if(u.origin!=='https://www.youtube.com')return route.abort();
      if(u.pathname==='/watch')return route.fulfill({contentType:'text/html',
        body:"<!doctype html><script>fetch('/youtubei/v1/player',{method:'POST'})</script>"});
      if(u.pathname==='/youtubei/v1/player')return route.fulfill({json:response});
      return route.abort();
    });
    // The helper emits JSON on stdout, omitting unavailable format fields.
    const info=JSON.parse(JSON.stringify(await readYouTube(page,id)));
    assert.deepEqual(info.streamingData.adaptiveFormats,publicTracks);
    assert(!JSON.stringify(info).includes('opaque'));
    response.videoDetails.videoId='jNQXAC9IVRw';
    assert.deepEqual(await readYouTube(page,id),{});
    response.videoDetails.videoId=id;
    response.playabilityStatus={status:'LOGIN_REQUIRED',reason:'Please sign in'};
    assert.deepEqual(await readYouTube(page,id),{playabilityStatus:response.playabilityStatus});
  } finally { await page.close(); }
}

(async()=>{
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const origin='http://127.0.0.1:'+server.address().port;
  const browser=await chromium.launch({channel:process.env.CODEX_TEST_BROWSER_CHANNEL||'chrome',headless:true});
  const page=await browser.newPage({viewport:{width:1440,height:940}});
  page.setDefaultTimeout(8000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const artifact=name=>path.join(root,'work','video-'+name+'.png');
  fs.mkdirSync(path.join(root,'work'),{recursive:true});
  const el=id=>page.locator('#video-'+id);
  const state=name=>page.locator('#video-status[data-state="'+name+'"]').waitFor();
  const byAction=action=>observed.filter(o=>o.action===action).map(o=>o.data);
  const go=key=>page.locator('#app-sidebar [data-page="'+key+'"]').click();
  async function sample(name,expected='ready'){
    await page.locator('#video-examples [data-platform="'+name+'"]').click();
    await el('submit').click();await state(expected);
    assert.equal(await page.locator('#page-video iframe').count(),0);
  }
  try {
    await checkPublicPage(browser);
    await page.route('**/*',route=>{
      const url=new URL(route.request().url());
      if(url.origin===origin)return route.continue();
      errors.push(url.hostname);return route.abort();
    });
    await page.goto(origin+'/codex-usage-report.html#page=overview&lang=zh-CN');
    await go('video');await state('idle');
    assert.equal(await page.locator('#global-filters').isVisible(),false);
    assert.equal(await el('examples').locator('button').count(),6);
    assert.equal(observed.length,0);
    assert(await el('stage').isVisible());
    assert(await el('placeholder').isVisible());
    assert.equal(await el('source').count(),0);
    await el('selftest').click();await state('local');
    await page.getByText(/自检通过/).waitFor();
    assert.equal(await el('stage').locator('video').evaluate(v=>v.videoWidth),640);
    await el('relaytest').click();await state('ready');
    await el('stage').locator('video[src]').waitFor();
    assert.deepEqual(byAction('resolve'),[{sample:'flower'}]);
    assert.deepEqual(byAction('relay'),[{source:'flower'}]);
    await sample('douyin');
    const rows=el('qualities').locator('button');
    assert.deepEqual(await rows.locator('strong').allTextContents(),['1080p','720p','480p']);
    const codecs=el('codecs').locator('button');
    assert.deepEqual(await codecs.locator('strong').allTextContents(),['H.264','H.265']);
    assert.match(await codecs.nth(1).innerText(),/500 KB/);
    await el('stage').locator('video[src]').waitFor();
    assert(await el('player').evaluate(v=>v.paused));
    assert((await el('stage').boundingBox()).x>(await el('download').boundingBox()).x);
    await page.screenshot({path:artifact('desktop'),fullPage:true});
    assert.match(await el('direct-url').inputValue(),/final\.example\/1080\.mp4/);
    assert.match(await el('download').innerText(),/下载 1080p/);
    assert.equal(await el('name').locator('img').count(),0);
    assert(!page.url().includes('private')&&!page.url().includes('douyin.com'));
    await codecs.nth(1).click();await state('unavailable');
    assert(await el('download').isDisabled());
    assert.match(await el('message').innerText(),/拒绝/);
    await codecs.first().click();await state('ready');
    if(!await el('local-link').isVisible())await el('details').locator('summary').click();
    await el('local-link').click();await el('local-url').waitFor();
    assert.equal(await el('local-url').inputValue(),origin+streamPath);
    assert.equal(await el('open').getAttribute('href'),origin+streamPath);
    assert.match(await el('direct-url').inputValue(),/final\.example\/1080\.mp4/);

    await el('stage').locator('video[src]').waitFor();
    assert.equal(await el('stage').locator('video').getAttribute('src'),streamPath);
    assert.deepEqual(byAction('relay').at(-1),{source:'1080'});
    await rows.nth(1).click();await state('ready');
    assert(!await el('local').isVisible());
    assert.equal(await el('local-url').inputValue(),'');
    await el('stage').locator('video[src]').waitFor();
    await codecs.nth(1).click();await state('ready');
    assert.match(await el('direct-url').inputValue(),/265-720/);
    await codecs.first().click();await state('ready');
    assert.match(await el('direct-url').inputValue(),/720\.mp4/);
    await Promise.all([page.waitForResponse(r=>r.url().endsWith('/folder')),el('download').click()]);
    await page.waitForFunction(()=>!document.querySelector('#video-folder').disabled);
    assert.equal(byAction('folder').length,1);
    assert.equal(byAction('download').length,0);
    await el('download').click();await state('saving');
    assert(await el('input').isDisabled());
    await el('cancel').click();await state('error');
    assert.match(await el('message').innerText(),/取消/);
    await rows.nth(2).click();await state('ready');
    await el('download').click();await state('error');
    assert.match(await el('message').innerText(),/未传完/);
    assert(!await el('saved').isVisible());
    await rows.first().click();await state('ready');
    await el('download').click();await state('saved');
    assert.match(await el('message').innerText(),/1920×1080.*h264.*aac/);
    assert.equal(byAction('folder').length,2);
    assert.deepEqual(byAction('download').map(d=>d.source),['720','480','1080']);
    assert(byAction('download').every(d=>d.folder_id==='test-folder'));
    await sample('bilibili');
    assert(await el('join').isChecked());
    assert.match(await el('audio-url').inputValue(),/final\.example\/b-audio/);
    assert.match(await el('direct-url').inputValue(),/final\.example\/b-video/);
    if(!await el('local-link').isVisible())await el('details').locator('summary').click();
    await el('local-link').click();await el('local-url').waitFor();
    assert.match(await el('expiry').innerText(),/仅含画面/);
    await el('join').uncheck();
    assert(!await el('audio').isVisible());
    assert.match(await el('summary').innerText(),/仅保存画面/);
    await el('join').check();await el('download').click();await state('saved');
    assert.deepEqual(byAction('download').at(-1),{folder_id:'test-folder',source:'b-video',audio:'b-audio'});
    assert.equal(await el('file').inputValue(),'/Downloads/Codex Office/样例.mp4');
    assert.equal(await el('player').getAttribute('src'),localFile);
    await page.getByText('正在预览本机文件').waitFor();
    await page.locator('#locale-switch').click();
    assert.equal(await el('status').innerText(),'Saved');
    assert.match(await el('download').innerText(),/Merge & save/);
    for (const width of [320,360,375,381,390,420,681,850,1440]) {
      await page.setViewportSize({width,height:900});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'overflow at '+width);
      assert(await page.evaluate(()=>{
        const controls=Array.from(document.querySelectorAll('#app-sidebar button,#app-sidebar a')).map(e=>e.getBoundingClientRect()).filter(r=>r.width);
        return controls.every(a=>controls.every(b=>a===b||a.right<=b.left+.1||b.right<=a.left+.1||a.bottom<=b.top+.1||b.bottom<=a.top+.1));
      }),'overlapping controls at '+width);
      if(width===390)await page.evaluate(()=>{window.scrollTo(0,0);document.activeElement.blur();});
      if(width===390)await page.screenshot({path:artifact('mobile'),fullPage:true});
    }
    await page.locator('#locale-switch').click();
    for(const [name,issue] of [['tiktok',/不允许下载/],['youtube',/登录/],['wechat',/预览页/]]){
      await sample(name,'empty');
      assert.match(await el('empty-note').innerText(),issue);
      assert(!await el('download').isVisible());
      assert.equal(await el('direct-url').inputValue(),'');
      assert.equal(await el('file').inputValue(),'');
      assert(!await el('provider').isVisible());
    }
    const before=byAction('resolve').length, downloads=byAction('download').length;
    await el('input').fill('https://youtu.be/wMnOo2zcjXA?si=not-forwarded');
    await el('submit').click();await state('offer');
    assert.match(await el('origin-state').innerText(),/确认访客/);
    assert.equal(byAction('resolve').length,before+1);
    assert.equal(byAction('download').length,downloads);
    assert.equal(await el('direct-url').isVisible(),false);
    assert.match(await el('provider-notice').innerText(),/yoink.tools/);
    assert.deepEqual(await rows.locator('strong').allTextContents(),['1080p','720p','480p']);
    assert.deepEqual(await rows.locator('em').allTextContents(),['待验证','待验证','待验证']);
    await rows.last().click();
    assert.equal(byAction('download').length,downloads);
    await el('download').click();await state('error');
    assert.match(await el('message').innerText(),/480p.*360p/);
    assert(!await el('local').isVisible());
    await rows.nth(1).click();await state('offer');
    await el('download').click();await state('saved');
    assert.deepEqual(byAction('download').at(-1),{folder_id:'test-folder',provider:'yoink',offer:'demo-offer',quality:720});
    assert.equal(await el('local-url').inputValue(),origin+streamPath);
    assert.match(await el('summary').innerText(),/1280×720.*MP4/);
    await el('download').click();
    await el('stage').locator('video[src]').waitFor();
    assert.equal(await el('stage').locator('video').getAttribute('src'),streamPath);
    assert.equal(byAction('download').length,downloads+2);
    await rows.first().click();await state('offer');
    assert.equal(await el('player').getAttribute('src'),null);
    assert.equal(await el('local-url').inputValue(),'');
    await el('download').click();await state('saved');
    await page.locator('#locale-switch').click();
    assert.match(await el('provider-notice').innerText(),/provided by Yoink/);
    assert.match(await el('download').innerText(),/Play local file.*1080p/);
    for(const width of [320,390,768,1440]){
      await page.setViewportSize({width,height:855});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'provider overflow at '+width);
    }
    await page.locator('#locale-switch').click();
    await rows.nth(1).click();await state('saved');
    assert.match(await el('download').innerText(),/720p/);
    await el('input').fill('https://youtu.be/no_match_12');
    assert(!await el('provider').isVisible());
    assert.equal(await el('file').inputValue(),'');
    assert.equal(await el('local-url').inputValue(),'');
    assert(!await el('download').isVisible());
    await el('input').fill('https://www.douyin.com/video/123456');
    const beforePlayback=byAction('download').length;
    await el('submit').click();await state('ready');
    assert(!await el('empty').isVisible());
    assert.match(await el('status').innerText(),/已核验播放源/);
    assert.match(await el('playback-note').innerText(),/平台下载.*公开播放器/);
    assert.equal(await el('source-label').innerText(),'公开播放地址');
    assert.match(await el('direct-url').inputValue(),/final\.example\/player\.mp4/);
    assert.deepEqual(await rows.locator('strong').allTextContents(),['1080p','720p']);
    if(!await el('local-link').isVisible())await el('details').locator('summary').click();
    await el('local-link').click();await el('local-url').waitFor();
    assert.equal(await el('local-url').inputValue(),origin+streamPath);
await el('stage').locator('video[src]').waitFor();
    await rows.nth(1).click();await state('ready');
    assert(!await el('local').isVisible());
    assert.match(await el('direct-url').inputValue(),/alternate\.mp4/);
    assert.equal(byAction('download').length,beforePlayback);
    await page.locator('#locale-switch').click();
    assert.equal(await el('source-label').innerText(),'Public playback URL');
    assert.match(await el('playback-note').innerText(),/public player/);
    await page.locator('#locale-switch').click();
    assert.match(await el('download').innerText(),/保存播放文件.*720p/);
    await el('download').click();await state('saved');
    assert.deepEqual(byAction('download').at(-1),{folder_id:'test-folder',source:'alternate'});
    await el('input').fill('https://www.douyin.com/video/654321');
    await el('submit').click();await state('empty');
    assert.match(await el('empty-title').innerText(),/未找到公开播放地址/);
    assert.equal(await el('direct-url').inputValue(),'');
    assert(!await el('download').isVisible());
    for(const [id,heading,note] of [['24680','播放受限',/受限媒体/],['13579','无法检查播放器',/Chrome/]]) {
      await el('input').fill('https://www.douyin.com/video/'+id);
      await el('submit').click();await state('empty');
      assert.equal(await el('status').innerText(),heading);
      assert.equal(await el('empty-title').innerText(),heading);
      assert.match(await el('empty-note').innerText(),note);
      assert(!await el('playback-note').isVisible());
      assert(!await el('download').isVisible());
    }
    await sample('douyin');
    assert(!await el('playback-note').isVisible());
    assert.equal(await el('source-label').innerText(),'源站媒体地址');
    assert.match(await el('download').innerText(),/下载 1080p/);
    await sample('xiaohongshu','unavailable');
    assert(await el('download').isDisabled());
    await el('input').fill('https://bad.example/watch');await el('submit').click();await state('failed');
    await el('clear').click();await state('idle');
    await el('selftest').click();await state('local');await go('overview');
    assert.equal(await el('player').getAttribute('src'),null);
    assert(await page.locator('#global-filters').isVisible());
    assert(observed.every(r=>r.token==='unit-token'));
    assert(byAction('probe').every(obj=>Object.keys(obj).join()==='source'));
    assert.deepEqual(errors,[]);
    console.log('PASS format selection, source and audio URLs, downloads, cancellation, error states, native preview, privacy and responsive navigation');
  } catch(e) {
    await page.screenshot({path:artifact('failure'),fullPage:true}).catch(()=>{});
    throw e;
  } finally {await browser.close();server.close();}
})().catch(e=>{server.close();console.error(e);process.exitCode=1;});
