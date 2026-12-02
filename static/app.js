"use strict";

const $ = id => document.getElementById(id);
const phaseNames = {waiting:"确认站位", standing:"站立 · 准备下蹲", descending:"下蹲中", bottom:"达到深度", ascending:"起身中"};
const colors = {green:"#c6e49c", muted:"#739880"};
let session = null, stream = null, running = false, busy = false;
let timer = null, currentFrame = null, frameTimer = null, lastState = null;
let angleHistory = [], deleteId = null, activePage = "training", historyRequest = 0;
let pauseRequested = false, unavailableSession = false;
let navigationRequest = 0;
let saving = false;
let elapsedAnchor = 0, elapsedValue = 0;
const canvas = $("pose-canvas"), ctx = canvas.getContext("2d");
const chart = $("chart"), chartCtx = chart.getContext("2d");
const capture = document.createElement("canvas");
capture.width = 640; capture.height = 480;
const captureCtx = capture.getContext("2d");

async function api(path, options = {}) {
  try {
    const response = await fetch(path, {...options, signal: AbortSignal.timeout(20000)});
    let result;
    try {result = await response.json();}
    catch {
      const error=new Error(response.status===413 ? "单帧图像不能超过 1 MB" : `本地服务返回了无法读取的响应（${response.status}），请稍后重试`);
      error.status=response.status;
      throw error;
    }
    if (!response.ok) {
      const error = new Error(result.error || `请求失败（${response.status}）`);
      error.status = response.status;
      throw error;
    }
    return result;
  } catch(error) {
    if(error.name === "TimeoutError" || error.name === "AbortError") throw new Error("本地服务响应超时，请稍后重试");
    if(error instanceof TypeError) throw new Error("无法连接本地服务，请确认启动窗口仍在运行");
    throw error;
  }
}
function post(path, value, options = {}) {
  return api(path, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(value), ...options});
}
function notice(message) {
  $("notice-text").textContent = message;
  $("notice").hidden = false;
}
$("dismiss-notice").onclick = () => { $("notice").hidden = true; };
function seconds(value) {
  return `${String(Math.floor(value / 60)).padStart(2,"0")}:${String(Math.floor(value % 60)).padStart(2,"0")}`;
}
function controls() {
  const active = !!session && !session.ended;
  ["profile","target","minus","plus"].forEach(id => { $(id).disabled = active || busy; });
  $("start-camera").hidden = active;
  $("start-demo").hidden = active;
  $("session-controls").hidden = !active;
  $("start-camera").disabled = $("start-demo").disabled = busy;
  $("pause").disabled = busy || unavailableSession;
  $("finish").disabled = busy;
  $("finish").textContent = unavailableSession ? "返回训练台" : "结束并保存";
  $("pause").textContent = session?.paused ? "继续训练" : "暂停训练";
}
function targetValue() {
  const raw = Number($("target").value);
  if (!Number.isInteger(raw) || raw < 1 || raw > 50) throw new Error("目标次数须为 1 至 50 的整数");
  return raw;
}
function updateGoal(count = 0, target = Number($("target").value) || 10) {
  $("progress").max = target; $("progress").value = Math.min(count, target);
  $("progress-label").textContent = `${count} / ${target}${count >= target ? " · 目标达成" : ""}`;
}
$("minus").onclick = () => { $("target").value = Math.max(1, (Number($("target").value) || 10) - 1); updateGoal(); };
$("plus").onclick = () => { $("target").value = Math.min(50, (Number($("target").value) || 10) + 1); updateGoal(); };
$("target").oninput = () => updateGoal();
$("profile").onchange = () => {
  $("angle-note").textContent = `站直 ≥160° · 下蹲 ≤${$("profile").value === "starter" ? 110 : 100}°`;
};

