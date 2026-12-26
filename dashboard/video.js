/* Media and relay addresses stay out of the router, storage and usage report. */
(() => {
  'use strict';
  const $ = id => document.getElementById('video-' + id);
  const {ui} = window.CodexI18n;
  const active = () => document.body.dataset.workspacePage === 'video';
  const live = location.protocol === 'http:' && ['127.0.0.1','localhost'].includes(location.hostname);
  const tr = (zh, en) => window.CodexI18n.locale === 'en' ? en : zh;
  const samples = {
    "douyin": "https://v.douyin.com/W1ILNXoSnU4/",
    "bilibili": "https://www.bilibili.com/video/BV1Nb411j7Y2/?p=2",
    "youtube": "https://www.youtube.com/watch?v=4czjS9h4Fpg",
    "wechat": "https://weixin.qq.com/sph/APVuWrUsc7",
    "xiaohongshu": "https://xhslink.com/o/8GqargIxrko",
    "tiktok": "https://www.tiktok.com/@scout2015/video/6718335390845095173"
  };
  const names = {douyin:'抖音',bilibili:'哔哩哔哩',youtube:'YouTube',wechat:'微信视频号',xiaohongshu:'小红书',tiktok:'TikTok'};
  const issues = {
    invalid:['请粘贴有效的视频分享链接。','Paste a valid video share link.'],
    unsupported:['请使用下列六个平台的链接。','Use a link from one of the six platforms.'],
    multiple:['一次只解析一个链接。','Enter one link at a time.'],
    redirect:['短链跳转异常，请使用完整的作品链接。','Unexpected redirect. Try the full post URL.'],
    network:['网络连接失败，请检查网络后重试。','Connection failed. Check your network and retry.'],
    timeout:['读取平台页面超时，请重试。','The platform timed out. Try again.'],
    login:['平台要求登录，当前页面没有公开媒体地址。','Sign-in is required. No public media URL was returned.'],
    guest_check:['YouTube 要求登录以确认访客身份，本次没有返回媒体地址。','YouTube requested a sign-in to verify this visit and returned no media URLs.'],
    provider:['Yoink 本次未能提供视频文件，请稍后重试。','Yoink could not provide a file. Try again later.'],
    unexpected_file:['返回的文件与预期作品或格式不符，已丢弃。','The file did not match the requested video or format. It was discarded.'],
    provider_limit:['Yoink 下载超过本机单文件 1 GiB 上限。','This download exceeds the 1 GiB local file limit.'],
    verify:['平台要求完成验证，请在原平台查看。','The platform requested verification. Open the original page.'],
    denied:['平台拒绝了此次访问。','The platform refused this request.'],
    missing:['当前作品无法访问，分享链接可能已失效。','The post is unavailable. The share link may have expired.'],
    limited:['平台暂时限制了请求频率。','The platform is rate limiting requests.'],
    preview:['微信只返回了预览页，请在微信内打开作品。','WeChat returned a preview only. Open the post in WeChat.'],
    gallery:['这是图文作品，未发现视频。','This is an image post. No video was found.'],
    oversize:['页面超过读取上限。','Page size exceeds the limit.'],
    not_page:['链接未返回作品页面。','The link did not return a post page.'],
    busy:['正在处理其他链接，请稍后再试。','Other links are being processed. Retry shortly.'],
    upstream:['暂时无法读取平台数据。','Could not read the platform response.'],
    service:['请确认本地工作台已启动并刷新页面。','Check the local server and reload this page.'],
    no_media:['页面中没有可提取的公开媒体地址。','The page provided no public media URL.'],
    download_disabled:['作品设置不允许下载。','The creator has disabled downloads.'],
    restricted:['当前作品只提供受限媒体，没有可直接下载的地址。','Only restricted formats were returned. No direct download URL is available.'],
    browser:['无法启动公开页面检查，请确认已安装 Node.js、Chrome 和视频解析依赖。','Could not inspect the public page. Check Node.js, Chrome and the video dependencies.'],
    expired:['地址已过期，请重新解析。','This link expired. Resolve the post again.'],
    incomplete:['文件未传完，请重新下载。','Incomplete transfer. Please try again.'],
    invalid_file:['文件无法通过媒体检查，未保存。','Media validation failed. No file saved.'],
    mismatch:['两条轨道时长不匹配，已停止合并。','Track durations differ. Merge stopped.'],
    resolution_mismatch:['文件尺寸与所选清晰度不符，请重新解析或更换线路。','Dimensions differ from the selected format. Resolve again or switch sources.'],
    not_media:['该线路没有返回完整媒体文件。','This source did not return a media file.'],
    manifest:['这是播放清单或单独片段，暂不支持保存为完整视频。','Saving a playlist or a fragment as a complete video is unavailable.'],
    save_failed:['保存失败，请检查网络和下载目录。','Check your connection and Downloads folder.'],
    convert_failed:['MP4 转码失败，可取消勾选并下载 WebM 原文件。','MP4 conversion failed. Uncheck conversion to save the original WebM.'],
    tools:['本地服务需要 FFmpeg 和 ffprobe 才能校验或合并文件。','Install FFmpeg and ffprobe for validation and merging.'],
    folder_changed:['保存目录已更改或不可用，请重新选择。','Save folder changed or is unavailable. Choose a folder again.'],
    picker:['无法打开系统目录选择窗口，请检查本机桌面环境。','Cannot open the folder picker. Check the local desktop session.'],
    disk:['下载目录不可用或剩余空间不足。','Downloads folder unavailable or low disk space.'],
    cancelled:['下载已取消。','Download cancelled.'],
    play_error:['当前浏览器无法预览这条线路。','This browser could not preview this source.']
  };
  const reason = code => tr(...(Object.hasOwn(issues,code) ? issues[code] : issues.upstream));
  const labels = {
    offer:['可请求下载','Request a download'], idle:['待解析','Ready'], loading:['解析中','Resolving'], failed:['解析失败','Unresolved'],
    empty:['无可下载文件','No downloads'], checking:['检查中','Checking'], unavailable:['暂不可用','Unavailable'],
    ready:['已读到媒体','Media verified'], saving:['下载中','Downloading'], saved:['已保存','Saved'],
    error:['下载未完成','Download stopped'], local:['本机自检','Local test']
  };
  const kinds = {
    video:['视频','Video'], silent:['视频轨','Video track'], audio:['音频','Audio'],
    fragment:['单独片段','Fragment'], hls:['播放清单','Playlist']
  };
  const byteSize = n => n>0 ? (n>=1024**3 ? (n/1024**3).toFixed(2)+' GB' :
    n>=1024**2 ? (n/1024**2).toFixed(1)+' MB' : Math.ceil(n/1024)+' KB') : '';
  const codec = t => {
    const c = t.codec || '';
    if (/^(avc|h\.?264)/i.test(c)) return 'H.264';
    if (/^(hev|hvc|h\.?265)/i.test(c)) return 'H.265';
    if (/^mp4a/i.test(c)) return 'AAC';
    if (/^av0?1/i.test(c)) return 'AV1';
    if (/^vp0?9/i.test(c)) return 'VP9';
    return c;
  };
  const dims = t => t.width && t.height ? t.width+'×'+t.height : '';
  const level = t => {
    if (t.kind==='audio' || t.label==='original') return 0;
    const {width,height}=t.report?.media || t;
    return width && height ? Math.min(width,height) : height || parseInt(t.label,10) || 0;
  };
  function quality(t) {
    if (t.label==='original') return tr('平台下载版','Download version');
    return level(t) ? level(t)+'p' : tr(...kinds[t.kind]);
  }
  const address = t => t.report?.url || t.url;
  const selected = group => group?.tracks[group.index];
  const canTest = t => ['video','silent','audio'].includes(t.kind);
  function variants(g) {
    const byCodec=new Map();
    for(const t of g.tracks) {
      const key=codec(t);
      if(key && (!byCodec.has(key) || t===selected(g)))byCodec.set(key,t);
    }
    return [...byCodec.values()];
  }
  function groupFormats(sources) {
    const map = new Map();
    for(const t of sources) {
      const key = [t.kind,level(t),t.label==='original'?'original':''].join('/');
      if(!map.has(key)) map.set(key,{key,tracks:[],index:0,pass:0});
      map.get(key).tracks.push(t);
    }
    const list=[...map.values()];
    const rank = t => ['H.264','AAC'].includes(codec(t)) ? 0 : 1;
    for(const group of list) group.tracks.sort((a,b)=>rank(a)-rank(b)||b.bitrate-a.bitrate);
    list.sort((a,b)=>level(selected(b))-level(selected(a)) ||
      Number(selected(a).kind==='audio')-Number(selected(b).kind==='audio'));
    return list;
  }

  let job, task, preview, copied, downloadState, selectedGroup;
  let destination=null, picking=false, preferredCodec='', loadedKey='', previewURL='';
  const player=$('player');
  let result, groups=[], token='', state='idle', errorCode='', requestLevel=1080;
  const providerFiles=new Map(), levels=[1080,720,480];
  const viaProvider=()=>result?.platform==='youtube' && !groups.length &&
    result.provider?.name==='yoink' && !!result.provider.offer;
  const savedLink=record=>record?.stage==='saved' && /^\/api\/video\/stream\/[\w-]{32}$/.test(record.local) ?
    location.origin+record.local : '';
  const soundGroup = () => groups.find(g=>selected(g).kind==='audio');
  const current = () => selected(selectedGroup);
  const join = () => current()?.kind==='silent' && soundGroup() && $('join').checked;
  const audio = () => join() ? selected(soundGroup()) : null;
  const ready = () => current()?.report?.ok && (!join() || audio()?.report?.ok);
  const fmt = (...items) => items.filter(Boolean).join(' · ');
  function formatDetails(t) {
    const media=t.report?.media;
    const audioName=media?.audio==='opus'?'Opus':media?.audio;
    return fmt(t.label==='original'?'':dims(media||t),codec(t),t.fps?t.fps+' fps':'',
      media?audioName||tr('无音轨','No audio'):'');
  }
  function chooseLevel(level) {
    if(task)return;
    stopPreview();clearLocalLink();
    requestLevel=level;
    downloadState=providerFiles.get(level);
    state=downloadState?.stage==='saved'?'saved':downloadState?.error?'error':'offer';
    render();
  }
  function savedInfo(data) {
    return fmt(dims(data),'MP4',codec({codec:data.video}),data.audio?.toUpperCase()||tr('无音轨','No audio'),byteSize(data.size));
  }
  function renderProvider() {
    const list=$('qualities'),running=!!task||picking,status=downloadState;
    $('origin-state').textContent=reason(result.status);
    for(const [i,q] of levels.entries()){
      let row=list.children[i];
      if(!row){
        row=document.createElement('button');row.type='button';row.className='vr-pick';
        row.dataset.quality=q;
        const span=document.createElement('span');
        const strong=document.createElement('strong');strong.textContent=q+'p';
        span.append(strong,document.createElement('small'));
        row.append(span,document.createElement('em'));list.append(row);
        row.addEventListener('click',()=>chooseLevel(q));
      }
      const item=providerFiles.get(q),ok=item?.stage==='saved',current=q===requestLevel;
      row.disabled=running;
      row.setAttribute('aria-pressed',String(current));
      const note=row.querySelector('small'),badge=row.querySelector('em');
      note.textContent=ok?savedInfo(item):item?.actual?
        tr('本次返回 '+item.actual+'p，未保存','Received '+item.actual+'p. Not saved.'):
        'MP4';
      badge.dataset.tone=ok?'ok':item?.error?'warn':'';
      badge.textContent=current&&running?tr('下载中','Downloading'):ok?tr('已保存','Saved'):
        item?.actual?tr('画质不符','Mismatch'):item?.error?tr('未完成','Incomplete'):tr('待验证','Unverified');
    }
    const saved=status?.stage==='saved',q=requestLevel+'p',link=savedLink(status);
    $('quality').textContent=q;
    $('summary').textContent=saved?savedInfo(status):fmt('YouTube',q,'MP4');
    $('provider-notice').textContent=saved?
      tr('文件由 Yoink 提供。本机播放链接只在这台电脑上有效。','File provided by Yoink. The playback URL works only on this computer.'):
      tr('点击下载后，会将这条 YouTube 视频链接发给第三方服务 yoink.tools。无需登录。仅保存符合所选画质的文件，单个文件最大 1 GiB。',
         'Downloading sends the YouTube URL to yoink.tools, a third party. No sign-in. Only matching resolutions are saved, up to 1 GiB per file.');
    $('join-row').hidden=true;
    $('transfer').hidden=!task;
    $('download').hidden=!!task;
    $('download').disabled=running;
    $('download').textContent=saved?tr('试播本机文件 · ','Play local file · ')+q:
      tr('通过 Yoink 下载 ','Download via Yoink · ')+q;
    $('saved').hidden=!saved;
    $('file').value=saved?status.path:'';
    $('message').dataset.tone=saved?'ok':status?.error?'warn':'';
    $('message').textContent=saved?fmt(tr('已完整解码','Full decode passed'),status.duration+' s'):
      status?.actual?tr('请求 '+q+'，实际返回 '+status.actual+'p。已丢弃该文件，可改选其他画质。',
        'Requested '+q+', received '+status.actual+'p. File discarded. Try a different resolution.'):
      status?.error?reason(status.error):running?'':'';
    if(link){
      mountPlayer(status.local);
      $('local-url').value=$('open').href=link;
      $('local').hidden=false;
      $('expiry').textContent=tr('链接最长有效 15 分钟。过期后可重新解析，或直接打开已保存的 MP4。','The link lasts up to 15 minutes. Resolve again or open the saved MP4 after expiry.');
    }else clearLocalLink();
  }
  function renderCodecs(g) {
    const list=$('codecs'), choices=variants(g);
    $('codec-row').hidden=!choices.length || selected(g).kind==='audio';
    if(list.children.length!==choices.length)list.replaceChildren();
    for(const [i,t] of choices.entries()){
      let button=list.children[i];
      if(!button){
        button=document.createElement('button');
        button.type='button';
        button.append(document.createElement('strong'),document.createElement('span'));
        button.addEventListener('click',()=>{
          const group=selectedGroup;
          const track=variants(group)[i];
          if(!track || track===selected(group))return;
          preferredCodec=codec(track);
          choose(group,group.tracks.indexOf(track));
        });
        list.append(button);
      }
      button.disabled=!!task||picking;
      button.setAttribute('aria-pressed',String(t===selected(g)));
      button.querySelector('strong').textContent=codec(t);
      const size=t.report?.size || t.size;
      const audioSize=audio()?.report?.size || audio()?.size;
      button.querySelector('span').textContent=t.report&&!t.report.ok?tr('不可用','Unavailable'):
        size?byteSize(size+(audioSize||0)):t.bitrate?(t.bitrate/1e6).toFixed(2)+' Mbps':tr('大小未知','Size unknown');
    }
  }
  function renderGroups() {
    const list=$('qualities');
    for(const [i,g] of groups.entries()) {
      const t=selected(g);
      let row=list.children[i];
      if (!row) {
        row=document.createElement('button');
        row.type='button'; row.className='vr-pick';
        const span=document.createElement('span');
        span.append(document.createElement('strong'),document.createElement('small'));
        row.append(span,document.createElement('em'));
        row.addEventListener('click',()=>{choose(g);});
        list.append(row);
      }
      row.disabled=!!task||picking;
      row.dataset.quality=level(t);
      row.setAttribute('aria-pressed',String(selectedGroup===g));
      row.querySelector('strong').textContent=quality(t);
      row.querySelector('small').textContent=t.kind==='silent'?tr('视频轨','Video track'):
        t.kind==='audio'?codec(t):dims(t)||tr(...kinds[t.kind]);
      const badge=row.querySelector('em');
      badge.dataset.tone=t.report?.ok?'ok':t.report?'warn':'';
      badge.textContent=!canTest(t)?tr('仅链接','URL only'):!t.report?tr('检查中','Checking'):
        t.report.ok?tr('可读取','Readable'):t.report.http>=400?'HTTP '+t.report.http:tr('不可用','Unavailable');
    }
  }
  function render() {
    const t=current(), sound=audio(), busy=state==='loading', offline=!live, running=!!task||picking;
    const douyin=result?.platform==='douyin';
    const playback=douyin && !!t && result.platform_download_allowed===false;
    // An access restriction or a browser error can supersede an earlier
    // download setting. Keep the actual reason visible when no tracks remain.
    const platformOff=douyin && result.status==='download_disabled';
    const douyinEmpty=douyin && state==='empty' &&
      (platformOff?tr('平台下载已关闭','Platform download off'):
       result.status==='browser'?tr('无法检查播放器','Player check failed'):
       ['denied','restricted'].includes(result.status)?tr('播放受限','Playback restricted'):
       tr('未找到公开播放地址','No public playback URL found'));
    if(t && !running && !downloadState) {
      state = !t.report || (sound && !sound.report) ? 'checking' : ready() ? 'ready' : 'unavailable';
    }
    $('input').disabled=$('selftest').disabled=$('relaytest').disabled=$('submit').disabled=offline||running;
    $('clear').disabled=running;
    $('clear').hidden=!$('input').value;
    $('offline').hidden=!offline;
    $('submit').textContent=busy?tr('取消解析','Cancel'):ui('解析下载地址');
    for(const button of $('examples').querySelectorAll('button')) {
      button.textContent=ui(names[button.dataset.platform]);
      button.disabled=offline||running;
      button.classList.toggle('current',$('input').value===samples[button.dataset.platform]);
    }
    $('status').dataset.state=state;
    $('status').dataset.tone=['ready','saved'].includes(state)?'ok':busy||running||state==='checking'?'busy':
      ['failed','empty','error','unavailable'].includes(state)?'warn':'';
    $('status').textContent=playback && state==='ready'?tr('已核验播放源','Stream verified'):
      douyinEmpty || tr(...labels[state]);
    const provider=viaProvider();
    $('empty').hidden=!!t||provider;
    $('media').hidden=!t&&!provider;
    $('provider').hidden=$('provider-notice').hidden=!provider;
    $('playback-note').hidden=!playback;
    $('playback-note').textContent=playback?
      tr('平台下载已关闭。以下版本来自公开播放器，请仅保存已获授权的内容。',
         'Platform downloads are off. Only save public player versions you have permission to use.'):'';
    $('source-label').textContent=playback?tr('公开播放地址','Public playback URL'):ui('源站媒体地址');
    $('upstream').hidden=!!provider;
    $('resolution-label').hidden=!!provider || !t;
    $('codec-row').hidden=true;
    $('folder').disabled=running;
    $('folder-name').textContent=destination?.path||tr('首次保存时选择文件夹','Choose a folder on first save');
    $('folder-name').title=destination?.path||'';
    $('folder-name').dir=destination?'rtl':'auto';
    $('folder-action').textContent=picking?tr('选择中…','Choosing…'):destination?tr('更改','Change'):tr('选择','Choose');
    $('player-hint').textContent=provider?tr('下载完成后可在此播放','Ready to play once saved'):
      busy||state==='checking'?tr('正在准备预览…','Preparing preview…'):
      state==='unavailable'?tr('当前版本暂时无法预览','Preview unavailable for this format'):
      tr('解析成功后在此预览','Resolve a link to preview it here');
    if(!t&&!provider)$('summary').textContent='';
    player.tabIndex=t||savedLink(downloadState)||state==='local'?0:-1;
    if(state==='unavailable')$('details').open=true;
    $('result').hidden=!result;
    $('quality').textContent=t?quality(t):'';
    $('page-data').hidden=!result || result.platform==='sample';
    $('empty-title').textContent=busy?tr('正在读取公开媒体信息','Reading public media data'):
      douyinEmpty?(platformOff?tr('未找到公开播放地址','No public playback URL found'):douyinEmpty):
      result?.platform==='youtube'&&result.metadata_available?tr('YouTube 未提供直链','No direct URL from YouTube'):
      state==='local'?ui('本机试播自检'):state==='idle'?tr('粘贴链接查看可下载的清晰度','Paste a link to see available formats'):tr(...labels[state]);
    $('empty-note').textContent=platformOff && state==='empty'?
      tr('这条作品未开放抖音平台下载，公开播放器也没有返回可用线路。','Platform downloads are off and the public player returned no usable streams.'):
      errorCode ? reason(errorCode) : busy ?
      tr('正在展开短链并查找视频和音频轨道…','Following links and looking for video and audio tracks…'):
      state==='local'?tr('仅检查本机播放能力。','Local playback check only.'):
      tr('点击上方平台名称可填入示例。','Choose a platform above to fill in a sample.');
    const qr=$('mobile-code');
    qr.hidden=!result?.mobile_code;
    $('empty-icon').hidden=!qr.hidden;
    if(!qr.hidden){
      qr.src=result.mobile_code;
      $('empty-title').textContent=tr('扫码回到原平台','Scan to open the original post');
    }else qr.removeAttribute('src');
    if(!result)return;
    const name=result.platform==='sample'?'':ui(names[result.platform]);
    $('name').textContent=fmt(name,result.title||result.id,result.author);
    $('origin').href=$('page-url').value=result.page_url;
    if(provider)return renderProvider();
    if(!t)return;
    renderGroups();
    const g=selectedGroup;
    const report=t.report;
    const size=report?.size||t.size, audioSize=sound?.report?.size||sound?.size;
    const total=size && (!sound||audioSize) ? size+(audioSize||0):0;
    $('summary').textContent=fmt(formatDetails(t),sound ? tr('合并音频','With audio') :
      t.kind==='silent'?tr('仅保存画面','Video only'):tr(...kinds[t.kind]),byteSize(total));
    $('join-row').hidden=t.kind!=='silent'||!soundGroup();
    $('join').disabled=running;
    renderCodecs(g);
    $('direct-url').value=address(t);
    $('audio').hidden=!sound;
    $('audio-url').value=sound?address(sound):'';
    $('retry').disabled=running||!canTest(t)||!report;
    $('local-link').disabled=running||!report?.ok;
    const savedMP4=savedLink(downloadState);
    if(report?.ok && active())mountPlayer(savedMP4?downloadState.local:t.source);
    if(savedMP4){
      $('summary').textContent=savedInfo(downloadState);
      if(!$('local').hidden)$('local-url').value=$('open').href=savedMP4;
    }
    $('probe').textContent=report?.http ? fmt('HTTP '+report.http,report.type,
      report.hops?tr('已跟随 '+report.hops+' 次跳转',report.hops+' redirects'):'',
      report.ok?tr('已检查文件头','File header checked'):'',
      report.ok&&report.via_origin?tr('已携带原站来源，单独打开可能受限。','Checked with the original referrer. Direct access may fail.'):''):'';
    $('expiry').textContent=fmt(tr('本机可用，最长 15 分钟。','Local machine only, up to 15 minutes.'),
      savedMP4?tr('已保存的 MP4。','Saved MP4.'):t.kind==='silent'?tr('这条链接仅含画面。','Video track only.'):t.kind==='audio'?tr('这条链接仅含音频。','Audio track only.'):'');

    $('transfer').hidden=!task;
    $('download').hidden=!!task;
    $('download').disabled=!ready()||running;
    const action=playback?tr('保存播放文件','Save playback file'):
      sound?tr('合并下载','Merge & save'):tr('下载','Download');
    $('download').textContent=fmt(action+' '+quality(t),byteSize(total));
    const err=report?.error || sound?.report?.error;
    const status=downloadState;
    $('saved').hidden=status?.stage!=='saved';
    $('file').value=status?.path||'';
    $('message').dataset.tone=status?.stage==='saved'?'ok':err||status?.error?'warn':'';
    $('message').textContent=status?.stage==='saved'?
      fmt(tr('已保存','Saved'),dims(status),status.video,status.audio||tr('无音轨','No audio'),status.duration+' s',byteSize(status.size)):
      status?.error?reason(status.error):err?reason(err):!ready()?tr('正在检查所选版本…','Checking this source…'):
        '';
  }
  function stopPreview() {
    preview?.abort();preview=null;
    loadedKey=previewURL='';
    player.onloadedmetadata=player.onerror=player.ontimeupdate=null;
    if(player.hasAttribute('src')){player.pause();player.removeAttribute('src');player.load();}
    $('placeholder').hidden=false;$('preview-text').textContent='';
    $('stage').classList.remove('portrait');
  }
  function clearLocalLink() {
    $('local').hidden=true;$('local-url').value='';$('open').removeAttribute('href');
  }
  function clearResult() {
    job?.abort(); job=null; token='';stopPreview();clearLocalLink();
    state='idle'; result=null; groups=[]; selectedGroup=null; downloadState=null; errorCode='';requestLevel=1080;providerFiles.clear();
    $('qualities').replaceChildren();$('codecs').replaceChildren();
    $('folder-note').textContent='';$('details').open=false;$('page-data').open=false;
    preferredCodec='';destination=null;
    $('join').checked=true;
    for(const key of ['file','page-url','direct-url','audio-url'])$(key).value='';
    $('origin').removeAttribute('href');
    $('name').textContent=$('message').textContent='';
    render();
  }
  async function post(path,data,signal) {
    const res=await fetch(path,{method:'POST',cache:'no-store',signal,
      headers:{'Content-Type':'application/json','X-Workspace-Token':token},body:JSON.stringify(data)});
    if(!res.ok)throw Error((await res.json()).error||'service');
    return res;
  }
  async function checkGroup(g,owner,manual=false) {
    if(!canTest(selected(g))){selected(g).report={error:'manifest'};render();return;}
    const pass=++g.pass;
    const initial=selected(g), host=new URL(initial.url).hostname;
    const other=g.tracks.find(t=>new URL(t.url).hostname!==host && codec(t)===codec(initial));
    for(const track of manual||!other?[initial]:[initial,other]) {
      if(job!==owner||g.pass!==pass)return;
      g.index=g.tracks.indexOf(track);
      track.report=null;render();
      let report;
      try{report=await(await post('/api/video/probe',{source:track.source},owner.signal)).json();}
      catch(e){report={error:Object.hasOwn(issues,e.message)?e.message:'network'};}
      if(job!==owner||g.pass!==pass)return;
      track.report=report;
      if(report.ok||['denied','login','limited','expired'].includes(report.error))break;
    }
    render();
  }
  async function scan(owner) {
    const queue=[...new Set([selectedGroup,soundGroup(),...groups].filter(Boolean))];
    async function worker(){
      while(job===owner && queue.length){
        const group=queue.shift();
        if(!group.pass)await checkGroup(group,owner);
      }
    }
    await Promise.all([worker(),worker()]);
  }
  function choose(g,index) {
    if(task)return;
    if(index===undefined && g!==selectedGroup && preferredCodec) {
      const target=variants(g).find(t=>codec(t)===preferredCodec);
      if(target && target!==selected(g))index=g.tracks.indexOf(target);
    }
    stopPreview();clearLocalLink();downloadState=null;selectedGroup=g;
    if(index!==undefined){g.pass++;g.index=index;}
    if(!selected(g).report && (index!==undefined || !g.pass))checkGroup(g,job);
    render();
  }
  async function resolve(sample=false){
    if(!live||task||!active())return;
    const cancel=state==='loading'&&!sample;
    clearResult();
    if(cancel)return;
    const data=sample?{sample:'flower'}:{url:$('input').value.trim()};
    if(!sample && (!data.url||new TextEncoder().encode(JSON.stringify(data)).length>8192)){
      state='failed';errorCode='invalid';render();return;
    }
    const owner=job=new AbortController();
    const timeout=setTimeout(()=>owner.abort(),96000);
    state='loading';render();
    try{
      const auth=await(await fetch('/api/usage-refresh',{signal:owner.signal,cache:'no-store'})).json();
      if(job!==owner)return;
      token=auth.edit_token;
      if(!token)throw Error('service');
      const json=await(await post('/api/video/resolve',data,owner.signal)).json();
      if(job!==owner)return;
      result=json;destination=json.destination||null;groups=groupFormats(json.sources);
      if(viaProvider()){
        for(const item of json.provider.saved||[]){
          if(levels.includes(item.quality) && savedLink(item))providerFiles.set(item.quality,item);
        }
        chooseLevel(levels.find(q=>providerFiles.has(q))||1080);
        return;
      }
      if(!groups.length){state='empty';errorCode=result.status;render();return;}
      selectedGroup=groups.find(g=>level(selected(g))===1080&&codec(selected(g))==='H.264')||groups[0];
      state='checking';render();await scan(owner);

    }catch(e){
      if(job!==owner)return;
      state='failed';errorCode=owner.signal.aborted?'timeout':Object.hasOwn(issues,e.message)?e.message:'service';render();
    }finally{clearTimeout(timeout);}
  }
  function progress(event) {
    const step={starting:['准备下载','Preparing'],video:['下载视频','Saving video'],audio:['下载音频','Saving audio'],
      verify:['检查文件','Checking file'],merge:['合并音画','Merging tracks'],convert:['转码为 MP4','Converting to MP4'],
      provider:['正在打开 Yoink','Opening Yoink'],requesting:['等待 Yoink 处理','Waiting for Yoink'],
      receiving:['正在接收文件','Receiving file'],publishing:['保存文件','Saving file']};
    if(!step[event.stage])return;
    const bar=$('progress');
    if(event.percent)bar.value=event.percent;
    else if(event.total)bar.value=event.done/event.total*100;
    else bar.removeAttribute('value');
    $('progress-text').textContent=fmt(tr(...step[event.stage]),event.percent?event.percent+'%':'',event.elapsed?event.elapsed+' s':'',event.done?byteSize(event.done)+(event.total?' / '+byteSize(event.total):''):'');
  }
  async function pickFolder(){
    if(task||picking||!job)return false;
    const owner=job;
    picking=true;$('folder-note').textContent='';render();
    try{
      const reply=await(await post('/api/video/folder',{lang:window.CodexI18n.locale},owner.signal)).json();
      if(job!==owner||reply.cancelled)return false;
      if(!reply.destination?.id)throw Error('disk');
      if(destination?.path!==reply.destination.path){
        downloadState=null;providerFiles.clear();clearLocalLink();
        if(viaProvider()){stopPreview();clearLocalLink();state='offer';}
      }
      destination=reply.destination;
      return true;
    }catch(e){
      if(job===owner)$('folder-note').textContent=reason(e.message);
      return false;
    }finally{picking=false;render();}
  }
  async function save(){
    if(task||!active())return;
    const provider=viaProvider();
    if(!provider&&!ready())return;
    if(provider && savedLink(downloadState))return player.play().catch(showPlayerError);
    if(picking||(!destination && !await pickFolder())||!active())return;
    const data=provider?{provider:'yoink',offer:result.provider.offer,quality:requestLevel}:{source:current().source};
    data.folder_id=destination.id;
    if(!provider&&audio())data.audio=audio().source;
    clearLocalLink();
    if(provider)providerFiles.delete(requestLevel);
    const owner=task=new AbortController();
    state='saving';downloadState=null;progress({stage:'starting'});render();
    try{
      const res=await post('/api/video/download',data,owner.signal);
      const reader=res.body.getReader(),decoder=new TextDecoder();
      let pending='';
      for(;;){
        const {done,value}=await reader.read();
        if(done)break;
        pending+=decoder.decode(value,{stream:true});
        const lines=pending.split('\n');pending=lines.pop();
        for(const line of lines){
          if(!line)continue;
          const item=JSON.parse(line);
          if(item.stage==='saved'||item.stage==='error')downloadState=item;
          else progress(item);
        }
      }
      if(!downloadState || (provider && downloadState.stage==='saved' &&
          (!savedLink(downloadState)||downloadState.quality!==requestLevel ||
           Math.min(downloadState.width,downloadState.height)!==requestLevel))) {
        downloadState=null;throw Error('incomplete');
      }
    }catch(e){
      if(downloadState?.stage!=='saved')downloadState={stage:'error',error:owner.signal.aborted?'cancelled':
        Object.hasOwn(issues,e.message)?e.message:'save_failed'};
    }finally{
      if(downloadState?.error==='folder_changed')destination=null;
      if(provider)providerFiles.set(requestLevel,downloadState);
      task=null;state=downloadState?.stage==='saved'?'saved':'error';render();
    }
  }
  function updatePlayerNote(){
    if(player.error)return showPlayerError();
    if(savedLink(downloadState))$('preview-text').textContent=tr('正在预览本机文件','Previewing the saved file');
    else if(current()?.kind==='silent')$('preview-text').textContent=tr('预览仅含画面，下载时可合并声音。','Video-only preview. Merge audio when saving.');
  }
  function showPlayerError(){
    $('preview-text').textContent=codec(current()||{})==='H.265'?
      tr('当前浏览器无法播放此版本，可尝试 H.264。','This browser cannot play this file. Try H.264.'):reason('play_error');
  }
  async function mountPlayer(key){
    if(!active()||key===loadedKey)return;
    stopPreview();
    loadedKey=key;
    const owner=preview=new AbortController();
    const local=key==='selftest', saved=key.startsWith('/api/video/stream/');
    try{
      const url=local?'/api/video/playback-check.mp4':saved?key:
        (await(await post('/api/video/relay',{source:key},owner.signal)).json()).path;
      if(owner!==preview)return;
      if(!local&&!/^\/api\/video\/stream\/[\w-]{32}$/.test(url))throw Error();
      previewURL=url;
      $('placeholder').hidden=true;
      player.onerror=()=>{if(owner===preview)showPlayerError();};
      player.onloadedmetadata=()=>{
        if(owner!==preview)return;
        $('stage').classList.toggle('portrait',player.videoHeight>player.videoWidth);
        updatePlayerNote();
      };
      if(local)player.ontimeupdate=()=>{
        if(owner===preview&&player.currentTime>.35)$('preview-text').textContent=fmt(tr('自检通过','Local check passed'),player.videoWidth+'×'+player.videoHeight);
      };
      player.src=url;
      if(local||result?.platform==='sample')await player.play();
    }catch(e){
      if(owner===preview)showPlayerError();
    }
  }
  async function showLocalLink(){
    const track=current(),owner=job;
    if(!track?.report?.ok)return;
    try{
      const url=previewURL||(await(await post('/api/video/relay',{source:track.source},owner.signal)).json()).path;
      if(owner!==job||track!==current())return;
      if(!/^\/api\/video\/stream\/[\w-]{32}$/.test(url))throw Error();
      $('local-url').value=$('open').href=location.origin+url;
      $('local').hidden=false;
    }catch(e){if(owner===job&&track===current())$('preview-text').textContent=reason('service');}
  }
  for(const [id,url] of Object.entries(samples)){
    const button=document.createElement('button');
    button.type='button';button.dataset.platform=id;
    button.addEventListener('click',()=>{$('input').value=url;clearResult();$('input').focus();});
    $('examples').append(button);
  }
  $('form').addEventListener('submit',e=>{e.preventDefault();resolve();});
  $('input').addEventListener('input',clearResult);
  $('clear').addEventListener('click',()=>{$('input').value='';clearResult();$('input').focus();});
  $('folder').addEventListener('click',pickFolder);
  $('join').addEventListener('change',()=>{clearLocalLink();downloadState=null;render();});
  $('selftest').addEventListener('click',()=>{clearResult();state='local';render();mountPlayer('selftest');});
  $('relaytest').addEventListener('click',()=>resolve(true));
  $('local-link').addEventListener('click',showLocalLink);
  $('retry').addEventListener('click',()=>{
    stopPreview();clearLocalLink();downloadState=null;
    const sound=audio();
    checkGroup(selectedGroup,job,true);
    if(sound&&!sound.report?.ok)checkGroup(soundGroup(),job,true);
  });
  $('download').addEventListener('click',save);
  $('cancel').addEventListener('click',()=>task?.abort());
  for(const [button,field] of [['copy','direct-url'],['audio-copy','audio-url'],['file-copy','file'],
      ['local-copy','local-url'],['page-copy','page-url']]){
    $(button).addEventListener('click',async()=>{
      const input=$(field);
      if(copied){clearTimeout(copied.timer);copied.button.textContent=ui('复制');}
      try{await navigator.clipboard.writeText(input.value);$(button).textContent=tr('已复制','Copied');}
      catch(_){input.focus();input.select();$(button).textContent=tr('请手动复制','Copy manually');}
      copied={button:$(button),timer:setTimeout(()=>{$(button).textContent=ui('复制');},1600)};
    });
  }
  window.addEventListener('codex:locale-change',()=>{render();updatePlayerNote();});
  window.addEventListener('codex:workspace-view',()=>{
    if(!active()){stopPreview();if(state==='loading')clearResult();}
    else render();
  });
  window.addEventListener('pagehide',()=>{task?.abort();clearResult();});
  render();
})();
