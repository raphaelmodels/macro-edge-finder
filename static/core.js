"use strict";
/* Outils communs, état, sauvegarde automatique, navigation. */
const $=s=>document.querySelector(s),CC=["USD","EUR","GBP","JPY","CHF","CAD","AUD","NZD"];
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ls={g(k,d){try{return JSON.parse(localStorage.getItem(k))??d}catch{return d}},s(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch{}}};
const f=(x,d=1)=>x==null||!isFinite(x)?"–":x.toLocaleString("fr-FR",{minimumFractionDigits:d,maximumFractionDigits:d}).replace("-","−");
const sg=(x,d=1)=>{if(x==null||!isFinite(x))return"–";const t=f(x,d);return/^−?[0,]+$/.test(t)?t.replace("−",""):(x>0?"+":"")+t};
const nf=x=>x==null?"":String(+(+x).toFixed(4)).replace(".",",").replace("-","−");
const pn=s=>{if(s==null||String(s).trim()==="")return null;const x=parseFloat(String(s).replace(/[\s\u202f\u00a0%]/g,"").replace("−","-").replace(",","."));return isFinite(x)?x:null};
const frn=s=>String(s??"–").replace(/(\d)\.(\d)/g,"$1,$2").replace(/(^|[\s(])-(?=\d)/g,"$1−"),rw=s=>esc(frn(s));
const px=(p,x)=>f(x,p.length!==6?0:p.endsWith("JPY")?3:5);
const cl=x=>x>0?"up":x<0?"dn":"";
const fmtP=p=>/^[A-Z]{6}$/.test(p)?p.slice(0,3)+"/"+p.slice(3):esc(p);
const all=()=>D?.board?[...D.board.indices,...D.board.pairs]:[];
const asset=p=>all().find(x=>x.pair===p);
const iso=d=>{const x=new Date(d);return x.getFullYear()+"-"+String(x.getMonth()+1).padStart(2,"0")+"-"+String(x.getDate()).padStart(2,"0")};
const D8=s=>new Date(String(s).length<11?s+"T12:00:00":s);
const day=s=>s?D8(s).toLocaleDateString("fr-FR",{day:"numeric",month:"short"}):"–";
const dlong=s=>D8(s).toLocaleDateString("fr-FR",{weekday:"long",day:"numeric",month:"long",year:"numeric"});
const hm=s=>new Date(s).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"}).replace(":"," h ");
const bar=(v,max,w=120)=>{const a=Math.min(1,Math.abs(v||0)/max)*50;return `<span class="bar" style="width:${w}px"><i class="${v>=0?"p":"n"}" style="width:${a}%"></i></span>`};
const cellBg=(v,m=2)=>{const a=(Math.min(1,Math.abs(v)/m)*.5).toFixed(2),c=`rgba(var(--${v>=0?"upC":"dnC"}),${a})`;return `background:linear-gradient(${c},${c}),rgb(var(--mid))`};
const HN={CT:"Court terme",MT:"Moyen terme",LT:"Long terme"},HD={CT:"quelques jours à 2 semaines",MT:"2 semaines à 3 mois",LT:"3 mois et plus"};
const bOf=s=>s==null?null:s>=2.5?"bull":s<=-2.5?"bear":"neutre";
const BN={bull:["u","▲","Bullish"],bear:["d","▼","Bearish"],neutre:["","●","Neutre"]};
const bias=(b,txt)=>b?`<span class="bias ${BN[b][0]}"><span aria-hidden="true">${BN[b][1]}</span>${txt??BN[b][2]}</span>`:`<span class="mut">–</span>`;
/* semaine ISO */
const monday=d=>{const x=new Date(d);x.setHours(12,0,0,0);x.setDate(x.getDate()-(x.getDay()+6)%7);return x};
const wkId=d=>{const m=monday(d),t=new Date(m);t.setDate(t.getDate()+3);const j=monday(new Date(t.getFullYear(),0,4));return t.getFullYear()+"-S"+String(Math.round((m-j)/6048e5)+1).padStart(2,"0")};
const wkMon=id=>{const[y,w]=id.split("-S").map(Number),m=monday(new Date(y,0,4,12));m.setDate(m.getDate()+(w-1)*7);return m};
const addD=(d,n)=>{const x=new Date(d);x.setDate(x.getDate()+n);return x};
const wkName=id=>{const m=wkMon(id),v=addD(m,4);return `Semaine du ${m.toLocaleDateString("fr-FR",{day:"numeric",month:m.getMonth()===v.getMonth()?undefined:"long"})} au ${v.toLocaleDateString("fr-FR",{day:"numeric",month:"long",year:"numeric"})}`.replace(/\b1(?= [a-zéû]|$| au)/g,"1er")};

let D=null,N={event:{},thesis:{},trade:{},week:{},bpcve:{}},down=0,route=[],dirtyW=false;
let sel=ls.g("sel",null),only=ls.g("only",false),fc=ls.g("fc",""),imp=ls.g("imp","High");
if(ls.g("look",0)<10){ls.s("theme","light");ls.s("look",10)}
document.documentElement.dataset.theme=ls.g("theme","light");
async function api(u,b){const r=await fetch(u,b===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b),keepalive:JSON.stringify(b).length<6e4});const j=await r.json();if(!r.ok)throw Error(j.error);return j}
let tT;const toast=t=>{const e=$("#toast");e.textContent=t;e.style.display="block";clearTimeout(tT);tT=setTimeout(()=>e.style.display="none",3200)};