function drawBackground() {
  ctx.clearRect(0,0,960,720);
  ctx.fillStyle = "#142e28"; ctx.fillRect(0,0,960,720);
  const grad = ctx.createRadialGradient(690,330,0,690,330,430);
  grad.addColorStop(0,"#31523a"); grad.addColorStop(1,"#142e28");
  ctx.fillStyle = grad; ctx.fillRect(0,0,960,720);
  ctx.lineWidth = 1; ctx.strokeStyle = "#a4c09309";
  for(let x = 0; x < 960; x += 60) { ctx.beginPath(); ctx.moveTo(x,0); ctx.lineTo(x,720); ctx.stroke(); }
  for(let y = 0; y < 720; y += 60) { ctx.beginPath(); ctx.moveTo(0,y); ctx.lineTo(960,y); ctx.stroke(); }
  ctx.strokeStyle = "#a9c68e25"; ctx.beginPath(); ctx.ellipse(680,645,160,27,0,0,Math.PI*2); ctx.stroke();
}
const edges = [[11,12],[11,13],[13,15],[12,14],[14,16],[11,23],[12,24],[23,24],[23,25],[25,27],[24,26],[26,28],[27,29],[29,31],[27,31],[28,30],[30,32],[28,32]];
function drawPoints(points, mode, width=640, height=480) {
  if (mode === "camera") ctx.clearRect(0,0,960,720); else drawBackground();
  const scale = Math.min(960 / width, 720 / height);
  const ox = (960 - width * scale) / 2, oy = (720 - height * scale) / 2;
  const point = p => [ox + (mode === "camera" ? 1 - p.x : p.x) * width * scale, oy + p.y * height * scale];
  ctx.lineCap = "round"; ctx.lineJoin = "round";
  edges.forEach(([a,b]) => {
    if (!points[a] || !points[b] || Math.min(points[a].visibility,points[b].visibility) < .5) return;
    const p = point(points[a]), q = point(points[b]);
    ctx.beginPath(); ctx.moveTo(...p); ctx.lineTo(...q);
    ctx.strokeStyle = mode === "demo" ? "#b5d38366" : "#172e3080"; ctx.lineWidth = mode === "demo" ? 26 : 14; ctx.stroke();
    ctx.strokeStyle = colors.green; ctx.lineWidth = 4; ctx.stroke();
  });
  [11,12,13,14,15,16,23,24,25,26,27,28,29,30,31,32].forEach(i => {
    const p = points[i]; if(!p || p.visibility < .5) return;
    const [x,y] = point(p); ctx.beginPath(); ctx.arc(x,y,5,0,Math.PI*2);
    ctx.fillStyle = "#e1f3c4"; ctx.fill();
  });
  if(mode === "demo" && points[0]) {
    const p = point(points[0]);
    ctx.beginPath(); ctx.arc(...p,24,0,Math.PI*2);ctx.fillStyle="#94b17644";ctx.fill();
    ctx.strokeStyle=colors.green;ctx.lineWidth=3;ctx.stroke();
    ctx.fillStyle = "#8eaa79"; ctx.font = '13px "Microsoft YaHei"';
    ctx.fillText("预设关键点回放 · 非摄像头识别",48,662);
  }
}
function drawPoster() {
  drawBackground();
  const pts = Array.from({length:33},()=>({x:.72,y:.28,visibility:0}));
  const positions = {0:[.72,.205],11:[.69,.31],12:[.72,.31],13:[.66,.44],14:[.75,.44],15:[.64,.54],16:[.77,.54],23:[.70,.52],24:[.73,.52],25:[.69,.69],26:[.75,.69],27:[.67,.86],28:[.77,.86],29:[.66,.88],30:[.76,.88],31:[.72,.88],32:[.83,.88]};
  Object.entries(positions).forEach(([k,v])=>{pts[k]={x:v[0],y:v[1],visibility:1};});
  drawPoints(pts,"demo");
  // The welcome illustration is decorative, distinct from running demo data.
  ctx.fillStyle="#142e28";ctx.fillRect(0,648,960,32);
}
function drawChart() {
  const w=chart.width, h=chart.height; chartCtx.clearRect(0,0,w,h);
  chartCtx.strokeStyle="#e8eddf";chartCtx.setLineDash([3,5]);chartCtx.beginPath();chartCtx.moveTo(0,h*.65);chartCtx.lineTo(w,h*.65);chartCtx.stroke();chartCtx.setLineDash([]);
  if(angleHistory.length < 2) return;
  chartCtx.beginPath();let connected=false;
  angleHistory.forEach((a,i)=>{
    if(a==null) {connected=false;return;}
    const x=i/(90-1)*w, y=h-(a-50)/140*(h-15)-7;
    if(connected)chartCtx.lineTo(x,y);else chartCtx.moveTo(x,y);
    connected=true;
  });
  chartCtx.strokeStyle="#739650";chartCtx.lineWidth=2.5;chartCtx.stroke();
}
function renderRows(reps, body) {
  body.replaceChildren();
  reps.slice().reverse().forEach(rep => {
    const row = document.createElement("tr");
    [`${String(rep.index).padStart(2,"0")}`,`${rep.min_angle}°`,`${rep.duration.toFixed(2)} 秒`,`${rep.score}`,rep.issues.join("、") || "动作达标"].forEach((value,i) => {
      const cell=document.createElement("td");
      if(i === 4) { const pill=document.createElement("span");pill.className=`pill${rep.qualified ? "" : " warn"}`;pill.textContent=value;cell.append(pill); }
      else cell.textContent=value;
      row.append(cell);
    });body.append(row);
  });
}
function paint(state) {
  lastState={...lastState,...state}; session={...session,...state};
  $("count").textContent=state.count; $("qualified-note").textContent=`其中 ${state.qualified} 次动作达标`;
  $("angle").textContent=state.metrics.angle ?? "—"; $("score").textContent=state.average_score ?? "—";
  $("feedback").textContent=state.feedback; $("tracking-label").textContent=state.tracking ? "● 关键点已就绪" : "○ 请调整站位";
  $("phase-label").textContent=phaseNames[state.phase] || "准备就绪";
  $("angle-note").textContent=`站直 ≥${state.profile.stand}° · 下蹲 ≤${state.profile.depth}°`;
  $("inference-label").textContent=state.mode === "demo" ? "LANDMARK REPLAY" : state.inference_ms == null ? "等待图像" : `推理 ${Math.round(state.inference_ms)} ms`;
  elapsedValue=state.elapsed; elapsedAnchor=performance.now();
  $("timer").textContent=seconds(state.elapsed); updateGoal(state.count,state.target);
  if(state.points) {
    angleHistory.push(state.tracking ? state.metrics.angle ?? null : null);
    angleHistory=angleHistory.slice(-90);drawChart();
  }
  if(state.mode==="camera" && (state.paused || !state.tracking)) ctx.clearRect(0,0,960,720);
  else if(state.points) drawPoints(state.points,state.mode,state.width,state.height);
  const changed=$("rep-body").children.length!==state.reps.length;
  if(changed) renderRows(state.reps,$("rep-body"));
  $("rep-empty").hidden=state.reps.length>0; $("rep-table").hidden=!state.reps.length;
}
function stopCamera() {
  stream?.getTracks().forEach(track=>track.stop());stream=null;
  $("video").srcObject=null; $("video").hidden=true;
}
async function haltLoop() {
  running=false;clearTimeout(frameTimer);clearInterval(timer);
  // A final in-flight frame may complete a repetition. Reconcile its result
  // before pausing or saving instead of silently dropping it from the UI.
  const pending=currentFrame;
  if(pending) { try { paint(await pending); } catch {} }
}
async function start(mode) {
  if(busy || (session && !session.ended)) return;
  busy=true;pauseRequested=false;unavailableSession=false;controls();$("notice").hidden=true;
  try {
    const target=mode === "demo" ? 3 : targetValue();
    if(mode === "camera") {
      if(!navigator.mediaDevices?.getUserMedia) throw new Error("浏览器无法访问摄像头，请使用 Chrome 或 Edge 打开本地地址");
      stream=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:640},height:{ideal:480},facingMode:"user"},audio:false});
      $("video").srcObject=stream; await $("video").play();
      const track=stream.getVideoTracks()[0];
      const openedStream=stream;
      track.addEventListener("ended",()=>{
        if(stream===openedStream) pauseForError("摄像头已断开，请结束本组后重新连接");
      },{once:true});
      const vw=$("video").videoWidth, vh=$("video").videoHeight;
      capture.width=640;capture.height=Math.round(640*vh/vw);
      if(capture.height>1080) {capture.height=1080;capture.width=Math.round(1080*vw/vh);}
    }
    session=await post("/api/sessions",{mode,profile:$("profile").value,target});
    if(mode==="camera" && !stream?.getVideoTracks().some(track=>track.readyState==="live")) {
      pauseRequested=true;
      notice("摄像头已断开，请结束本组后重新连接");
    }
    lastState=null;
    $("target").value=target; angleHistory=[]; drawChart();
    $("stage-copy").hidden=true;$("video").hidden=mode!=="camera";
    $("studio-title").textContent=mode==="demo" ? "动作演示" : "实时训练";
    $("source-tag").textContent=mode==="demo" ? "预设关键点" : "MediaPipe 识别";
    $("stage-mode").textContent=mode==="demo" ? "DEMO / 非真实识别" : "CAMERA / 本地推理";
    $("setup-note").textContent=mode==="demo" ? "将依次演示达标、浅蹲、达标三次动作。约 24 秒后自动保存总结。" : "准备后站直，再缓慢下蹲。达到目标后可结束保存。";
    $("studio-dot").classList.add("live");paint(session);beginLoop();
  } catch(error) {
    stopCamera();
    const messages={NotAllowedError:"摄像头权限未获允许，请在地址栏允许相机后重试",NotFoundError:"未找到摄像头，可先体验动作演示",NotReadableError:"摄像头可能被其他程序占用，请关闭后重试"};
    notice(messages[error.name] || error.message);
  } finally {busy=false;controls();await honorPendingPause();}
}
function beginLoop() {
  running=true;
  timer=setInterval(()=>{if(running)$("timer").textContent=seconds(elapsedValue+(performance.now()-elapsedAnchor)/1000);},250);
  frameTimer=setTimeout(loop,0);
}
async function loop() {
  if(!running || !session || session.ended) return;
  let state;
  try {
    currentFrame=(async()=>{
      if(session.mode==="demo") return post(`/api/sessions/${session.id}/frame`,{});
      if($("video").readyState<2) throw new Error("摄像头尚未就绪，请稍后继续");
      captureCtx.drawImage($("video"),0,0,capture.width,capture.height);
      const blob=await new Promise(resolve=>capture.toBlob(resolve,"image/jpeg",.78));
      if(!blob) throw new Error("无法读取摄像头图像");
      return api(`/api/sessions/${session.id}/frame`,{method:"POST",headers:{"Content-Type":"image/jpeg"},body:blob});
    })();
    state=await currentFrame;
    if(running) paint(state);
  } catch(error) {
    currentFrame=null;
    if(running) await pauseForError(error.message);
    return;
  } finally {currentFrame=null;}
  if(running && state?.demo_done) { await finish(); return; }
  if(running) frameTimer=setTimeout(loop,session.mode==="demo" ? 200 : 65);
}
async function pauseForError(message) {
  notice(message);
  if(busy) {pauseRequested=true;return;}
  if(!session || session.ended) return;
  busy=true;controls();
  try {
    await haltLoop();
    session.paused=true;
    paint(await post(`/api/sessions/${session.id}/pause`,{paused:true}));
  } catch(error) {
    if(error.status===404 || error.status===410) unavailableSession=true;
    stopCamera();ctx.clearRect(0,0,960,720);
  } finally {
    busy=false;controls();
    $("phase-label").textContent="输入中断";$("tracking-label").textContent="训练已暂停";
    $("studio-dot").classList.remove("live");
  }
}
async function pause(wanted = !session?.paused) {
  if(!session || session.ended || unavailableSession) return;
  if(busy) {if(wanted)pauseRequested=true;return;}
  if(wanted===session.paused) return;
  busy=true;controls();
  try {
    await haltLoop();
    if(!wanted && session.mode==="camera" && !stream?.getVideoTracks().some(track=>track.readyState==="live")) {
      throw new Error("摄像头已断开，请结束本组后重新开启训练");
    }
    paint(await post(`/api/sessions/${session.id}/pause`,{paused:wanted}));
    if(wanted) {angleHistory.push(null);drawChart();$("phase-label").textContent="已暂停";$("tracking-label").textContent="训练已暂停";$("feedback").textContent="当前动作已清除。继续后请先站直。";$("studio-dot").classList.remove("live");}
    else {$("studio-dot").classList.add("live");beginLoop();}
  } catch(error) {
    session.paused=true;
    if(error.status===404 || error.status===410) unavailableSession=true;
    notice(error.message);
  } finally {busy=false;controls();await honorPendingPause();}
}
async function honorPendingPause() {
  if((pauseRequested || document.hidden || activePage!=="training") && running && session && !session.ended) {
    pauseRequested=false;
    await pause(true);
  } else {pauseRequested=false;}
}
async function finish() {
  if(busy || !session || session.ended) return;
  if(unavailableSession) {session.ended=true;stopCamera();controls();return;}
  saving=true;busy=true;controls();
  try {
    await haltLoop();
    const record=await post(`/api/sessions/${session.id}/finish`,{}, {keepalive:true});
    session.ended=true; stopCamera();ctx.clearRect(0,0,960,720);
    // Saved data is authoritative even if a frame response timed out.
    $("count").textContent=record.count;$("qualified-note").textContent=`其中 ${record.qualified} 次动作达标`;
    $("score").textContent=record.average_score ?? "—";$("timer").textContent=seconds(record.elapsed);
    updateGoal(record.count,record.target);renderRows(record.reps,$("rep-body"));
    $("rep-empty").hidden=record.reps.length>0;$("rep-table").hidden=!record.reps.length;
    if(lastState?.points?.length) drawPoints(lastState.points,record.mode==="demo" ? "demo" : "summary",lastState.width,lastState.height);else drawPoster();
    $("studio-dot").classList.remove("live");$("studio-title").textContent="训练已保存";
    $("phase-label").textContent="本组结束";$("tracking-label").textContent="● 记录已保存";
    $("feedback").textContent="本组完成，动作指标已保存在训练记录中。";
    $("setup-note").textContent="本组已保存。可查看历史记录，或选择方案开始新一组。";
    $("summary-source").textContent=`${record.mode==="demo" ? "预设关键点演示" : "摄像头训练"} · ${record.profile==="starter" ? "入门练习" : "标准训练"} · ${seconds(record.elapsed)}`;
    $("summary-stats").replaceChildren();
    [[record.count,"完成次数"],[record.qualified,"动作达标"],[record.average_score ?? "—","平均规则分"]].forEach(([n,label])=>{
      const div=document.createElement("div"),strong=document.createElement("strong");strong.textContent=n;div.append(strong,document.createTextNode(label));$("summary-stats").append(div);
    });
    const issueCounts=["深度不足","节奏过快","前倾较多"].map(issue=>[issue,record.reps.filter(r=>r.issues.includes(issue)).length]).filter(([,count])=>count);
    $("summary-insight").textContent=record.count===0 ? "本组尚无完整动作。下次请先保持站直，再完成下蹲和起身。" : issueCounts.length ? `本组反馈：${issueCounts.map(([issue,count])=>`${issue} ${count} 次`).join("，")}。可结合动作明细调整下一组练习。` : "本组动作均满足当前规则。保持舒适幅度与平稳节奏。";
    $("summary-dialog").showModal();
  } catch(error) {
    if(error.status===404 || error.status===410) unavailableSession=true;
    notice(`${error.message}${unavailableSession ? "" : "；本组数据未清除，可再次点击结束保存。"}`);
    if(session)session.paused=true;stopCamera();
  }
  finally {saving=false;busy=false;controls();}
}
$("start-camera").onclick=()=>start("camera");$("start-demo").onclick=()=>start("demo");
$("pause").onclick=()=>pause();$("finish").onclick=finish;
$("close-summary").onclick=$("again").onclick=()=>$("summary-dialog").close();
$("summary-history").onclick=()=>{$("summary-dialog").close();showPage("history");};

