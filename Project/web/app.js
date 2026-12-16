"use strict";
const $ = id => document.getElementById(id);
const canvas = $("viewer"), ctx = canvas.getContext("2d");
let photos = [], active = 0, view = "overlay", revision = 0, selectionRevision = 0, drag = null;
const states = new Map();
const localHost = location.hostname === "127.0.0.1" || location.hostname === "localhost";
const cameraEnabled = localHost && new URLSearchParams(location.search).get("camera") === "1";
$("cameraControls").hidden = !cameraEnabled;
let photoBusy = false, cameraBusy = false, previewRevision = 0;
let cameraStream = null, cameraSession = 0, cameraTimer, cameraStarting = false, cameraSaving = false;
let sdkActive = false, sdkQueue = Promise.resolve(), discoveryRevision = 0;
const sourceSelections = {browser:"", sdk:""};
function sdkTask(task) {
  const result = sdkQueue.then(task);
  sdkQueue = result.catch(()=>{});
  return result;
}
const cameraCanvas = document.createElement("canvas");
const current = () => states.get(active);
const photoById = id => photos.find(photo=>photo.id===id);
const activeIndex = () => photos.findIndex(photo=>photo.id===active);
function status(message, kind = "") { $("status").textContent = message; $("status").className = kind; }
async function api(path, body) {
  const response = await fetch(path, body ? {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)} : {});
  if(response.ok && response.headers.get("content-type")?.includes("application/zip")) {
    const blob=await response.blob();
    const link=document.createElement("a");link.href=URL.createObjectURL(blob);link.download="grain-analysis.zip";link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),60000);
    return {output:"Downloaded",download_url:null};
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Request failed");
  return data;
}
function payload() { return {id:active, ...current().params}; }
function library() {
  $("photos").replaceChildren();
  for (const photo of photos) {
    const button = document.createElement("button"); button.className = "photo" + (photo.id === active ? " selected" : "");
    const img = document.createElement("img"); img.src = `/api/image?id=${photo.id}`; img.alt = ""; img.loading = "lazy";
    const text = document.createElement("span"), name = document.createElement("span"), label = document.createElement("span");
    name.className = "name"; name.textContent = photo.name; label.className = "state";
    const state = states.get(photo.id); label.textContent = state?.saved ? "Saved" : state ? "Not saved / changed" : "Not analyzed";
    text.append(name,label); button.append(img,text); button.onclick = () => select(photo.id); $("photos").append(button);
  }
}
function syncDownload() {
  const link=$("downloadExport"), state=current();
  if(!link)return;
  const available=!!(state?.saved && !state.pending && !state.bestPending && state.downloadUrl);
  link.hidden=!available; link.setAttribute("aria-disabled",String(!available));
  if(available) {link.href=state.downloadUrl;link.setAttribute("download","");}
  else link.removeAttribute("href");
}
function syncControls() {
  const p = current().params;
  syncDownload();
  resultSummary();
  if($("scaleMmPerPx"))$("scaleMmPerPx").value=p.scale_mm_per_px ?? "";
  if($("scaleReference"))$("scaleReference").value=p.scale_reference ?? "";
  if($("calibrationStatus"))$("calibrationStatus").textContent=p.scale_mm_per_px
    ? "mm² · user scale, unverified. Not instrument calibrated."
    : "Pixel areas only (px²). No physical calibration supplied.";
  $("detectionMode").value = p.mode;
  $("threshold").value = $("thresholdNumber").value = p.threshold;
  $("minimum").value = p.min_area; $("blur").value = p.blur; $("invert").checked = p.invert;
  $("filename").textContent = active === -1 ? ((cameraStream||sdkActive)?"Live camera · count per frame":"No photo selected") : photoById(active)?.name ?? "No photo selected";
  $("position").textContent = active === -1 ? ((cameraStream||sdkActive)?"Live":"—") : `${activeIndex()+1} / ${photos.length}`;
  $("saveState").textContent = current().saved ? "Saved" : "Not saved / changed";
  $("autoBest").disabled=active===-1;
  $("autoBestStatus").textContent=current().bestMessage ?? "Auto chooses mode and threshold once for each new photo.";
  $("save").disabled=!current().result || !!current().pending || !!current().bestPending;
  $("roiLabel").textContent = p.roi ? `ROI: ${p.roi.join(", ")} (original pixels)` : "ROI: full image";
  const roi=p.roi ?? [0,0,current().result?.width ?? "",current().result?.height ?? ""];
  ["roiX","roiY","roiW","roiH"].forEach((id,i)=>{$(id).value=roi[i];$(id).removeAttribute("aria-invalid");});
  $("roiStatus").textContent="Enter a rectangle within the image.";
}
// Primary status is derived from the active result, never from diagnostic rejection totals.
function resultSummary() {
  const state=current(), data=state?.result;
  const pending=state?.pending || state?.bestPending;
  const overlaps=data?.remaining_uncertain_groups ?? (data?.review_regions ?? []).filter(r=>r.reason?.startsWith("uncertain")).length;
  $("resultTitle").textContent=pending?"Analyzing…":!data?"Choose a photo":overlaps?"Partial count":"Automatic count";
  $("reviewWarning").textContent=pending?"Separating and counting grains…":!data?"Import a photograph to count its grains.":overlaps?"Some overlapping grains are still unclear. This count may be incomplete.":"Grains were counted automatically. Check the highlighted result before saving.";
  $("resultTitle").parentElement.classList.toggle("partial",!pending && overlaps>0);
  $("count").textContent=pending?"—":data?data.particles.length:"—";
  $("overlapCount").textContent=pending?"—":data?overlaps:"—";
  const scaled=!!data?.calibration;
  const mean=data?.particles.length?data.particles.reduce((sum,p)=>sum+(scaled?p.area_mm2:p.area_px2),0)/data.particles.length:NaN;
  $("sizeSummary").textContent=!pending && Number.isFinite(mean)?`${mean.toLocaleString(undefined,{maximumSignificantDigits:4})} ${scaled?"mm²":"px²"}`:"—";
  $("addScale").textContent=scaled?"Scale details":"Add a scale";
  $("sizeChart").hidden=!!pending || !data;
}
$("addScale").onclick=()=>{ $("calibration").open=true; $("scaleMmPerPx").focus(); };
$("technicalTools").addEventListener("toggle",()=>{
  const open=$("technicalTools").open;
  document.body.classList.toggle("technical-mode",open);
  if(!open && !["overlay","original"].includes(view))document.querySelector('[data-view="overlay"]').click();
});
function invalidate() {
  current().bestPending=false;
  current().bestMessage="Manual settings · Auto choose mode & threshold is available.";
  revision++; current().editRevision=(current().editRevision ?? 0)+1; current().saved = false; current().downloadUrl=null; current().pending = true;
  $("save").disabled = true;
  syncControls(); library();
  status("Analyzing updated settings…", "busy");
}
function changed() {
  invalidate();
  if(active !== -1) analyze();
  else if(cameraStream || sdkActive) { clearTimeout(cameraTimer); cameraFrame(cameraSession); }
}
async function select(id) {
  if(!photoById(id)) return;
  if(cameraStream || sdkActive || cameraStarting) stopCamera(false);
  if(current()?.bestPending){current().bestPending=false;current().bestMessage="Auto selection cancelled on navigation. Using existing settings; retry Auto to choose both.";current().autoRevision=(current().autoRevision ?? 0)+1;}
  revision++; selectionRevision++; active = id;
  status("Loading photo…", "busy");
  const firstSelection = !states.has(id);
  if (firstSelection) states.set(id,{params:{mode:"robust",threshold:127,min_area:photoById(id).min_area ?? 30,blur:5,invert:false,roi:null},saved:false,result:null});
  syncControls(); library(); ctx.clearRect(0,0,canvas.width,canvas.height);
  const state = current();
  if (state.result && !state.pending) { render(state.result); status("Restored this photo’s session settings and analysis."); return; }
  if(firstSelection) await autoBest();
  else await analyze();
}
async function analyze() {
  if(active === -1 || photoBusy || current()?.bestPending) return;
  photoBusy = true;
  const token = ++revision, id = active;
  current().pending=true;syncDownload();resultSummary();
  $("save").disabled = true; status("Processing original-resolution image…", "busy");
  try {
    const data = await api("/api/analyze",payload());
    if (token !== revision || id !== active) return;
    current().result = data; current().pending = false; render(data); status("Result ready. Check the highlighted grains before saving.");
  } catch(error) { if (token === revision) {current().pending=true;$("save").disabled=true;syncDownload();status(error.message,"error");} }
  finally {
    photoBusy = false;
    if(token !== revision && active !== -1) analyze();
  }
}
function imageDraw() {
  const data = current()?.result; if (!data) return;
  canvas.dataset.ready = "false";
  const id = active, token = revision, previewToken = ++previewRevision, image = new Image();
  $("viewExplanation").textContent = view === "binary"
    ? "Raw binary: threshold foreground before area, shape and boundary filters. Outside the ROI is black."
    : view === "review_overlay"
      ? "Review only: yellow unresolved / uncertain regions; red rejected regions. Accepted outlines are hidden. Not all touching grains can be separated."
      : view === "mask_numbered" ? "Accepted mask: only objects included in the accepted count."
      : view === "original" ? "Original photograph. Drag to select an ROI in original-image coordinates."
      : "Detections: green accepted, yellow unresolved / uncertain, red rejected. Candidates are not verified grains.";
  image.onload = () => {
    if (id !== active || token !== revision || previewToken !== previewRevision) return;
    canvas.width = image.width; canvas.height = image.height; ctx.drawImage(image,0,0);
    canvas.dataset.ready = "true";
    if (view === "original" && current().params.roi) {
      const [x,y,w,h] = current().params.roi, sx=canvas.width/data.width, sy=canvas.height/data.height;
      ctx.strokeStyle="#42e2b1"; ctx.lineWidth=2; ctx.strokeRect(x*sx,y*sy,w*sx,h*sy);
    }
  };
  const source = view === "original" ? (active === -1 ? data.original : `/api/image?id=${active}`) : view === "overlay" ? (data.images?.result_overlay ?? data.images?.overlay) : data.images?.[view];
  if(typeof source!=="string" || !source) {ctx.clearRect(0,0,canvas.width,canvas.height);return;}
  image.onerror=()=>{if(id===active && token===revision && previewToken===previewRevision)status("Image preview unavailable. Choose another view or retry analysis.","error");};
  image.src=source;
}
function histogram(data) {
  const svg = $("histogram"); svg.replaceChildren();
  const add = (tag, attrs, text) => { const el=document.createElementNS("http://www.w3.org/2000/svg",tag); Object.entries(attrs).forEach(([k,v])=>el.setAttribute(k,v)); if(text!==undefined)el.textContent=text; svg.append(el); };
  const {counts,edges} = data.histogram;
  const scale=data.calibration?.mm_per_px;
  const unit=scale?"mm² · supplied scale":"px²";
  $("histogramUnit").textContent=`Grain area (${unit}) →`;
  svg.setAttribute("aria-label",`Size distribution: grain area (${unit}) and grain count`);
  if (!counts.length) { add("text",{x:200,y:100,fill:"#839087"},"No accepted particles"); return; }
  const step=Math.max(1,Math.ceil(Math.max(...counts)/4)), max=4*step, left=64, width=516, top=15, height=165;
  for(let tick=0;tick<=4;tick++) { const y=top+height-tick*height/4;
    add("line",{x1:left,y1:y,x2:580,y2:y,stroke:"#e8eeea"});
    add("text",{x:54,y:y+5,"text-anchor":"end",fill:"#53645a","font-size":18},(tick*step).toLocaleString()); }
  counts.forEach((n,i)=>add("rect",{x:left+i*width/counts.length+2,y:top+height-n/max*height,width:width/counts.length-4,height:n/max*height,rx:3,fill:"#18876d"}));
  [...new Set([0,Math.floor((edges.length-1)/2),edges.length-1])].forEach(i=>add("text",{x:left+i/(edges.length-1)*width,y:205,"text-anchor":i===0?"start":i===edges.length-1?"end":"middle",fill:"#53645a","font-size":18},(scale?edges[i]*scale**2:edges[i]).toLocaleString(undefined,{maximumSignificantDigits:3})));
}
function render(data) {
  $("count").textContent=data.particles.length; $("border").textContent=data.border_excluded;
  $("reviewCount").textContent=data.review_count ?? 0;
  const regions=data.review_regions ?? [];
  const rejected=regions.filter(region=>region.reason?.startsWith("rejected")).length;
  $("uncertainCount").textContent=regions.length-rejected;
  $("rejectedCount").textContent=rejected;
  $("reviewEmpty").hidden=regions.length>0;
  $("reviewRegions").replaceChildren();
  $("reviewLimit").textContent=regions.length>200 ? `Showing first 200 of ${regions.length} review regions. Counts include all regions.` : `${regions.length} review regions.`;
  regions.slice(0,200).forEach((region,index)=>{
    const row=document.createElement("tr");
    const disposition=region.reason?.startsWith("rejected")?"Red · ":"Yellow · ";
    [index+1,disposition+(region.reason ?? "uncertain").replaceAll("_"," "),
      [region.x,region.y,region.width,region.height].join(", ")].forEach(value=>{
        const cell=document.createElement("td");cell.textContent=value;row.append(cell);
      });
    $("reviewRegions").append(row);
  });
  $("overlayLegend").hidden=false;
  const diagnostics=data.foreground_diagnostics ?? {};
  $("foregroundDiagnostics").textContent=Object.entries(diagnostics)
    .filter(([,value])=>typeof value === "number" && Number.isFinite(value))
    .map(([key,value])=>`${key.replaceAll("_"," ")}: ${value.toLocaleString(undefined,{maximumFractionDigits:4})}`).join(" · ");
  $("background").textContent=data.background_excluded;
  const scaled=!!current().params.scale_mm_per_px && data.particles.every(p=>Number.isFinite(p.area_mm2));
  if($("measurementUnit"))$("measurementUnit").textContent=scaled?"Area (mm² · user scale, unverified)":"Area (px²)";
  if($("meanUnit"))$("meanUnit").textContent=scaled?"mm² · user scale, unverified":"px²";
  else if($("mean").previousElementSibling)$("mean").previousElementSibling.textContent=scaled?"Mean area · mm² · user scale, unverified":"Mean area · px²";
  if($("measurementSummary"))$("measurementSummary").textContent=scaled?"Supplied scale · unverified":"Area in square pixels";
  const mean=data.particles.reduce((sum,p)=>sum+(scaled?p.area_mm2:p.area_px2),0)/data.particles.length;
  $("mean").textContent=Number.isFinite(mean)?mean.toLocaleString(undefined,{maximumFractionDigits:1}):"—";
  $("results").replaceChildren();
  for(const p of data.particles) { const row=document.createElement("tr");
    [p.id,scaled?p.area_mm2:p.area_px2,p.cx_px,p.cy_px].forEach(v=>{const td=document.createElement("td");td.textContent=v.toLocaleString(undefined,{maximumFractionDigits:1});row.append(td);}); $("results").append(row); }
  $("rowCount").textContent=`${data.particles.length} objects`; $("save").disabled=!!current().pending || !!current().bestPending;
  $("imageHint").textContent=`${data.width} × ${data.height} px · Drag to select ROI`;
  syncControls(); histogram(data); imageDraw();
}
async function save() {
  if(active === -1) { await saveCamera(); return; }
  if (!current()?.result || current().bestPending || $("save").disabled) return;
  const id=active, snapshot=JSON.stringify(current().params), token=revision;
  $("save").disabled=true; status("Saving per-photo measurements and images…","busy");
  try { const response=await api("/api/save",payload());
    if(token===revision && JSON.stringify(states.get(id).params)===snapshot) {
      states.get(id).saved=true;states.get(id).downloadUrl=response.download_url ?? null;
    }
    if(id===active && token===revision) {syncControls();status(`Saved to ${response.output}`);} library();
  } catch(error) {status(error.message,"error");}
  finally { if(id===active && token===revision)$("save").disabled=!current().result||!!current().pending; }
}
$("threshold").oninput = event => {current().params.threshold=Number(event.target.value); changed();};
$("thresholdNumber").oninput = event => {const n=Number(event.target.value); if(event.target.value!==""&&Number.isInteger(n)&&n>=0&&n<=255){current().params.threshold=n;changed();}};
$("thresholdNumber").onchange = event => {const n=Number(event.target.value);if(event.target.value!==""&&Number.isInteger(n)&&n>=0&&n<=255&&n!==current().params.threshold){current().params.threshold=n;changed();}else syncControls();};
$("minimum").oninput=event=>{const n=Number(event.target.value);if(event.target.value!==""&&Number.isFinite(n)&&n>=0&&n!==current().params.min_area){current().params.min_area=n;changed();}};
$("minimum").onchange=()=>syncControls();
$("blur").onchange=event=>{current().params.blur=Number(event.target.value);changed();};
$("detectionMode").onchange=event=>{
  const state=current(), p=state.params;
  state.thresholds ??= {classic:active===-1?127:photoById(active)?.threshold ?? 127,robust:127};
  state.thresholds[p.mode]=p.threshold;
  p.mode=event.target.value;
  p.threshold=state.thresholds[p.mode];
  changed();
};
$("invert").onchange=event=>{current().params.invert=event.target.checked;changed();};
$("reset").onclick=()=>{current().params.roi=null;changed();};
$("roiApply").onclick=()=>{
  const data=current()?.result, fields=["roiX","roiY","roiW","roiH"].map(id=>$(id));
  if(!data)return;
  const values=fields.map(field=>field.value===""?NaN:Number(field.value)), [x,y,w,h]=values;
  const valid=values.map((v,i)=>Number.isInteger(v) && (i<2?v>=0:v>0));
  if(valid.every(Boolean)){if(x+w>data.width)valid[2]=false;if(y+h>data.height)valid[3]=false;}
  fields.forEach((field,i)=>field.setAttribute("aria-invalid",String(!valid[i])));
  if(valid.some(v=>!v)){$("roiStatus").textContent=`Enter whole numbers within ${data.width} × ${data.height} pixels.`;fields[valid.indexOf(false)].focus();return;}
  $("roiStatus").textContent="Region applied.";current().params.roi=values;changed();
};
$("save").onclick=save;
$("previous").onclick=()=>{if(photos.length)select(photos[(activeIndex()-1+photos.length)%photos.length].id);};
$("next").onclick=()=>{if(photos.length)select(photos[(activeIndex()+1)%photos.length].id);};
async function autoBest() {
  const id=active, state=current(), selection=selectionRevision;
  if(!state || id===-1)return;
  const edit=state.editRevision ?? 0;
  const token=state.autoRevision=(state.autoRevision ?? 0)+1;
  const relevant=()=>id===active && current()===state && selection===selectionRevision &&
    edit===(state.editRevision ?? 0) && token===state.autoRevision;
  revision++; state.bestPending=true; state.pending=true; state.saved=false; state.downloadUrl=null;
  state.bestMessage="Auto choosing mode & threshold…";
  syncControls(); library(); status(state.bestMessage,"busy");
  try {
    const {roi,min_area,blur,invert}=state.params;
    const result=await api("/api/recommend",{id,roi,min_area,blur,invert});
    if(!relevant())return;
    if(!["classic","robust"].includes(result.mode) || !Number.isInteger(result.threshold) || result.threshold<0 || result.threshold>255)
      throw new Error("Invalid recommendation");
    state.thresholds ??= {classic:photoById(id)?.threshold ?? 127,robust:127};
    state.thresholds[state.params.mode]=state.params.threshold;
    state.params.mode=result.mode;state.params.threshold=result.threshold;
    state.thresholds[result.mode]=result.threshold;
    state.bestMessage=`Auto selected ${result.mode==="classic"?"Standard":"Robust"} · threshold ${result.threshold} · ${result.auto_selection?.reason ?? "Inspect the mask before accepting."}`;
  } catch(error) {
    if(!relevant())return;
    state.params.threshold=127;
    state.bestMessage=`Auto unavailable: ${error.message}. Using ${state.params.mode==="classic"?"Standard":"Robust"} · threshold 127. Adjust manually or retry.`;
  } finally {
    if(relevant()) {state.bestPending=false;syncControls();await analyze();}
  }
}
$("autoBest").onclick=autoBest;
async function autoThreshold() {
  const id=active, state=current(), selection=selectionRevision;
  if(!state || (id===-1&&!state.result))return;
  if(state.bestPending){state.bestPending=false;state.bestMessage="Mode-specific Auto threshold selected manually.";}
  const edit=state.editRevision ?? 0, mode=state.params.mode;
  const token=state.autoRevision=(state.autoRevision ?? 0)+1;
  const relevant=()=>id===active && current()===state && selection===selectionRevision &&
    edit===(state.editRevision ?? 0) && mode===state.params.mode && token===state.autoRevision;
  state.autoPending=true;
  status("Finding starting threshold…","busy");
  try {
    const body=id===-1?{...state.params,frame:state.result.original}:payload();
    const result=await api(id===-1?"/api/camera/auto":"/api/auto",body);
    if(relevant() && Number.isInteger(result.threshold) && result.threshold>=0 && result.threshold<=255){
      state.params.threshold=result.threshold;changed();
    }
  }catch(error){if(relevant())status(`Auto unavailable: ${error.message}. Adjust threshold manually or retry Auto.`,"error");}
  finally {if(token===state.autoRevision)state.autoPending=false;}
}
$("auto").onclick=autoThreshold;
document.querySelectorAll("[data-view]").forEach(button=>button.onclick=()=>{view=button.dataset.view;document.querySelectorAll("[data-view]").forEach(b=>{b.classList.toggle("active",b===button);b.setAttribute("aria-pressed",String(b===button));});imageDraw();});
function coordinate(event) {const r=canvas.getBoundingClientRect(), d=current().result;return [Math.max(0,Math.min(d.width,Math.round((event.clientX-r.left)/r.width*d.width))),Math.max(0,Math.min(d.height,Math.round((event.clientY-r.top)/r.height*d.height)))];}
canvas.onpointerdown=event=>{if(!document.body.classList.contains("technical-mode")||!current()?.result||canvas.dataset.ready!=="true")return;drag={start:coordinate(event),id:active};canvas.setPointerCapture(event.pointerId);event.preventDefault();};
canvas.onpointermove=event=>{if(!drag||!current()?.result||drag.id!==active)return;const end=coordinate(event),d=current().result;
  if(!drag.background)drag.background=ctx.getImageData(0,0,canvas.width,canvas.height);
  ctx.putImageData(drag.background,0,0);const sx=canvas.width/d.width,sy=canvas.height/d.height;
  ctx.strokeStyle="#42e2b1";ctx.lineWidth=3;ctx.strokeRect(drag.start[0]*sx,drag.start[1]*sy,(end[0]-drag.start[0])*sx,(end[1]-drag.start[1])*sy);};
