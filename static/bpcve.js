"use strict";
/* Méthode BPCVE de Finova, une fois par semaine : un écran par lettre, puis la page de synthèse. */
const BW=[["B","Biais","Construis ton scénario macro de la semaine, puis choisis ton camp devise par devise."],
 ["P","Pricing","Ce que le marché a déjà mis dans les prix. Sans écart entre ta vue et le prix, il n'y a pas de trade."],
 ["C","Catalyseur","Ce qui peut faire bouger le marché cette semaine, et dans quel sens tu l'attends."],
 ["V","Véhicule","L'actif qui exprime le mieux ton scénario. Un à trois, pas plus."],
 ["E","Exécution","Ton entrée, ton risque, et le niveau qui te donne tort."]];
const isW=w=>/^\d{4}-S\d\d$/.test(w||""),curW=()=>{const d=new Date();return wkId([0,6].includes(d.getDay())?addD(d,2):d)};
const bv=o=>Object.entries(o?.v||{}).filter(([,x])=>x?.a?.trim()).sort((a,b)=>a[0]-b[0]);
const tx=(...x)=>x.every(s=>String(s||"").trim());
const bwDone=(o,k)=>{if(!o)return false;const V=bv(o);return{B:tx(o.story)&&Object.values(o.bias||{}).some(Boolean),P:tx(o.priced,o.gap),C:tx(o.key)||Object.values(o.ev||{}).some(e=>e?.on),
 V:V.some(([,x])=>x.bias),E:V.length>0&&V.every(([,x])=>pn(x.stop)!=null&&tx(x.inval))}[k]};
const bwN=o=>BW.filter(([k])=>bwDone(o,k)).length;
const bwEv=(w,o)=>EVS().filter(e=>wkId(e.t)===w||o?.ev?.[e.id]?.on);
/* une ligne par lettre, pour la page Semaine et la synthèse */
function bwLine(o,k){if(!o)return"";const V=bv(o),b=s=>Object.entries(o.bias||{}).filter(x=>x[1]===s).map(x=>x[0]);
 if(k==="B")return[b("bull").length&&"Bullish "+b("bull").join(", "),b("bear").length&&"Bearish "+b("bear").join(", ")].filter(Boolean).join(". ")||(o.story||"").split("\n")[0];
 if(k==="P")return(o.gap||o.priced||"").split("\n")[0];
 if(k==="C"){const n=Object.entries(o.ev||{}).filter(x=>x[1]?.on).map(x=>evOf(x[0])?.title).filter(Boolean);return n.slice(0,2).join(", ")+(n.length>2?` et ${n.length-2} de plus`:"")||(o.key||"").split("\n")[0]}
 if(k==="V")return V.map(([,x])=>`${fmtN(x.a)}${x.bias?" "+BN[x.bias][2].toLowerCase():""}`).join(", ");
 return V.filter(([,x])=>pn(x.stop)!=null).map(([,x])=>`${fmtN(x.a)} stop ${x.stop}`).join(", ")}
const bwRail=(w,l,o)=>`<nav class="rail" aria-label="Les cinq étapes">${BW.map(([k,n])=>`<a href="${href("bpcve",w,k)}" class="${bwDone(o,k)?"done":""}" data-bw="${k}" ${k===l?'aria-current="step"':""}><b>${k}</b><span>${n}</span></a>`).join("")}</nav>`;
const why=(a,ph)=>`<input type="text" data-f="${a}" value="${esc(val_(a))}" placeholder="${esc(ph)}" aria-label="Pourquoi">`;