/* ---- sauvegarde automatique : une file par fiche, réessai tant que l'app ne répond pas ---- */
const Q=new Map();let qT,saving=false;
function touch(kind,id){if(!N[kind][id]){N[kind][id]=draft}const v=N[kind][id];v.upd=Date.now();Q.set(kind+"\n"+id,[kind,id]);clearTimeout(qT);qT=setTimeout(flush,500);live()}
async function flush(){if(saving)return;saving=true;clearTimeout(qT);
 for(const[k,[kind,id]]of[...Q]){const v=N[kind][id];if(!v){Q.delete(k);continue}const u=v.upd;try{await api("/api/note",{kind,id,v});if(N[kind][id]?.upd===u)Q.delete(k)}catch{break}}
 saving=false;if(Q.size)qT=setTimeout(flush,3000);live()}
async function del(kind,id){const v=N[kind][id];delete N[kind][id];Q.delete(kind+"\n"+id);try{await api("/api/note/delete",{kind,id})}catch{N[kind][id]=v;toast("Suppression impossible : l'app ne répond pas.");return false}return true}
addEventListener("beforeunload",e=>{if(Q.size){flush();e.preventDefault()}});

/* ---- liaison des champs : data-f="chemin" sur les champs, data-set="chemin=valeur" sur les boutons ---- */
let cur=null,draft=null; // fiche ouverte {kind,id} ; draft = fiche pas encore commencée, rien n'est enregistré tant qu'on n'écrit pas
const obj=()=>cur&&(N[cur.kind][cur.id]??draft);
const open_=(kind,id,make)=>{cur={kind,id};draft=N[kind][id]?null:make();return obj()};
const at=(o,p)=>p.split(".").reduce((a,k)=>a?.[k],o);
const put=(o,p,v)=>{const k=p.split("."),l=k.pop();let a=o;for(const x of k)a=a[x]??={};a[l]=v};
const val_=p=>at(obj(),p)??"";
const inp=(p,ph="",x="")=>`<input type="text" data-f="${p}" value="${esc(val_(p))}" placeholder="${esc(ph)}" ${x}>`;
const area=(p,ph="",x="")=>`<textarea data-f="${p}" placeholder="${esc(ph)}" ${x}>${esc(val_(p))}</textarea>`;
const fld=(lab,html,hint="")=>`<label class="f"><span>${lab}</span>${html}${hint?`<small>${hint}</small>`:""}</label>`;
const seg=(p,opts,lab="")=>`<span class="seg" role="group" aria-label="${esc(lab)}">${opts.map(([v,t,c=""])=>`<button type="button" class="${c}" data-set="${p}=${v}" aria-pressed="${String(val_(p))===String(v)}">${t}</button>`).join("")}</span>`;
const pick=(p,opts)=>`<select data-f="${p}">${opts.map(([v,t])=>`<option value="${esc(v)}" ${String(val_(p))===String(v)?"selected":""}>${esc(t)}</option>`).join("")}</select>`;