canvas.onpointerup=event=>{if(!drag||!current()?.result||drag.id!==active){drag=null;return;}const end=coordinate(event),start=drag.start;drag=null;const x=Math.min(start[0],end[0]),y=Math.min(start[1],end[1]),w=Math.abs(end[0]-start[0]),h=Math.abs(end[1]-start[1]);if(w>2&&h>2){current().params.roi=[x,y,w,h];changed();}};
canvas.onpointercancel=()=>{drag=null;};
document.addEventListener("keydown",event=>{if(!current()||document.querySelector("dialog[open]")||event.target.isContentEditable||/INPUT|SELECT|TEXTAREA/.test(event.target.tagName)||event.ctrlKey||event.metaKey||event.altKey)return;
  if(document.body.classList.contains("technical-mode") && ["+","=","-"].includes(event.key)){event.preventDefault();current().params.threshold=Math.max(0,Math.min(255,current().params.threshold+(event.key==="-"?-5:5)));changed();}
  else if(event.key==="ArrowRight"){event.preventDefault();$("next").click();}else if(event.key==="ArrowLeft"){event.preventDefault();$("previous").click();}else if(event.key.toLowerCase()==="s"){event.preventDefault();save();}});
async function refreshCameras() {
  if(!cameraEnabled)return [];
  const method=$("cameraMethod").value, discovery=++discoveryRevision;
  if(method==="sdk") {
    const selected=$("cameraDevice").value;
    $("cameraDevicesInfo").textContent="Detecting ToupCam SDK USB cameras…";
    try {
      const data=await api("/api/sdk/devices");
      if(discovery!==discoveryRevision || $("cameraMethod").value!==method)return [];
      $("cameraDevice").replaceChildren(new Option("Select a ToupCam SDK camera",""));
      data.devices.forEach(device=>$("cameraDevice").add(new Option(device.name,device.id)));
      if(selected&&!data.devices.some(device=>device.id===selected))$("cameraDevice").add(new Option("Selected SDK camera disconnected · reconnect or choose another",selected));
      $("cameraDevice").value=selected;
      $("cameraDevicesInfo").textContent=data.devices.length
        ? `${data.devices.length} SDK USB camera(s) · ${data.version}. Select a camera, then Start.`
        : `No ToupCam SDK USB cameras found. SDK loaded · ${data.version}. Connect USB, check permissions and detect again. No webcam fallback.`;
      return data.devices;
    } catch(error) {
      if(discovery===discoveryRevision) {
        $("cameraDevice").replaceChildren(new Option("SDK unavailable · detect again",""));
        $("cameraDevicesInfo").textContent=`ToupCam SDK unavailable: ${error.message}. Check SDK installation and USB permissions; no webcam fallback.`;
      }
      return [];
    }
  }
  if(!navigator.mediaDevices?.enumerateDevices){
    $("cameraDevicesInfo").textContent="Camera discovery requires a supported browser on localhost.";
    return [];
  }
  const devices=(await navigator.mediaDevices.enumerateDevices()).filter(device=>device.kind==="videoinput");
  if(discovery!==discoveryRevision || $("cameraMethod").value!==method)return [];
  const selected=$("cameraDevice").value;
  $("cameraDevice").replaceChildren(new Option("Auto · ToupCam / UCMOS only",""));
  devices.filter(device=>device.deviceId).forEach((device,index)=>$("cameraDevice").add(new Option(device.label||`Camera ${index+1} · name available after permission`,device.deviceId)));
  if(selected&&!devices.some(device=>device.deviceId===selected)){
    $("cameraDevice").add(new Option("Selected camera disconnected · reconnect or choose another",selected));
  }
  $("cameraDevice").value=selected;
  $("cameraDevicesInfo").textContent=devices.length
    ? `${devices.length} browser camera(s). Auto opens only ToupCam / UCMOS, never the laptop webcam. If names are hidden, explicitly select the camera before Start.`
    : "No browser cameras found. Connect USB and detect again. SDK-only ToupCam models will not appear here.";
  return devices;
}
function stopCamera(restore = true) {
  cameraSession++; cameraStarting=false; clearTimeout(cameraTimer); revision++; drag=null;
  if(sdkActive) {
    sdkActive=false;
    sdkTask(()=>api("/api/sdk/stop",{})).catch(error=>status(`SDK stop failed: ${error.message}`,"error"));
  }
  if(cameraStream)cameraStream.getTracks().forEach(track=>track.stop());
  cameraStream=null; $("cameraVideo").srcObject=null;
  $("cameraStart").disabled=false; $("cameraStop").disabled=true;
  $("cameraMethod").disabled=$("cameraDevice").disabled=$("cameraRefresh").disabled=false;
  $("cameraInfo").textContent="Camera stopped. No frames are being captured.";
  if(restore){if(photos.length)select(photos[0].id);else{$("save").disabled=true;status("Camera stopped. Start camera to resume.");}}
}
async function cameraFrame(session) {
  if(session!==cameraSession||(!cameraStream&&!sdkActive)||active!==-1||cameraBusy)return;
  cameraBusy=true;
  if(!drag&&!cameraSaving){
    const video=$("cameraVideo"), token=revision;
    try {
      const params=structuredClone(current().params), start=performance.now();
      let frame;
      if(sdkActive) {
        frame=(await api("/api/sdk/frame")).frame;
        if(session!==cameraSession)throw new Error("Capture session cancelled");
      } else {
        if(!video.videoWidth)throw new Error("Camera has no video frames");
        const scale=Math.min(1,960/Math.max(video.videoWidth,video.videoHeight));
        cameraCanvas.width=Math.round(video.videoWidth*scale);cameraCanvas.height=Math.round(video.videoHeight*scale);
        cameraCanvas.getContext("2d").drawImage(video,0,0,cameraCanvas.width,cameraCanvas.height);
        frame=cameraCanvas.toDataURL("image/jpeg",0.85);
      }
      const data=await api("/api/camera/analyze",{...params,frame});
      if(session===cameraSession&&active===-1&&token===revision&&!drag&&!cameraSaving){
        data.original=frame;data.params=params;current().result=data;current().saved=false;current().pending=false;render(data);
        $("cameraInfo").textContent=`Live · ${data.width} × ${data.height} px · analysis ${Math.round(performance.now()-start)} ms · not a cumulative count`;
        status("Live detection · touching grains may merge; count can fluctuate.");
      }
    }catch(error){if(session===cameraSession){stopCamera(false);$("save").disabled=true;status(`Camera stopped: ${error.message}`,"error");}}
    finally { cameraBusy=false; }
  }
  cameraBusy=false;
  if((cameraStream||sdkActive)&&active===-1)cameraTimer=setTimeout(()=>cameraFrame(cameraSession),current().pending?0:200);
}
async function startCamera() {
  if(!cameraEnabled)return;
  if(cameraStream||sdkActive||cameraStarting)return;
  cameraStarting=true;const session=++cameraSession;
  const method=$("cameraMethod").value;
  $("cameraStart").disabled=true;$("cameraStop").disabled=false;
  $("cameraMethod").disabled=$("cameraDevice").disabled=$("cameraRefresh").disabled=true;
  status(method==="sdk"?"Starting ToupCam SDK USB camera…":"Requesting camera permission…","busy");
  try {
    if(method==="sdk") {
      const id=$("cameraDevice").value;
      if(!id)throw new Error("Select a detected ToupCam SDK USB camera first. Check SDK installation and USB connection");
      await sdkTask(async()=>{
        if(session!==cameraSession)return;
        try {
          await api("/api/sdk/start",{id});
        } catch(error) {
          // A failed or cancelled open can still have allocated an SDK handle.
          await api("/api/sdk/stop",{});
          throw error;
        }
        if(session!==cameraSession){await api("/api/sdk/stop",{});return;}
        sdkActive=true;
      });
      if(session!==cameraSession)return;
    } else {
    if(!navigator.mediaDevices?.getUserMedia)throw new Error("Camera access requires a supported browser on localhost");
    const devices=await refreshCameras();
    if(session!==cameraSession)return;
    const selected=$("cameraDevice").value;
    if(session!==cameraSession)return;
    const preferred=devices.find(device=>device.deviceId&&/toup|ucmos/i.test(device.label));
    const deviceId=selected||preferred?.deviceId;
    if(!deviceId)throw new Error("ToupCam / UCMOS is not available to the browser. Auto will not open the laptop webcam. If labels are hidden, select the camera explicitly");
    const videoConstraints={width:{ideal:960},height:{ideal:720}};
    videoConstraints.deviceId={exact:deviceId};
    const stream=await navigator.mediaDevices.getUserMedia({audio:false,video:videoConstraints});
    if(session!==cameraSession){stream.getTracks().forEach(track=>track.stop());return;}
    cameraStream=stream;const video=$("cameraVideo");video.srcObject=stream;await video.play();
    if(session!==cameraSession)return;
    }
    if(current()?.bestPending){current().bestPending=false;current().bestMessage="Auto selection cancelled on navigation. Using existing settings; retry Auto to choose both.";current().autoRevision=(current().autoRevision ?? 0)+1;}
    revision++;selectionRevision++;active=-1;drag=null;
    states.set(-1,{params:{mode:"classic",threshold:127,min_area:30,blur:5,invert:false,roi:null},saved:false,result:null});
    syncControls();library();cameraStarting=false;
    if(cameraStream)cameraStream.getVideoTracks()[0].onended=()=>{if(session===cameraSession){stopCamera();status("Camera disconnected.","error");}};
    await cameraFrame(session);
  }catch(error){if(session===cameraSession){stopCamera(false);status(`Cannot start camera: ${error.message}. ${method==="sdk"?"Check ToupCam SDK installation, USB permissions and camera selection. No webcam fallback.":"Check permission, USB and camera selection. SDK-only ToupCam cameras cannot use this browser input."}`,"error");}}
}
async function saveCamera() {
  const data=current()?.result;if(!data||cameraSaving||$("save").disabled)return;
  const session=cameraSession;cameraSaving=true;$("save").disabled=true;
  try {const result=await api("/api/camera/save",{...data.params,frame:data.original});
    if(session===cameraSession&&active===-1){current().saved=true;current().downloadUrl=result.download_url ?? null;syncControls();status(`Saved camera snapshot to ${result.output}`);}
  }catch(error){status(error.message,"error");}
  finally{cameraSaving=false;if(active===-1)$("save").disabled=!current()?.result||!!current()?.pending;}
}
$("cameraStart").onclick=startCamera;
$("cameraStop").onclick=()=>stopCamera();
$("cameraRefresh").onclick=()=>refreshCameras().catch(error=>$("cameraDevicesInfo").textContent=`Camera discovery failed: ${error.message}`);
$("cameraMethod").onchange=()=>{
  const method=$("cameraMethod").value;
  $("cameraDevice").replaceChildren(new Option(method==="sdk"?"Select a ToupCam SDK camera":"Auto · ToupCam / UCMOS only",""));
  if(sourceSelections[method])$("cameraDevice").add(new Option("Previously selected camera",sourceSelections[method]));
  $("cameraDevice").value=sourceSelections[method];
  $("cameraRefresh").click();
};
$("cameraDevice").onchange=()=>sourceSelections[$("cameraMethod").value]=$("cameraDevice").value;
if(cameraEnabled)navigator.mediaDevices?.addEventListener("devicechange",()=>{if(!cameraStream&&!sdkActive&&!cameraStarting&&$("cameraMethod").value==="browser")$("cameraRefresh").click();});
if(cameraEnabled)$("cameraRefresh").click();
window.addEventListener("pagehide",()=>{
  // Keepalive survives document teardown, including an in-flight SDK open.
  if(sdkActive || (cameraStarting && $("cameraMethod").value==="sdk"))
    fetch("/api/sdk/stop",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}",keepalive:true}).catch(()=>{});
  if(cameraEnabled)stopCamera(false);
});
let importBusy=false;
async function importPhotos() {
  if(importBusy)return;
  const input=$("photoUpload"), files=Array.from(input.files ?? []);
  if(!files.length){$("uploadStatus").textContent="Choose PNG or JPEG photographs first.";return;}
  importBusy=true;$("importPhotos").disabled=true;input.disabled=true;
  const failures=[];let imported=0,lastId;
  try {
    for(const [index,file] of files.entries()) {
      $("uploadStatus").textContent=`Importing ${index+1} / ${files.length}: ${file.name}`;
      try {
        if(!["image/png","image/jpeg"].includes(file.type))throw new Error("Only PNG and JPEG files are supported");
        const data_url=await new Promise((resolve,reject)=>{
          const reader=new FileReader();reader.onload=()=>resolve(reader.result);
          reader.onerror=()=>reject(new Error("Could not read this file"));reader.onabort=()=>reject(new Error("File reading cancelled"));
          reader.readAsDataURL(file);
        });
        const response=await api("/api/upload",{name:file.name,data_url});
        if(response.photo?.id===undefined)throw new Error("Upload returned no photo identifier");
        imported++;lastId=response.photo.id;
      } catch(error) {failures.push(`${file.name}: ${error.message}`);}
    }
    if(imported) {
      try {
        const data=await api("/api/photos");photos=data.photos;
        $("photoCount").textContent=photos.length;$("previous").disabled=$("next").disabled=!photos.length;
        library();if(lastId!==undefined)await select(lastId);
      } catch(error) {failures.push(`Library refresh failed: ${error.message}. Reload to recover imported photos.`);}
    }
  } finally {
    importBusy=false;$("importPhotos").disabled=false;input.disabled=false;input.value="";
    $("uploadStatus").textContent=`${imported} photo${imported===1?"":"s"} imported.${failures.length?" Failed: "+failures.join("; "):" Inspect the auto result before saving."}`;
  }
}
if($("importPhotos"))$("importPhotos").onclick=()=>{
  if($("photoUpload").files?.length)importPhotos();else $("photoUpload").click();
};
if($("photoUpload"))$("photoUpload").onchange=importPhotos;
if($("applyScale"))$("applyScale").onclick=()=>{
  if(!current())return;
  const value=Number($("scaleMmPerPx").value), reference=$("scaleReference").value.trim();
  const invalidScale=!Number.isFinite(value)||value<=0||value>1000000, invalidReference=!reference||reference.length>200;
  $("scaleMmPerPx").setAttribute("aria-invalid",String(invalidScale));$("scaleReference").setAttribute("aria-invalid",String(invalidReference));
  if(invalidScale||invalidReference){$("calibrationStatus").textContent="Enter a positive mm/pixel scale no greater than 1,000,000 and describe the measured reference. No scale was applied.";(invalidScale?$("scaleMmPerPx"):$("scaleReference")).focus();return;}
  current().params.scale_mm_per_px=value;current().params.scale_reference=reference;changed();
};
if($("clearScale"))$("clearScale").onclick=()=>{if(!current())return;$("scaleMmPerPx").removeAttribute("aria-invalid");$("scaleReference").removeAttribute("aria-invalid");delete current().params.scale_mm_per_px;delete current().params.scale_reference;changed();};
if($("helpOpen"))$("helpOpen").onclick=()=>$("helpDialog").showModal();
if($("helpClose"))$("helpClose").onclick=()=>$("helpDialog").close();
canvas.tabIndex=0;canvas.setAttribute("aria-keyshortcuts","+ - ArrowLeft ArrowRight S");
canvas.setAttribute("aria-label","Photo analysis preview. Drag to select ROI. Plus or minus adjusts threshold; left or right changes photo; S saves. Reset ROI uses the Reset button.");
async function loadLibrary() {
  if(!localHost){
    const response=await fetch("/api/session",{method:"POST"});
    if(!response.ok)throw new Error("Could not start a browser session.");
    $("cameraControls").hidden=true;
    $("importPhotos").disabled=true;
    $("uploadStatus").textContent="Online demo: the included sample photos are available. Photo uploads are not enabled.";
    $("save").hidden=true;
  }
  return api("/api/photos");
}
loadLibrary().then(data=>{photos=data.photos;$("photoCount").textContent=photos.length;if(photos.length&&!cameraStream&&!sdkActive&&!cameraStarting)select(photos[0].id);else if(!photos.length){
  states.set(-1,{params:{mode:cameraEnabled?"classic":"robust",threshold:127,min_area:30,blur:5,invert:false,roi:null},saved:false,result:null});active=-1;syncControls();
  status(cameraEnabled?"No photos found. Start live camera to count grains.":"No photos yet. Import a photograph to begin.");$("previous").disabled=$("next").disabled=true;
}}).catch(error=>status(error.message,"error"));