async function showPage(page) {
  const requestId=++navigationRequest;
  if(page!=="training" && session && !session.ended) {
    pauseRequested=true;
    await pause(true);
  }
  if(requestId!==navigationRequest) return;
  activePage=page;
  document.querySelectorAll(".page").forEach(el=>{el.hidden=el.id!==`page-${page}`;});
  document.querySelectorAll("[data-page]").forEach(el=>el.classList.toggle("active",el.dataset.page===page));
  $("breadcrumb").textContent={training:"训练工作台",history:"训练记录",guide:"使用指南"}[page];
  if(page==="history") loadHistory();
}
document.querySelectorAll("[data-page]").forEach(el=>{el.onclick=()=>showPage(el.dataset.page);});
async function loadHistory() {
  const requestId=++historyRequest;
  $("history-list").textContent="正在读取训练记录…";
  $("refresh-history").disabled=true;
  try {
    const {sessions}=await api("/api/history");
    if(requestId!==historyRequest) return;
    const container=$("history-list");container.replaceChildren();
    if(!sessions.length) {
      const el=document.createElement("div");el.className="history-empty";
      const h=document.createElement("h2");h.textContent="还没有训练记录";
      const p=document.createElement("p");p.textContent="完成一组训练或体验演示后，在这里回看并导出。";el.append(h,p);container.append(el);return;
    }
    sessions.forEach(record=>{
      const card=document.createElement("article");card.className="history-card";
      const top=document.createElement("div");top.className="history-top";
      const meta=document.createElement("div"),title=document.createElement("h2"),time=document.createElement("p");
      title.textContent=`${record.profile==="starter" ? "入门练习" : "标准训练"} · 深蹲训练`;
      time.textContent=`${new Date(record.created_at).toLocaleString("zh-CN",{hour12:false})} · ${seconds(record.elapsed)}`;meta.append(title,time);
      const tag=document.createElement("span");tag.className="pill";tag.textContent=record.mode==="demo" ? "演示数据" : "摄像头训练";top.append(meta,tag);
      const values=document.createElement("div");values.className="history-values";
      [[record.count,"次完成"],[record.qualified,"次达标"],[record.average_score ?? "—","平均规则分"]].forEach(([n,label])=>{const d=document.createElement("div"),b=document.createElement("strong");b.textContent=n;d.append(b,document.createTextNode(label));values.append(d);});
      const actions=document.createElement("div");actions.className="history-actions";
      const details=document.createElement("details"),summary=document.createElement("summary");summary.textContent="查看动作明细";details.append(summary);
      const scroll=document.createElement("div");scroll.className="table-scroll";const table=document.createElement("table"),head=document.createElement("thead"),tr=document.createElement("tr");
      ["动作","最小膝角","时长","规则分","反馈"].forEach(v=>{const th=document.createElement("th");th.textContent=v;tr.append(th);});head.append(tr);const body=document.createElement("tbody");renderRows(record.reps,body);table.append(head,body);scroll.append(table);details.append(scroll);
      ["csv","json"].forEach(ext=>{const a=document.createElement("a");a.href=`/api/history/${record.id}/export.${ext}`;a.className="button secondary";a.textContent=`导出 ${ext.toUpperCase()}`;a.download="";actions.append(a);});
      const del=document.createElement("button");del.className="button secondary";del.textContent="删除记录";del.onclick=()=>{deleteId=record.id;$("delete-dialog").showModal();};actions.append(del);
      if(!record.reps.length) {details.replaceChildren(summary);const empty=document.createElement("p");empty.className="empty-inline";empty.textContent="本组没有完整动作记录。";details.append(empty);}
      card.append(top,values,actions,details);container.append(card);
    });
  } catch(error) {
    if(requestId===historyRequest) {$("history-list").textContent="记录暂时无法读取，请点击刷新重试。";notice(error.message);}
  } finally {if(requestId===historyRequest)$("refresh-history").disabled=false;}
}
$("refresh-history").onclick=loadHistory;
$("cancel-delete").onclick=()=>$("delete-dialog").close();
$("confirm-delete").onclick=async()=>{
  $("confirm-delete").disabled=true;
  try {await api(`/api/history/${deleteId}`,{method:"DELETE"});$("delete-dialog").close();await loadHistory();}
  catch(error){notice(error.message);}finally{$("confirm-delete").disabled=false;}
};
window.addEventListener("beforeunload",event=>{if(session && !session.ended){event.preventDefault();event.returnValue="";}});
window.addEventListener("pagehide",event=>{
  if(!event.persisted && !saving && session && !session.ended) {
    navigator.sendBeacon?.(`/api/sessions/${session.id}/discard`);
    stopCamera();
  }
});
document.addEventListener("visibilitychange",()=>{if(document.hidden && session && !session.ended) {pauseRequested=true;pause(true);}});
drawPoster();drawChart();controls();
api("/api/health").then(data=>{$("health").textContent=data.model_available ? "本地服务已就绪" : "演示可用 · 模型待安装";}).catch(()=>{$("health").textContent="服务未连接";notice("无法连接本地服务，请运行启动项目.cmd");});
