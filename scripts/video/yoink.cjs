/* Explicit guest download through the public Yoink UI in a disposable browser.
 * No account, saved browser profile or private service API is used.
 * Python runs this in a fresh private directory and validates the final MP4.
 */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const HOME = 'https://yoink.tools/';
const LIMIT = 1024 ** 3;

function publicPage(raw) {
  try {
    const u = new URL(raw);
    return u.protocol === 'https:' && !u.port && !u.username && !u.password &&
      ['yoink.tools','i.ytimg.com','img.youtube.com'].includes(u.hostname);
  } catch { return false; }
}

function eligibleDownload(raw, name) {
  // Without persistent service workers a completed download may be a
  // browser-local object URL. Only accept one created by the same origin.
  const local = /^blob:https:\/\/yoink\.tools\/[a-f0-9-]{36}$/i.test(raw);
  if (!local && (!publicPage(raw) || new URL(raw).origin !== new URL(HOME).origin)) return false;
  return typeof name === 'string' && name.length <= 512 && /^[^/\\\x00-\x1f]+\.mp4$/i.test(name);
}

async function request(page, id, quality, update) {
  if (!/^[\w-]{11}$/.test(id) || !['480','720','1080'].includes(quality)) throw Error('invalid');
  const button = name => page.getByRole('button',{name,exact:true});
  const dismiss = async () => {
    if (await button('dismiss').isVisible()) await button('dismiss').click();
  };
  await page.goto(HOME,{waitUntil:'domcontentloaded'});
  const settings = page.getByRole('link',{name:'Settings',exact:true});
  await settings.waitFor();
  await dismiss();
  await settings.click();
  await button(quality+'p').click();
  await button('mp4').click();
  await page.goto(HOME,{waitUntil:'domcontentloaded'});
  const input = page.getByPlaceholder('paste the link here...');
  await input.waitFor();
  await dismiss();
  const url = 'https://www.youtube.com/watch?v='+id;
  await input.fill(url);
  await button('video').click();
  if (await input.inputValue() !== url) throw Error('provider');
  update('requesting');
  const pending = page.waitForEvent('download',{timeout:900000}).catch(()=>null);
  await button('yoink').click();
  // Report the site's own progress and stop if the UI requests verification.
  const queue = page.getByRole('button',{name:/^queue\b/i});
  await queue.click({timeout:4000}).catch(()=>{});
  for (;;) {
    const download = await Promise.race([pending, new Promise(resolve=>setTimeout(()=>resolve(false),1500))]);
    if (download === null) throw Error('timeout');
    if (download) return download;
    const text = await page.locator('body').innerText({timeout:4500});
    if (/sign in to confirm|verify you are human|login required|captcha required/i.test(text)) throw Error('guest_check');
    if (/download failed|failed to download|video unavailable|could not download|format is not available|try again later/i.test(text)) throw Error('provider');
    const progress = text.match(/(\d{1,3})%\s*·/);
    if (progress) update('receiving',Number(progress[1]));
  }
}

async function run() {
  const [id,quality] = process.argv.slice(2);
  const {chromium} = require('playwright-core');
  const browser = await chromium.launch({channel:'chrome',headless:true,args:['--mute-audio'],timeout:15000,
    downloadsPath:path.join(process.cwd(),'browser')});
  const quit = () => browser.close().catch(()=>{});
  process.once('SIGTERM',quit);
  try {
    const context = await browser.newContext({viewport:{width:1340,height:920},permissions:[],
      serviceWorkers:'block',acceptDownloads:true});
    const page = await context.newPage();
    page.setDefaultTimeout(25000);
    context.on('page',p=>{if (p!==page) p.close().catch(()=>{});});
    page.on('dialog',d=>d.dismiss().catch(()=>{}));
    await context.route('**/*',route=>publicPage(route.request().url())?route.continue():route.abort());
    const update = (stage,percent=0) => fs.writeFileSync('status',stage+' '+percent,{mode:0o600});
    let tooLarge = false, receivedMedia = false;
    page.on('response',r=>{
      const headers = r.headers();
      if (new URL(r.url()).origin !== new URL(HOME).origin || !headers['content-type']?.startsWith('video/')) return;
      if (r.ok() && headers['content-type'].startsWith('video/mp4')) receivedMedia = true;
      if (Number(headers['content-length']) > LIMIT) { tooLarge=true;quit(); }
      else update('receiving');
    });
    try {
      const download = await request(page,id,quality,update);
      const blob = download.url().startsWith('blob:');
      if (!eligibleDownload(download.url(),download.suggestedFilename()) || (blob && !receivedMedia)) {
        await download.cancel();
        return {error:'unexpected_file',blob,receivedMedia,mp4:download.suggestedFilename().endsWith('.mp4')};
      }
      update('receiving');
      const file = await download.path();
      if (!file || fs.statSync(file).size>LIMIT) throw Error('oversize');
      // Use only a fixed private path. Never execute or publish the suggested name.
      fs.linkSync(file,'source');
      return {ok:true,name:download.suggestedFilename(),host:'yoink.tools',blob};
    } catch (e) {
      if (tooLarge) throw Error('oversize');
      throw e;
    }
  } finally {
    // A closed Chrome process can leave its driver waiting for a pipe held
    // by a background child. Never keep a completed transfer waiting for it.
    await Promise.race([quit(),new Promise(resolve=>setTimeout(resolve,8000).unref())]);
  }
}

module.exports = {publicPage,eligibleDownload,request};
if (require.main===module) run().catch(e=>{
  const safe = ['provider','guest_check','oversize','timeout','unexpected_file','invalid'];
  return {error:safe.includes(e.message)?e.message:e.name==='TimeoutError'?'timeout':
    e.code==='MODULE_NOT_FOUND'||e.message?.includes('browserType.launch')?'browser':'provider'};
}).then(result=>{
  // The browser is closed and the private file is linked. Playwright may
  // still have pending timer handles. Exit once the one JSON reply is flushed.
  process.stdout.write(JSON.stringify(result),()=>process.exit(0));
});