/* ---- infobulle et courbes ---- */
document.addEventListener("pointermove",e=>{const b=$("#tip"),t=e.target.closest?.("[data-t]"),s=e.target.closest?.("svg.ln");
 document.querySelectorAll("svg.ln .cx").forEach(c=>c.setAttribute("visibility","hidden"));
 if(s&&charts[s.id]){const c=charts[s.id],r=s.getBoundingClientRect(),n=c.labels.length,i=Math.max(0,Math.min(n-1,Math.round(((e.clientX-r.left)/r.width*c.W-(c.L??54))/(c.W-(c.L??54)-(c.R??8))*(n-1)))),q=s.querySelector(".cx");
  q.setAttribute("x1",c.X(i));q.setAttribute("x2",c.X(i));q.setAttribute("visibility","visible");b.textContent=c.tip?c.tip(i):c.labels[i]+" : "+c.series.map(z=>(c.series.length>1?z.n+" ":"")+c.fmt(z.v[i])).join(", ")}
 else if(t)b.textContent=t.dataset.t;else{b.style.display="none";return}
 b.style.display="block";const r=b.getBoundingClientRect();b.style.left=Math.max(6,Math.min(innerWidth-r.width-8,e.clientX+14))+"px";b.style.top=(e.clientY+r.height+22>innerHeight?e.clientY-r.height-10:e.clientY+16)+"px"});
let charts={};
function line(id,series,labels,{h=170,fmt=x=>f(x,2),zero=false}={}){const W=600,L=54,R=8,T=10,B=22,al=series.flatMap(s=>s.v).filter(x=>x!=null);
 let lo=Math.min(...al),hi=Math.max(...al);if(zero){lo=Math.min(0,lo);hi=Math.max(0,hi)}if(hi===lo){hi+=1;lo-=1}
 const n=labels.length,X=i=>L+(W-L-R)*(n<2?0:i/(n-1)),Y=v=>T+(h-T-B)*(1-(v-lo)/(hi-lo));charts[id]={series,labels,fmt,X,W};
 return `<svg id="${id}" class="ln" viewBox="0 0 ${W} ${h}" style="width:100%;display:block" role="img" aria-label="${esc(series.map(s=>s.n).join(", "))}">`+
 [lo,(lo+hi)/2,hi].map(v=>`<line x1="${L}" x2="${W-R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${L-6}" y="${Y(v)+4}" text-anchor="end">${fmt(v)}</text>`).join("")+
 `<text x="${L}" y="${h-5}">${esc(labels[0])}</text><text x="${W-R}" y="${h-5}" text-anchor="end">${esc(labels[n-1])}</text>`+
 series.map(s=>`<path d="${s.v.map((v,i)=>(i?"L":"M")+X(i).toFixed(1)+" "+Y(v).toFixed(1)).join("")}" fill="none" stroke="${s.c}" stroke-width="2" stroke-linejoin="round"/>`).join("")+
 `<line class="cx" y1="${T}" y2="${h-B}" stroke="var(--ink2)" visibility="hidden"/><rect x="${L}" y="0" width="${W-L-R}" height="${h}" fill="transparent"/></svg>`}

