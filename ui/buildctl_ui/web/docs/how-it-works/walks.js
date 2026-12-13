(function(){
const VIEWS=JSON.parse(document.getElementById("walk-data").textContent);
const reduce=window.matchMedia&&window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const MOVE=1300;
const holdFor=s=>Math.min(9000,Math.max(3200,s.cap.split(/\s+/).length*290));
const synth=window.speechSynthesis||null;
const N={on:false,voice:null,
  pick() {
    if (!synth) return;
    const english = synth.getVoices().filter(voice => /^en(-|_|$)/i.test(voice.lang));
    const local = english.filter(voice => voice.localService);
    const choices = local.length ? local : english;
    const score = voice => (/premium|enhanced|natural|neural/i.test(voice.name) ? 4 : 0)
      + (/en[-_]US/i.test(voice.lang) ? 2 : 0);
    this.voice = choices.sort((a, b) => score(b) - score(a))[0];
  },
  audio:null,
  say(step, done) {
    this.stop();
    const audio = new Audio();
    this.audio = audio;
    let settled = false;
    const fallback = () => {
      if (this.audio !== audio || settled) return;
      settled = true;
      this.tts(step.spoken, done);
    };
    audio.onended = () => {
      if (this.audio !== audio || settled) return;
      settled = true;
      done();
    };
    audio.onerror = fallback;
    audio.src = step.clip;
    audio.play().catch(fallback);
  },
  tts(text, done) {
    if (!synth) {
      done();
      return;
    }
    const utterance = new SpeechSynthesisUtterance(text);
    if (this.voice) utterance.voice = this.voice;
    const audio = this.audio;
    const finish = () => {
      if (this.audio === audio) done();
    };
    utterance.onend = finish;
    utterance.onerror = finish;
    synth.speak(utterance);
  },
  stop() {
    const audio = this.audio;
    this.audio = null;
    if (audio) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
    if (synth) synth.cancel();
  }
};
if(synth){N.pick(); synth.onvoiceschanged=()=>N.pick();}

function Printer(view,R,steps,title){
  const paper=document.getElementById(view+"-paper"), box=document.getElementById(view+"-printer"), save=document.getElementById(view+"-save");
  let n=-1, torn=false, tearT=null, busyT=null;
  const el=(tag,cls,txt)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(txt!=null)e.textContent=txt;return e;};
  const stamp=()=>{const d=new Date(),p=x=>String(x).padStart(2,"0");return d.getFullYear()+"-"+p(d.getMonth()+1)+"-"+p(d.getDate())+"  "+p(d.getHours())+":"+p(d.getMinutes());};
  const row=(k,v,cls)=>{const r=el("div","ln"+(cls?" "+cls:""));r.append(el("span","k",k),el("span","f"),el("span","v",v));return r;};
  function header(){paper.replaceChildren(el("div","hd1","buildctl"),el("div","hd2",R.sub),el("div","hd3","example receipt  "+stamp()),el("div","rule"));}
  function line(k){const L=R.lines[k]; const out=[]; if(L[2])out.push(el("div","sec",L[2])); const r=row(L[0],L[1]); r.dataset.k=k; out.push(r); return out;}
  function bars(){const NS="http://www.w3.org/2000/svg",s=document.createElementNS(NS,"svg");s.setAttribute("class","bars");s.setAttribute("viewBox","0 0 200 30");s.setAttribute("preserveAspectRatio","none");
    let x=0,h=0; for(const c of view)h=(h*31+c.charCodeAt(0))>>>0; while(x<200){h=(h*1103515245+12345)>>>0;const w=1+(h>>>16)%3;const r=document.createElementNS(NS,"rect");r.setAttribute("x",x);r.setAttribute("y",0);r.setAttribute("width",w);r.setAttribute("height",30);s.appendChild(r);x+=w+1+((h>>>8)%3);} return s;}
  function footer(){return [el("div","rule"),...R.foot.map(([k,v])=>row(k,v,"tot")),bars(),el("div","hd3","every step is in the log")];}
  function mark(k){paper.querySelectorAll(".ln.now").forEach(e=>e.classList.remove("now")); const r=paper.querySelector('.ln[data-k="'+k+'"]'); if(r){r.classList.add("now"); void r.offsetWidth; requestAnimationFrame(()=>r.classList.remove("now"));}}
  function feed(nodes){const before=paper.offsetHeight; paper.append(...nodes); const dy=paper.offsetHeight-before;
    box.classList.add("busy"); clearTimeout(busyT); busyT=setTimeout(()=>box.classList.remove("busy"),420);
    if(!reduce&&dy>0)paper.animate([{transform:"translateY("+dy+"px)"},{transform:"translateY(0)"}],{duration:Math.min(700,260+dy*4),easing:"steps("+Math.max(4,Math.round(dy/4))+",end)"});}
  function tear(anim){if(torn)return; torn=true; paper.classList.add("torn"); save.hidden=false;
    if(anim&&!reduce)paper.animate([{transform:"translateY(0) rotate(0)"},{transform:"translateY(-14px) rotate(-1.4deg)"},{transform:"translateY(-8px) rotate(-.8deg)"}],{duration:900,easing:"cubic-bezier(.16,1,.3,1)",fill:"forwards"});}
  function rebuild(k){clearTimeout(tearT); paper.getAnimations().forEach(a=>a.cancel()); torn=false; paper.classList.remove("torn"); save.hidden=true;
    header(); for(let j=0;j<=k;j++)paper.append(...line(j)); n=k; if(k===steps.length-1){paper.append(...footer()); tear(false);} }
  function render(k,seq){
    if(seq&&k===n+1&&!torn){clearTimeout(tearT); feed(line(k)); n=k; mark(k);
      if(k===steps.length-1)tearT=setTimeout(()=>{feed(footer()); tearT=setTimeout(()=>tear(true),reduce?0:600);},reduce?0:900); return;}
    if(seq&&k===0&&n===steps.length-1&&!reduce){const old=paper.animate([{transform:getComputedStyle(paper).transform==="none"?"none":getComputedStyle(paper).transform,opacity:1},{transform:"translateY(-90px) rotate(-4deg)",opacity:0}],{duration:520,easing:"cubic-bezier(.5,0,.75,0)",fill:"forwards"});
      old.onfinish=()=>{old.cancel(); clearTimeout(tearT); torn=false; paper.classList.remove("torn"); save.hidden=true; header(); n=-1; feed(line(0)); n=0; mark(0);}; return;}
    rebuild(k); mark(k);}
  function text(){const W=34,pad=(k,v)=>k+" "+".".repeat(Math.max(2,W-k.length-v.length-2))+" "+v; const out=["buildctl",R.sub,"example receipt  "+stamp(),"-".repeat(W)];
    R.lines.forEach(L=>{if(L[2])out.push("",L[2]);out.push(pad(L[0],L[1]));}); out.push("-".repeat(W)); R.foot.forEach(([k,v])=>out.push(pad(k.toUpperCase(),v))); out.push("","every step is in the log",""); return out.join("\n");}
  save.onclick = () => {
    const url = URL.createObjectURL(new Blob([text()], {type: "text/plain"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = "buildctl-receipt-" + view + ".txt";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return {render};
}
function Walk(view,key,steps,R){
  const P=Printer(view,R,steps);
  const svg=document.getElementById("svg"+key), $=s=>document.getElementById(view+"-"+s);
  const dot=svg.querySelector(".dot"), fig=svg.closest("figure"), panel=$("panel");
  let i=0,t=0,last=null,playing=false,active=false,spoken=true;
  const dots=$("dots");
  steps.forEach((s,k)=>{const b=document.createElement("button");b.type="button";b.setAttribute("aria-label","Step "+(k+1)+": "+s.title);b.onclick=()=>{user();go(k);};dots.appendChild(b);});
  function user(){playing=false;$("play").textContent="Play";panel.setAttribute("aria-live","polite");}
  function show(k,seq){
    const s=steps[k]; P.render(k,!!seq);
    svg.querySelectorAll(".el.lit").forEach(e=>e.classList.remove("lit"));
    const lit=[];
    if(s.lit){svg.classList.add("dim");s.lit.forEach(id=>{const e=document.getElementById(id);if(e){e.classList.add("lit");lit.push(e);}});}
    else svg.classList.remove("dim");
    panel.className="panel tone-"+(s.tone||"cyan");
    $("count").textContent="Step "+(k+1)+" of "+steps.length;
    $("tag").textContent=s.tag||"";
    $("step").textContent=s.title; $("cap").textContent=s.cap;
    [...dots.children].forEach((b,j)=>b.setAttribute("aria-current",j===k?"true":"false"));
    dot.style.opacity=0;
    if(N.on&&active){spoken=false;const me=k;N.say(s,()=>{if(i===me)spoken=true;});} else spoken=true;
    if(fig.scrollWidth>fig.clientWidth+4&&lit.length){
      let x0=1e9,x1=-1e9; lit.forEach(e=>{try{const b=e.getBBox();x0=Math.min(x0,b.x);x1=Math.max(x1,b.x+b.width);}catch(_){}});
      const vb=svg.viewBox.baseVal, sc=svg.clientWidth/vb.width, mid=((x0+x1)/2)*sc;
      fig.scrollTo({left:Math.max(0,mid-fig.clientWidth/2),behavior:reduce?"auto":"smooth"});
    }
  }
  function go(k,seq){const p=i;i=(k+steps.length)%steps.length;t=(reduce||!playing)?MOVE:0;show(i,seq!==false&&(i===p+1||(p===steps.length-1&&i===0)));}
  function tick(ts){
    const s=steps[i];
    if(last!==null&&playing&&active){t+=ts-last; if(t>MOVE+(N.on?1400:holdFor(s))+(i===steps.length-1?2600:0)&&(!N.on||spoken)){go(i+1);}}
    last=ts;
    if(s.move&&t<MOVE+500){const p=document.getElementById(s.move+"-p"); if(p){const L=p.getTotalLength(),f=Math.min(1,t/MOVE),e=1-Math.pow(1-f,4),q=p.getPointAtLength(L*e);
      dot.setAttribute("cx",q.x);dot.setAttribute("cy",q.y);dot.style.opacity=1;}}
    else dot.style.opacity=0;
    $("bar").style.width=(100*(i+Math.min(1,t/(MOVE+holdFor(s))))/steps.length)+"%";
    requestAnimationFrame(tick);
  }
  $("prev").onclick=()=>{user();go(i-1);}; $("next").onclick=()=>{user();go(i+1);};
  $("play").onclick=()=>{playing=!playing;$("play").textContent=playing?"Pause":"Play";panel.setAttribute("aria-live",playing?"off":"polite");};
  show(0); requestAnimationFrame(tick);
  return {start(){active=true;playing=!reduce;$("play").textContent=playing?"Pause":"Play";panel.setAttribute("aria-live",playing?"off":"polite");go(0,false);},
          stop(){active=false;playing=false;}, prev(){user();go(i-1);}, next(){user();go(i+1);}, again(){show(i);}};
}
const W={}; VIEWS.forEach(v=>W[v.id]=Walk(v.id,v.key,v.steps,v.rc));
const ids=VIEWS.map(v=>v.id); let cur=null;
function route(){
  N.stop();
  let v=location.hash.slice(1); if(!ids.includes(v))v=ids[0];
  ids.forEach(n=>{document.getElementById("v-"+n).hidden=n!==v;document.querySelector('.tabs a[href="#'+n+'"]').setAttribute("aria-current",n===v?"true":"false");});
  Object.entries(W).forEach(([n,w])=>n===v?w.start():w.stop()); cur=v;
}
document.addEventListener("keydown",e=>{if(e.altKey||e.metaKey||e.ctrlKey)return; if(e.key==="ArrowRight"){W[cur].next();e.preventDefault();} if(e.key==="ArrowLeft"){W[cur].prev();e.preventDefault();}});
window.addEventListener("hashchange",route); route();
const nb=document.getElementById("narr");
nb.onclick=()=>{N.on=!N.on; nb.setAttribute("aria-pressed",N.on);
  nb.querySelector("span").textContent=N.on?"Narration on":"Turn on narration";
  if(N.on){N.pick(); W[cur].again();} else N.stop();};
})();
