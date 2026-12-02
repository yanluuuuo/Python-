"use strict";

// Exercise the shipped script with delayed/failed HTTP responses. This is a
// DOM test double, not browser automation; visual layout is checked separately.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname,"..");
const script = fs.readFileSync(path.join(root,"static/app.js"),"utf8");
const template = fs.readFileSync(path.join(root,"templates/index.html"),"utf8");
const drawing = new Proxy({}, {get:(_,key)=>key==="createRadialGradient" ? ()=>({addColorStop(){}}) : ()=>{}});

class Element {
  constructor(id="") {this.id=id;this.children=[];this.value="";this.hidden=false;this.disabled=false;this.dataset={};this.classList={add(){},remove(){},toggle(){}};}
  append(...elements) {this.children.push(...elements);}
  replaceChildren(...elements) {this.children=[...elements];}
  set textContent(value) {this.text=String(value);this.children=[];}
  get textContent() {return this.text ?? "";}
  getContext() {return drawing;}
  showModal() {this.open=true;}
  close() {this.open=false;}
}

function setup(handler) {
  const elements=new Map([...template.matchAll(/id="([^"]+)"/g)].map(([,id])=>[id,new Element(id)]));
  elements.get("target").value="10";elements.get("profile").value="standard";
  const listeners={},windowListeners={},calls=[];
  const canvasCalls=[];
  elements.get("pose-canvas").getContext=()=>new Proxy(drawing,{get:(target,key)=>(...args)=>{
    canvasCalls.push({method:key,args});return target[key](...args);
  }});
  const navigation=["training","history","guide"].map(name=>{const el=new Element();el.dataset.page=name;return el;});
  const pages=["training","history","guide"].map(name=>elements.get("page-"+name));
  const context=vm.createContext({
    document:{hidden:false,getElementById:id=>elements.get(id),createElement:()=>new Element(),createTextNode:value=>({textContent:value}),
              querySelectorAll:selector=>selector===".page" ? pages : navigation,addEventListener:(name,fn)=>{listeners[name]=fn;}},
    window:{addEventListener:(name,fn)=>{windowListeners[name]=fn;}},navigator:{},performance:{now:()=>context.now},now:0,
    setTimeout:()=>1,clearTimeout(){},setInterval:()=>2,clearInterval(){},AbortSignal,Error,TypeError,
    fetch:async(url,options={})=>{
      calls.push({url,...options});
      if(url==="/api/health")return {ok:true,status:200,json:async()=>({model_available:true})};
      const value=await handler(url,options);
      if(value.rawResponse) return value.rawResponse;
      return {ok:!value.status || value.status<400,status:value.status || 200,json:async()=>value.data ?? value};
    }
  });
  vm.runInContext(script,context);
  return {context,elements,calls,listeners,windowListeners,canvasCalls,run:code=>vm.runInContext(code,context)};
}
function state(extra={}) {
  return {id:"s1",mode:"demo",target:3,paused:false,ended:false,elapsed:5,phase:"standing",tracking:true,
          feedback:"准备完成",metrics:{angle:174},count:0,qualified:0,average_score:null,reps:[],
          profile:{stand:160,depth:100},...extra};
}
function seed(env,value=state()) {
  env.context.seed=value;
  env.run("session=seed;paint(seed);running=true;");
}
const rep={index:1,min_angle:90,duration:3,max_lean:12,score:100,qualified:true,issues:[]};
function record(extra={}) {return {id:"s1",mode:"demo",profile:"standard",count:1,qualified:1,average_score:100,reps:[rep],elapsed:6,target:3,...extra};}

test("finish reconciles the last in-flight frame and the committed record",async()=>{
  const env=setup(async()=>record());seed(env);
  let release;env.context.pending=new Promise(resolve=>{release=resolve;});env.run("currentFrame=pending;");
  const saving=env.run("finish()");
  release(state({count:1,qualified:1,average_score:100,reps:[rep],elapsed:6}));await saving;
  assert.equal(env.elements.get("count").textContent,"1");
  assert.equal(env.elements.get("rep-body").children.length,1);
  assert.equal(env.elements.get("summary-dialog").open,true);
});

test("a failed save keeps the session and allows a second save",async()=>{
  let attempts=0;
  const env=setup(async()=>++attempts===1 ? {status:503,data:{error:"本地读写失败"}} : record());seed(env);
  await env.run("finish()");
  assert.equal(env.run("session.ended"),false);
  assert.match(env.elements.get("notice-text").textContent,/再次点击结束保存/);
  await env.run("finish()");
  assert.equal(env.run("session.ended"),true);
  assert.equal(attempts,2);
});

test("internal navigation pauses before loading history",async()=>{
  const env=setup(async url=>url.endsWith("/pause") ? state({paused:true,tracking:false,metrics:{}}) : {sessions:[]});seed(env);
  await env.run('showPage("history")');
  const relevant=env.calls.filter(call=>call.url!=="/api/health");
  assert.deepEqual(relevant.map(call=>call.url),["/api/sessions/s1/pause","/api/history"]);
  assert.equal(env.run("running"),false);
  assert.equal(env.elements.get("page-training").hidden,true);
});

test("visibility changes during a busy action are honored afterwards",async()=>{
  const env=setup(async()=>state({paused:true,tracking:false,metrics:{}}));seed(env);
  env.run("busy=true;document.hidden=true;");env.listeners.visibilitychange();
  assert.equal(env.run("pauseRequested"),true);
  await env.run("busy=false;honorPendingPause()");
  assert.equal(env.run("session.paused"),true);
  assert.equal(env.run("running"),false);
});

test("resume resets the timer anchor instead of including paused time",async()=>{
  const env=setup(async(_url,options)=>state({paused:JSON.parse(options.body).paused,elapsed:5,tracking:false,metrics:{}}));seed(env);
  await env.run("pause(true)");env.context.now=60000;
  await env.run("pause(false)");
  assert.equal(env.run("elapsedAnchor"),60000);
  assert.equal(env.run("elapsedValue"),5);
  assert.equal(env.elements.get("angle").textContent,"—");
});

test("expired sessions provide a route back to a new training session",async()=>{
  const env=setup(async()=>({status:404,data:{error:"训练已过期"}}));seed(env);
  await env.run('pauseForError("训练已过期")');
  assert.equal(env.elements.get("finish").textContent,"返回训练台");
  await env.run("finish()");
  assert.equal(env.run("session.ended"),true);
  assert.equal(env.elements.get("start-demo").hidden,false);
});

test("summary includes speed and lean feedback as well as depth",async()=>{
  const env=setup(async()=>record({qualified:0,average_score:50,reps:[{...rep,score:50,qualified:false,issues:["节奏过快","前倾较多"]}]}));seed(env);
  await env.run("finish()");
  assert.match(env.elements.get("summary-insight").textContent,/节奏过快 1 次/);
  assert.match(env.elements.get("summary-insight").textContent,/前倾较多 1 次/);
});

test("history errors are visible and refresh remains available",async()=>{
  const env=setup(async()=>({status:503,data:{error:"读取失败"}}));
  await env.run("loadHistory()");
  assert.match(env.elements.get("history-list").textContent,/刷新重试/);
  assert.equal(env.elements.get("refresh-history").disabled,false);
});

test("a slow navigation cannot override a later page selection",async()=>{
  let release;
  const env=setup(async()=>new Promise(resolve=>{release=resolve;}));seed(env);
  const first=env.run('showPage("guide")');
  await new Promise(resolve=>setImmediate(resolve));
  await env.run('showPage("training")');
  release(state({paused:true,tracking:false,metrics:{}}));await first;
  assert.equal(env.run("activePage"),"training");
  assert.equal(env.elements.get("page-training").hidden,false);
});

test("error pause locks controls until its response arrives",async()=>{
  let release;
  const env=setup(async()=>new Promise(resolve=>{release=resolve;}));seed(env);
  const pausing=env.run('pauseForError("输入中断")');
  assert.equal(env.elements.get("pause").disabled,true);
  assert.equal(env.elements.get("finish").disabled,true);
  await new Promise(resolve=>setImmediate(resolve));
  release(state({paused:true,tracking:false,metrics:{}}));await pausing;
  assert.equal(env.run("running"),false);
  assert.equal(env.elements.get("pause").textContent,"继续训练");
});

test("camera disconnect during session creation prevents the frame loop",async()=>{
  let release,ended;
  const env=setup(async(url,options)=>url==="/api/sessions" ? new Promise(resolve=>{release=resolve;}) : state({mode:"camera",paused:true,tracking:false,metrics:{}}));
  const track={readyState:"live",addEventListener(_name,fn){ended=fn;},stop(){this.readyState="ended";}};
  env.context.cameraTrack=track;
  env.context.navigator.mediaDevices={getUserMedia:async()=>({getVideoTracks:()=>[track],getTracks:()=>[track]})};
  const video=env.elements.get("video");video.play=async()=>{};video.videoWidth=640;video.videoHeight=480;
  const starting=env.run('start("camera")');
  await new Promise(resolve=>setImmediate(resolve));
  track.readyState="ended";ended();release(state({mode:"camera"}));await starting;
  assert.equal(env.run("running"),false);
  assert.equal(env.run("session.paused"),true);
  assert.match(env.elements.get("notice-text").textContent,/摄像头.*断开/);
});

test("leaving an unsaved page releases only that temporary session",()=>{
  const env=setup(async()=>({}));seed(env);
  const beacons=[];env.context.navigator.sendBeacon=url=>{beacons.push(url);return true;};
  env.windowListeners.pagehide?.({persisted:false});
  assert.deepEqual(beacons,["/api/sessions/s1/discard"]);
  env.run("session.ended=true;");env.windowListeners.pagehide?.({persisted:false});
  assert.equal(beacons.length,1);
});

test("pausing a live camera clears stale skeleton while retaining the last pose for summary",async()=>{
  const env=setup(async()=>state({mode:"camera",paused:true,tracking:false,metrics:{}}));
  seed(env,state({mode:"camera",points:[]}));
  env.canvasCalls.length=0;
  await env.run("pause(true)");
  assert.ok(env.canvasCalls.some(call=>call.method==="clearRect" && call.args[2]===960 && call.args[3]===720));
  assert.equal(env.run("lastState.points.length"),0);
});

test("plain HTTP payload-limit errors remain actionable",async()=>{
  const env=setup(async()=>({rawResponse:{ok:false,status:413,json:async()=>{throw new SyntaxError("plain response");}}}));
  await assert.rejects(env.run('api("/api/sessions/s1/frame")'),error=>error.status===413 && /1 MB/.test(error.message));
});

test("leaving while finish waits for a frame never discards the group",async()=>{
  const env=setup(async()=>record());seed(env);
  const beacons=[];env.context.navigator.sendBeacon=url=>{beacons.push(url);return true;};
  let release;env.context.pending=new Promise(resolve=>{release=resolve;});env.run("currentFrame=pending;");
  const saving=env.run("finish()");
  env.windowListeners.pagehide({persisted:false});
  release(state({count:1,qualified:1,average_score:100,reps:[rep]}));await saving;
  assert.deepEqual(beacons,[]);
  assert.equal(env.run("session.ended"),true);
});

test("leaving during the save request keeps the commit alive",async()=>{
  let release;
  const env=setup(async()=>new Promise(resolve=>{release=resolve;}));seed(env);
  const beacons=[];env.context.navigator.sendBeacon=url=>{beacons.push(url);return true;};
  const saving=env.run("finish()");await new Promise(resolve=>setImmediate(resolve));
  env.windowListeners.pagehide({persisted:false});
  assert.deepEqual(beacons,[]);
  const request=env.calls.find(call=>call.url.endsWith("/finish"));
  assert.equal(request.keepalive,true);
  release(record());await saving;
});