const wait=t=>`<div class="card empty">${t}</div>`;
const srcErr=(...ids)=>{const m=D.status.filter(s=>ids.includes(s.id)&&s.err&&(s.state==="absent"||s.state==="ancien"));return m.length?`<p class="note sm">${m.map(s=>esc(s.label)+" : "+esc(s.err)+(s.t?`. Dernières données : ${ago(s.t)}.`:".")).join("<br>")}</p>`:""};
const ago=t=>{const s=Math.max(0,D.now-t);return s<90?"à l'instant":s<5400?`il y a ${Math.round(s/60)} min`:s<129600?`il y a ${Math.round(s/3600)} h`:`il y a ${Math.round(s/86400)} j`};
const need=()=>D.board?null:wait(D.calc_err?esc(D.calc_err):D.status[0].err?`Pas de prix pour l'instant : ${esc(D.status[0].err)}. Nouvel essai automatique.`:"Premier chargement : les prix arrivent en quelques secondes, les indicateurs éco en 1 à 2 minutes.");
const head=(t,p="",a="")=>`<div class="head"><div><h1>${t}</h1>${p?`<p>${p}</p>`:""}</div>${a?`<div class="acts">${a}</div>`:""}</div>`;

/* ---- texte et PDF : une fiche = [titre, sous-titre, [[rubrique, texte], …]] ---- */
const docText=([t,s,b])=>[t,s,...b.filter(x=>x[1]).map(([h,x])=>"\n"+h+"\n"+x)].filter(x=>x!=null&&x!=="").join("\n");
function printDoc([t,s,b]){$("#print").innerHTML=`<h1>${esc(t)}</h1><p class="s">${esc(s)}</p>`+b.filter(x=>x[1]).map(([h,x])=>`<h2>${esc(h)}</h2><p>${esc(x)}</p>`).join("");const o=document.title;document.title=t.replace(/[\/:]/g,"-");window.print();document.title=o}
async function copy(t){try{await navigator.clipboard.writeText(t)}catch{const a=document.createElement("textarea");a.value=t;document.body.append(a);a.select();document.execCommand("copy");a.remove()}toast("Texte copié.")}
function download(name,text,type){const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([text],{type}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)}

/* ---- navigation ---- */
const go=(...p)=>{location.hash="#/"+p.map(encodeURIComponent).join("/")},href=(...p)=>"#/"+p.map(encodeURIComponent).join("/");
const NAV=[["Mon carnet",[["semaine","Semaine"],["bpcve","BPCVE"],["theses","Thèses"],["brief","Brief"],["journal","Journal"],["weekly","Weekly"]]],
 ["Marchés",[["scores","Scores"],["graphique","Graphique"],["marches","Marchés"],["tendance","Tendance"],["micro","Micro"],["saisons","Saisons"],["cot","COT"],["macro","Macro"],["fx","FX"],["commodities","Commodities"],["divergences","Divergences"]]],
 ["Actualité",[["infos","Infos"],["annonces","Calendrier"]]]];
