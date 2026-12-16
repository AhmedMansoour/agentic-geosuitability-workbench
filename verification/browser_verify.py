import os, sys, json, time, socket, subprocess, pathlib, traceback, argparse
from playwright.sync_api import sync_playwright, expect
import httpx
from urllib.parse import urlsplit
root=pathlib.Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser();parser.add_argument('--base-url');parser.add_argument('--output-dir',type=pathlib.Path,default=root/'browser_artifacts');parser.add_argument('--chromium-path');args=parser.parse_args()
out=args.output_dir;out.mkdir(parents=True,exist_ok=True)
with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
url=args.base_url.rstrip('/') if args.base_url else f'http://127.0.0.1:{port}';records=[];errors=[];projects={}
if not url.startswith(('https://','http://127.0.0.1:','http://localhost:')):parser.error('Use a verified HTTPS or loopback URL')
with open(out/'server.log','w') as log:
 server=None if args.base_url else subprocess.Popen([sys.executable,'-m','uvicorn','backend.app:app','--host','127.0.0.1','--port',str(port)],cwd=root,stdout=log,stderr=log,env={**os.environ,'ALLOWED_HOSTS':'127.0.0.1,localhost'})
 try:
  for i in range(100):
   try:
    if httpx.get(url+'/api/health',timeout=.5,trust_env=False).status_code==200:break
   except Exception:time.sleep(.1)
  h=httpx.get(url+'/api/health',timeout=15,trust_env=False);h.raise_for_status()
  assert h.json().get('version')=='1.1.0rc8', "Unexpected Workbench version"
  assert h.json().get('gis_available') and h.json().get('raster_available'), "GIS capabilities unavailable"
  def mark(name,detail=None):records.append({'check':name,'passed':True,'detail':detail});print('PASS',name,flush=True)
  with sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=args.chromium_path,headless=True);
   def setup(page):
    page.set_default_timeout(12000)
    page.on('pageerror',lambda e: errors.append(str(e.stack or e)))
    page.on('dialog',lambda dialog:dialog.accept())
    # Local browser verification only: block external requests (including tile downloads).
    origin=urlsplit(url)
    def same_origin(request_url):
     target=urlsplit(request_url)
     return (target.scheme,target.netloc)==(origin.scheme,origin.netloc)
    page.route('**/*',lambda route:route.continue_() if same_origin(route.request.url) else route.abort())
    def remember_project(response):
     if same_origin(response.url) and urlsplit(response.url).path=='/api/projects' and response.request.method=='POST' and response.ok:
      data=response.json();projects[data['project_id']]=data['project_token']
    page.on('response',remember_project)
   def idle(page):expect(page.locator('#busyScreen')).to_be_hidden(timeout=40000)
   def shot(page,name):page.screenshot(path=str(out/name),full_page=True,animations='disabled')
   def click(page,id):page.locator('#'+id).click();idle(page)
   ctx=browser.new_context(viewport={'width':1500,'height':1000},accept_downloads=True)
   p=ctx.new_page();setup(p);p.goto(url);idle(p)
   expect(p.locator('#projectBadge')).not_to_have_text('PROJECT …');mark('Desktop initialization');shot(p,'01_home.png')
   click(p,'trySample');expect(p.locator('[data-bind-card]')).to_have_count(2);expect(p.locator('[data-bind-accept]:checked')).to_have_count(0);mark('Synthetic example with explicit unaccepted bindings');shot(p,'02_example_bindings.png')
   p.locator('[data-bind-accept="0"]').check();p.locator('[data-bind-accept="1"]').check();click(p,'validateBindings');expect(p.locator('#bindingSummary')).to_contain_text('Bindings ready');mark('Accept and validate both bindings')
   p.locator('#confirmWeights').check();expect(p.locator('#confirmWeights')).to_be_checked();p.locator('[data-step="workflow"]').click();click(p,'compileExecution');click(p,'runExecution');expect(p.locator('#liveMetrics')).to_contain_text('Selected sites');print(p.locator('#liveMetrics').inner_text(),flush=True);mark('Full general browser execution');shot(p,'03_example_results.png')
   p.locator('[data-view="map"]').click();shot(p,'04_example_map.png');p.locator('[data-view="workflow"]').click();expect(p.locator('[data-artifact]')).not_to_have_count(0)
   with p.expect_download() as dl:p.locator('[data-artifact]').first.click()
   assert dl.value.suggested_filename;mark('Authorized GIS artifact download',dl.value.suggested_filename)
   with p.expect_download() as dl:p.locator('#exportState').click()
   data=json.loads(pathlib.Path(dl.value.path()).read_text());assert data['weightingConfirmed'] and data['executionRun']['metrics']['selected_count']==3 and 'apiKey' not in json.dumps(data) and 'projectToken' not in json.dumps(data);mark('Decision export with no project token or API key')
   p.locator('[data-step="logic"]').click();p.locator('[data-widx="0"]').fill('0.8');p.locator('#weightTotal').click();expect(p.locator('#confirmWeights')).not_to_be_checked();p.locator('[data-step="decision"]').click();expect(p.locator('#liveMetrics')).not_to_contain_text('Selected sites');mark('Weight change revokes confirmation and stale live result')
   p.locator('[data-view="bindings"]').click();p.locator('[data-bind-value="1"]').fill('2');p.locator('[data-bind-value="1"]').press('Tab');expect(p.locator('[data-bind-accept="1"]')).not_to_be_checked();mark('Threshold change revokes binding acceptance')
   click(p,'loadMerced');expect(p.locator('#areaText')).to_contain_text('Merced');expect(p.locator('#plannerQuestion')).to_be_disabled();p.locator('[data-view="bindings"]').click();expect(p.locator('[data-bind-card]')).to_have_count(4);expect(p.locator('[data-bind-accept]:checked')).to_have_count(4);mark('Merced replaces general state and exposes locked reference bindings');p.locator('[data-view="map"]').click();shot(p,'05_merced_map.png')
   p.locator('[data-step="workflow"]').click();click(p,'runExecution');expect(p.locator('#liveMetrics')).to_contain_text('Live selected-set Jaccard');expect(p.locator('#metrics')).to_contain_text('Analysis cells');mark('Live Merced replay plus distinct reference metrics');shot(p,'06_merced_results.png')
   p.locator('[data-step="check"]').click();click(p,'runCritic');expect(p.locator('#checksPanel')).to_contain_text('CONSTRAINT_VIOLATION');expect(p.locator('#checksPanel')).not_to_contain_text('DATA_BINDING_MISSING');mark('Paper case diagnoses controlled role conflict, not missing bundled bindings');shot(p,'07_merced_trace.png')
   p.locator('[data-view="relations"]').click();expect(p.locator('#relationSvg .relationship-node')).to_have_count(59);mark('59-factor circular explorer');shot(p,'08_relationships.png')
   p.locator('#openAbout').click();click(p,'deleteSession');idle(p);mark('User-triggered session deletion and new workspace');ctx.close()
   # Independent narrow browser context; no hidden required controls.
   mobile=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,accept_downloads=True);p=mobile.new_page();setup(p);p.goto(url);idle(p);expect(p.locator('#plannerQuestion')).to_be_visible();mark('Mobile planner accessible');shot(p,'09_mobile_home.png')
   click(p,'trySample');expect(p.locator('#bindingBoard')).to_be_visible();p.locator('[data-bind-accept="0"]').check();p.locator('[data-bind-accept="1"]').check();p.locator('[data-panel="state"][aria-pressed]').click();expect(p.locator('#confirmWeights')).to_be_visible();p.locator('#confirmWeights').check();mark('Mobile bindings and decision controls reachable');shot(p,'10_mobile_state.png')
   p.locator('[data-step="workflow"]').click();click(p,'runExecution');expect(p.locator('#liveMetrics')).to_contain_text('Selected sites');mark('Mobile end-to-end execution');shot(p,'11_mobile_results.png');p.locator('#openAbout').click();click(p,'deleteSession');mobile.close();browser.close()
   assert not errors,errors
 except Exception as e:
  traceback.print_exc();records.append({'check':'browser failure','passed':False,'detail':str(e)});
  try:shot(p,'failure.png')
  except Exception:pass
 finally:
  # Never persist test tokens. Also clean the empty workspace created by the UI after deletion.
  for pid,token in projects.items():
   try:
    status=httpx.delete(url+'/api/projects/'+pid,headers={'X-Project-Token':token},timeout=15,trust_env=False).status_code
    if status not in (204,403):records.append({'check':'Test workspace cleanup','passed':False,'detail':str(status)})
   except Exception as exc:records.append({'check':'Test workspace cleanup','passed':False,'detail':type(exc).__name__})
  if server:server.terminate();server.wait(timeout=10)
 report={'scope':'Chromium browser on approved base URL; third-party requests blocked intentionally, no live provider claim','checks':records,'page_errors':errors,'passed':sum(x['passed'] for x in records),'total':len(records)}
 (out/'browser_report.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));sys.exit(0 if all(x['passed'] for x in records) and not errors else 1)