const BF={
 B:(w,o)=>{const B=D.board,pv=N.bpcve[prevW(w)],rk=B?[...CC].sort((a,b)=>B.ccy[b].C-B.ccy[a].C):CC;
  const row=(a,s,lab=a)=>`<div class="bc"><b>${lab}</b>${seg("bias."+a,BS.map(([v,t,c])=>[v,`<span aria-hidden="true">${t.split(" ")[0]}</span><span class="vh">${t}</span>`,c]),"Biais "+lab)}${why("why."+a,"Pourquoi")}<span class="mut sm" data-t="Ce que disent les données">${s}</span></div>`;
  return[`${pv&&!tx(o.story)&&!Object.keys(o.bias||{}).length?`<p><button ${act("bwCopy",w)}>Repartir de la semaine dernière</button></p>`:""}
  <div class="lab">Régime de marché</div>${seg("regime",[["on","Risk-on"],["neutre","Entre les deux"],["off","Risk-off"]],"Régime de marché")}
  ${fld("Mon scénario macro",area("story","L'histoire de la semaine en 3 phrases : ce qui domine, et où ça mène."))}
  <div class="g2">${fld("Croissance",area("growth","Qui accélère, qui ralentit ?"))}${fld("Inflation",area("infl","Où est-elle encore trop haute ?"))}${fld("Banques centrales",area("cb","Qui est hawkish, qui est dovish ?"))}${fld("Ce qui me ferait changer d'avis",area("flip","Le chiffre ou l'événement qui casse le scénario."))}</div>
  <h2 class="mt">Mon biais, devise par devise</h2><p class="mut sm">Laisse vide ce sur quoi tu n'as pas d'avis.</p>
  ${CC.map(c=>row(c,B?`score ${sg(B.ccy[c].C)}`:"")).join("")}${(B?.indices||[]).map(p=>row(p.pair,`score ${sg(p.score)}`,fmtP(p.pair))).join("")}`,
  B?`<h2>Ce que disent les données</h2>${B.regime?`<p>Régime : <b>${esc(B.regime.label.toLowerCase())}</b><br><span class="mut sm">${esc(frn(B.regime.parts.join(", ")))}</span></p>`:""}<h3>De la plus forte à la plus faible</h3><div class="rank">${rk.map(c=>`<div><b>${c}</b>${bar(B.ccy[c].C,1.5)}<b class="${cl(B.ccy[c].C)}">${sg(B.ccy[c].C)}</b></div>`).join("")}</div>
  <h3>En chiffres</h3><div class="scroll"><table class="sm"><thead><tr><th class="l"></th><th>Taux</th><th>Inflation</th><th>PIB</th></tr></thead><tbody>${rk.map(c=>`<tr><td class="l">${c}</td><td>${f(B.rates[c]?.rate,2)}</td><td>${f(B.macro.cpi[c]?.v,1)}</td><td>${f(B.macro.gdp[c]?.v,1)}</td></tr>`).join("")}</tbody></table></div><p class="mut sm">En %. <a href="#/macro">Tout voir</a></p>`:""]},
 P:(w,o)=>{const B=D.board,mine=CC.filter(c=>["bull","bear"].includes(o.bias?.[c])),L=mine.length?mine:CC;
  return[`${fld("Ce que le marché a déjà intégré",area("priced","Hausses ou baisses de taux attendues, positionnement, mouvement déjà fait."))}
  ${fld("Où ma vue diffère du prix",area("gap","Le marché pense que… Moi je pense que… parce que…"))}
  ${fld("Ce qui surprendrait le plus",area("surp","Le résultat que presque personne n'attend."))}
  ${fld("Combien de chemin reste-t-il ?",area("room","Le mouvement est-il déjà fait, ou à peine commencé ?"))}`,
  B?`<h2>Ce qui est déjà dans le trade</h2><p class="mut sm">${mine.length?"Les devises de ton biais.":"Toutes les devises : choisis d'abord ton biais pour filtrer."}</p>
  <div class="scroll"><table class="sm"><thead><tr><th class="l"></th><th data-t="Dernier geste de la banque centrale">Dernier geste</th><th>Réunion</th><th data-t="Place du positionnement spéculatif sur 3 ans : 100 = très acheteur">Spéculateurs</th></tr></thead><tbody>${L.map(c=>{const r=B.rates[c],k=B.cot[c];return `<tr><td class="l"><b>${c}</b></td><td>${r&&r.prev!=null?sg((r.rate-r.prev)*100,0)+" pb":"–"}</td><td>${r?.next?day(r.next):"–"}</td><td>${k?f(k.pct,0)+" / 100":"–"}${k?.crowd?` <span class="tag">extrême</span>`:""}</td></tr>`}).join("")}</tbody></table></div>
  <h3>Les paires sur un mois</h3>${B.pairs.filter(p=>mine.length>1?mine.includes(p.pair.slice(0,3))&&mine.includes(p.pair.slice(3)):p.pair.includes("USD")&&(!mine.length||p.pair.includes(mine[0])||mine[0]==="USD")).slice(0,8).map(p=>{const s=p.spark,v=s.length>21?(s.at(-1)/s.at(-22)-1)*100:null;return `<div class="kv"><span>${fmtP(p.pair)}</span><span class="${cl(v)}">${v==null?"–":sg(v,1)+" %"}</span><span class="mut">${p.retail?f(p.retail.long,0)+" % des particuliers acheteurs":""}</span></div>`}).join("")||`<p class="mut sm">–</p>`}
  ${typeof fedLine==="function"&&fedLine()?`<h3>Ce que le marché price pour la Fed</h3><p>${fedLine()}</p>`:""}<p class="mut sm">Calculé avec les futures Fed funds. Pour les autres banques centrales, l'app n'a pas de source gratuite : regarde les taux 2 ans.</p>`:""]},
 C:(w,o)=>{const E=bwEv(w,o),hi=E.filter(e=>e.imp!=="Medium"||o.ev?.[e.id]?.on),md=E.filter(e=>!hi.includes(e)),row=e=>{const on=!!o.ev?.[e.id]?.on;return `<div class="ce ${on?"on":""}"><label><input type="checkbox" data-bev="${esc(e.id)}" ${on?"checked":""}> <b>${esc(e.title)}</b><span class="mut sm">${esc([whenA(e),e.ccy,leadTxt(e)].filter(Boolean).join(", "))}</span></label>${on?`${area(`ev.${e.id}.x`,"Ce que j'attends, et ce que je fais si ça surprend.",`aria-label="Ce que j'attends" style="min-height:62px"`)}<a class="sm" href="${href("annonces",e.id)}">Écrire les trois scénarios</a>`:""}</div>`};
  return[`${fld("Le catalyseur qui compte le plus",area("key","L'événement qui peut déclencher ton scénario, et pourquoi lui."))}
  <h2 class="mt">Les annonces de la semaine</h2><p class="mut sm">Coche celles qui comptent pour ton scénario.</p>${hi.map(row).join("")||`<p class="mut">Aucune grosse annonce cette semaine.</p>`}
  ${md.length?`<details data-k="md"><summary>${md.length} annonce${md.length>1?"s":""} d'impact moyen</summary>${md.map(row).join("")}</details>`:""}
  ${fld("Hors calendrier",area("other","Discours, géopolitique, matières premières, résultats d'entreprises…"))}`,
  `<h2>Rappel de ton biais</h2><p>${esc(bwLine(o,"B"))||`<span class="mut">Pas encore écrit.</span>`}</p>${tx(o.gap)?`<h3>L'écart que tu vois</h3><p class="pre">${esc(o.gap)}</p>`:""}<h3>Tout le calendrier</h3><p><a href="${href("annonces",w)}">Voir les annonces de la semaine</a></p>`]},
 V:(w,o)=>{const B=D.board,b=s=>CC.filter(c=>o.bias?.[c]===s),P=(B?.pairs||[]).flatMap(p=>{const x=p.pair.slice(0,3),y=p.pair.slice(3);return b("bull").includes(x)&&b("bear").includes(y)?[[p,"bull"]]:b("bear").includes(x)&&b("bull").includes(y)?[[p,"bear"]]:[]}).concat((B?.indices||[]).filter(p=>["bull","bear"].includes(o.bias?.[p.pair])).map(p=>[p,o.bias[p.pair]])).sort((m,n)=>n[0].score*(n[1]==="bull"?1:-1)-m[0].score*(m[1]==="bull"?1:-1));
  const n=Math.min(3,Math.max(1,o.n||1,...bv(o).map(x=>+x[0]+1))),used=bv(o).map(x=>ak(x[1].a));
  return[`${[...Array(n).keys()].map(i=>`<div class="veh"><h2>${["Mon idée principale","Deuxième idée","Troisième idée"][i]}</h2>${fld("Actif",inp(`v.${i}.a`,"EUR/USD, S&P 500, Or…",'list="assets"'))}
   <div class="row" style="gap:14px 24px;margin-top:16px"><div><div class="lab">Sens</div>${seg(`v.${i}.bias`,BS.filter(x=>x[0]!=="neutre"),"Sens")}</div><div><div class="lab">Horizon</div>${seg(`v.${i}.h`,HS,"Horizon")}</div></div>
   ${fld("Pourquoi cet actif",area(`v.${i}.why`,"Pourquoi lui plutôt qu'un autre : écart de taux, tendance, liquidité, corrélation."))}</div>`).join("")}${assetList()}
   ${n<3?`<p><button ${act("bwMore",n+1)}>Ajouter une idée</button></p>`:""}${fld("Ce que j'écarte",area("skip","Les actifs que tu laisses de côté cette semaine, et pourquoi."))}`,
  `<h2>Ce que ton biais propose</h2>${P.length?`<p class="mut sm">Devises bullish contre devises bearish. En premier, là où les données sont le plus d'accord avec toi.</p><ul class="todo-list">${P.slice(0,6).map(([p,s])=>`<li><div class="prop"><span><b>${fmtP(p.pair)}</b> ${bias(s)}<br><span class="mut sm">Les données : ${esc(verdict(p).t.toLowerCase())} (${sg(p.score)})</span></span>${used.includes(p.pair)?`<span class="st ok">Retenu</span>`:`<button ${act("bwAdd",p.pair,s)}>Retenir</button>`}</div></li>`).join("")}</ul>`:`<p class="mut">Mets au moins une devise bullish et une bearish à l'étape Biais : les paires possibles s'afficheront ici.</p><p><a href="${href("bpcve",w,"B")}">Aller à Biais</a></p>`}`]},
 E:(w,o)=>{const V=bv(o),R=V.map(([,x])=>pn(x.risk)).filter(x=>x!=null);
  return[V.map(([i,x])=>{const p=asset(ak(x.a)),t=x.thesis&&N.thesis[x.thesis];return `<div class="veh"><div class="row" style="justify-content:space-between"><h2>${esc(fmtN(x.a))} ${x.bias?bias(x.bias):""}</h2>${t?`<a class="sm lk" href="${href("theses",x.thesis)}">Ouvrir la thèse</a>`:`<button ${act("bwThesis",w,i)}>En faire une thèse suivie</button>`}</div>
   <div class="g3">${fld("Entrée",inp(`v.${i}.entry`,p?px(p.pair,p.px):""))}${fld("Stop",inp(`v.${i}.stop`))}${fld("Objectif",inp(`v.${i}.target`))}${fld("Risque (% du compte)",inp(`v.${i}.risk`,"0,5"))}</div><p data-out="rr-${i}">${esc(rrTxt(x))}</p>
   ${fld("Déclencheur",area(`v.${i}.trig`,"Ce que je veux voir avant d'entrer : niveau, clôture, réaction à l'annonce."))}${fld("Niveau ou fait qui invalide",area(`v.${i}.inval`,"Si ça arrive, je sors sans discuter."))}${fld("Gestion de la position",area(`v.${i}.mng`,"Quand je réduis, quand je déplace le stop, quand je coupe avant une annonce."))}</div>`}).join("")||`<div class="empty">Choisis d'abord ton actif à l'étape Véhicule.<br><button class="pri" ${act("go","bpcve",w,"V")}>Aller à Véhicule</button></div>`,
  `<h2>Repères</h2>${V.map(([,x])=>asset(ak(x.a))).filter(Boolean).map(p=>`<h3>${fmtP(p.pair)}</h3><div class="kv"><span>Prix</span><b>${px(p.pair,p.px)}</b></div><div class="kv"><span data-t="Annualisée, mesurée sur les dernières séances">Volatilité</span><b>${p.vol!=null?f(p.vol,1)+" %":"–"}</b></div>`).join("")||`<p class="mut">Le prix et la volatilité de tes actifs s'afficheront ici.</p>`}
  <h3>Risque total de la semaine</h3><p class="big" data-out="tot">${R.length?nf(R.reduce((a,b)=>a+b,0))+" %":"–"}</p><p class="mut sm">Si toutes tes idées sont stoppées en même temps. Deux paires avec la même devise, c'est souvent le même pari.</p>`]}};

VIEW.bpcve=(w,l)=>{if(!isW(w))w=curW();const o0=N.bpcve[w];l=l==="S"||BW.some(x=>x[0]===l)?l:(BW.find(([k])=>!bwDone(o0,k))||["S"])[0];
 if(route[1]!==w||route[2]!==l){history.replaceState(null,"",href("bpcve",w,l));route=["bpcve",w,l]} // l'étape ne change que sur demande
 const o=open_("bpcve",w,()=>({created:Date.now()})),i=BW.findIndex(x=>x[0]===l),now=curW();
 const H=head("Mon BPCVE",wkName(w),`<button ${act("go","bpcve",prevW(w))}>Précédente</button>${w!==now?`<button ${act("go","bpcve",now)}>En cours</button>`:""}<button ${act("go","bpcve",wkId(addD(wkMon(w),7)))}>Suivante</button><button ${act("go","memo")}>Aide-mémoire</button><button class="${l==="S"?"pri":""}" ${act("go","bpcve",w,"S")}>Synthèse</button>`)+bwRail(w,l,o);
 if(l==="S")return H+synth(w,o);
 const[k,n,q]=BW[i],[L,R]=BF[k](w,o);
 return H+`<div class="split bw"><section class="card"><h2 class="big">${n}</h2><p class="mut">${q}</p>${memoL(k)}<div class="mt0">${L}</div>${memoCk(k)}
 <div class="row" style="justify-content:space-between;margin-top:34px">${i?`<button ${act("go","bpcve",w,BW[i-1][0])}>${BW[i-1][1]}</button>`:"<span></span>"}<button class="pri" ${act("go","bpcve",w,i<4?BW[i+1][0]:"S")}>${i<4?"Continuer vers "+BW[i+1][1]:"Voir la synthèse"}</button></div></section>${R?`<aside class="side">${R}</aside>`:""}</div>`};

function synth(w,o){const old=Object.keys(N.bpcve).filter(x=>x!==w&&isW(x)).sort().reverse(),[, ,S]=DOC.bpcve(w);
 return `<div class="split bw"><section class="card">${BW.map(([k,n])=>{const T=S.filter(x=>x[2]===k&&x[1]);return `<div class="bp ${bwDone(o,k)?"done":""}"><b aria-hidden="true">${k}</b><div><div class="row" style="justify-content:space-between"><h2>${n}</h2><a class="sm lk" href="${href("bpcve",w,k)}">${T.length?"Modifier":"Écrire"}</a></div>${T.map(([h,x])=>`<p class="pre"><span class="mut sm">${esc(h)}</span><br>${esc(x)}</p>`).join("")||`<p class="mut">Pas encore écrit.</p>`}</div></div>`}).join("")}</section>
 <aside class="side"><h2>${bwN(o)} étape${bwN(o)>1?"s":""} sur 5</h2><div class="row" style="margin:14px 0"><button class="pri" ${act("pdf","bpcve",w)}>Enregistrer en PDF</button><button ${act("copy","bpcve",w)}>Copier en texte</button>${N.bpcve[w]?`<button class="dng" ${act("rm","bpcve",w)}>Supprimer</button>`:""}</div>
 ${fld("Bilan de fin de semaine",area("rev","Quelle lettre était juste, laquelle t'a manqué ? Ce que tu gardes pour la semaine prochaine."))}
 ${old.length?`<h3>Mes autres semaines</h3><ul class="todo-list">${old.slice(0,12).map(x=>`<li><a href="${href("bpcve",x,"S")}"><b>${wkName(x)}</b><span class="mut sm">${bwN(N.bpcve[x])} sur 5</span></a></li>`).join("")}</ul>`:""}</aside></div>`}

/* bloc de la page Semaine */
const bwCard=w=>{const o=N.bpcve[w],n=bwN(o);return `<section class="card gap"><div class="row" style="justify-content:space-between"><h2>Mon BPCVE</h2><button class="${n?"link":"pri"}" ${act("go","bpcve",w,...(n===5?["S"]:[]))}>${n===5?"Voir la synthèse":n?"Continuer":"Commencer"}</button></div><div class="bwc">${BW.map(([k,t])=>`<a href="${href("bpcve",w,k)}" class="${bwDone(o,k)?"done":""}"><b>${k}</b><span><strong>${t}</strong><span class="mut sm">${esc(bwLine(o,k))||"À écrire"}</span></span></a>`).join("")}</div></section>`};

const bwDoc=w=>{const o=N.bpcve[w]??draft??{},V=bv(o);return["BPCVE de la semaine",wkName(w),[
 ["Régime",{on:"Risk-on",off:"Risk-off",neutre:"Entre les deux"}[o.regime],"B"],["Scénario macro",o.story,"B"],["Croissance",o.growth,"B"],["Inflation",o.infl,"B"],["Banques centrales",o.cb,"B"],
 ["Biais",Object.entries(o.bias||{}).filter(x=>x[1]).map(([c,b])=>`${c} : ${BN[b][2].toLowerCase()}${o.why?.[c]?`, ${o.why[c]}`:""}`).join("\n"),"B"],["Ce qui me ferait changer d'avis",o.flip,"B"],
 ["Déjà intégré",o.priced,"P"],["Ma vue contre le prix",o.gap,"P"],["La surprise",o.surp,"P"],["Le chemin restant",o.room,"P"],
 ["Le catalyseur principal",o.key,"C"],["Annonces suivies",Object.entries(o.ev||{}).filter(x=>x[1]?.on).map(([i,x])=>{const e=evOf(i);return e?`${whenA(e)}, ${e.title}${x.x?` : ${x.x}`:""}`:x.x}).filter(Boolean).join("\n"),"C"],["Hors calendrier",o.other,"C"],
 ["Actifs retenus",V.map(([,x])=>`${fmtN(x.a)}${x.bias?" : "+BN[x.bias][2].toLowerCase():""}${x.h?", "+HN[x.h].toLowerCase():""}${x.why?`. ${x.why}`:""}`).join("\n"),"V"],["Ce que j'écarte",o.skip,"V"],
 ...V.map(([,x])=>[`Plan ${fmtN(x.a)}`,[(x.entry||x.stop)&&`Entrée ${x.entry||"–"}, stop ${x.stop||"–"}, objectif ${x.target||"–"}${x.risk?`, risque ${x.risk} %`:""}`,x.trig&&`Déclencheur : ${x.trig}`,x.inval&&`Invalidation : ${x.inval}`,x.mng&&`Gestion : ${x.mng}`].filter(Boolean).join("\n"),"E"]),["Bilan de la semaine",o.rev,"R"]]]};

ACT.bwCopy=w=>{const p=N.bpcve[prevW(w)],o=obj();for(const k of["regime","story","growth","infl","cb","flip","bias","why"])if(p[k])o[k]=structuredClone(p[k]);touch("bpcve",w);render();toast("Biais repris de la semaine dernière. Mets-le à jour.")};
ACT.bwMore=n=>{put(obj(),"n",n);touch(cur.kind,cur.id);render()};
ACT.bwAdd=(p,s)=>{const o=obj(),i=[0,1,2].find(i=>!o.v?.[i]?.a?.trim());if(i==null){toast("Tu as déjà trois idées. Vide un actif pour le remplacer.");return}put(o,`v.${i}.a`,fmtN(p));put(o,`v.${i}.bias`,s);o.v[i].h??="CT";touch(cur.kind,cur.id);render()};
ACT.bwThesis=(w,i)=>{const o=obj(),x=o.v[i],id=newId("t"),p=asset(ak(x.a)),L=a=>a.filter(Boolean).join("\n");
 N.thesis[id]={created:Date.now(),status:"active",asset:x.a,bias:x.bias||"",h:x.h||"",px0:p?.px,pxa:p?.pair,B:o.story||"",P:L([o.priced,o.gap]),C:L([o.key,o.other]),V:x.why||"",E:L([x.trig,x.mng]),entry:x.entry||"",stop:x.stop||"",target:x.target||"",risk:x.risk||"",inval:x.inval||"",ev:Object.fromEntries(Object.entries(o.ev||{}).filter(e=>e[1]?.on).map(e=>[e[0],1]))};
 x.thesis=id;touch("thesis",id);touch("bpcve",w);render();toast("Thèse créée. Tu la retrouves dans Thèses et dans ton journal.")};
document.addEventListener("change",e=>{const i=e.target.dataset?.bev;if(i&&cur?.kind==="bpcve"){put(obj(),`ev.${i}.on`,e.target.checked?1:0);touch(cur.kind,cur.id);render()}});
function bwDerive(o){document.querySelectorAll("[data-bw]").forEach(b=>b.classList.toggle("done",!!bwDone(o,b.dataset.bw)));const out=(k,v)=>{const e=$(`[data-out="${k}"]`);if(e)e.textContent=v};
 for(const[i,x]of bv(o))out("rr-"+i,rrTxt(x));const R=bv(o).map(([,x])=>pn(x.risk)).filter(x=>x!=null);out("tot",R.length?nf(R.reduce((a,b)=>a+b,0))+" %":"–")}