const NOF={devises:"scores",memo:"bpcve"};
const WIDE=["brief","graphique","marches","tendance","micro","saisons","cot","macro","fx","commodities","divergences","infos"],ALIAS={positions:"cot",calendrier:"annonces"};
const VIEW={},ACT={};
function render(top){if(!D)return;charts={};cur=null;
 route=location.hash.slice(2).split("/").filter(Boolean).map(decodeURIComponent);if(ALIAS[route[0]])route[0]=ALIAS[route[0]];if(!VIEW[route[0]])route=["semaine"];document.body.classList.toggle("term",WIDE.includes(route[0]));
 const todo=typeof todos==="function"?todos().length:0;
 const mk=["scores","devises"].includes(route[0]),lk=(L,on)=>L.map(([k,n])=>`<a href="#/${k}" ${on(k)?'aria-current="page"':""}>${n}</a>`).join("");
 $("#nav").innerHTML=NAV.map(([g,L])=>`<span role="group" aria-label="${g}">${L.map(([k,n])=>`<a href="#/${k}" ${k===(NOF[route[0]]??route[0])?'aria-current="page"':""}>${n}${k==="semaine"&&todo?`<b data-t="À faire">${todo}</b>`:""}</a>`).join("")}</span>`).join("");
 $("#sub").innerHTML=mk?lk([["scores","Par actif"],["devises","Par devise"]],k=>k===route[0]):"";document.querySelectorAll("[data-theme-set]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.themeSet===document.documentElement.dataset.theme)));if(top!==false)$("#nav [aria-current]")?.scrollIntoView({block:"nearest",inline:"nearest"});$("#menu").open=false;
 $("#mkt").innerHTML=!mk?"":Object.entries(D.board?.mkt||{}).map(([k,v])=>`<span><span class="mut">${esc(k==="OR"?"Or":k)}</span> <b>${f(v.last,v.last<1000?2:0)}</b> <span class="${cl(v.chg)}">${sg(v.chg,2)} %</span></span>`).join("");
 const m=$("#main"),y=scrollY,keep=[...m.querySelectorAll(".scroll")].map(e=>[e.scrollLeft,e.scrollTop]),op=Object.fromEntries([...m.querySelectorAll("details")].map((e,i)=>[route[0]+(e.dataset.k??i),e.open])),fp=document.activeElement?.closest?.("#main")&&(document.activeElement.dataset.p||document.activeElement.dataset.set);
 try{m.innerHTML=(typeof guide==="function"?guide(route):"")+VIEW[route[0]](...route.slice(1))}catch(e){console.error(e);m.innerHTML=wait("Cet écran n'a pas pu s'afficher. Tes fiches sont intactes ; change de rubrique ou relance l'app.")}
 if(top)scrollTo(0,0);else{m.querySelectorAll(".scroll").forEach((e,i)=>{if(keep[i]){e.scrollLeft=keep[i][0];e.scrollTop=keep[i][1]}});m.querySelectorAll("details").forEach((e,i)=>{const o=op[route[0]+(e.dataset.k??i)];if(o!=null)e.open=o});scrollTo(0,y);
  if(fp)[...m.querySelectorAll("[data-p],[data-set]")].find(x=>(x.dataset.p||x.dataset.set)===fp)?.focus({preventScroll:true})}
 live()}
let appV=null,upding=false;
function updBar(){const a=D.app,n=a?.new,b=$("#upd");if(!a||upding)return;const h=n?`<span><b>Nouvelle version prête.</b> ${esc([].concat(n.notes||[]).join(" "))}</span><button ${act("update")}>Mettre à jour</button>`:"";if(b.dataset.h!==h){b.dataset.h=h;b.innerHTML=h}}
async function doUpdate(){await flush();if(Q.size){toast("Une fiche n'est pas encore enregistrée. Réessaie dans quelques secondes.");return}
 const b=$("#upd");upding=true;b.textContent="Mise à jour en cours, la page va se recharger…";
 try{await api("/api/update",{})}catch(e){upding=false;b.dataset.h="";toast("La mise à jour a échoué. Ta version actuelle est intacte.");return}
 for(let i=0;i<40;i++){await new Promise(r=>setTimeout(r,700));try{if((await api("/api/ping")).version!==appV){location.reload();return}}catch{}}
 b.textContent="L'app n'a pas redémarré : relance-la depuis le Bureau. Ton carnet est intact."}
function live(){const e=$("#live");if(!D)return;updBar();e.classList.toggle("alert",down>1);if(down>1){e.textContent=Q.size?"App arrêtée : relance-la, tes dernières modifications seront alors enregistrées":"App arrêtée : relance-la";return}
 const p=D.status[0],b=D.status.filter(s=>s.busy).length;e.textContent=(Q.size?"Enregistrement… ":cur?"Enregistré. ":"")+(p.t?`Prix ${ago(p.t)}`:"Prix en attente")+(b?`, ${b} source${b>1?"s":""} en cours`:"")}
const typing=()=>{const a=document.activeElement;return a?.closest?.("#main")&&/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)&&a.type!=="checkbox"};
let sig="",T=null,tBusy=false;
/* pages de marché : un seul bloc de données, relu quand le serveur annonce du neuf */
async function loadT(){if(tBusy||!D||T&&T.v===D.tver+"."+D.ver)return;tBusy=true;try{const v=D.tver+"."+D.ver,t=await api("/api/term");t.v=v;T=t}catch(e){console.error(e)}tBusy=false}
async function poll(){try{const d=await api("/api/state");if(!D)N=await api("/api/notes");D=d;if(!upding)await loadT();if(appV===null)appV=d.app?.version;else if(!upding&&d.app?.version!==appV&&!Q.size&&!typing()){location.reload();return}const back=down>1;down=0;
 const s=JSON.stringify([D.ver,T?.ver,D.status.map(x=>[x.state,x.busy,x.err]),!!D.val,D.ann.length,Math.floor(D.now/60)]);
 if((s!==sig||back)&&!typing()&&!dirtyW){sig=s;render()}else live();if(back&&Q.size)flush()}catch(e){if(D)down++;else $("#live").textContent="L'app ne répond pas : relance-la";try{live()}catch(x){console.error(x)}}
 finally{setTimeout(poll,D?.board?10000:2500)}}
