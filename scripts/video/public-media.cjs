/* Read only the requested public post's own format metadata.
   Never attach to a user's profile or pass site cookies back to the app. */
'use strict';
const [platform, id] = process.argv.slice(2);
const pages = {
  douyin: ['https://open.douyin.com/player/video?vid='+id+'&autoplay=0','www.douyin.com','/aweme/v1/web/aweme/detail/'],
  tiktok: ['https://www.tiktok.com/player/v1/'+id+'?autoplay=0','www.tiktok.com','/player/api/v1/items'],
  youtube: ['https://www.youtube.com/watch?v='+id]
};
function douyin(item, expectedId) {
  if (!item || String(item.aweme_id??item.awemeId)!==expectedId) return {};
  const video=item.video||{}, control=item.video_control||item.videoControl||{}, status=item.status||{};
  if (status.is_private || status.isPrivate || status.is_delete || status.isDelete ||
      item.is_paid_video || item.isPaidVideo || control.allow_play===false || control.allowPlay===false ||
      video.is_drm || video.isDrm || video.drm || video.is_encrypted || video.isEncrypted) return {restricted:true};
  // The platform download action and public playback are separate. Only
  // forward the download field when the platform has not disabled it.
  const {width,height,play_addr_h264,play_addr_265}=video;
  const allow=control.allow_download??control.allowDownload;
  const media={width,height,bit_rate:video.bit_rate??video.bitRate,
    play_addr:video.play_addr??video.playAddr,play_addr_h264,play_addr_265};
  if (allow!==false) media.download_addr=video.download_addr??video.downloadAddr;
  return {aweme_id:expectedId,desc:item.desc,video_control:{allow_download:allow},video:media};
}
function youtube(data, expectedId) {
  const {status, reason}=data?.playabilityStatus||{};
  const {videoId, title}=data?.videoDetails||{};
  if (!status || (videoId && videoId!==expectedId)) return {};
  if (status!=='OK') return {playabilityStatus:{status,reason}};
  if (videoId!==expectedId) return {};
  // Retain only the watch page's plain format fields. Never return a player,
  // cookies, authentication data, cipher text or URLs for protected tracks.
  const src=data.streamingData||{}, streams={};
  for (const key of ['formats','adaptiveFormats']) {
    streams[key]=[];
    for (const t of (Array.isArray(src[key])?src[key]:[])) {
      if (!t || t.drmFamilies || t.drmTrackType || t.signatureCipher || t.cipher) {
        streams.restricted=true;
        continue;
      }
      if (typeof t.url!=='string' || t.audioTrack?.audioIsDefault===false) continue;
      const {url,mimeType,width,height,bitrate,contentLength,qualityLabel,fps}=t;
      streams[key].push({url,mimeType,width,height,bitrate,contentLength,qualityLabel,fps});
    }
  }
  if (src.serverAbrStreamingUrl) streams.restricted=true;
  if (src.hlsManifestUrl) streams.hlsManifestUrl=src.hlsManifestUrl;
  if (!streams.restricted && !streams.hlsManifestUrl && !streams.formats.length && !streams.adaptiveFormats.length) return {};
  return {playabilityStatus:{status},videoDetails:{videoId,title},streamingData:streams};
}
async function readYouTube(page, videoId) {
  const url='https://www.youtube.com/watch?v='+videoId;
  const pending=page.waitForResponse(r=>{
    const u=new URL(r.url());
    return u.origin==='https://www.youtube.com' && u.pathname==='/youtubei/v1/player' && r.status()===200;
  },{timeout:18000}).catch(()=>null);
  const main=await page.goto(url,{waitUntil:'domcontentloaded',timeout:22000});
  if (!main?.ok() || page.url()!==url) return {};
  const initial=youtube(await page.evaluate(()=>window.ytInitialPlayerResponse),videoId);
  if (initial.playabilityStatus) return initial;
  const response=await pending;
  if (!response || page.url()!==url) return {};
  return youtube(await response.json(),videoId);
}
async function inspect() {
  const valid=platform==='youtube'?/^[a-zA-Z0-9_-]{11}$/:/^[0-9]{5,25}$/;
  if (!Object.hasOwn(pages,platform) || !valid.test(id)) return {};
  const {chromium} = require('playwright-core');
  const [url,host,path] = pages[platform];
  const browser = await chromium.launch({channel:'chrome',headless:true,timeout:9000,args:['--mute-audio']});
  try {
    const context = await browser.newContext({viewport:{width:800,height:486},acceptDownloads:false,
      serviceWorkers:'block',permissions:[]});
    const page = await context.newPage();
    // Metadata only. Large media and third-party frames are unnecessary.
    await page.route('**/*',route => {
      const req=route.request(), dest=new URL(req.url());
      if (dest.protocol !== 'https:' || ['media','image','font'].includes(req.resourceType()) ||
          (platform==='youtube' && dest.hostname!=='www.youtube.com' && dest.hostname!=='s.ytimg.com') ||
          (req.isNavigationRequest() && dest.origin !== new URL(url).origin)) return route.abort();
      return route.continue();
    });
    if (platform==='youtube') return await readYouTube(page,id);
    const pending = page.waitForResponse(r=>{
      const u = new URL(r.url());
      return u.protocol==='https:' && u.host===host && u.pathname===path && r.status()===200;
    },{timeout:32500}).catch(()=>null);
    await page.goto(url,{waitUntil:'domcontentloaded',timeout:22000});
    const response=await pending;
    if (!response || new URL(page.url()).origin !== new URL(url).origin) return {};
    const data=await response.json();
    if (platform==='douyin') return douyin(data.aweme_detail,id);
    const item=data.items?.find(x=>String(x.id_str||x.id)===id);
    if (!item) return {};
    if (item.control_info?.allow_download===false) return {denied:true};
    return {id,desc:item.desc,video_info:item.video_info};
  } catch (_) {
    return {};
  } finally {await browser.close();}
}
module.exports={readYouTube,douyin};
if (require.main===module) inspect().then(result=>{
  const out=JSON.stringify(result);
  process.stdout.write(out.length<=1024*1024 ? out : '{}');
}).catch(()=>{process.stdout.write('{}');process.exitCode=1;});