addEventListener("hashchange",()=>{dirtyW=false;render(true)});

document.addEventListener("input",e=>{const t=e.target;if(t.dataset.f&&cur){put(obj(),t.dataset.f,t.value);touch(cur.kind,cur.id);if(typeof derive==="function")derive()}
 else if(t.dataset.w){t.nextElementSibling.value=t.value;dirtyW=true;$("#msg").textContent="Clique sur Appliquer pour recalculer."}});
document.addEventListener("change",e=>{const t=e.target,i=t.id;if(t.dataset.f&&t.tagName==="SELECT"){t.blur();render();return}
 if(i==="only"){only=t.checked;ls.s("only",only)}else if(i==="fc"){fc=t.value;ls.s("fc",fc)}else if(i==="imp"){imp=t.value;ls.s("imp",imp)}else return;t.blur();render()});
document.addEventListener("click",async e=>{const q=s=>e.target.closest(s);let t;
 if((t=q("[data-set]"))&&cur){const[p,v]=t.dataset.set.split(/=(.*)/s);put(obj(),p,String(at(obj(),p)??"")===v?"":v);touch(cur.kind,cur.id);render();return}
 if(t=q("[data-act]")){const[a,...r]=JSON.parse(t.dataset.act);await ACT[a]?.(...r);return}
 if(t=q("tr[data-go]")){location.hash=t.dataset.go;return}
 if(t=q("[data-p]")){sel=t.dataset.p;ls.s("sel",sel);if(route[0]!=="scores"){go("scores");return}render();if(innerWidth<=1020)$("#det")?.scrollIntoView();return}
 const i=e.target.id;
 if(i==="ref"){$("#live").textContent="Actualisation…";try{await api("/api/refresh",{})}catch{}}
 if(t=q("[data-theme-set]")){const c=t.dataset.themeSet;document.documentElement.dataset.theme=c;ls.s("theme",c);render()}
 if(i==="quit"){await flush();if(Q.size){toast("Une fiche n'est pas encore enregistrée. Réessaie dans quelques secondes.");return}try{await api("/api/quit",{})}catch{}document.body.innerHTML='<div class="empty">App arrêtée. Tu peux fermer cette fenêtre.</div>';window.close()}});
document.addEventListener("keydown",e=>{if(e.key==="Enter"&&(e.target.dataset?.p||e.target.dataset?.go))e.target.click()});
const act=(...a)=>`data-act="${esc(JSON.stringify(a))}"`;
ACT.update=doUpdate;
document.addEventListener("click",e=>{const m=$("#menu");if(m?.open&&!e.target.closest("#menu"))m.open=false});
