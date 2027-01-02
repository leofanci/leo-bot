const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const esc = s => (s==null?"":String(s)).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
// One outline icon set: the sprite in app.html, symbol ids "i-<name>".
const icon = (name, cls = "") => `<svg class="i${cls ? " " + cls : ""}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
// A tool name from the engine stream as a step row: an icon and a plain label. App tools
// (mcp__<app>__<action>) name the app and show the action as code; unknown tools show their name.
function stepView(name){
  const raw = String(name || "tool"), t = raw.toLowerCase();
  const mcp = raw.match(/^mcp__([^_]+(?:_[^_]+)*?)__(.+)$/);
  if (mcp) return { ic: "link", label: `Used ${mcp[1].replace(/[-_]+/g, " ")}`, code: mcp[2] };
  const rules = [
    [/^(bash|shell|exec|run_shell|terminal)/, "terminal", "Ran a command"],
    [/^(websearch|web_search|search_web)/, "search", "Searched the web"],
    [/^(webfetch|web_fetch|fetch|browser|navigate|open_url)/, "globe", "Opened a page"],
    [/^(read|view|cat|open_file)/, "doc", "Read a file"],
    [/^(write|edit|multiedit|str_replace|notebookedit|apply_patch|create_file)/, "compose", "Edited a file"],
    [/^(glob|grep|ls|list|search|find)/, "search", "Searched files"],
    [/^(task|agent|delegate)/, "users", "Asked a helper"],
    [/^(todowrite|todo|plan)/, "list-check", "Updated its plan"],
  ];
  for (const [re, ic, label] of rules) if (re.test(t)) return { ic, label, code: "" };
  return { ic: "zap", label: raw, code: "" };
}
const EMPTY = "n/a";
function normalizeDashes(s){ return String(s==null?"":s).replace(/\s*—\s*/g,", "); }

function formatInlineMd(s){
  let t=esc(normalizeDashes(s));
  // A bot's link to a settings page (core/owner_steps.py). No other address becomes a link.
  t=t.replace(/\[([^\[\]\n]+)\]\((#\/settings\/[a-z0-9\/-]+)\)/g,'<a href="$2">$1</a>');
  // A bot's own browser is logged out of a site (core/owner_steps.py log_in): a button that opens the
  // login window for that bot, on that site only. The site's name is on the button.
  t=t.replace(/\[([^\[\]\n]+)\]\(#\/login\/([a-z0-9-]+)\/((?:[a-z0-9-]+\.)+[a-z]{2,})(?:\/[^\s()"'<>]*)?\)/gi,
    '<button type="button" class="btn sm primary chat-login" data-login-bot="$2" data-login-host="$3">$1</button>');
  // A web source reads as its words and its site, never as a link: the site shows where it goes.
  t=t.replace(/\[([^\[\]\n]+)\]\(https?:\/\/(?:www\.)?([a-z0-9.-]+)[^\s()]*\)/gi,'$1 <span class="md-src">($2)</span>');
  t=t.replace(/\*\*(.+?)\*\*/g,"<strong>$1</strong>");
  t=t.replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g,"<em>$1</em>");
  t=t.replace(/(?<![\w])_([^_\n]+)_(?![\w])/g,"<em>$1</em>");
  return t;
}

// A markdown table (header row, |---| row, body rows) as HTML, or "" when the lines are not one.
function mdTable(lines){
  if(lines.length<2||!lines.every(l=>/^\|.*\|$/.test(l))||!/^\|(\s*:?-{2,}:?\s*\|)+$/.test(lines[1].replace(/\s+/g,""))) return "";
  const cells=l=>l.slice(1,-1).split("|").map(c=>formatInlineMd(c.trim()));
  const row=(l,tag)=>`<tr>${cells(l).map(c=>`<${tag}>${c}</${tag}>`).join("")}</tr>`;
  return `<div class="md-table"><table><thead>${row(lines[0],"th")}</thead><tbody>${lines.slice(2).map(l=>row(l,"td")).join("")}</tbody></table></div>`;
}

function formatBlocks(raw){
  if(raw==null||raw==="") return "";
  const text=normalizeDashes(raw).replace(/\r\n/g,"\n");
  const blocks=text.split(/\n\s*\n/);
  let html="";
  for(const block of blocks){
    const lines=block.split("\n").map(l=>l.trim()).filter(Boolean);
    if(!lines.length) continue;
    const bullet=lines.every(l=>/^[-*•]\s+/.test(l));
    const numbered=lines.every(l=>/^\d+[.)]\s+/.test(l));
    const table=mdTable(lines);
    if(table) html+=table;
    else if(bullet&&lines.length){
      html+=`<ul class="memo-list">${lines.map(l=>`<li>${formatInlineMd(l.replace(/^[-*•]\s+/,""))}</li>`).join("")}</ul>`;
    } else if(numbered&&lines.length){
      html+=`<ol class="memo-list">${lines.map(l=>`<li>${formatInlineMd(l.replace(/^\d+[.)]\s+/,""))}</li>`).join("")}</ol>`;
    } else {
      html+=`<p>${formatInlineMd(lines.join(" "))}</p>`;
    }
  }
  return html;
}

function formatMdDoc(raw, opts={}){
  if(raw==null||String(raw).trim()==="") return `<p class="memo-empty">Empty — fill via chat or your editor.</p>`;
  const lines=String(raw).replace(/\r\n/g,"\n").split("\n");
  let html="", para=[], list=null, rows=[];
  const flushRows=()=>{ if(rows.length){ const t=mdTable(rows); if(t) html+=t; else para.push(...rows); rows=[]; } };
  const flushPara=()=>{ flushRows(); if(para.length){ html+=`<p>${formatInlineMd(para.join(" "))}</p>`; para=[]; } };
  const closeList=()=>{ if(list){ html+=`</${list.tag}>`; list=null; } };
  const pushListItem=(tag,line)=>{
    if(!list||list.tag!==tag){ flushPara(); closeList(); html+=`<${tag} class="memo-list">`; list={tag}; }
    const item=tag==="ul"?line.replace(/^[-*•]\s+/,""):line.replace(/^\d+[.)]\s+/,"");
    html+=`<li>${formatInlineMd(item)}</li>`;
  };
  for(const line of lines){
    const t=line.trim();
    if(!t){ flushPara(); closeList(); continue; }
    if(/^\|.*\|$/.test(t)){ if(!rows.length){ flushPara(); closeList(); } rows.push(t); continue; }
    flushRows();
    if(/^#{1,3}\s+/.test(t)){
      flushPara(); closeList();
      const lvl=(t.match(/^#+/)||["#"])[0].length;
      if (opts.dropH1 && lvl === 1) continue;
      const txt=t.replace(/^#+\s+/,"");
      html+=lvl<=1?`<h3 class="md-h">${esc(txt)}</h3>`:`<h4 class="md-h">${esc(txt)}</h4>`;
    } else if(/^[-*•]\s+/.test(t)) pushListItem("ul",t);
    else if(/^\d+[.)]\s+/.test(t)) pushListItem("ol",t);
    else { closeList(); para.push(t); }
  }
  flushPara(); closeList();
  return html||`<p class="memo-empty">Empty — fill via chat or your editor.</p>`;
}

function memoField(label,value){
  const body=formatBlocks(value);
  return body?`<div class="memo-field">${label?`<b>${esc(label)}</b>`:""}${body}</div>`:"";
}

const MEMO_BODY_META=new Set(["status","date","version"]);
/** Fallback until /api/schemas loads — keep in sync with core/project_schemas.py */
const MEMO_FIELD_LABELS_FALLBACK={
  problem_statement:"Problem", who_has_it:"Who", current_workaround:"Workaround",
  cheapest_next_test:"Next test", willingness_to_pay_signal:"WTP signal",
  pace_recommendation:"Pace", riskiest_assumption:"Riskiest assumption",
  recommendation:"Call", summary:null, evidence:"Evidence",
  segment:"Segment", sam:"SAM", som:"SOM", sizing_confidence:"Confidence",
};
const MEMO_FIELD_ORDER_FALLBACK={
  "problem-validation":["problem_statement","who_has_it","_status","current_workaround","willingness_to_pay_signal","cheapest_next_test","evidence","recommendation"],
  assessment:["pace_recommendation","riskiest_assumption","recommendation"],
  "market-sizing":["segment","sam","som","sizing_confidence","recommendation"],
  _default:["summary","recommendation"],
};

function memoFieldOrder(type){
  const o = _SCHEMAS?.memo_render_order?.[type];
  if (o && o.length) return o;
  return MEMO_FIELD_ORDER_FALLBACK[type] || MEMO_FIELD_ORDER_FALLBACK._default;
}
function memoFieldLabel(key){
  const fromApi = _SCHEMAS?.memo_field_labels?.[key];
  if (fromApi != null) return fromApi;
  if (key in MEMO_FIELD_LABELS_FALLBACK) return MEMO_FIELD_LABELS_FALLBACK[key];
  return humanizeKey(key);
}

function renderMemoEvidence(list){
  if(!Array.isArray(list)||!list.length) return "";
  const items=list.map(e=>{
    if(e&&typeof e==="object"){
      const sig=e.signal||e.text||e.note||"";
      const tag=e.strength||e.kind||"signal";
      const src=e.source?` <span class="memo-src">(${esc(e.source)})</span>`:"";
      return `<li><b>${esc(tag)}</b> ${formatInlineMd(sig)}${src}</li>`;
    }
    return `<li>${formatInlineMd(e)}</li>`;
  }).join("");
  return `<div class="memo-field"><b>Evidence</b><ul class="memo-list">${items}</ul></div>`;
}

const SAM_LABELS={population:"Population",reach_filter:"Reach filter",arpu_assumption:"ARPU",
  annual_revenue_low:"Revenue (low)",annual_revenue_mid:"Revenue (mid)",annual_revenue_high:"Revenue (high)"};
const SOM_LABELS={capture_rate:"Capture rate",customers_year1:"Customers (yr1)",mrr_year1:"MRR (yr1)",
  arr_year1:"ARR (yr1)",what_changes_the_number:"What changes it"};
function renderMemoKV(obj,labels){
  if(!obj||typeof obj!=="object") return "";
  const rows=Object.entries(obj).filter(([,v])=>v!=null&&v!=="")
    .map(([k,v])=>`<li><b>${esc(labels[k]||k)}</b> ${formatInlineMd(String(v))}</li>`).join("");
  return rows?`<ul class="memo-list">${rows}</ul>`:"";
}

function renderMemoValue(key,val){
  if(val==null||val==="") return "";
  // the decision call-out gets a highlighted block (mockup "recommend" card)
  if((key==="recommendation"||key==="pace_recommendation")&&typeof val!=="object"){
    const label=memoFieldLabel(key)||"Recommend";
    return `<div class="memo-rec"><span class="rec-lbl">${esc(label)}</span><div class="rec-body">${formatBlocks(val)}</div></div>`;
  }
  if(key==="evidence"&&Array.isArray(val)) return renderMemoEvidence(val);
  if(key==="sam"&&val&&typeof val==="object"&&!Array.isArray(val)){
    const kv=renderMemoKV(val,SAM_LABELS);
    return kv?`<div class="memo-field"><b>SAM</b>${kv}</div>`:"";
  }
  if(key==="som"&&val&&typeof val==="object"&&!Array.isArray(val)){
    const kv=renderMemoKV(val,SOM_LABELS);
    return kv?`<div class="memo-field"><b>SOM</b>${kv}</div>`:"";
  }
  if(Array.isArray(val)){
    if(!val.length) return "";
    const items=val.map(v=>`<li>${typeof v==="object"?esc(JSON.stringify(v)):formatInlineMd(v)}</li>`).join("");
    const label=memoFieldLabel(key);
    return `<div class="memo-field"><b>${esc(label)}</b><ul class="memo-list">${items}</ul></div>`;
  }
  const label=memoFieldLabel(key);
  if(label===null) return `<div class="memo-field">${formatBlocks(val)}</div>`;
  return memoField(label, val);
}

function renderMemoBody(b,type){
  const order=memoFieldOrder(type);
  const seen=new Set();
  let html="";
  for(const key of order){
    if(key==="_status"&&type==="problem-validation"){
      html+=`<div class="memo-field"><b>Status</b><p>${esc(b.validation_status||"?")} · severity ${esc(b.severity||"?")} · ${esc(b.frequency||EMPTY)}</p></div>`;
      seen.add("validation_status"); seen.add("severity"); seen.add("frequency");
      continue;
    }
    if(seen.has(key)||!(key in b)) continue;
    seen.add(key);
    html+=renderMemoValue(key,b[key]);
  }
  for(const [key,val] of Object.entries(b||{})){
    if(MEMO_BODY_META.has(key)||seen.has(key)) continue;
    if(val==null||val===""||(Array.isArray(val)&&!val.length)) continue;
    html+=renderMemoValue(key,val);
  }
  return html;
}

// Chat text: paragraphs and lists, with @mentions as accent-colored names.
function formatChatText(raw){
  // Steps right under a sentence, or a sentence right under steps, are blocks of their own.
  const item = /^\s*(?:[-*•]|\d+[.)])\s/, lines = String(raw ?? "").replace(/\r\n/g, "\n").split("\n");
  const text = lines.map((l, i) => i && l.trim() && lines[i-1].trim() && !/^\s/.test(l) && item.test(l) !== item.test(lines[i-1]) ? "\n" + l : l).join("\n");
  return formatBlocks(text).replace(/(^|[\s>(])@([a-z][a-z0-9-]*)/g, '$1<b class="mention">@$2</b>');
}
const slugify = s => s.toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/(^-|-$)/g,"");
function toast(m,sticky){const t=$("#toast");t.textContent=m;t.style.opacity=1;clearTimeout(t._timer);if(!sticky)t._timer=setTimeout(()=>t.style.opacity=0,2400);}
async function api(p,o){const r=await fetch(p,o);const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.error||r.status);return j;}
function jpost(p,body){return api(p,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});}
function postUrl(id, profileSlug, suffix=""){
  const base = `/api/post/${id}${suffix}`;
  return profileSlug ? `${base}?profile=${encodeURIComponent(profileSlug)}` : base;
}

// ── router ───────────────────────────────────────────────────────────────────
let _NAV_EXTRAS = {};
// Bumped on every navigation. An async view takes a guard before it fetches and
// checks it before drawing, so a slow load never paints over the next page.
let ROUTE_SEQ = 0;
const routeGuard = () => { const seq = ROUTE_SEQ; return () => seq === ROUTE_SEQ; };
function navigate(hash, extras){
  _NAV_EXTRAS = extras || {};
  if(location.hash===hash) parseRoute(hash);
  else location.hash = hash;
}
const ROUTES = [
  [/^\/content(?:\/(posts|calendar|briefs|voice))?$/, ([t]) => { setState("content",{tab:t||"posts"}); renderContent(t||"posts"); }],
  [/^\/calendar$/,                              ()       => { setState("calendar"); renderTimeline(); }],
  [/^\/day\/(\d{4}-\d{2}-\d{2})$/,              ([d])    => { setState("day",{day:d}); renderDay(d); }],
  [/^\/operations$/,                            ()       => { setState("operations"); renderOperations(); }],
  [/^\/loops$/,                                 ()       => { setState("loops"); renderLoops(); }],
  [/^\/team$/,                                  ()       => { if (!isPerson()) return location.replace(projectSettings(_WS, "team")); setState("team"); renderTeam(); }],
  [/^\/approvals$/,                             ()       => { setState("approvals"); renderApprovals(); }],
  [/^\/briefing$/,                              ()       => { if (_WS === "hq" && !isPerson()) window.ChatRooms?.showCanvas(); setState("briefing"); renderBriefing(); }],
  [/^\/settings\/folders$/,                     ()       => location.replace("#/folders")],
  [/^\/settings\/(?:integrations|projects\/[^/]+\/integrations)$/, () => location.replace("#/settings/apps")],
  [/^\/settings\/defaults$/,                    ()       => location.replace("#/settings/engines")],
  [/^\/settings(?:\/(.+))?$/,                   ([t])    => { setState("settings",{tab:t||"general"}); trackSettings(`#/settings/${STATE.tab}`); renderSettings(STATE.tab); }],
  [/^\/engines$/,                               ()       => location.replace("#/settings/engines")],
  [/^\/integrations$/,                          ()       => location.replace("#/settings/apps")],
  [/^\/folders$/,                               ()       => location.replace(projectSettings(_WS, "folders"))],
  [/^\/files$/,                                 ()       => { setState("files"); renderFiles(); }],
  [/^\/canvas\/(cv\d{1,6})$/,                    ([c])    => { setState("canvas"); renderCanvas(c); }],
  [/^\/canvases$/,                              ()       => { setState("canvases"); renderCanvasList(); }],
  [/^\/room\/new$/,                              ()       => renderRoomForm(null)],
  [/^\/room\/([a-z0-9-]+)\/edit$/,                ([n])    => renderRoomForm(n)],
  [/^\/needs$/,                                 ()       => { setState("needs"); renderNeeds(); }],
  [/^\/workspace\/([^/]+)\/logo$/,               ([w])    => { let id = w; try { id = decodeURIComponent(w); } catch {} renderWsLogo(id); }],
  [/^\/avatar$/,                                 ()       => renderAvatar()],
  [/^\/project\/new$/,                          ()       => location.replace("#/settings/new-project")],
  [/^\/project\/([^/]+)\/edit$/,                ([s])    => location.replace(projectSettings(s, "overview"))],
  [/^\/project\/([^/]+)\/delete$/,              ([s])    => renderConfirmDeleteProject(s)],
  [/^\/project\/([^/]+)\/profile\/new$/,        ([s])    => renderNewProfile(s)],
  [/^\/project\/([^/]+)\/intake\/new$/,          ([s])    => renderNewIntake(s)],
  [/^\/project\/([^/]+)\/technical\/new$/,       ([s])    => renderNewTechnical(s)],
  [/^\/project\/([^/]+)\/technical\/subsection\/new$/, ([s]) => renderNewDocSubsection(s, "technical")],
  [/^\/project\/([^/]+)\/technical\/subsection\/edit\/([^/]+)$/, ([s,k]) => renderEditDocSubsection(s, "technical", k, _NAV_EXTRAS)],
  [/^\/project\/([^/]+)\/intake\/subsection\/edit\/([^/]+)$/, ([s,k]) => renderEditDocSubsection(s, "intake", k, _NAV_EXTRAS)],
  [/^\/project\/([^/]+)\/memo\/new\/([^/]+)$/,   ([s,t])  => renderNewMemo(s,t)],
  [/^\/project\/([^/]+)\/memo\/([^/]+)\/(\d+)\/edit$/,   ([s,t,v]) => renderEditMemo(s,t,v)],
  [/^\/project\/([^/]+)\/memo\/([^/]+)\/(\d+)\/delete$/, ([s,t,v]) => renderConfirmDeleteMemo(s,t,v)],
  [/^\/project\/([^/]+)\/experiment\/new$/,     ([s])    => renderNewExperiment(s)],
  [/^\/project\/([^/]+)\/experiment\/([^/]+)\/edit$/,   ([s,stem]) => renderEditExperiment(s,stem)],
  [/^\/project\/([^/]+)\/experiment\/([^/]+)\/delete$/, ([s,stem]) => renderConfirmDeleteExperiment(s,stem)],
  [/^\/project\/([^/]+)\/gtm\/phase\/new$/,            ([s])      => renderNewPhase(s)],
  [/^\/project\/([^/]+)\/gtm\/phase\/([^/]+)\/edit$/,  ([s,pid])  => renderEditPhase(s,pid)],
  [/^\/project\/([^/]+)\/gtm\/strategy\/new$/,         ([s])      => renderNewStrategy(s)],
  [/^\/project\/([^/]+)\/gtm\/strategy\/([^/]+)\/edit$/, ([s,stem]) => renderEditStrategy(s,stem)],
  [/^\/project\/([^/]+)\/product\/new$/,          ([s])    => renderNewProduct(s)],
  [/^\/product\/([^/]+)\/feature\/new$/,         ([ps])   => renderNewFeature(ps, _NAV_EXTRAS.projectSlug)],
  [/^\/product\/([^/]+)\/feature\/([^/]+)\/edit$/,   ([ps,fid]) => renderEditFeature(ps,fid,_NAV_EXTRAS.projectSlug)],
  [/^\/product\/([^/]+)\/feature\/([^/]+)\/delete$/, ([ps,fid]) => renderConfirmDeleteFeature(ps,fid,_NAV_EXTRAS.projectSlug)],
  [/^\/project\/([^/]+)\/([^/]+)$/,             ([s,k])  => { setState("section",{project:s,section:k}); OPEN.projects.add(s); saveOpen(); renderProjectSection(s,k); }],
  [/^\/profile\/([^/]+)\/setup$/,               ([s])    => { setState("profileSetup",{profile:s}); _expandProfile(s); renderProfileSetup(s); }],
  [/^\/profile\/([^/]+)\/delete$/,              ([s])    => { setProfileContext(s); renderConfirmDeleteProfile(s); }],
  [/^\/profile\/([^/]+)\/add$/,                 ([s])    => { setProfileContext(s); renderAddIdea(s); }],
  [/^\/profile\/([^/]+)\/log$/,                 ([s])    => { setProfileContext(s); renderLogPosted(s); }],
  [/^\/profile\/([^/]+)\/generate$/,            ([s])    => { setProfileContext(s); renderGenerateIdeas(s); }],
  [/^\/profile\/([^/]+)\/channel\/new$/,        ([s])    => { setProfileContext(s); renderNewChannel(s); }],
  [/^\/profile\/([^/]+)$/,                      ([s])    => { setState("profile",{profile:s}); _expandProfile(s); renderProfile(s, _NAV_EXTRAS.chanFilter||null); }],
  [/^\/channel\/([^/]+)\/setup$/,               ([s])    => { setProfileContext(_NAV_EXTRAS.profileSlug||""); renderChannelSetup(s, _NAV_EXTRAS.profileSlug||""); }],
  [/^\/channel\/([^/]+)\/delete$/,              ([s])    => { setProfileContext(_NAV_EXTRAS.profileSlug||""); renderConfirmDeleteChannel(s, _NAV_EXTRAS.profileSlug||""); }],
  [/^\/post\/([^/]+)\/revise$/,                 ([id])   => { setProfileContext(_NAV_EXTRAS.profileSlug||""); renderRevise(id); }],
  [/^\/post\/([^/]+)\/edit$/,                   ([id])   => { setProfileContext(_NAV_EXTRAS.profileSlug||""); renderEditPost(id, _NAV_EXTRAS.profileSlug||""); }],
  [/^\/post\/([^/]+)\/delete$/,                 ([id])   => { setProfileContext(_NAV_EXTRAS.profileSlug||""); renderConfirmDelete(id, _NAV_EXTRAS.profileSlug||""); }],
  [/^\/post\/([^/]+)$/,                         ([id])   => { setProfileContext(_NAV_EXTRAS.profileSlug||""); renderPostDetail(id, _NAV_EXTRAS.profileSlug||""); }],
  [/^\/posts\/delete$/,                         ()       => renderConfirmBulkDelete(_NAV_EXTRAS.ids||[], _NAV_EXTRAS.profileSlug||"")],
  [/^\/activity\/new$/,                         ()       => renderNewActivity(_NAV_EXTRAS)],
  [/^\/milestone\/new$/,                        ()       => renderNewMilestone(_NAV_EXTRAS)],
  [/^\/milestone\/([^/]+)\/edit$/,              ([id])   => renderEditMilestone(id, _NAV_EXTRAS)],
];
// What an invited person may open: Team, channel forms (admins) and canvases pinned where they see.
const PERSON_ROUTE = /^\/(team|avatar|room\/new|room\/[a-z0-9-]+\/edit|canvas\/cv\d{1,6})$/;
function parseRoute(hash){
  stopCanvasBrowserWatch();
  let path = (hash||"#/calendar").replace(/^#/,"").replace(/\?.*$/,"");
  if (isPerson() && !PERSON_ROUTE.test(path)) path = "/team";
  if (!/^\/settings\b/.test(path)) { selectedSettingsProject = null; SETTINGS_TRAIL.length = 0; }
  ROUTE_SEQ += 1;
  $("#main")?.classList.toggle("form-view", /\/(?:new|edit|setup|add|log|generate|revise)$/.test(path));
  $("#app")?.classList.toggle("settings-open", /^\/settings\b/.test(path));
  CURRENT_POST = null;
  CURRENT_PROFILE_SLUG = null;
  setState("route");
  const ex = _NAV_EXTRAS; _NAV_EXTRAS = {};
  setFocus(ex.focus);   // only a deliverable link focuses; any other navigation shows all
  for(const [re, fn] of ROUTES){
    const m = path.match(re);
    if(m){
      _NAV_EXTRAS = ex;
      const out = fn(m.length>1?m.slice(1):[]);
      if (out && typeof out.then === "function") void out;
      _NAV_EXTRAS={}; highlight(); return;
    }
  }
  navigate(defaultRoute());
}
// Where the canvas opens when nothing else is asked for.
const defaultRoute = () => (isPerson() ? "#/team" : _WS === "hq" ? "#/briefing" : "#/content");
function setState(view, extra={}){
  STATE={view, project:extra.project||null, section:extra.section||null,
         profile:extra.profile||null, channelGuidelines:extra.channelGuidelines||null,
         day:extra.day||null, tab:extra.tab||null};
}
// True only while the URL shows this profile's post list. STATE.view stays
// "profile" on post/form sub-pages, so redraws must check the route itself.
function onProfileList(slug){
  const path = (location.hash||"").replace(/^#/,"").replace(/\?.*$/,"");
  return path === `/profile/${slug}`;
}
function setProfileContext(slug, view="profile"){
  if(!slug) return;
  setState(view,{profile:slug});
  _expandProfile(slug);
}
function _expandProfile(slug){
  const pp=_TREE.find(p=>p.profiles.some(pr=>pr.slug===slug));
  if(pp && !OPEN.projects.has(pp.slug)){
    OPEN.projects.add(pp.slug); saveOpen();
    void renderRail();
  }
}
window.addEventListener("hashchange", ()=>parseRoute(location.hash));

// ── form helpers ─────────────────────────────────────────────────────────────
const flabel = (t, osId=null) => {
  const chip = osId ? ` <span class="label-id">${sectionIdChip(osId)}</span>` : "";
  return `<label class="flabel">${esc(t)}${chip}</label>`;
};
const finput = (name,val='',extra='',osId=null) => `<input name="${name}"${osId?` data-os-id="${esc(osId)}"`:""} value="${esc(val)}" ${extra}>`;
const fsel = (name,opts,val,osId=null) => `<select name="${name}"${osId?` data-os-id="${esc(osId)}"`:""}>`+opts.map(([v,l])=>`<option value="${esc(v)}"${v===val?" selected":""}>${esc(l)}</option>`).join("")+`</select>`;
const fta = (name,val='',rows=5,extra='',osId=null) => `<textarea name="${name}" rows="${rows}"${osId?` data-os-id="${esc(osId)}"`:""} ${extra}>${esc(val)}</textarea>`;
// channel picker: checkboxes from the profile's channels (no manual slug typing)
const fchannels = (channels, selected=[]) => (channels && channels.length)
  ? `<div class="chan-checks">${channels.map(c=>`<label class="chan-check"><input type="checkbox" class="chanbox" value="${esc(c.slug)}"${(selected||[]).includes(c.slug)?" checked":""}> <span style="opacity:.55">${platIcon(c.platform)}</span> ${esc(PLAT_NAME[c.platform]||c.platform||c.name||c.slug)}</label>`).join("")}</div>`
  : `<div class="help">No channels yet — add one in Setup first.</div>`;
const checkedChannels = root => [...root.querySelectorAll(".chanbox:checked")].map(b=>b.value).join(",");
const mentionBare = c => {
  if (c.osId && c.osId.includes(".")) return c.osId.split(".").pop();
  if (c.osId && c.osId.includes(":")) return c.osId.split(":").pop();
  return c.slug;
};
function formVals(root){ const d={}; root.querySelectorAll("[name]").forEach(i=>d[i.name]=i.value); return d; }
function pageHeader(title, crumb, btns='', pageId=null){
  const idBar = pageId ? `<div class="sec-meta" style="margin-top:5px">${sectionIdChip(pageId, {dropTabSuffix:true})}</div>` : "";
  return `<div class="topbar"><div><div class="crumbs"><a class="bk text-link">← ${esc(crumb)}</a></div><h1 class="title">${esc(title)}</h1>${idBar}</div><div style="margin-left:auto;display:flex;gap:8px">${btns}</div></div>`;
}
document.addEventListener("click", e=>{ if(e.target.classList.contains("bk")) history.back(); });

// ── undo toast (for small reversible deletes) ────────────────────────────────
function undoToast(msg, undoFn){
  const t=$("#toast");
  t.innerHTML=`${esc(msg)} <button>Undo</button>`;
  t.style.opacity=1; clearTimeout(t._timer);
  t.querySelector("button").onclick=async()=>{ t.style.opacity=0; try{await undoFn();}catch(e){toast("✗ "+e.message);} };
  t._timer=setTimeout(()=>t.style.opacity=0, 8000);
}

// A button that destroys something asks twice: the first click arms it for a few seconds.
function twoClicks(btn, again, run){
  const first = btn.textContent;
  let timer;
  const disarm = () => { clearTimeout(timer); delete btn.dataset.armed; btn.classList.remove("danger"); btn.textContent = first; };
  btn.onclick = () => {
    if (btn.dataset.armed) { disarm(); run(); return; }
    btn.dataset.armed = "1"; btn.classList.add("danger"); btn.textContent = again;
    timer = setTimeout(disarm, 4000);
  };
}
// Redraw `box` and put the keyboard back on the same control: a redraw replaces every node in it.
function keepFocus(box, paint){
  const el = document.activeElement;
  const key = !box.contains(el) || el === box ? "" : el.id ? `#${CSS.escape(el.id)}`
    : [...el.attributes].filter(a => a.name.startsWith("data-") && !["data-on", "data-armed"].includes(a.name))
      .map(a => `[${a.name}="${CSS.escape(a.value)}"]`).join("");
  paint();
  if (key) box.querySelector(key)?.focus({ preventScroll: true });
}
// Text typed in a settings form and not saved yet, kept while you look at another page.
const formDrafts = new Map();
// Fills `root`'s named fields from the draft under `key` and keeps it up to date. Returns "saved".
function keepDraft(key, root, note){
  const fields = [...root.querySelectorAll("[name]")].map(el => [el, el.value]);
  const draft = formDrafts.get(key) || {};
  fields.forEach(([el]) => { if (el.name in draft) el.value = draft[el.name]; });
  const track = () => {
    const now = Object.fromEntries(fields.filter(([el, was]) => el.value !== was).map(([el]) => [el.name, el.value]));
    Object.keys(now).length ? formDrafts.set(key, now) : formDrafts.delete(key);
    if (note) note.textContent = formDrafts.has(key) ? "Unsaved changes" : "";
  };
  root.addEventListener("input", track);
  track();
  return () => {
    fields.forEach(f => { f[1] = f[0].value; });
    track();
  };
}

const SECTIONS = PROJECT_SECTIONS;
let STATE = {view:"calendar", project:null, section:null, profile:null, channelGuidelines:null};
let _TREE = [];
let _POSTS = [];   // flat post index for @-mentions, refreshed in renderRail
let _SKILLS = [];  // [{name, description}] for the manual skill picker (/ and +)
let _BOTS = [];    // team roster from /api/bots (@handle teammates that own skills)
const botById = id => _BOTS.find(b => b.id === id);
const botDisplayLabel = b => b.handle ? `${b.name} (@${b.handle})` : b.name;
// Identity hues shared by bots, profiles and project tiles (--ui-id-<hue>-*).
const ID_HUES = ["ocean", "clay", "plum", "ochre", "slate", "rose"];
const hueFor = key => ID_HUES[[...String(key)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 0) % ID_HUES.length];
// Built-in teammates get a fixed icon and hue; any other bot falls back to its
// initial on a hue derived from its id.
const BOT_LOOK = {
  cmo: ["chart", "clay"], cos: ["compass", "slate"], cto: ["terminal", "plum"], gtm: ["route", "ocean"],
  product: ["layers", "ochre"], research: ["search", "rose"], social: ["compose", "ocean"],
};
// Pictures a bot can wear (dashboard/vendor/avatars/<name>.webp); filled from /api/bots.
const botPicUrl = name => `/vendor/avatars/${encodeURIComponent(name)}.webp`;
function botAvatar(b, cls = ""){
  if (b?.avatar) return `<span class="av bot has-img${cls ? " " + cls : ""}" aria-hidden="true"><img src="${botPicUrl(b.avatar)}" alt=""></span>`;
  const [ic, hue] = BOT_LOOK[b?.id] || [null, hueFor(b?.id || "")];
  return `<span class="av bot t-${hue}${cls ? " " + cls : ""}" aria-hidden="true">${ic ? icon(ic) : esc((b?.name || "?")[0].toUpperCase())}</span>`;
}
// People's profile pictures: {id: {image} | {icon, hue}}; "ceo" is the owner.
let _AVATARS = {};
const PICK_ICONS = ["smile", "zap", "flag", "globe", "compass", "chart", "flask", "map", "route", "mic", "book", "layers"];
async function loadAvatars(){ try { _AVATARS = (await api("/api/avatars")).avatars || {}; } catch {} }
// A person's avatar: their uploaded picture, a preset icon on a hue, or their initial.
function userAvatar(who, name, cls = ""){
  const a = _AVATARS[who || "ceo"], c = cls ? " " + cls : "";
  if (a?.image) return `<span class="av has-img${c}" aria-hidden="true"><img src="/api/avatar/${encodeURIComponent(who || "ceo")}?v=${encodeURIComponent(a.image)}" alt=""></span>`;
  if (a?.icon) return `<span class="av t-${esc(a.hue)}${c}" aria-hidden="true">${icon(a.icon)}</span>`;
  return `<span class="av${c}" aria-hidden="true">${esc((name || "?")[0].toUpperCase())}</span>`;
}
// A person's message avatar keeps who wrote it, so a new picture shows in the open chat at once.
function msgAvatar(who, name){
  const el = document.createElement("div");
  el.innerHTML = userAvatar(who, name);
  const av = el.firstElementChild;
  av.dataset.av = who || "ceo";
  av.dataset.avName = name || "";
  return av.outerHTML;
}
function repaintMsgAvatars(){
  document.querySelectorAll(".msg > .av[data-av]").forEach(el => { el.outerHTML = msgAvatar(el.dataset.av, el.dataset.avName); });
}
const myAvatarId = () => isPerson() ? _ME.id : "ceo";
// Post open in detail view. Full slot+brief inlined only when the turn needs it
// (content keywords, @mention) — otherwise a compact pointer saves tokens.
// Set in renderPostDetail, cleared on every navigation in parseRoute.
let CURRENT_POST = null;
// Profile slug for the current main view — lean pointer by default; voice/spec
// only when the turn is content-related or user @mentions the profile.
let CURRENT_PROFILE_SLUG = null;

// Rail fold state — which projects/profiles are expanded. Persisted so folds
// survive the full renderRail() that fires after every chat action / refresh.
const OPEN = loadOpen();
function loadOpen(){
  try{ const o = JSON.parse(localStorage.getItem("Leo Bot.rail.open") || "{}");
    return { projects:new Set(o.projects||[]), profiles:new Set(o.profiles||[]) }; }
  catch{ return { projects:new Set(), profiles:new Set() }; }
}
function saveOpen(){
  localStorage.setItem("Leo Bot.rail.open",
    JSON.stringify({ projects:[...OPEN.projects], profiles:[...OPEN.profiles] }));
}
// A node is open if it's in the OPEN set (persisted). Navigate actions below
// auto-add the parent to OPEN so navigating to a child keeps it visible,
// but the user can still manually collapse the parent afterwards.
// Who is signed in: the owner, or a person invited into some workspaces
// (core.people). A person sees only their workspaces' Team and channels.
let _ME = { kind: "owner", id: "ceo", name: "Owner", ws: {} };
const isPerson = () => _ME.kind === "person";
const myRole = (ws = _WS) => isPerson() ? (_ME.ws || {})[ws] || null : "owner";
async function loadMe(){
  try { _ME = await api("/api/me"); } catch {}
  document.body.classList.toggle("as-person", isPerson());
  const joined = new URLSearchParams(location.search).get("joined");
  if (joined) {
    _WS = joined;
    try { localStorage.setItem("wsId", joined); } catch {}
    history.replaceState(null, "", location.pathname + location.hash);
  }
}
// A server's clock is often on UTC: the owner's browser zone is saved once while none was ever picked.
function browserZone(){ try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { return ""; } }
// Two names for one clock (Asia/Calcutta, Asia/Kolkata): same wall time at each month of two years.
function sameZone(a, b){
  if (!a || !b) return false;
  if (a === b) return true;
  try {
    const y = new Date().getUTCFullYear();
    for (let i = 0; i < 24; i++) {
      const at = new Date(Date.UTC(y + Math.floor(i / 12), i % 12, 15, 12));
      const fmt = z => at.toLocaleString("en-US", { timeZone: z, hourCycle: "h23" });
      if (fmt(a) !== fmt(b)) return false;
    }
    return true;
  } catch { return false; }
}
async function adoptBrowserZone(){
  const zone = browserZone();
  if (isPerson() || !zone) return;
  try {
    const r = await jpost("/api/settings/browser-timezone", { zone });
    if (r.adopted) toast(`Timezone set to ${r.timezone} from your browser. Change it in Settings, General, Preferences.`);
  } catch {}
}
async function boot(){ await loadMe(); loadUpdate(); loadHalt(); adoptBrowserZone(); await Promise.all([ensureSchemas(), loadAvatars()]); await renderRail(); parseRoute(location.hash||defaultRoute()); }

async function ensureIdRegistry(force=false){
  if (!force && Object.keys(IdReg.lookup || {}).length) return;
  try { IdReg.load(await api("/api/id-registry")); }
  catch { IdReg.load({}); }
}

async function refreshIdRegistry(){
  try { IdReg.load(await api("/api/id-registry")); }
  catch { IdReg.load({}); }
}

let _SCHEMAS = null;
async function ensureSchemas(force=false){
  if (!force && _SCHEMAS) return _SCHEMAS;
  try { _SCHEMAS = await api("/api/schemas"); }
  catch { _SCHEMAS = { memos: {}, experiment: [], feature: [] }; }
  setSchemas(_SCHEMAS);
  return _SCHEMAS;
}

function renderSchemaField(spec, values={}){
  const key = spec.key;
  const label = spec.label || humanizeKey(key);
  const req = spec.required ? " required" : "";
  const ph = spec.placeholder ? ` placeholder="${esc(spec.placeholder)}"` : "";
  let val = values[key];
  if (spec.type === "textarea" || spec.type === "evidence") {
    const hint = spec.type === "evidence" ? ' placeholder="One signal per line"' : ph;
    // evidence is stored as [{signal,source,strength}, ...]; the form only
    // edits the signal text (one per line), same as what saving re-creates
    // via _coerce_evidence — so flatten to text for display, not [object Object].
    if (spec.type === "evidence" && Array.isArray(val)) {
      val = val.map(e => (e && typeof e === "object") ? (e.signal || "") : String(e)).join("\n");
    }
    return `${flabel(label)}${fta(key, val ?? "", spec.rows || 3, hint + req)}`;
  }
  if (spec.type === "select") {
    const opts = (spec.options || []).map(o => [o, o === "" ? "—" : (o.charAt(0).toUpperCase() + o.slice(1))]);
    return `${flabel(label)}${fsel(key, opts, val ?? (spec.default || opts[0]?.[0] || ""))}`;
  }
  return `${flabel(label)}${finput(key, val ?? "", ph + req)}`;
}

function schemaFields(kind, memoType=null){
  const s = _SCHEMAS || {};
  if (kind === "memo") return (s.memos && s.memos[memoType]) || [];
  if (kind === "experiment") return s.experiment || [];
  if (kind === "feature") return s.feature || [];
  return [];
}

// ── workspaces (Slack-style): HQ = the holding's CEO office, every project =
// one company. Each has its own channels, DMs, threads and switched-on bots;
// bots in one never see another. The calendar is the one shared thing.
let _WORKSPACES = [];  // [{id, name, kind}] from /api/workspaces
let _WS = "hq";
let workspaceEpoch = 0;
try { _WS = localStorage.getItem("wsId") || "hq"; } catch {}
let _ROOMS = [];   // current workspace's rooms: [{id, kind, name, members, lead}]
let _APPROVALS = [];  // pending approvals visible here (HQ: every workspace)
let _RECEIPTS = [];   // jobs bots set up lately: shown in their thread with Undo and Pause
let _SENT = [];       // browser sends that ran this week: listed on Approvals
let _APPROVED = [];   // browser sends approved and not sent yet: listed on Approvals with Withdraw
const fmtTokens = n => !n ? "" : n >= 1e6 ? `${(n/1e6).toFixed(1)}M tok` : n >= 1000 ? `${(n/1000).toFixed(1)}k tok` : `${n} tok`;
const fmtCost = c => c ? `$${c < 0.01 ? c.toFixed(4) : c.toFixed(2)}` : "";
const fmtUsage = (tokens, cost) => [fmtTokens(tokens), fmtCost(cost)].filter(Boolean).join(" · ");
const roomById = id => _ROOMS.find(r => r.id === id);
const wsById = id => _WORKSPACES.find(w => w.id === id);
const wsProject = () => (_WS !== "hq" ? _TREE.find(p => p.slug === _WS) || null : null);

function wsBadge(w){
  if (w.id === "hq") return "HQ";
  const words = (w.name || w.id).split(/[\s_-]+/).filter(Boolean);
  return ((words[0] || "")[0] + ((words[1] || "")[0] || (words[0] || "")[1] || "")).toUpperCase();
}

// Uploaded workspace logo (versioned so a new upload shows at once); HQ falls
// back to the Leo Bot mark, a project to its initials.
const wsLogoUrl = w => w?.logo ? `/api/workspace-logo/${encodeURIComponent(w.id)}?v=${encodeURIComponent(w.logo)}`
  : (w?.id === "hq" ? "/logo.svg" : null);

function renderWsBar(){
  const bar = $("#ws-bar"); if (!bar) return;
  bar.innerHTML = _WORKSPACES.map(w => {
    const url = wsLogoUrl(w);
    return `<button class="ws-btn${w.id === _WS ? " active" : ""}${w.logo ? " has-logo" : url ? " ws-mark" : ` t-${hueFor(w.id)}`}" data-ws="${esc(w.id)}" title="${esc(w.name)}${w.id === "hq" ? " · holding" : ` · ${esc(w.kind)}`}" aria-label="${esc(w.name)}">${url ? `<img src="${esc(url)}" alt="">` : esc(wsBadge(w))}</button>`;
  }).join("")
    + (isPerson() ? "" : `<button class="ws-btn ws-add" id="new-project-btn" data-os-id="btn:global:new-project" title="New project (= new workspace)" aria-label="New project">${icon("plus")}</button>`)
    + (isPerson() ? "" : `<button class="ws-btn ws-settings" id="ws-settings" title="Settings" aria-label="Settings">${icon("settings")}<span class="ws-update-dot" aria-hidden="true"></span></button>`)
    + (isPerson() ? "" : `<button class="ws-btn ws-halt" id="ws-halt" title="Stop everything: every bot run ends now, nothing starts until Resume (Ctrl+Shift+.)" aria-label="Stop everything">${icon("stop")}</button>`);
  bar.querySelectorAll("[data-ws]").forEach(b => b.onclick = () => switchWorkspace(b.dataset.ws));
  if ($("#new-project-btn")) $("#new-project-btn").onclick = e => { e.stopPropagation(); openNewProject(); };
  if ($("#ws-settings")) $("#ws-settings").onclick = () => STATE.view === "settings" ? closeSettings() : openSettings();
  if ($("#ws-settings") && _UPDATE?.available) $("#ws-settings").classList.add("has-update");
  if ($("#ws-halt")) $("#ws-halt").onclick = () => haltEverything();
}

// Stop everything (core/halt.py): the owner's kill switch. No confirm on the way in, since
// Resume undoes it; the banner stays until Resume, also after a reload or a `leobot halt`.
let _HALTED = null;
function renderHalt(){
  let b = $("#halt-banner");
  if (!_HALTED) { b?.remove(); return; }
  if (!b) {
    b = document.createElement("div");
    b.id = "halt-banner"; b.className = "halt-banner"; b.setAttribute("role", "status");
    document.body.appendChild(b);
  }
  b.innerHTML = `${icon("stop")}<span>Everything is stopped. No bot runs and no job starts until you resume.</span>`
    + `<button class="btn sm" id="halt-resume">Resume</button>`;
  $("#halt-resume").onclick = resumeEverything;
}
async function loadHalt(){
  if (isPerson()) return;
  try { _HALTED = (await api("/api/halt")).halted; } catch { return; }
  renderHalt();
}
async function haltEverything(){
  if (isPerson()) return;
  try {
    _HALTED = (await api("/api/halt", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })).halted;
    renderHalt();
    toast("Stopped everything");
  } catch (e) { toast("Stop failed: " + e.message, true); }
}
async function resumeEverything(){
  try {
    await api("/api/resume", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    _HALTED = null;
    renderHalt();
    toast("Resumed");
  } catch (e) { toast("Resume failed: " + e.message, true); }
}
document.addEventListener("keydown", e => {
  if (e.ctrlKey && e.shiftKey && e.code === "Period" && !isPerson()) { e.preventDefault(); haltEverything(); }
});
setInterval(loadHalt, 15000);  // a `leobot halt` from a terminal shows here too

// Settings covers the whole machine, so it takes over the window (.settings-open)
// and closing it returns to exactly where you were.
let _BEFORE_SETTINGS = null;
function openSettings(hash = "#/settings"){
  if (STATE.view === "settings") return navigate(hash);
  _BEFORE_SETTINGS = { hash: location.hash, hidden: !!$("#app")?.classList.contains("canvas-hidden") };
  closeNav();
  window.ChatRooms?.showCanvas();
  navigate(hash);
}
function closeSettings(){
  const back = _BEFORE_SETTINGS;
  _BEFORE_SETTINGS = null;
  navigate(back?.hash || defaultRoute());
  if (!back || back.hidden) window.ChatRooms?.hideCanvas();
}

async function switchWorkspace(ws){
  if (window.ChatRooms?.busy()) return toast("Reply in progress · Esc to stop");
  const stillOn = routeGuard();
  const changed = ws !== _WS;
  if (changed) workspaceEpoch++;
  _WS = ws;
  try { localStorage.setItem("wsId", ws); } catch {}
  await renderRail();
  if (_WS !== ws) return;
  await window.ChatRooms?.enterWorkspace();
  if (_WS !== ws || !stillOn()) return;
  if (changed) {   // new company: back to the conversation, canvas closed but ready on its content
    if (ws === "hq" && !isPerson()) window.ChatRooms?.showCanvas();
    else window.ChatRooms?.hideCanvas();
    navigate(defaultRoute());
  } else if (STATE.view === "settings") closeSettings();
}
window.Workspaces = { switchTo: switchWorkspace, current: () => _WS };

// Sidebar sections the user folded away (Channels, Teammates, Your time).
const RAIL_COLLAPSED = new Set((() => { try { return JSON.parse(localStorage.getItem("railCollapsed")) || []; } catch { return []; } })());
// Narrow windows: the workspace bar and sidebar live in a drawer.
const closeNav = () => document.getElementById("app")?.classList.remove("nav-open");
// One menu open at a time; the button that opened it tracks aria-expanded.
const closeMenus = () => document.querySelectorAll(".menu.open").forEach(m => {
  m.classList.remove("open"); m._btn?.setAttribute("aria-expanded", "false");
});
function toggleMenu(btn, menu){
  const opening = !menu.classList.contains("open");
  closeMenus();
  if (!opening) return;
  menu.classList.add("open"); menu._btn = btn; btn.setAttribute("aria-expanded", "true");
}
document.addEventListener("click", closeMenus);
// Keyboard in an open menu: Escape closes it and puts focus back on its button; the arrows,
// Home and End move between its items (role="menu" promises that).
function menuKeys(e){
  const m = document.querySelector(".menu.open");
  if (!m) return;
  if (e.key === "Escape") {
    const inside = m.contains(document.activeElement) || m._btn === document.activeElement;
    closeMenus();
    if (inside) m._btn?.focus();
    return;
  }
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
  if (!m.contains(document.activeElement) && m._btn !== document.activeElement) return;
  const items = [...m.querySelectorAll("button:not([disabled]), a[href]")].filter(x => x.offsetParent !== null);
  if (!items.length) return;
  e.preventDefault();
  const at = items.indexOf(document.activeElement);
  const next = e.key === "Home" ? 0 : e.key === "End" ? items.length - 1
    : e.key === "ArrowDown" ? (at + 1) % items.length : (at <= 0 ? items.length - 1 : at - 1);
  items[next].focus();
}
document.addEventListener("keydown", menuKeys);

async function renderRail(){
  const epoch = workspaceEpoch;
  const skillsP = _SKILLS.length ? Promise.resolve(_SKILLS) : api("/api/skills-index").catch(() => []);
  const person = isPerson();   // an invited person: no ids, tree, posts or approvals (owner-only)
  const regP = person ? Promise.resolve(IdReg.load({})) : api("/api/id-registry").then(d => { IdReg.load(d); }).catch(() => IdReg.load({}));
  const schP = ensureSchemas();
  const wsP = api("/api/workspaces").then(d => d.workspaces || []).catch(() => [{ id: "hq", name: "HQ", kind: "hq" }]);
  const snapshot = await Promise.all([
    person ? [] : api("/api/tree"), person ? [] : api("/api/posts-index").catch(() => []),
    skillsP, regP, schP, wsP]);
  if (epoch !== workspaceEpoch) return;
  [_TREE, _POSTS, _SKILLS, , , _WORKSPACES] = snapshot;
  if (!wsById(_WS)) { _WS = _WORKSPACES[0]?.id || "hq"; try { localStorage.setItem("wsId", _WS); } catch {} }
  const ws = _WS, q = `?ws=${encodeURIComponent(ws)}`;
  const [bots, rooms, approvals] = await Promise.all([
    api("/api/bots" + q).then(d => d.bots || []).catch(() => []),
    api("/api/rooms" + q).then(d => d.rooms || []).catch(() => []),
    person ? {} : api("/api/approvals" + q).catch(() => ({})),
  ]);
  if (epoch !== workspaceEpoch || ws !== _WS) return;
  [_BOTS, _ROOMS, _APPROVALS] = [bots, rooms, approvals.approvals || []];
  [_RECEIPTS, _SENT, _APPROVED] = [approvals.receipts || [], approvals.sent || [], approvals.approved || []];
  renderWsBar();
  const w = wsById(_WS) || { id: "hq", name: "HQ", kind: "hq" };
  const roomRow = r => {
    const b = r.kind === "dm" ? botById(r.lead) : null;
    const lead = r.kind === "self" ? userAvatar(myAvatarId(), _ME.name || "You") : b ? botAvatar(b) : icon(r.private ? "lock" : "hash");
    const note = r.kind === "self" ? "you" : b?.handle ? `@${b.handle}` : "";
    return `<a class="room-row" href="#" data-room="${esc(r.id)}"${r.private ? ' title="Private channel"' : ""}>${lead}<span class="rail-name">${esc(r.name)}</span>${note ? `<span class="rail-note">${esc(note)}</span>` : ""}</a>`;
  };
  const section = (key, title, rows, add = "") => `<section class="rail-sec${RAIL_COLLAPSED.has(key) ? " collapsed" : ""}">
      <div class="rail-hdr"><button class="rail-tg" data-rail-tg="${key}" aria-expanded="${!RAIL_COLLAPSED.has(key)}">${icon("chevron")}<span>${title}</span></button>${add}</div>
      <nav class="nav${key === "time" ? "" : " rooms"}">${rows}</nav>
    </section>`;
  const channels = _ROOMS.filter(r => r.kind !== "dm" && r.kind !== "self");
  const manage = myRole() === "owner" || myRole() === "admin";
  const dms = _ROOMS.filter(r => r.kind === "self").concat(_ROOMS.filter(r => r.kind === "dm"));
  $("#rail").innerHTML = `
    <div class="rail-head">
      <div class="ws-name" id="brand-btn">${wsLogoUrl(w) ? `<img class="mark" src="${esc(wsLogoUrl(w))}" alt="">` : `<span class="mark t-${hueFor(w.id)}" aria-hidden="true">${esc(wsBadge(w))}</span>`}<b>${esc(w.name)}</b></div>
      <button class="rail-ib" id="rail-compose" title="New thread" aria-label="New thread">${icon("compose")}</button>
    </div>
    <div class="rail-scroll">
      <nav class="nav">
        ${_ME.kind === "owner" && _WS === "hq" ? `<a href="#/briefing" data-view="briefing">${icon("lock")}<span class="rail-name">Daily briefing</span></a>` : ""}
        ${person ? "" : `<a data-view="approvals">${icon("inbox")}<span class="rail-name">Approvals</span>${_APPROVALS.length ? `<span class="badge">${_APPROVALS.length}</span>` : ""}</a>
        ${w.id !== "hq" ? `<a data-view="files">${icon("folder")}<span class="rail-name">Files</span></a>` : ""}
        <a data-view="folders">${icon("link")}<span class="rail-name">Linked folders</span></a>
        <a data-view="content">${icon("layers")}<span class="rail-name">Content</span></a>`}
        <a data-view="team">${icon("users")}<span class="rail-name">Team</span><span class="count">${_BOTS.filter(b => b.active).length}</span></a>
      </nav>
      ${section("channels", "Channels", channels.map(roomRow).join(""),
        manage ? `<button class="add-btn" id="new-room-btn" title="New channel" aria-label="New channel">${icon("plus")}</button>` : "")}
      ${section("teammates", "Teammates", dms.map(roomRow).join(""))}
      ${person ? "" : section("time", "Your time", `
        <a data-view="needs">${icon("sun")}<span class="rail-name">Today</span></a>
        <a data-view="calendar">${icon("calendar")}<span class="rail-name">Calendar</span></a>
        <a data-view="operations">${icon("list-check")}<span class="rail-name">Operations</span></a>`)}
    </div>`;
  $("#rail").querySelectorAll("[data-view]").forEach(a => a.onclick = () => {
    if (!person && ["team", "folders"].includes(a.dataset.view)) return openSettings(projectSettings(_WS, a.dataset.view));
    closeNav();
    window.ChatRooms?.showCanvas();
    selectGlobal(a.dataset.view);
  });
  $("#rail").querySelectorAll("[data-room]").forEach(a => a.onclick = e => { e.preventDefault(); closeNav(); window.ChatRooms?.select(a.dataset.room); });
  $("#rail").querySelectorAll("[data-rail-tg]").forEach(b => b.onclick = () => {
    const key = b.dataset.railTg;
    RAIL_COLLAPSED.has(key) ? RAIL_COLLAPSED.delete(key) : RAIL_COLLAPSED.add(key);
    try { localStorage.setItem("railCollapsed", JSON.stringify([...RAIL_COLLAPSED])); } catch {}
    b.closest(".rail-sec").classList.toggle("collapsed", RAIL_COLLAPSED.has(key));
    b.setAttribute("aria-expanded", String(!RAIL_COLLAPSED.has(key)));
  });
  if ($("#new-room-btn")) $("#new-room-btn").onclick = e => { e.stopPropagation(); closeNav(); window.ChatRooms?.showCanvas(); navigate("#/room/new"); };
  $("#rail-compose").onclick = () => { closeNav(); window.ChatRooms?.newThread(); };
  window.ChatRooms?.refresh();
  highlight();
  if (STATE.view === "settings") loadSettingsTeams();
}

// Project the canvas is showing: the open view's project, else (unless
// viewOnly) the active room's.
function canvasProject(viewOnly=false){
  if (STATE.project) return _TREE.find(p => p.slug === STATE.project) || null;
  const prof = STATE.profile || CURRENT_PROFILE_SLUG;
  if (prof) return _TREE.find(p => p.profiles.some(x => x.slug === prof)) || null;
  if (STATE.channelGuidelines) return _TREE.find(p => p.profiles.some(pr => pr.channels.some(c => c.slug === STATE.channelGuidelines))) || null;
  const path = (location.hash || "").replace(/^#/, "");
  const m = path.match(/^\/project\/([^/]+)/);
  if (m && _TREE.some(p => p.slug === m[1])) return _TREE.find(p => p.slug === m[1]);
  return viewOnly ? null : wsProject();
}

// Canvas bar: a breadcrumb of what is open, Files, and a More menu holding the
// project's sections and profiles.
// kind: [icon, Files filter label, one item's label]
const KIND_META = {
  memo: ["doc", "Memos", "Memo"], experiment: ["flask", "Experiments", "Experiment"], doc: ["book", "Docs", "Doc"],
  roadmap: ["map", "Roadmap", "Roadmap"], plan: ["route", "Go-to-market", "Go-to-market plan"],
  content: ["calendar", "Content", "Content plan"], brief: ["compose", "Post briefs", "Post brief"], voice: ["mic", "Voice", "Voice"],
  canvas: ["layers", "Canvases", "Canvas"],
};
const VIEW_LABEL = { briefing: "Daily briefing", content: "Content", files: "Files", team: "Team", approvals: "Approvals", folders: "Linked folders", calendar: "Calendar", needs: "Today", operations: "Operations" };
const profileName = slug => _TREE.flatMap(p => p.profiles).find(x => x.slug === slug)?.name || slug;
// "Instagram, TikTok": the channels of a deliverable's profile.
const delivChannels = d => (_TREE.flatMap(p => p.profiles).find(x => x.slug === d.profile)?.channels || [])
  .map(c => PLAT_NAME[c.platform] || c.platform || c.slug).join(", ");

// [[label, route or null]] from the workspace down to the open item.
function canvasCrumbs(){
  const p = wsProject();
  const path = (location.hash || "").replace(/^#/, "").replace(/\?.*$/, "");
  if (/^\/settings\b/.test(path)) return settingsCrumbs(settingsPage(STATE.tab || "general"));
  const crumbs = [[p ? p.name : (wsById(_WS)?.name || "HQ"), defaultRoute()]];
  const prof = STATE.profile || CURRENT_PROFILE_SLUG;
  let m;
  if (/^\/content\b/.test(path)) crumbs.push(["Content", "#/content"]);
  else if ((m = path.match(/^\/profile\/([^/]+)/))) crumbs.push([profileName(m[1]), `#/profile/${m[1]}`]);
  else if ((m = path.match(/^\/post\/([^/]+)/))) {
    if (prof) crumbs.push([profileName(prof), `#/profile/${prof}`]);
    crumbs.push([(OSID.post(m[1]) || m[1]).split(".").pop(), null]);
  }
  else if ((m = path.match(/^\/project\/[^/]+\/([^/]+)$/))) crumbs.push([SECTIONS.find(x => x.key === m[1])?.label || m[1], null]);
  else if ((m = path.match(/^\/canvas\/(cv\d+)$/))) {
    if (!isPerson()) crumbs.push(["Canvases", "#/canvases"]);
    crumbs.push([CANVAS?.id === m[1] && CANVAS.doc ? CANVAS.doc.title : m[1], null]);
  }
  else if (path === "/canvases") crumbs.push(["Canvases", null]);
  else if (VIEW_LABEL[path.slice(1)]) crumbs.push([VIEW_LABEL[path.slice(1)], null]);
  return crumbs;
}

function renderCanvasNav(){
  const nav = $("#canvas-nav"); if (!nav) return;
  const p = STATE.view === "settings" ? null : wsProject();
  const crumbs = canvasCrumbs();
  // The open room's pinned canvases as tabs, plus a + for a new one.
  const room = STATE.view === "settings" || !_WORKSPACES.length ? null : window.ChatRooms?.current();
  const pins = room ? canvasPins(room) : null;
  const openCv = ((location.hash || "").match(/^#\/canvas\/(cv\d+)/) || [])[1];
  // Another room opened while a canvas shows: its Pin button follows that room.
  if (openCv && CANVAS?.id === openCv && CANVAS.doc && CANVAS.room !== (room || null) && CANVAS.roomPending !== room) {
    CANVAS.roomPending = room;
    requestCanvasReload();
  }
  const canNew = !!room && !noCanvasRoom(room);
  const tabs = pins && pins.length ? `<div class="cn-tabs" role="navigation" aria-label="Canvases in this channel">
      ${pins.map(c => `<button type="button" class="cn-tab" data-cn-tab="${esc(c.id)}"${c.id === openCv ? ' aria-current="page"' : ""}>${icon("layers")}<span>${esc(c.title)}</span></button>`).join("")}
    </div>` : "";
  nav.hidden = false;
  const inSettings = STATE.view === "settings";
  nav.innerHTML = `<div class="cn-row">
      ${inSettings ? `<button class="term-btn cn-menu" data-cn-menu title="Settings menu" aria-label="Open the settings menu">${icon("menu")}</button>
        <button class="term-btn" data-cn-back title="Back" aria-label="Back">${icon("arrow-left")}</button>` : ""}
      <span class="cn-crumb">${crumbs.map(([label, go], i) => i === crumbs.length - 1 || !go
        ? `<b>${esc(label)}</b>` : `<a href="${esc(go)}" data-go="${esc(go)}">${esc(label)}</a>`).join(icon("chevron-right"))}</span>
      ${canNew ? `<div class="cn-more"><button class="term-btn" data-cn-new aria-haspopup="menu" aria-expanded="false" title="New canvas" aria-label="New canvas">${icon("plus")}</button>
        <div class="menu" role="menu">
          <button type="button" role="menuitem" data-cn-blank>Blank canvas</button>
          <hr><div class="menu-h">From a template</div>
          <div data-cn-tpls><div class="menu-h">Loading templates…</div></div>
          ${isPerson() ? "" : `<hr><button type="button" role="menuitem" data-cn-canvases>All canvases</button>`}
        </div></div>` : ""}
      ${p ? `<button class="btn ghost sm cn-files${STATE.view === "files" ? " on" : ""}" data-cn-files>${icon("folder")} Files</button>
      <div class="cn-more"><button class="term-btn" data-cn-more aria-haspopup="menu" aria-expanded="false" title="More" aria-label="More">${icon("more")}</button>
        <div class="menu" role="menu">
          <div class="menu-h">Sections</div>
          ${SECTIONS.map(x => `<button data-cn-sec="${esc(x.key)}">${esc(x.label)}</button>`).join("")}
          ${(p.profiles || []).length ? `<hr><div class="menu-h">Profiles</div>
          ${p.profiles.map(x => `<button data-cn-prof="${esc(x.slug)}">${esc(x.name)}</button>`).join("")}` : ""}
          ${isPerson() ? "" : `<hr><button data-cn-canvases>All canvases</button>`}
          <hr><button data-cn-edit>Project settings</button>
        </div></div>` : ""}
      ${FOCUS_ID && STATE.view !== "content" ? `<button class="btn ghost sm" data-cn-all title="Show the rest of this section">Show all</button>` : ""}
      <button class="term-btn cn-close" data-cn-close title="${inSettings ? "Close settings" : "Close canvas"}" aria-label="${inSettings ? "Close settings" : "Close canvas"}">${icon("x")}</button>
    </div>${tabs}`;
  nav.querySelectorAll("[data-go]").forEach(a => a.onclick = () => navigate(a.dataset.go));
  nav.querySelector("[data-cn-back]")?.addEventListener("click", settingsBack);
  nav.querySelector("[data-cn-menu]")?.addEventListener("click", () => $("#app").classList.add("nav-open"));
  nav.querySelector("[data-cn-files]")?.addEventListener("click", () => navigate("#/files"));
  nav.querySelector("[data-cn-close]").onclick = () => STATE.view === "settings" ? closeSettings() : window.ChatRooms?.hideCanvas();
  nav.querySelector("[data-cn-more]")?.addEventListener("click", e => {
    e.stopPropagation();
    toggleMenu(e.currentTarget, e.currentTarget.nextElementSibling);
  });
  nav.querySelector("[data-cn-new]")?.addEventListener("click", e => {
    e.stopPropagation();
    const menu = e.currentTarget.nextElementSibling;
    toggleMenu(e.currentTarget, menu);
    if (menu.classList.contains("open")) void fillTemplateMenu(menu.querySelector("[data-cn-tpls]"));
  });
  nav.querySelector("[data-cn-blank]")?.addEventListener("click", () => createCanvas(null));
  nav.querySelectorAll("[data-cn-canvases]").forEach(b => b.onclick = () => navigate("#/canvases"));
  nav.querySelectorAll("[data-cn-tab]").forEach(b => b.onclick = () => navigate(`#/canvas/${b.dataset.cnTab}`));
  nav.querySelectorAll("[data-cn-sec]").forEach(b => b.onclick = () => selectSection(p.slug, b.dataset.cnSec));
  nav.querySelectorAll("[data-cn-prof]").forEach(b => b.onclick = () => selectProfile(b.dataset.cnProf, null));
  nav.querySelector("[data-cn-edit]")?.addEventListener("click", () => openEditProject(p.slug));
  nav.querySelector("[data-cn-all]")?.addEventListener("click", () => { setFocus(null); renderCanvasNav(); });
}

// Open one deliverable in the canvas, scrolled to its card. On project
// sections, focus also hides the other groups (a generated rule keyed on the
// item's id, so re-renders keep it); the Content view highlights the row.
let FOCUS_ID = null;
function setFocus(id){
  FOCUS_ID = id || null;
  let tag = document.getElementById("focus-style");
  if (!tag) { tag = document.createElement("style"); tag.id = "focus-style"; document.head.appendChild(tag); }
  tag.textContent = FOCUS_ID
    ? `#main .sec-group:not(:has([data-os-id="${CSS.escape(FOCUS_ID)}"])){display:none}`
    : "";
}
function openDeliverable(item){
  if (!item) return;
  window.ChatRooms?.showCanvas();
  const from = item.bot ? { bot: item.bot, at: item.updated } : null;
  navigate(item.link, { ...(item.profile ? { profileSlug: item.profile } : {}), focus: item.focus || null, from });
  if (!item.focus) return;
  let tries = 0;
  const seek = () => {
    const el = $("#main").querySelector(`[data-os-id="${CSS.escape(item.focus)}"]`);
    if (!el) { if (++tries < 20) setTimeout(seek, 100); return; }
    (el.closest(".post-row, .pf, .pcard, .post, .sec-group") || el).scrollIntoView({ block: "start", behavior: "smooth" });
  };
  setTimeout(seek, 60);
}

// ── Content (canvas default): every profile's posts, one card per profile ────
let CONTENT_FILTER = "all";              // all | ideas | drafts | ready | published
const CONTENT_EXPANDED = new Set();      // profile slugs showing every row
const CONTENT_COLLAPSED = new Set();     // profile slugs whose card is folded
const CONTENT_TABS = [["posts", "Posts"], ["calendar", "Calendar"], ["briefs", "Briefs"], ["voice", "Voice"]];
const CONTENT_FILTERS = [["all", "All"], ["ideas", "Ideas"], ["drafts", "Drafts"], ["ready", "Ready"], ["published", "Published"]];
const FILTER_EMPTY = { all: "No posts yet", ideas: "No ideas", drafts: "No drafts", ready: "Nothing ready", published: "Nothing published" };
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// The workspace's project, or every project in HQ. Profiles carry their
// identity hue, by position in the project.
const contentProjects = () => (wsProject() ? [wsProject()] : _TREE).map(p => ({
  ...p, profiles: (p.profiles || []).map((pf, i) => ({ ...pf, hue: ID_HUES[i % ID_HUES.length] })),
}));

const channelChips = channels => channels.map(c =>
  `<span class="plat">${platIcon(c.platform)}${esc(PLAT_NAME[c.platform] || c.platform || c.slug)}</span>`).join("");

// One post as a row: status, channels, date; title; excerpt; next step.
function postRowHtml(post, channels, { selectable = false, focused = false, selected = false, note = "" } = {}){
  const na = nextActionFor(post);
  const osId = OSID.post(post.id);
  const platforms = [...new Set((post.channels || []).map(sl => channels.find(c => c.slug === sl)).filter(Boolean))];
  const excerpt = post.concept
    ? `<div class="pr-x">${esc(post.concept)}</div>`
    : post.brief_path ? "" : `<div class="pr-x empty">Not written yet</div>`;
  return `<div class="post-row${focused ? " focused" : ""}${selected ? " sel" : ""}" data-post="${esc(post.id)}"${osId ? ` data-os-id="${esc(osId)}"` : ""}>
    ${selectable ? `<input type="checkbox" class="selbox" data-sel="${esc(post.id)}"${selected ? " checked" : ""} aria-label="Select post">` : ""}
    <div class="pr-top"><span class="stp ${STATUS_PILL_CLASS[post.status] || "idea"}">${esc(plainStatus(post.status))}</span>${channelChips(platforms)}
      <span class="when">${icon("clock")}${esc(post.date || "No date")}</span></div>
    <button type="button" class="pr-title" data-view="${esc(post.id)}">${esc(post.working_title || post.pillar || post.id)}</button>
    ${excerpt}
    <div class="pr-foot">
      ${na ? `<button class="btn sm${na.kind === "review" ? " primary" : ""}" data-act="${esc(post.id)}">${esc(na.label)}</button>` : ""}
      <button class="btn sm ghost" data-edit="${esc(post.id)}">Edit</button>
      ${note ? `<span class="focus-note">${icon("reply")}${esc(note)}</span>` : ""}
      <span class="pr-id">${sectionIdChip(osId)}</span>
    </div></div>`;
}

// Profile header shared by the Content cards and the profile page.
function profileHeadHtml(profile, { tag = "div", end = "", sub = "", chips = true } = {}){
  const name = profile.name || profile.slug;
  return `<${tag} class="pf-head">
      <span class="av t-${profile.hue || "slate"}" aria-hidden="true">${esc(name[0].toUpperCase())}</span>
      <div class="pf-id">
        <div class="pf-name"><a href="#/profile/${esc(profile.slug)}">${esc(name)}</a>${sectionIdChip(OSID.prof(profile.slug))}</div>
        <div class="pf-sub">${chips ? channelChips(profile.channels || []) : ""}${sub}</div>
      </div>
      <div class="pf-end">${end}</div>
    </${tag}>`;
}

// One collapsible card per profile; the first `limit` rows, then "Show N more".
function profileCardHtml(group, { limit = ContentView.PAGE_SIZE, filter = "all", focusId = null, note = "", collapsed = false } = {}){
  const { profile, counts, needsYou } = group;
  const posts = group.posts.filter(p => filter === "all" || STAGE_GROUP[p.status] === filter);
  const shown = posts.slice(0, limit);
  const channels = profile.channels || [];
  const mix = ["ideas", "drafts", "ready", "published"].filter(b => counts[b])
    .map(b => `<i class="mix-${b}" style="width:${(counts[b] / counts.all * 100).toFixed(1)}%"></i>`).join("");
  const rows = shown.map(p => {
    const focused = !!focusId && OSID.post(p.id) === focusId;
    return postRowHtml(p, channels, { focused, note: focused ? note : "" });
  }).join("") || `<div class="empty">${FILTER_EMPTY[group.posts.length ? filter : "all"]}</div>`;
  const osId = OSID.prof(profile.slug);
  return `<details class="pf${focusId && focusId === osId ? " focused" : ""}"${collapsed ? "" : " open"} data-profile="${esc(profile.slug)}"${osId ? ` data-os-id="${esc(osId)}"` : ""}>
    ${profileHeadHtml(profile, { tag: "summary",
      sub: needsYou ? `<span class="pf-needs">${needsYou} waiting on you</span>` : "",
      end: `${counts.all ? `<span class="mix" aria-hidden="true">${mix}</span>` : ""}<span class="cnt">${plural(counts.all, "post")}</span>${icon("chevron", "chev")}` })}
    ${rows}
    ${posts.length > shown.length ? `<button class="pf-more" data-pf-more="${esc(profile.slug)}">Show ${posts.length - shown.length} more</button>` : ""}
  </details>`;
}

const contentHead = (tab, summary) => `<div class="doc-head">
    <h2 class="doc-title">Content</h2>
    <p class="doc-lede">${esc(summary)}</p>
    <nav class="doc-tabs">${CONTENT_TABS.map(([k, label]) => `<a href="#/content${k === "posts" ? "" : "/" + k}"${k === tab ? ' class="on" aria-current="page"' : ""}>${label}</a>`).join("")}</nav>
  </div>`;

async function renderContent(tab = "posts"){
  const from = _NAV_EXTRAS.from || null, focusArrived = !!_NAV_EXTRAS.focus;
  const stillOn = routeGuard();
  const projects = contentProjects();
  const profiles = projects.flatMap(p => p.profiles);
  const noProfiles = `<div class="empty">No profiles yet. Ask a teammate in chat to set one up.</div>`;
  if (tab === "calendar") {
    const scope = wsProject() ? new Set(projects.flatMap(p => [p.slug, ...(p.products || []).map(x => x.slug),
      ...p.profiles.flatMap(pf => [pf.slug, ...(pf.channels || []).map(c => c.slug)])])) : null;
    return renderTimeline({ scope, head: contentHead(tab, plural(profiles.length, "profile")) });
  }
  if (tab === "briefs" || tab === "voice") {
    const [seg, key, ic, noun] = tab === "briefs" ? ["brief-specs", "specs", "doc", "brief spec"] : ["voices", "voices", "mic", "voice"];
    const lists = await Promise.all(profiles.map(pf =>
      api(`/api/profile/${encodeURIComponent(pf.slug)}/${seg}`).then(d => d[key] || []).catch(() => [])));
    if (!stillOn()) return;
    const cards = profiles.map((pf, i) => `<section class="pf">${profileHeadHtml(pf, { end: `<span class="cnt">${plural(lists[i].length, noun)}</span>` })}
        ${lists[i].map(x => `<a class="doc-row" href="#/profile/${esc(pf.slug)}/setup">${icon(ic)}<b>${esc(x.id)}</b>
          <span class="doc-row-x">${esc((x.text || "").split("\n").find(l => l.trim()) || "Empty")}</span>
          <span class="plat">${esc(x.platforms || "all")}</span></a>`).join("")
          || `<div class="empty">No ${noun}s yet</div>`}
      </section>`).join("");
    $("#main").innerHTML = `<div class="scroll"><div class="doc">${contentHead(tab, plural(profiles.length, "profile"))}${cards || noProfiles}</div></div>`;
    return;
  }

  const lists = await Promise.all(profiles.map(pf =>
    api(`/api/profile/${encodeURIComponent(pf.slug)}/posts`).catch(() => [])));
  if (!stillOn()) return;
  const posts = lists.flat();
  const byId = new Map(posts.map(p => [p.id, p]));
  const sections = projects.map(project => ({ project, groups: ContentView.groupByProfile(posts, project.profiles) }))
    .filter(sec => sec.groups.length);
  const groups = sections.flatMap(sec => sec.groups);
  const waiting = groups.reduce((n, g) => n + g.needsYou, 0);
  const summary = [plural(profiles.length, "profile"), plural(posts.length, "post"), waiting ? `${waiting} waiting on you` : ""]
    .filter(Boolean).join(" · ");
  const focusId = FOCUS_ID;
  if (focusArrived) CONTENT_FILTER = "all";   // a deliverable's row must be visible
  const age = from && relAge(from.at);
  const note = from ? `from @${botById(from.bot)?.handle || from.bot}, ${age === "now" ? "just now" : `${age} ago`}` : "";
  const total = b => groups.reduce((n, g) => n + g.counts[b], 0);

  const card = g => {
    const focused = !!focusId && (OSID.prof(g.profile.slug) === focusId || g.posts.some(p => OSID.post(p.id) === focusId));
    const opts = { filter: CONTENT_FILTER, focusId, note, collapsed: CONTENT_COLLAPSED.has(g.profile.slug) && !focused };
    return profileCardHtml(g, CONTENT_EXPANDED.has(g.profile.slug) || focused ? { ...opts, limit: Infinity } : opts);
  };
  const draw = () => {
    $("#main").innerHTML = `<div class="scroll"><div class="doc">${contentHead("posts", summary)}
      ${groups.length ? `<div class="filters">${CONTENT_FILTERS.map(([k, label]) => `<button type="button" class="chip${CONTENT_FILTER === k ? " on" : ""}" data-f="${k}" aria-pressed="${CONTENT_FILTER === k}">${label} <span class="n">${total(k)}</span></button>`).join("")}</div>
      ${sections.map(sec => `${wsProject() ? "" : `<h3 class="cv-project">${esc(sec.project.name)}</h3>`}${sec.groups.map(card).join("")}`).join("")}` : noProfiles}
    </div></div>`;
    const main = $("#main");
    main.querySelectorAll("[data-f]").forEach(c => c.onclick = () => { CONTENT_FILTER = c.dataset.f; draw(); });
    main.querySelectorAll("[data-pf-more]").forEach(b => b.onclick = () => { CONTENT_EXPANDED.add(b.dataset.pfMore); draw(); });
    main.querySelectorAll("details.pf").forEach(d => d.addEventListener("toggle", () => {
      d.open ? CONTENT_COLLAPSED.delete(d.dataset.profile) : CONTENT_COLLAPSED.add(d.dataset.profile);
    }));
    const open = (id, suffix = "") => navigate(`#/post/${id}${suffix}`, { profileSlug: byId.get(id)?.profile_slug });
    main.querySelectorAll("[data-view]").forEach(a => a.onclick = () => open(a.dataset.view));
    main.querySelectorAll("[data-edit]").forEach(b => b.onclick = () => open(b.dataset.edit, "/edit"));
    main.querySelectorAll("[data-act]").forEach(b => b.onclick = async () => {
      const post = byId.get(b.dataset.act);
      b.disabled = true;
      if (!await runNextAction(post, post.profile_slug)) { b.disabled = false; return; }
      renderRail();
      if (stillOn()) renderContent("posts");
    });
  };
  draw();
}

// Files: everything this company's team has handed you, newest first.
async function renderFiles(){
  const p = wsProject();
  if (!p) { $("#main").innerHTML = `<div class="scroll"><div class="empty">Files live in each company's workspace.</div></div>`; return; }
  const stillOn = routeGuard();
  const files = (await api(`/api/files?ws=${encodeURIComponent(_WS)}`).catch(() => ({}))).files || [];
  if (!stillOn()) return;
  let filt = "all";
  const kinds = [...new Set(files.map(f => f.kind))];
  const draw = () => {
    const list = filt === "all" ? files : files.filter(f => f.kind === filt);
    const rows = list.length ? list.map((f, i) => `<div class="post file-row" data-file="${i}">
        <span class="kind-ic">${icon(KIND_META[f.kind]?.[0] || "doc")}</span>
        <div class="t">${esc(f.label)}<small>${esc(KIND_META[f.kind]?.[1] || f.kind)}${f.status ? ` · ${esc(f.status)}` : ""} · ${relAge(f.updated)}</small></div>
        <button class="go">Open</button></div>`).join("")
      : `<div class="empty">Nothing here yet. Ask in #general, e.g. "@cmo draft our positioning".</div>`;
    $("#files-list").innerHTML = `<div class="filters" style="margin-bottom:12px">
        <button class="chip${filt === "all" ? " on" : ""}" data-kind="all">All <span class="n">${files.length}</span></button>
        ${kinds.map(k => `<button class="chip${filt === k ? " on" : ""}" data-kind="${esc(k)}">${esc(KIND_META[k]?.[1] || k)}</button>`).join("")}
      </div><div class="rowc">${rows}</div>`;
    $("#files-list").querySelectorAll("[data-kind]").forEach(c => c.onclick = () => { filt = c.dataset.kind; draw(); });
    $("#files-list").querySelectorAll("[data-file]").forEach(r => r.onclick = () => openDeliverable(list[+r.dataset.file]));
  };
  $("#main").innerHTML = `<div class="topbar"><div><div class="crumbs">${esc(p.name)}</div><h1 class="title">Files</h1></div></div>
    <div class="scroll"><div id="files-list"></div></div>`;
  draw();
}

// ── canvases: pinned tabs, the canvas page, block editors, list grid, history ──
// Blocks are drawn by canvas-view.js; this part fetches, wires events and writes.
// Every write goes through POST /api/canvases with the version it read: a 409
// means someone changed it first, so the page reloads and says so.
const CANVAS_STALE = "Changed by someone else: reloaded";
const CANVAS_PINS = { key: null, list: null, at: 0, pending: null, req: 0 };
// The open canvas: {id, ws, doc, lists and missing (by list block id), editing, drafts, preview,
// conflict (text blocks someone else changed mid-edit), editCell, colForm, limits (by block), history}.
let CANVAS = null;
let CANVAS_BROWSER_WATCH = null;
function stopCanvasBrowserWatch(){
  CANVAS_BROWSER_WATCH?.();
  CANVAS_BROWSER_WATCH = null;
}

// Rooms with no canvas pins: notes to self (one room id for everyone), and a bot DM for a coworker.
function noCanvasRoom(room){
  const kind = roomById(room)?.kind;
  return kind === "self" || (isPerson() && kind === "dm");
}

// Canvases pinned in `room`, in pin order; null while the first load runs.
// Loads in the background and redraws the canvas bar when it lands.
function canvasPins(room){
  // A coworker has no HQ and no tabs in DM rooms, and notes to self hold no canvases:
  // the server answers 404, so never ask.
  if ((isPerson() && room.startsWith("hq/")) || noCanvasRoom(room)) return [];
  const key = `${_WS}|${room}`;
  const have = CANVAS_PINS.key === key ? CANVAS_PINS.list : null;
  if (have && Date.now() - CANVAS_PINS.at < 30000) return have;
  if (CANVAS_PINS.pending !== key) {
    CANVAS_PINS.pending = key;
    const req = ++CANVAS_PINS.req;   // a later request wins, whatever order the answers land in
    api(`/api/canvases?ws=${encodeURIComponent(_WS)}&room=${encodeURIComponent(room)}`)
      .then(d => {
        const byId = Object.fromEntries((d.canvases || []).map(c => [c.id, c]));
        return (d.pins || []).map(id => byId[id]).filter(Boolean);
      })
      .catch(() => [])
      .then(list => {
        if (req !== CANVAS_PINS.req) return;
        const changed = CANVAS_PINS.key !== key || CanvasView.pinSig(CANVAS_PINS.list) !== CanvasView.pinSig(list);
        Object.assign(CANVAS_PINS, { key, list, at: Date.now(), pending: null });
        // Redraw only on a change: the poll below must not close an open menu.
        if (changed && `${_WS}|${window.ChatRooms?.current()}` === key) renderCanvasNav();
      });
  }
  return have;
}
// Reload the open room's tabs after a change. The old tabs stay until the new list
// lands, and the bar redraws only if it differs (no flash, open menus stay open).
function refreshCanvasPins(){
  Object.assign(CANVAS_PINS, { at: 0, pending: null });
  const room = STATE.view === "settings" ? null : window.ChatRooms?.current();
  if (room) canvasPins(room);
}
// Bots and coworkers pin canvases too: the tabs refresh every 30 s while the canvas
// pane shows (the pane hides with #app.canvas-hidden) in a visible browser tab.
const canvasPaneShown = () => !$("#app")?.classList.contains("canvas-hidden");
setInterval(() => {
  const room = window.ChatRooms?.current();
  if (document.visibilityState === "visible" && room && STATE.view !== "settings" && canvasPaneShown()) canvasPins(room);
}, 30000);

async function cvFetch(url, opts){
  const r = await fetch(url, opts);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(j.error || "Error " + r.status); e.status = r.status; throw e; }
  return j;
}
const cvQuery = (extra = {}) => new URLSearchParams({ ws: _WS, ...extra }).toString();

// One canvas command. Answers null when it did not land (and says why). `onStale`
// runs on a 409 before the reload, so a caller can keep what the viewer typed.
async function canvasCmd(cmd, params, onStale){
  try {
    return await cvFetch("/api/canvases", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ws: _WS, cmd, params }) });
  } catch (e) {
    if (e.status === 409) { onStale?.(); toast(CANVAS_STALE); await reloadCanvas(); return null; }
    if (e.status === 404) { toast("Not found: it was deleted or is no longer shared with you"); await reloadCanvas(); return null; }
    toast(e.message || "Could not save");
    return null;
  }
}

async function fillTemplateMenu(box){
  if (!box) return;
  const out = await canvasCmd("list-templates", {});   // fresh each time: bots save new ones
  const tpls = out?.templates || [];
  if (!box.isConnected) return;
  box.innerHTML = tpls.length
    ? tpls.map(t => `<button type="button" role="menuitem" data-cn-tpl="${esc(t.id)}">${esc(t.title)}</button>`).join("")
    : `<div class="menu-h">No templates yet</div>`;
  box.querySelectorAll("[data-cn-tpl]").forEach(b => b.onclick = () => createCanvas(b.dataset.cnTpl));
}

// A new canvas, blank or from a template, pinned in the open room.
async function createCanvas(template){
  closeMenus();
  const params = {};
  if (template) params.template = template;
  else {
    const title = (prompt("Name the canvas") || "").trim();
    if (!title) return;
    params.title = title;
  }
  const room = window.ChatRooms?.current();
  if (room && !noCanvasRoom(room)) params.pin = room;
  const out = await canvasCmd("create-canvas", params);
  if (!out?.id) return;
  refreshCanvasPins();
  window.ChatRooms?.showCanvas();
  navigate("#/canvas/" + encodeURIComponent(out.id));
}

const isoAge = iso => { const t = Date.parse(iso || ""); return Number.isFinite(t) ? relAge(t / 1000) : ""; };
const myCanvasTag = () => isPerson() ? "person:" + _ME.id : "owner";
function canvasWho(tag){
  const t = String(tag || "");
  if (t === "owner") return isPerson() ? "Owner" : "You";
  if (t === myCanvasTag()) return "You";
  if (t.startsWith("bot:")) return botById(t.slice(4))?.name || t.slice(4);
  if (t.startsWith("person:")) return "Coworker";
  return t;
}
const roomLabel = id => { const r = roomById(id); return r ? (r.kind === "dm" ? r.name : "#" + r.name) : String(id || "").split("/").pop(); };
function canvasViewRoutes(){
  if (isPerson() || _WS === "hq") return [];
  return SECTIONS.map(x => ["#/project/" + _WS + "/" + x.key, x.label]);
}
// formatMdDoc answers empty text with memo copy ("fill via chat"): a canvas block has its own
// empty lines, so blank or contentless markdown is "" here.
function cvMd(s){
  const html = (s != null && String(s).trim()) ? formatMdDoc(s) : "";
  return html.startsWith('<p class="memo-empty">') ? "" : html;
}
function canvasHelpers(doc){
  const canEdit = !isPerson() || doc.coworkers !== "view";
  return { esc, md: cvMd, icon, owner: !isPerson(), canEdit, canOpen: !isPerson(), ws: _WS,
    memoSection: _SCHEMAS?.memo_section || {}, viewRoutes: canvasViewRoutes(), who: canvasWho,
    bots: _BOTS.filter(b => b.active).map(b => ({ id: b.id, name: b.name })) };
}

// Load the canvas, its lists and the room's pin state. Loads may overlap (a write's
// reload, a bot's deliverable): each takes a sequence number and only the newest one
// lands, so an older answer never overwrites newer data. Answers whether it landed.
async function loadCanvas(st){
  const seq = st.loadSeq = (st.loadSeq || 0) + 1;
  const room = window.ChatRooms?.current() || null;
  const pinsP = room && !noCanvasRoom(room)
    ? cvFetch(`/api/canvases?${cvQuery({ room })}`).then(d => (d.pins || []).includes(st.id)).catch(() => false)
    : Promise.resolve(false);
  let doc;
  try {
    doc = await cvFetch(`/api/canvases/${encodeURIComponent(st.id)}?${cvQuery()}`);
  } catch (e) {
    if (seq !== st.loadSeq) return false;
    st.doc = null; st.room = room; st.roomPending = null;
    st.error = e.status === 404 ? "gone" : (e.message || "error");
    return true;
  }
  // Each list block gets the rows of its own saved filter, sort and page size. Blocks
  // asking the very same thing share one fetch.
  const lists = {}, missing = {}, fetches = {};
  const blocks = (doc.blocks || []).filter(b => b.type === "list" && b.list && !b.summary?.deleted);
  await Promise.all(blocks.map(async b => {
    const view = b.view || {};
    const q = { limit: String(st.limits[b.id] || 100) };
    if (view.filter && Object.keys(view.filter).length) q.filter = JSON.stringify(view.filter);
    if (view.sort) q.sort = view.sort;
    const url = `/api/lists/${encodeURIComponent(b.list)}?${cvQuery(q)}`;
    fetches[url] = fetches[url] || cvFetch(url);
    try { lists[b.id] = await fetches[url]; }
    catch (e) { if (e.status === 404) missing[b.id] = true; }
  }));
  const pinnedHere = await pinsP;
  if (seq !== st.loadSeq) return false;
  Object.assign(st, { doc, error: null, lists, missing, pinnedHere, room, roomPending: null });
  st.projects = {}; st.viewDone = {};   // view blocks redraw from fresh data once per load
  // A bot or coworker pinned or unpinned it since the tabs loaded: reload them.
  const tabs = CANVAS_PINS.key === `${_WS}|${room}` ? CANVAS_PINS.list : null;
  if (tabs && tabs.some(c => c.id === st.id) !== pinnedHere) refreshCanvasPins();
  if (st.history) await loadCanvasHistory(st, seq);
  return seq === st.loadSeq;
}

async function loadCanvasHistory(st, seq = st.loadSeq){
  const ids = [st.id, ...new Set(Object.values(st.lists || {}).map(d => d.id))];
  const all = await Promise.all(ids.map(fid =>
    cvFetch(`/api/${fid.startsWith("cv") ? "canvases" : "lists"}/${encodeURIComponent(fid)}/history?${cvQuery({ limit: "50" })}`)
      .then(d => (d.entries || []).map(e => ({ ...e, fid }))).catch(() => [])));
  if (seq !== st.loadSeq) return;   // a newer load owns the page now
  st.entries = all.flat().sort((a, b) => String(b.at || "").localeCompare(String(a.at || ""))).slice(0, 80);
}

async function renderCanvas(cv){
  const stillOn = routeGuard();
  if (!CANVAS || CANVAS.id !== cv || CANVAS.ws !== _WS) {
    CANVAS = { id: cv, ws: _WS, doc: null, lists: {}, missing: {}, editing: {}, drafts: {}, preview: {}, conflict: {},
      announce: {}, itemDrafts: {}, pathDrafts: {}, editCell: null, colForm: null, limits: {}, history: false,
      entries: [], projects: {}, viewHtml: {}, viewDone: {}, loadSeq: 0, reloadPending: false };
    $("#main").innerHTML = `<div class="scroll"><div class="empty">Loading canvas…</div></div>`;
  }
  const st = CANVAS;
  const landed = await loadCanvas(st);
  if (!landed || !stillOn() || CANVAS !== st) return;
  drawCanvas();
  renderCanvasNav();   // the breadcrumb now knows the title
}

// Reload the open canvas after a write, keeping focus, scroll and what is typed.
async function reloadCanvas(){
  const st = CANVAS;
  if (!st || !/^#\/canvas\//.test(location.hash || "")) return;
  const stillOn = routeGuard();
  st.reloadPending = false;
  if (await loadCanvas(st) && stillOn() && CANVAS === st) drawCanvas();
}

// A focused text field in the canvas holding unsaved text.
function canvasTyping(){
  const a = document.activeElement;
  const shell = $("#main .cv-shell");
  return !!(shell && a && shell.contains(a) && a.matches("input:not([type=checkbox]), textarea")
    && a.value !== a.defaultValue);
}
// A reload nobody asked for here (a bot's deliverable, another room opened): while the
// viewer is mid-edit it waits, and runs when the edit ends (drawCanvas, focus leaving).
function requestCanvasReload(){
  const st = CANVAS;
  if (!st || !/^#\/canvas\//.test(location.hash || "")) return;
  if (CanvasView.busy(st, canvasTyping())) { st.reloadPending = true; return; }
  void reloadCanvas();
}
function runPendingReload(st){
  if (st.reloadPending && CANVAS === st && !CanvasView.busy(st, canvasTyping())) setTimeout(reloadCanvas, 0);
}

// Copy what the viewer typed out of the live fields before a redraw replaces them:
// the cell editor, the rename and column forms, the add-item and add-file inputs.
function captureCanvasInputs(st){
  const shell = $("#main .cv-shell");
  if (!shell) return;
  const ed = shell.querySelector("[data-cv-celledit]");
  const e = st.editCell, td = ed?.closest("td");
  if (ed && e && cvBk(td) === e.bk && td.closest("[data-rw]")?.dataset.rw === e.rw && td.dataset.cvCell === e.key) e.draft = ed.value;
  const rn = shell.querySelector("[data-cv-renameform] input[name=title]");
  if (rn && st.renaming) st.renameDraft = rn.value;
  const cf = shell.querySelector("[data-cv-colform]");
  if (cf && st.colForm && cf.dataset.cvColform === st.colForm.bk && (cf.dataset.key || "") === (st.colForm.key || ""))
    st.colForm.draft = { label: cf.elements.label.value, type: cf.elements.type.value, options: cf.elements.options.value };
  shell.querySelectorAll("[data-cv-additem]").forEach(f => { st.itemDrafts[f.dataset.cvAdditem] = f.elements.text.value; });
  shell.querySelectorAll("[data-cv-addpath]").forEach(f => { st.pathDrafts[f.dataset.cvAddpath] = f.elements.path.value; });
  shell.querySelectorAll("[data-cv-md]").forEach(t => { st.drafts[t.dataset.cvMd] = t.value; });
}

// A redraw may replace the submitted form while its write is pending. Clear only
// that submitted value in the live form, never text typed for the next addition.
function clearCanvasAddInput(st, bk, kind, submitted){
  const drafts = kind === "item" ? st.itemDrafts : st.pathDrafts;
  const field = kind === "item" ? "text" : "path";
  const live = CANVAS === st
    ? $("#main").querySelector(`[data-cv-add${kind}="${CSS.escape(bk)}"]`)?.elements[field] : null;
  if (live?.value === submitted) live.value = "";
  if (live) drafts[bk] = live.value;
  else if (drafts[bk] === submitted) drafts[bk] = "";
}

// Where focus is, to put it back after a redraw: the element's own data-cv-* attribute,
// or (a form field) its form's attribute plus the field name.
function canvasFocusKey(){
  const a = document.activeElement;
  if (!a || !$("#main").contains(a)) return null;
  const own = el => [...el.attributes].map(x => x.name).find(n => n.startsWith("data-cv-"));
  let el = a, field = null, name = own(a);
  if (!name && a.form && own(a.form)) { el = a.form; field = a.name; name = own(a.form); }
  if (!name) return null;
  const scope = el.closest("[data-rw]")?.dataset.rw || el.closest("[data-bk]")?.dataset.bk || "";
  return { name, value: el.getAttribute(name), scope, field, caret: a.selectionStart ?? null };
}
function canvasRestoreFocus(k){
  if (!k) return;
  const all = [...$("#main").querySelectorAll("[" + k.name + '="' + CSS.escape(k.value) + '"]')];
  const scopeOf = e => e.closest("[data-rw]")?.dataset.rw || e.closest("[data-bk]")?.dataset.bk || "";
  let el = all.find(e => scopeOf(e) === k.scope) || all[0];
  if (el && k.field) el = el.elements?.[k.field];
  if (!el) return;
  el.focus();
  if (k.caret != null && typeof el.setSelectionRange === "function") { try { el.setSelectionRange(k.caret, k.caret); } catch {} }
}

function drawCanvas(){
  const st = CANVAS;
  if (!st || st.ws !== _WS || (location.hash || "").split("?")[0] !== "#/canvas/" + st.id) return;
  stopCanvasBrowserWatch();
  const main = $("#main");
  if (!st.doc) {
    const msg = st.error === "gone"
      ? "This canvas was deleted, or it is not pinned in a channel you can see."
      : `Could not load this canvas: ${esc(st.error)}`;
    main.innerHTML = `<div class="scroll"><div class="empty">${msg}</div></div>`;
    return;
  }
  const focus = canvasFocusKey();
  captureCanvasInputs(st);
  const top = $("#cv-scroll")?.scrollTop || 0;
  const doc = st.doc;
  const h = canvasHelpers(doc);
  const room = st.room;
  const pinned = !!st.pinnedHere;
  const { mayDelete, mayPin } = CanvasView.rights({ person: isPerson(), me: myCanvasTag(), doc, pinned,
    roomKind: roomById(room)?.kind, canEdit: h.canEdit });
  const outside = doc.outside ? `<span class="tag cv-outside" title="Written by a coworker, or by a bot after it read outside content">Outside content</span>` : "";
  const trustAll = !isPerson() && (doc.outside || (doc.blocks || []).some(b => b.outside || (b.items || []).some(i => i.outside)))
    ? `<button type="button" class="btn sm" data-cv-trustall>Trust all</button>` : "";
  const titleHtml = st.renaming
    ? `<form class="cv-inline" data-cv-renameform><input class="cv-input" name="title" value="${esc(st.renameDraft ?? doc.title)}" aria-label="Canvas name" maxlength="200" required autocomplete="off">
        <button class="btn primary sm" type="submit">Save</button><button class="btn ghost sm" type="button" data-cv-renamecancel>Cancel</button></form>`
    : `<h1 class="title">${esc(doc.title)}</h1>`;
  const coworkers = isPerson() ? (doc.coworkers === "view" ? `<span class="tag">View only</span>` : "")
    : `<label class="cv-note">Coworkers <select class="cv-input" data-cv-coworkers aria-label="What coworkers may do">
        <option value="edit"${doc.coworkers !== "view" ? " selected" : ""}>can edit</option>
        <option value="view"${doc.coworkers === "view" ? " selected" : ""}>can view</option></select></label>`;
  const pinBtn = room && mayPin
    ? `<button type="button" class="btn ghost sm" data-cv-pin="${pinned ? "off" : "on"}">${pinned ? "Unpin from" : "Pin to"} ${esc(roomLabel(room))}</button>` : "";
  const blocks = (doc.blocks || []).map(b => CanvasView.blockHtml(b, st, h)).join("")
    || `<div class="empty">This canvas is empty.${h.canEdit ? " Add a block below." : ""}</div>`;
  const types = [["text", "Text"], ["checklist", "Checklist"], ["list", "List"], ["files", "Files"]]
    .concat(h.viewRoutes.length ? [["view", "View"]] : [])
    .concat(h.owner && h.bots.length ? [["browser", "Browser"]] : []);
  const addBar = h.canEdit ? `<div class="cv-add" role="group" aria-label="Add a block"><span class="cv-note">Add</span>
      ${types.map(([t, l]) => `<button type="button" class="btn sm" data-cv-add="${t}">${icon("plus")} ${l}</button>`).join("")}</div>` : "";
  const history = st.history ? canvasHistoryHtml(st) : "";
  main.innerHTML = `<div class="cv-shell"><div class="topbar cv-top"><div class="cv-titlewrap">${titleHtml}${outside}</div>
      <div class="topbar-end">
        ${h.canEdit && !st.renaming ? `<button type="button" class="btn ghost sm" data-cv-rename>Rename</button>` : ""}
        ${coworkers}${pinBtn}${trustAll}
        <button type="button" class="btn ghost sm" data-cv-history aria-expanded="${st.history ? "true" : "false"}">History</button>
        ${mayDelete ? `<button type="button" class="btn ghost sm danger-btn" data-cv-delete>Delete</button>` : ""}
      </div></div>
    <div class="cv-layout"><div class="scroll" id="cv-scroll"><div class="cv-page">${blocks}${addBar}</div></div>${history}</div></div>`;
  $("#cv-scroll").scrollTop = top;
  wireCanvas(main.querySelector(".cv-shell"), h);
  CANVAS_BROWSER_WATCH = watchCanvasBrowsers(main.querySelector(".cv-shell"), st);
  fillViewBlocks();
  canvasRestoreFocus(focus);
  if (st.focusNext) { const sel = st.focusNext; st.focusNext = null; main.querySelector(sel)?.focus(); }
  // A conflict alert is announced once: later redraws draw it without role="alert".
  st.announce = {};
  if (st.editCell) st.editCell.announce = false;
  runPendingReload(st);
}

// Refresh browser pixels and labels without replacing focused controls.
function paintCanvasBrowsers(root, st){
  root.querySelectorAll("[data-cv-browser]").forEach(box => {
    const bot = box.dataset.cvBrowser;
    const frame = st.browsers?.[bot];
    const error = st.browserErrors?.[bot] || "";
    const stopping = !!st.browserStopping?.[bot];
    const text = (selector, value) => {
      const el = box.querySelector(selector);
      if (el.textContent !== value) el.textContent = value;
      return el;
    };
    text("[data-cv-browser-status]", stopping ? "Stopping…" : frame ? (frame.live ? "Browsing" : "Not browsing")
      : error ? "Browser unavailable" : "Loading browser…");
    text("[data-cv-browser-title]", frame?.title || "").hidden = !frame?.title;
    const url = text("[data-cv-browser-url]", frame?.url || "");
    url.hidden = !frame?.url;
    if (/^https?:\/\//i.test(frame?.url || "") && CanvasView.safeHref(frame.url)) url.href = frame.url;
    else url.removeAttribute("href");
    const image = box.querySelector("[data-cv-browser-image]");
    const source = CanvasView.browserImage(frame?.image) ? frame.image : null;
    image.hidden = !source;
    if (source && image.getAttribute("src") !== source) image.src = source;
    else if (!source) image.removeAttribute("src");
    box.querySelector("[data-cv-browser-empty]").hidden = !!source;
    let captured = Number.isFinite(frame?.at) ? new Date(frame.at * 1000) : null;
    if (captured && !Number.isFinite(captured.getTime())) captured = null;
    text("[data-cv-browser-time]", captured ? "Last screenshot: " + captured.toLocaleString() : "").hidden = !captured;
    text("[data-cv-browser-error]", error).hidden = !error;
    const stop = text("[data-cv-stopbot]", stopping ? "Stopping…" : "Stop");
    stop.disabled = stopping || !frame?.live;
  });
}

function watchCanvasBrowsers(root, st){
  const boxes = [...root.querySelectorAll("[data-cv-browser]")];
  if (!boxes.length) return () => {};
  st.browsers ||= {}; st.browserErrors ||= {}; st.browserStopping ||= {};
  st.browserPollAt ||= {}; st.browserGeneration ||= {};
  const visible = new Set(), requests = new Map();
  let closed = false;
  const here = () => !closed && CANVAS === st && _WS === st.ws
    && (location.hash || "").split("?")[0] === "#/canvas/" + st.id;
  const tick = () => {
    if (!here() || document.visibilityState !== "visible" || !canvasPaneShown()) return;
    const bots = new Set([...visible].filter(b => b.isConnected).map(b => b.dataset.cvBrowser));
    for (const bot of bots) {
      if (requests.has(bot) || st.browserStopping[bot] || Date.now() - (st.browserPollAt[bot] || 0) < 3000) continue;
      st.browserPollAt[bot] = Date.now();
      const controller = new AbortController();
      const generation = st.browserGeneration[bot] || 0;
      requests.set(bot, controller);
      cvFetch("/api/browser/live?" + new URLSearchParams({ ws: st.ws, bot }), { signal: controller.signal })
        .then(frame => {
          if (!here() || generation !== (st.browserGeneration[bot] || 0)) return;
          st.browsers[bot] = frame; delete st.browserErrors[bot];
          paintCanvasBrowsers(root, st);
        }).catch(e => {
          if (!here() || controller.signal.aborted || e.status === 429) return;
          st.browserErrors[bot] = "Could not refresh browser: " + e.message + ". Retrying while visible.";
          paintCanvasBrowsers(root, st);
        }).finally(() => requests.delete(bot));
    }
  };
  const observer = new IntersectionObserver(entries => {
    entries.forEach(e => e.isIntersecting ? visible.add(e.target) : visible.delete(e.target));
    tick();
  });
  boxes.forEach(box => observer.observe(box));
  paintCanvasBrowsers(root, st);
  const timer = setInterval(tick, 3000);
  document.addEventListener("visibilitychange", tick);
  return () => {
    closed = true; observer.disconnect(); clearInterval(timer);
    document.removeEventListener("visibilitychange", tick);
    requests.forEach(c => c.abort());
  };
}

async function stopCanvasBrowser(root, st, bot){
  st.browserStopping ||= {}; st.browserGeneration ||= {}; st.browsers ||= {};
  if (st.browserStopping[bot]) return;
  st.browserStopping[bot] = true;
  st.browserGeneration[bot] = (st.browserGeneration[bot] || 0) + 1;
  paintCanvasBrowsers(root, st);
  try {
    await cvFetch("/api/chat-stop", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ws: st.ws, bot }) });
    st.browsers[bot] = { ...st.browsers[bot], live: false };
  } catch (e) { toast("Could not stop browser: " + e.message); }
  finally {
    st.browserStopping[bot] = false;
    // A redraw during the await swapped the shell: paint the live one, not the detached root.
    const live = $("#main .cv-shell");
    if (CANVAS === st && live) paintCanvasBrowsers(live, st);
  }
}

function canvasHistoryHtml(st){
  const mine = myCanvasTag();
  const rows = (st.entries || []).map(e => {
    const can = !isPerson() || e.by === mine;
    const list = Object.values(st.lists || {}).find(d => d.id === e.fid);
    const where = e.fid === st.id ? "" : ` · ${esc(list?.title || e.fid)}`;
    const undo = can && e.op !== "undo" ? `<button type="button" class="btn ghost sm" data-cv-undo="${esc(e.id)}" data-fid="${esc(e.fid)}">Undo</button>` : "";
    return `<li><div><b>${esc(CanvasView.historyLabel(e))}</b><small>${esc(canvasWho(e.by))}${where} · ${esc(isoAge(e.at))}</small></div>${undo}</li>`;
  }).join("");
  return `<aside class="cv-history" aria-label="History"><div class="cv-hhead"><h2>History</h2>
      <button type="button" class="term-btn" data-cv-history aria-label="Close history">${icon("x")}</button></div>
    ${rows ? `<ul>${rows}</ul>` : `<p class="cv-note">No changes yet.</p>`}</aside>`;
}

// View blocks: a project section (any workspace's) drawn read-only (inert) inside the
// block. Other pages (Content, Calendar, ...) draw only into the main view, with
// fetches and handlers of their own, so they keep an Open link instead.
// The project is fetched once per load and the drawing kept across redraws.
async function fillViewBlocks(){
  const st = CANVAS;
  const boxes = [...$("#main").querySelectorAll("[data-cv-view]")];
  if (!boxes.length) return;
  if (!isPerson()) await ensureIdRegistry();
  for (const box of boxes) {
    const bk = box.dataset.cvView;
    const b = (st.doc.blocks || []).find(x => x.id === bk);
    const route = b?.route || "";
    const m = route.match(/^#\/project\/([a-z0-9][a-z0-9-]*)\/([^/]+)$/);
    let html;
    if (isPerson()) html = `<p class="cv-note">Views show to the owner only.</p>`;
    else if (!m || !SECTIONS.some(x => x.key === m[2]))
      html = `<p class="cv-note">Only project sections draw inside a canvas. Open shows this page.</p>`;
    else if (st.viewDone[bk] === route) continue;
    else {
      try {
        st.projects[m[1]] = st.projects[m[1]] || api(`/api/project/${encodeURIComponent(m[1])}`);
        html = sectionBodyHtml(m[1], await st.projects[m[1]], m[2]);
      } catch (e) {
        html = `<p class="cv-note">Could not load this view: ${esc(e.message)}</p>`;
      }
      if (CANVAS !== st) return;
    }
    st.viewDone[bk] = route;
    st.viewHtml[bk] = { route, html };
    const now = $("#main").querySelector(`[data-cv-view="${CSS.escape(bk)}"]`);   // a redraw may have replaced it
    if (now && now.innerHTML !== html) now.innerHTML = html;
  }
}

const cvBlock = bk => (CANVAS?.doc?.blocks || []).find(b => b.id === bk);
// List data and rows are kept per list block (each block has its own filter).
const cvBk = el => el.closest(".cv-block")?.dataset.bk || "";
const cvList = bk => CANVAS?.lists?.[bk];
const cvRow = (bk, rw) => (cvList(bk)?.rows || []).find(r => r.id === rw);
const cvCellSel = (bk, rw, key) => `.cv-block[data-bk="${CSS.escape(bk)}"] [data-rw="${CSS.escape(rw)}"] [data-cv-cell="${CSS.escape(key)}"]`;

// update-block on one block, with the canvas version and the block's own.
async function cvUpdateBlock(bk, patch){
  const b = cvBlock(bk);
  if (!b) return null;
  const out = await canvasCmd("update-block", { id: CANVAS.id, block: bk, version: CANVAS.doc.version, item_version: b.v, ...patch });
  if (out) await reloadCanvas();
  return out;
}
async function cvItemsOp(bk, ops){
  const out = await canvasCmd("update-block", { id: CANVAS.id, block: bk, version: CANVAS.doc.version, items: ops });
  if (out) await reloadCanvas();
  return out;
}
// Save one cell. The editor stays open until the write lands: on a 409 it shows the
// value someone else saved and keeps what the viewer typed (Enter saves it, Escape drops it).
async function cvSaveCell(td, input){
  const st = CANVAS;
  const bk = cvBk(td), rw = td.closest("[data-rw]").dataset.rw, key = td.dataset.cvCell;
  const data = cvList(bk), row = cvRow(bk, rw);
  const col = (data?.columns || []).find(c => c.key === key);
  const edit = st.editCell;
  if (!row || !col) return;
  const parsed = CanvasView.parseCell(col, input.value);
  if (parsed.error) { toast(parsed.error); input._done = false; input.focus(); return; }
  const mine = () => st.editCell === edit;
  if (((row.cells || {})[key] ?? null) === parsed.value) {
    if (mine()) { st.editCell = null; st.focusNext = cvCellSel(bk, rw, key); drawCanvas(); }
    return;
  }
  const typed = input.value;
  let stale = false;
  const keep = () => { stale = true; if (edit) { edit.draft = typed; edit.conflict = true; edit.announce = true; } };
  const out = await canvasCmd("update-row", { id: data.id, row: rw, version: edit?.version ?? data.version,
    item_version: edit?.item_version ?? row.v, cells: { [key]: parsed.value } }, keep);
  if (stale && edit && cvRow(bk, rw)) {
    edit.version = cvList(bk).version; edit.item_version = cvRow(bk, rw).v;
  }
  if (out) {
    if (mine()) { st.editCell = null; st.focusNext = cvCellSel(bk, rw, key); }
    await reloadCanvas();
  } else if (edit && (mine() || !st.editCell) && cvRow(bk, rw)) {
    // Refused, or changed by someone else: this cell's editor (re)opens with the typing.
    if (edit.draft == null) edit.draft = typed;
    st.editCell = edit;
    st.focusNext = `.cv-block[data-bk="${CSS.escape(bk)}"] [data-cv-celledit]`;
    drawCanvas();
  } else if (mine()) {
    st.editCell = null;   // the row is gone
    drawCanvas();
  } else {
    // Saved on leaving the cell, and the viewer is already editing another one: say what was not saved.
    toast("Not saved, " + col.label + " changed meanwhile. What you typed: " + typed, true);
  }
}

function wireCanvas(root, h){
  const st = CANVAS;
  const cv = st.id;
  root.onclick = async e => {
    const t = e.target.closest("button, td[data-cv-cell]");
    if (!t || !root.contains(t)) return;
    const d = t.dataset;
    if (t.matches("[data-cv-stopbot]")) return stopCanvasBrowser(root, st, d.cvStopbot);
    if (t.matches("[data-cv-bmenu]")) { e.stopPropagation(); toggleMenu(t, t.nextElementSibling); return; }
    if (t.matches("[data-cv-move]")) {
      closeMenus();
      const p = CanvasView.moveParams(st.doc.blocks, d.bk, d.cvMove);
      if (!p) return toast(d.cvMove === "up" ? "Already the first block" : "Already the last block");
      if (await canvasCmd("move-block", { id: cv, block: d.bk, version: st.doc.version, ...p })) await reloadCanvas();
      return;
    }
    if (t.matches("[data-cv-delblock]")) {
      closeMenus();
      const b = cvBlock(d.cvDelblock);
      if (!b || !confirm("Delete this block? You can undo it from History.")) return;
      if (await canvasCmd("delete-block", { id: cv, block: b.id, version: st.doc.version, item_version: b.v })) await reloadCanvas();
      return;
    }
    if (t.matches("[data-cv-trust]")) {
      const p = d.ls ? { id: d.ls, ...(d.row ? { row: d.row } : {}) } : { id: cv, block: d.bk, ...(d.item ? { item: d.item } : {}) };
      if (await canvasCmd("trust", p)) await reloadCanvas();
      return;
    }
    if (t.matches("[data-cv-trustall]")) {
      if (!confirm("Trust every outside item on this canvas? Lists keep their own labels.")) return;
      if (await canvasCmd("trust", { id: cv })) await reloadCanvas();
      return;
    }
    if (t.matches("[data-cv-editmd]")) {
      const b = cvBlock(d.cvEditmd);
      st.editing[b.id] = { version: st.doc.version, item_version: b.v };
      st.drafts[b.id] = b.md || ""; st.preview[b.id] = false;
      st.focusNext = `[data-cv-md="${CSS.escape(b.id)}"]`;
      return drawCanvas();
    }
    if (t.matches("[data-cv-mode]")) {
      const ta = root.querySelector(`[data-cv-md="${CSS.escape(d.bk)}"]`);
      if (ta) st.drafts[d.bk] = ta.value;
      st.preview[d.bk] = d.cvMode === "preview";
      return drawCanvas();
    }
    if (t.matches("[data-cv-savemd]")) {
      const bk = d.cvSavemd;
      const ta = root.querySelector(`[data-cv-md="${CSS.escape(bk)}"]`);
      const md = ta ? ta.value : (st.drafts[bk] ?? "");
      st.drafts[bk] = md;
      // A 409 keeps the editor and draft open and shows their version (st.conflict): the
      // next Save, now on the fresh version, is the viewer's explicit choice to replace it.
      const base = st.editing[bk];
      let stale = false;
      const out = await canvasCmd("update-block", { id: cv, block: bk, version: base.version,
        item_version: base.item_version, blocks: { md } },
        () => { stale = true; st.conflict[bk] = true; st.announce[bk] = true; st.focusNext = `[data-cv-savemd="${CSS.escape(bk)}"]`; });
      if (out) { delete st.editing[bk]; delete st.drafts[bk]; delete st.conflict[bk]; st.focusNext = `[data-cv-editmd="${CSS.escape(bk)}"]`; await reloadCanvas(); }
      else if (stale && st.editing[bk] && cvBlock(bk)) st.editing[bk] = { version: st.doc.version, item_version: cvBlock(bk).v };
      return;
    }
    if (t.matches("[data-cv-cancelmd]")) {
      const bk = d.cvCancelmd;
      delete st.editing[bk]; delete st.drafts[bk]; delete st.conflict[bk];
      st.focusNext = `[data-cv-editmd="${CSS.escape(bk)}"]`;
      return drawCanvas();
    }
    if (t.matches("[data-cv-delitem]")) {
      const it = (cvBlock(d.bk)?.items || []).find(i => i.id === d.cvDelitem);
      if (it) await cvItemsOp(d.bk, [{ id: it.id, delete: true, item_version: it.v }]);
      return;
    }
    if (t.matches("td[data-cv-cell]")) {
      if (!h.canEdit || t.classList.contains("cv-editing")) return;
      if (e.target.closest("a")) return;   // a link cell opens its link
      startCellEdit(t);
      return;
    }
    if (t.matches("[data-cv-delrow]")) {
      const bk = cvBk(t), data = cvList(bk);
      const row = cvRow(bk, d.cvDelrow);
      if (!row || !confirm("Delete this row? You can undo it from History.")) return;
      if (await canvasCmd("delete-row", { id: data.id, row: row.id, version: data.version, item_version: row.v })) await reloadCanvas();
      return;
    }
    if (t.matches("[data-cv-addrow]")) {
      const bk = d.cvAddrow, data = cvList(bk);
      const out = await canvasCmd("add-row", { id: data.id, version: data.version, cells: {} });
      if (!out) return;
      await reloadCanvas();
      const cell = out.row && $("#main").querySelector(`.cv-block[data-bk="${CSS.escape(bk)}"] [data-rw="${CSS.escape(out.row)}"] td[data-cv-cell]`);
      if (cell) startCellEdit(cell);
      return;
    }
    if (t.matches("[data-cv-addcol]")) { st.colForm = { bk: d.cvAddcol, version: cvList(d.cvAddcol).version }; st.focusNext = "[data-cv-colform] input[name=label]"; return drawCanvas(); }
    if (t.matches("[data-cv-col]")) { const bk = cvBk(t); st.colForm = { bk, key: d.cvCol, version: cvList(bk).version }; st.focusNext = "[data-cv-colform] input[name=label]"; return drawCanvas(); }
    if (t.matches("[data-cv-colcancel]")) return closeColumnForm();
    if (t.matches("[data-cv-more]")) { st.limits[d.cvMore] = (st.limits[d.cvMore] || 100) + 100; return reloadCanvas(); }
    if (t.matches("[data-cv-delpath]")) {
      const b = cvBlock(d.bk);
      const paths = (b?.paths || []).filter((_, i) => i !== +d.cvDelpath);
      await cvUpdateBlock(d.bk, { blocks: { paths } });
      return;
    }
    if (t.matches("[data-cv-add]")) {
      const routes = h.viewRoutes;
      const spec = { text: { type: "text", md: "" }, checklist: { type: "checklist", items: [] },
        list: { type: "list", title: "List", columns: [{ label: "Name", type: "text" }] },
        files: { type: "files", paths: [] }, view: { type: "view", route: routes[0]?.[0] },
        browser: { type: "browser", bot: h.bots?.[0]?.id } }[d.cvAdd];
      const out = await canvasCmd("add-block", { id: cv, version: st.doc.version, blocks: spec });
      if (!out) return;
      await reloadCanvas();
      if (d.cvAdd === "text" && out.block && CANVAS === st && cvBlock(out.block)) {
        st.editing[out.block] = { version: st.doc.version, item_version: cvBlock(out.block).v };
        st.drafts[out.block] = ""; st.focusNext = `[data-cv-md="${CSS.escape(out.block)}"]`; drawCanvas();
      } else if (out.block && CANVAS === st && cvBlock(out.block)) {
        const sel = CanvasView.addFocus(d.cvAdd, out.block);   // the new block's first control
        if (sel) $("#main").querySelector(sel)?.focus();
      }
      return;
    }
    if (t.matches("[data-cv-rename]")) { st.renaming = true; st.renameVersion = st.doc.version; st.renameDraft = null; st.focusNext = "[data-cv-renameform] input"; return drawCanvas(); }
    if (t.matches("[data-cv-renamecancel]")) { st.renaming = false; st.renameDraft = null; st.focusNext = "[data-cv-rename]"; return drawCanvas(); }
    if (t.matches("[data-cv-pin]")) {
      const room = st.room;
      const on = d.cvPin === "on";
      if (await canvasCmd(on ? "pin-canvas" : "unpin-canvas", { id: cv, room, version: st.doc.version })) {
        toast(on ? `Pinned to ${roomLabel(room)}` : `Unpinned from ${roomLabel(room)}`);
        refreshCanvasPins(); await reloadCanvas();
      }
      return;
    }
    if (t.matches("[data-cv-history]")) {
      st.history = !st.history;
      if (st.history) await loadCanvasHistory(st);
      st.focusNext = st.history ? ".cv-history [data-cv-history]" : ".cv-top [data-cv-history]";
      return drawCanvas();
    }
    if (t.matches("[data-cv-undo]")) {
      if (await canvasCmd("undo", { id: d.fid, change: d.cvUndo })) { toast("Undone"); await reloadCanvas(); }
      return;
    }
    if (t.matches("[data-cv-delete]")) {
      if (!confirm("Delete this canvas? It stays in the trash for 30 days, and the owner can restore it.")) return;
      if (await canvasCmd("delete-canvas", { id: cv, version: st.doc.version })) {
        refreshCanvasPins(); CANVAS = null; toast("Canvas deleted");
        navigate(isPerson() ? defaultRoute() : "#/canvases");
      }
    }
  };
  root.onchange = async e => {
    const t = e.target;
    const d = t.dataset;
    if (t.matches("[data-cv-item]")) {
      const it = (cvBlock(d.bk)?.items || []).find(i => i.id === d.cvItem);
      if (it) await cvItemsOp(d.bk, [{ id: it.id, done: t.checked, item_version: it.v }]);
    } else if (t.matches("[data-cv-cellbox]")) {
      const bk = cvBk(t), rw = t.closest("[data-rw]").dataset.rw;
      const data = cvList(bk), row = cvRow(bk, rw);
      if (!row) return;
      const out = await canvasCmd("update-row", { id: data.id, row: rw, version: data.version, item_version: row.v, cells: { [d.cvCellbox]: t.checked } });
      if (out) await reloadCanvas();
    } else if (t.matches("[data-cv-route]")) {
      await cvUpdateBlock(d.cvRoute, { blocks: { route: t.value } });
    } else if (t.matches("[data-cv-browserbot]")) {
      await cvUpdateBlock(d.cvBrowserbot, { blocks: { bot: t.value } });
    } else if (t.matches("[data-cv-coworkers]")) {
      if (await canvasCmd("update-canvas", { id: cv, version: st.doc.version, coworkers: t.value })) await reloadCanvas();
    }
  };
  root.oninput = e => {
    if (e.target.matches("[data-cv-md]")) st.drafts[e.target.dataset.cvMd] = e.target.value;
  };
  root.onsubmit = async e => {
    const f = e.target;
    e.preventDefault();
    if (f.matches("[data-cv-additem]")) {
      const bk = f.dataset.cvAdditem;
      const submitted = f.elements.text.value;
      const text = submitted.trim();
      if (!text) return;
      // The input empties only once the item landed; a refusal keeps the typing.
      const out = await canvasCmd("update-block", { id: cv, block: bk, version: st.doc.version, items: [{ text }] });
      if (!out) return;
      clearCanvasAddInput(st, bk, "item", submitted);
      st.focusNext = `[data-cv-additem="${CSS.escape(bk)}"] input`;
      await reloadCanvas();
    } else if (f.matches("[data-cv-addpath]")) {
      const submitted = f.elements.path.value;
      const path = submitted.trim().replace(/^\/+/, "");
      const pre = _WS === "hq" ? "" : `projects/${_WS}/`;
      const full = path.startsWith(pre) ? path : pre + path;
      if (!path || full.split("/").includes("..")) return toast("Enter a file path inside this workspace");
      const bk = f.dataset.cvAddpath, b = cvBlock(bk);
      if (!b) return;
      const out = await canvasCmd("update-block", { id: cv, block: bk, version: st.doc.version, item_version: b.v,
        blocks: { paths: [...(b.paths || []), full] } });
      if (!out) return;
      clearCanvasAddInput(st, bk, "path", submitted);
      await reloadCanvas();
    } else if (f.matches("[data-cv-colform]")) {
      const data = cvList(f.dataset.cvColform);
      const form = st.colForm;
      const ls = data?.id;
      const label = f.elements.label.value.trim();
      const type = f.elements.type.value;
      if (!label || !data) return;
      const options = type === "select" ? f.elements.options.value.split(",").map(x => x.trim()).filter(Boolean) : null;
      const col = { label, type, ...(options ? { options } : {}) };
      const cols = (data.columns || []).map(c => ({ ...c }));
      const columns = f.dataset.key ? cols.map(c => c.key === f.dataset.key ? { key: c.key, ...col } : c) : [...cols, col];
      let stale = false;
      if (await canvasCmd("update-list", { id: ls, version: form.version, columns }, () => { stale = true; })) {
        st.colForm = null; st.focusNext = colOpenerSel(f.dataset.cvColform, f.dataset.key); await reloadCanvas();
      } else if (stale && st.colForm === form && cvList(form.bk)) form.version = cvList(form.bk).version;
    } else if (f.matches("[data-cv-renameform]")) {
      const title = f.elements.title.value.trim();
      if (!title) return;
      let stale = false;
      if (await canvasCmd("update-canvas", { id: cv, version: st.renameVersion, title }, () => { stale = true; })) { st.renaming = false; st.renameDraft = null; st.focusNext = "[data-cv-rename]"; refreshCanvasPins(); await reloadCanvas(); renderCanvasNav(); }
      else if (stale && st.renaming && st.doc) st.renameVersion = st.doc.version;
    }
  };
  root.onkeydown = e => {
    const t = e.target;
    if (t.matches("td[data-cv-cell]") && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      if (h.canEdit) startCellEdit(t);
    } else if (t.matches("[data-cv-celledit]")) {
      if (e.key === "Enter") { e.preventDefault(); t._done = true; cvSaveCell(t.closest("td"), t); }
      else if (e.key === "Escape") {
        e.preventDefault(); e.stopPropagation(); t._done = true;
        const td = t.closest("td");
        st.focusNext = cvCellSel(cvBk(td), td.closest("[data-rw]").dataset.rw, td.dataset.cvCell);
        st.editCell = null; drawCanvas();
      }
    } else if (t.matches("[data-cv-colform] *") && e.key === "Escape") {
      e.stopPropagation(); closeColumnForm();
    } else if (t.matches("[data-cv-renameform] *") && e.key === "Escape") {
      e.stopPropagation(); st.renaming = false; st.renameDraft = null; st.focusNext = "[data-cv-rename]"; drawCanvas();
    }
  };
  // Leaving a cell editor saves it, like a spreadsheet; Escape already cancelled.
  root.onfocusout = e => {
    const t = e.target;
    setTimeout(() => runPendingReload(st), 0);   // a deferred reload runs once the edit ends
    if (!t.matches?.("[data-cv-celledit]") || t._done) return;
    t._done = true;
    cvSaveCell(t.closest("td"), t);
  };
}

function startCellEdit(td){
  // Another cell's editor still open (focus did not leave it): save it first, never drop it.
  const open = $("#main").querySelector("[data-cv-celledit]");
  if (open && !open._done && open.closest("td") !== td) {
    // A value that does not parse keeps its editor open: opening the next cell would drop the typing.
    const otd = open.closest("td"), obk = cvBk(otd);
    const ocol = (cvList(obk)?.columns || []).find(c => c.key === otd.dataset.cvCell);
    const bad = ocol && CanvasView.parseCell(ocol, open.value).error;
    if (bad) { toast(bad); open.focus(); return; }
    open._done = true; void cvSaveCell(otd, open);
  }
  const bk = cvBk(td), rw = td.closest("[data-rw]").dataset.rw;
  CANVAS.editCell = { bk, rw, key: td.dataset.cvCell, version: cvList(bk).version, item_version: cvRow(bk, rw).v };
  CANVAS.focusNext = `.cv-block[data-bk="${CSS.escape(bk)}"] [data-rw="${CSS.escape(rw)}"] [data-cv-celledit]`;
  drawCanvas();
}
// The column form closes back onto the button that opened it.
const colOpenerSel = (bk, key) => key
  ? `.cv-block[data-bk="${CSS.escape(bk)}"] [data-cv-col="${CSS.escape(key)}"]`
  : `[data-cv-addcol="${CSS.escape(bk)}"]`;
function closeColumnForm(){
  const form = CANVAS.colForm;
  CANVAS.colForm = null;
  if (form) CANVAS.focusNext = colOpenerSel(form.bk, form.key);
  drawCanvas();
}

// The owner's list of every canvas in this workspace (More menu: All canvases).
async function renderCanvasList(){
  const stillOn = routeGuard();
  const d = await api(`/api/canvases?${cvQuery()}`).catch(e => ({ error: e.message }));
  if (!stillOn()) return;
  const rows = (d.canvases || []).map(c => {
    const rooms = (c.pinned_in || []).map(roomLabel).join(", ") || "Not pinned";
    const tag = c.outside ? ` <span class="tag cv-outside">Outside content</span>` : "";
    return `<tr><th scope="row"><a href="#/canvas/${esc(c.id)}">${esc(c.title)}</a>${tag}</th>
      <td>${esc(rooms)}</td><td>${esc(isoAge(c.updated))}</td></tr>`;
  }).join("");
  const body = d.error ? `<div class="empty">Could not load canvases: ${esc(d.error)}</div>`
    : rows ? `<div class="cv-gridwrap"><table class="cv-grid cv-index"><thead><tr><th scope="col">Canvas</th><th scope="col">Pinned in</th><th scope="col">Updated</th></tr></thead><tbody>${rows}</tbody></table></div>`
    : `<div class="empty">No canvases yet. Use New canvas, or ask a bot to make one.</div>`;
  // Deleted canvases (owner only, 30 days): Restore undoes the delete and pins them back.
  const trash = (d.trash || []).map(c => `<tr><th scope="row">${esc(c.title)}</th><td>${esc(isoAge(c.deleted))}</td>
      <td><button type="button" class="btn sm" data-cv-restore="${esc(c.id)}" data-change="${esc(c.change)}">Restore</button></td></tr>`).join("");
  const deleted = trash ? `<h2 class="cv-subhead">Deleted</h2><p class="cv-note">Kept for 30 days, then removed.</p>
      <div class="cv-gridwrap"><table class="cv-grid cv-index"><thead><tr><th scope="col">Canvas</th><th scope="col">Deleted</th><th scope="col"><span class="cv-sr">Restore</span></th></tr></thead><tbody>${trash}</tbody></table></div>` : "";
  $("#main").innerHTML = `<div class="topbar"><div><div class="crumbs">${esc(wsById(_WS)?.name || "HQ")}</div><h1 class="title">Canvases</h1></div>
      <div class="topbar-end"><button type="button" class="btn primary sm" id="cv-new">${icon("plus")} New canvas</button></div></div>
    <div class="scroll">${body}${deleted}</div>`;
  $("#cv-new").onclick = () => createCanvas(null);
  $("#main").querySelectorAll("[data-cv-restore]").forEach(b => b.onclick = async () => {
    b.disabled = true;
    if (await canvasCmd("undo", { id: b.dataset.cvRestore, change: b.dataset.change })) {
      toast("Restored"); refreshCanvasPins();
      return navigate("#/canvas/" + encodeURIComponent(b.dataset.cvRestore));
    }
    b.disabled = false;
  });
}
// ── end canvases ─────────────────────────────────────────────────────────────

// Topic channel form (canvas): name, project, members, lead.
async function renderRoomForm(name){
  const stillOn = routeGuard();
  const existing = name ? roomById(`${_WS}/t-${name}`) : null;
  if (name && !existing) { $("#main").innerHTML = `<div class="scroll"><div class="empty">Channel not found.</div></div>`; return; }
  if (!["owner", "admin"].includes(myRole())) { $("#main").innerHTML = `<div class="scroll"><div class="empty">Only admins manage channels.</div></div>`; return; }
  // Private channels: only the owner and the people ticked here see them.
  const folks = _WS === "hq" ? [] : ((await api(`/api/people?ws=${encodeURIComponent(_WS)}`).catch(() => null))?.people || [])
    .filter(r => r.role !== "owner");
  if (!stillOn()) return;
  const inRoom = new Set(existing?.people || []);
  const active = _BOTS.filter(b => b.active);
  const members = new Set(existing ? existing.members : []);
  const lead = existing ? existing.lead : roomById(`${_WS}/general`)?.lead || "cos";
  $("#main").innerHTML = `
    ${pageHeader(existing ? `#${existing.name}` : "New channel", "Back", existing ? `<button class="btn" id="room-del">Delete channel</button>` : "")}
    <div class="scroll"><form class="form fpage" id="room-form">
      ${flabel("Name")}${finput("name", existing?.name || "", 'placeholder="acme-launch" autocomplete="off"')}
      <p class="field-help">Lowercase, digits, dashes. Shows as #name.</p>
      <p class="field-help">In ${esc(wsById(_WS)?.name || "HQ")}: bots here only see this workspace.</p>
      ${flabel("Members")}
      <div class="chan-checks">${active.map(b => `<label class="chan-check"><input type="checkbox" class="room-member" value="${esc(b.id)}"${members.has(b.id) ? " checked" : ""}> ${botAvatar(b)} ${esc(botDisplayLabel(b))}</label>`).join("")}</div>
      ${flabel("Lead")}${fsel("lead", active.map(b => [b.id, botDisplayLabel(b)]), lead)}
      <p class="field-help">The lead is one of the members. An untagged message goes to the bot that spoke last, else the lead. Bots hand work to each other; @tag one to ask it directly.</p>
      ${_WS === "hq" ? "" : `<label class="chan-check"><input type="checkbox" id="room-private"${existing?.private ? " checked" : ""}> Private channel</label>
      <p class="field-help">Everyone in the workspace sees an open channel. A private one shows only to the owner and the people ticked below.</p>
      <div class="chan-checks" id="room-people"${existing?.private ? "" : " hidden"}>${folks.length ? folks.map(r => `<label class="chan-check"><input type="checkbox" class="room-person" value="${esc(r.id)}"${inRoom.has(r.id) || r.you ? " checked" : ""}${r.you ? " disabled" : ""}> ${esc(r.name)} <small>${esc(r.role)}</small></label>`).join("") : `<p class="field-help">Nobody invited yet. Invite people on the Team page.</p>`}</div>`}
      <div style="margin-top:18px;display:flex;gap:8px"><button class="btn primary" type="submit">${existing ? "Save" : "Create channel"}</button></div>
    </form></div>`;
  $("#room-form").onsubmit = async e => {
    e.preventDefault();
    const v = formVals($("#room-form"));
    const picked = [...document.querySelectorAll(".room-member:checked")].map(i => i.value);
    try {
      const priv = !!$("#room-private")?.checked;
      const ppl = [...document.querySelectorAll(".room-person:checked")].map(i => i.value);
      const out = await jpost("/api/rooms", { ws: _WS, name: v.name, members: picked, lead: v.lead, replace: existing?.name || null,
                                              private: priv, people: priv ? ppl : [] });
      await renderRail();
      window.ChatRooms?.select(out.id);
      history.back();
      toast(existing ? "Channel saved ✓" : "Channel created ✓");
    } catch (err) { toast("✗ " + err.message); }
  };
  // The lead is picked among the ticked members only: never a bot outside the channel.
  const leadSel = $("#room-form [name=lead]"), saveBtn = $("#room-form [type=submit]");
  const syncLead = () => {
    const picked = active.filter(b => document.querySelector(`.room-member[value="${CSS.escape(b.id)}"]`)?.checked);
    const keep = picked.some(b => b.id === leadSel.value) ? leadSel.value : (picked.find(b => b.id === lead) || picked[0])?.id;
    leadSel.innerHTML = picked.length ? picked.map(b => `<option value="${esc(b.id)}"${b.id === keep ? " selected" : ""}>${esc(botDisplayLabel(b))}</option>`).join("")
      : `<option value="">Tick members first</option>`;
    leadSel.disabled = saveBtn.disabled = !picked.length;
  };
  document.querySelectorAll(".room-member").forEach(i => i.onchange = syncLead);
  syncLead();
  const privBox = $("#room-private");
  if (privBox) privBox.onchange = () => { $("#room-people").hidden = !privBox.checked; };
  const del = $("#room-del");
  if (del) del.onclick = async () => {
    if (!del.classList.contains("armed")) { del.classList.add("armed"); del.textContent = "Click again to delete"; return; }
    try {
      await jpost("/api/rooms/delete", { ws: _WS, name: existing.name });
      await renderRail(); window.ChatRooms?.select(`${_WS}/general`);
      toast("Channel deleted ✓ (threads moved to #general)");
    } catch (err) { toast("✗ " + err.message); }
  };
}

function openNewProject(){ openSettings("#/settings/new-project"); }
function openEditProject(slug){ openSettings(projectSettings(slug)); }
function openNewProfile(projectSlug){ navigate(`#/project/${projectSlug}/profile/new`); }
function openNewChannel(profileSlug){ navigate(`#/profile/${profileSlug}/channel/new`); }

// New project: one optional folder, linked with edit access once the project exists.
// Every other change (more folders, access, limits, unlink) is on the Folders screen.
function localFolderField(){
  return `${flabel("Folder (optional)")}
    <div class="folder-link-control">
      ${finput("local_folder","",'placeholder="/Users/you/Projects/my-app"')}
      <button type="button" class="btn" data-pick-local-folder>Choose…</button>
    </div>
    <p class="field-help">Bots can read and search it, and change files in it when you tag them. Add more folders, or make one read-only, on the project's Folders page.</p>`;
}

function wireLocalFolderControls(root){
  const input=root.querySelector("input[name=local_folder]");
  const pick=root.querySelector("[data-pick-local-folder]");
  if(pick) pick.onclick=async()=>{
    pick.disabled=true;
    try{
      const out=await jpost("/api/local-folder/pick",{});
      if(!out.cancelled&&out.path) input.value=out.path;
    }catch(err){ toast("✗ "+err.message); }
    finally{ pick.disabled=false; }
  };
}

// ── Folders (owner only): linked folders, their access, channel and bot limits ──
async function renderFolders(ws = _WS){
  const stillOn = routeGuard();
  const wname = wsById(ws)?.name || (ws === "hq" ? "HQ" : ws);
  $("#main").innerHTML = `
    ${settingsTop()}
    <div class="scroll"><div class="help">Folders on this machine that ${esc(wname)}'s bots can work in. Bots read and search every folder here on your own private threads, and change files in Edit folders when you tag them (@bot, /skill or a DM). They cannot run tests, builds or git, and never touch git, editor or secret files. Invited people never see these folders.</div><div id="fold"></div></div>`;
  if (isPerson()) { $("#fold").innerHTML = `<div class="empty">Only the owner manages folders.</div>`; return; }
  const draw = async () => {
    const d = await api(`/api/folders?ws=${encodeURIComponent(ws)}`).catch(e => ({ error: e.message }));
    if (!stillOn()) return;
    const box = $("#fold");
    if (d.error) { box.innerHTML = `<div class="empty">${esc(d.error)}</div>`; return; }
    const rows = d.folders || [];
    const accessSel = (cur, attrs) => `<select ${attrs} aria-label="Access">${[["read", "Read"], ["edit", "Edit"]].map(([v, l]) =>
      `<option value="${v}"${cur === v ? " selected" : ""}>${l}</option>`).join("")}</select>`;
    const warn = r => [r.missing && "Missing on this machine", r.problem && esc(r.problem),
      r.not_git && "Not a git repo: edits can't be undone easily", r.cant_write && "Leo Bot can't write here"]
      .filter(Boolean).map(t => `<span class="folder-warn">${t}</span>`).join("");
    const folderRows = rows.map(r => `<div class="post"><div class="t"><b>${esc(r.name)}</b><small>${esc(r.path)}</small>${warn(r)}</div>
        ${accessSel(r.access, `data-access="${esc(r.id)}"`)}
        ${d.chooser && !r.missing ? `<button class="go" data-open="${esc(r.id)}">Open</button>` : ""}
        <button class="more" data-unlink="${esc(r.id)}">Unlink</button></div>`).join("")
      || `<div class="empty">No folders yet.</div>`;
    const add = `<form class="integ-key folder-add">
        <input name="path" placeholder="${d.chooser ? "/Users/you/Projects/my-app" : "/home/you/my-app (a folder on this server)"}" aria-label="Folder path">
        ${accessSel("edit", 'name="access"')}
        ${d.chooser ? `<button class="btn sm" type="button" data-choose>Choose…</button>` : ""}
        <button class="btn sm primary" type="submit">Add folder</button></form>`;
    const limitRow = (kind, key, label, layer) => {
      const limited = layer !== undefined;
      const per = limited ? rows.map(r => `<label class="folder-pick">${esc(r.name)}
          <select data-limit-folder="${esc(r.id)}" data-kind="${kind}" data-key="${esc(key)}" aria-label="${esc(r.name)}">
          ${(r.access === "edit" ? [["", "None"], ["read", "Read"], ["edit", "Edit"]] : [["", "None"], ["read", "Read"]]).map(([v, l]) => `<option value="${v}"${(layer[r.id] || "") === v ? " selected" : ""}>${l}</option>`).join("")}
          </select></label>`).join("") : "";
      return `<div class="eng-choice"><label>${esc(label)} <select data-limit-mode data-kind="${kind}" data-key="${esc(key)}">
          <option value="all"${limited ? "" : " selected"}>All folders</option><option value="limit"${limited ? " selected" : ""}>Limited</option></select></label>
          ${limited ? `<div class="folder-limits">${per}</div>` : ""}</div>`;
    };
    const layers = rows.length ? `
      <section class="integ-group"><h3>Channels</h3><div class="help">A channel can only narrow what its bots get. DMs follow the bot's own limit.</div>
        ${(d.channels || []).map(c => limitRow("rooms", c.id, "#" + c.name, d.rooms?.[c.id])).join("")}</section>
      <section class="integ-group"><h3>Bots</h3>
        ${(d.team || []).map(b => limitRow("bots", b.id, `${b.name} (@${b.handle})`, d.bots?.[b.id])).join("")}</section>` : "";
    const broken = d.damaged ? `<div class="folder-warn">This project's folders.json is damaged, so bots get no folders and changes are refused. Fix the file by hand or delete it, then reload.</div>` : "";
    keepFocus(box, () => { box.innerHTML = `<section class="integ-group">${broken}${folderRows}${add}</section>${layers}`; });
    const call = async (route, body) => {
      try { await jpost(`/api/folders/${route}`, { ws, ...body }); await draw(); }
      catch (err) { toast("✗ " + err.message); if (route !== "add") await draw(); return; }  // a path typed wrong stays in its box
      toast(route === "remove" ? "Unlinked" : route === "add" ? "Folder added ✓" : "Saved ✓");
    };
    box.querySelectorAll("[data-access]").forEach(s => s.onchange = () => call("access", { id: s.dataset.access, access: s.value }));
    box.querySelectorAll("[data-open]").forEach(b => b.onclick = () => jpost("/api/folders/open", { ws, id: b.dataset.open }).catch(err => toast("✗ " + err.message)));
    box.querySelectorAll("[data-unlink]").forEach(b => twoClicks(b, "Click again to unlink", () => call("remove", { id: b.dataset.unlink })));
    const form = box.querySelector(".folder-add");
    form.querySelector("[data-choose]")?.addEventListener("click", async e => {
      e.target.disabled = true;
      try { const out = await jpost("/api/local-folder/pick", {}); if (!out.cancelled && out.path) form.elements.path.value = out.path; }
      catch (err) { toast("✗ " + err.message); }
      e.target.disabled = false;
    });
    form.onsubmit = e => {
      e.preventDefault();
      const path = form.elements.path.value.trim();
      if (!path) return toast("Type or choose a folder first");
      call("add", { path, access: form.elements.access.value });
    };
    const layerOf = (kind, key) => {
      const out = {};
      box.querySelectorAll(`[data-limit-folder][data-kind="${kind}"][data-key="${CSS.escape(key)}"]`).forEach(s => { if (s.value) out[s.dataset.limitFolder] = s.value; });
      return out;
    };
    box.querySelectorAll("[data-limit-mode]").forEach(s => s.onchange = () => {
      const { kind, key } = s.dataset;
      // Limited starts from every folder at its own access: nothing changes until you narrow it.
      const start = Object.fromEntries(rows.map(r => [r.id, r.access]));
      call("limit", { kind, key, limit: s.value === "all" ? null : start });
    });
    box.querySelectorAll("[data-limit-folder]").forEach(s => s.onchange = () =>
      call("limit", { kind: s.dataset.kind, key: s.dataset.key, limit: layerOf(s.dataset.kind, s.dataset.key) }));
  };
  draw();
}

function highlight(){
  renderCanvasNav();
  if (STATE.view === "settings") paintSettingsNav();
  const mark=(a,on)=>{a.classList.toggle("active",on);if(on)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");};
  const canvasOpen = !document.getElementById("app")?.classList.contains("canvas-hidden");
  document.querySelectorAll("#rail [data-view]").forEach(a=>mark(a,canvasOpen&&STATE.view===a.dataset.view&&!STATE.project&&!STATE.profile&&!STATE.channelGuidelines));
  document.querySelectorAll("#rail [data-room]").forEach(a=>mark(a,a.dataset.room===window.ChatRooms?.current()));
  const inSettings = STATE.view === "settings";
  document.querySelectorAll("#ws-bar [data-ws]").forEach(b=>b.classList.toggle("active",!inSettings&&b.dataset.ws===_WS));
  document.getElementById("ws-settings")?.classList.toggle("active",inSettings);
  requestAnimationFrame(()=>document.querySelector("#rail [aria-current='page']")?.scrollIntoView({block:"nearest"}));
}
function selectGlobal(v){ navigate(`#/${v}`); }
function selectSection(project,section){ OPEN.projects.add(project); saveOpen(); navigate(`#/project/${project}/${section}`); }
function selectProfile(slug, chanFilter){ navigate(`#/profile/${slug}`, chanFilter?{chanFilter}:{}); }
function selectChannelGuidelines(slug){
  const parentProf=_TREE.flatMap(p=>p.profiles).find(pr=>pr.channels.some(c=>c.slug===slug));
  const parentProj=_TREE.find(p=>p.profiles.some(pr=>pr.channels.some(c=>c.slug===slug)));
  if(parentProf){OPEN.profiles.add(parentProf.slug);} if(parentProj){OPEN.projects.add(parentProj.slug);}
  if(parentProf||parentProj) saveOpen();
  STATE={view:"channelGuidelines",project:null,section:null,profile:null,channelGuidelines:slug}; highlight(); renderChannelGuidelines(slug); }

// Re-render the rail + the current center view (used after the chat agent
// mutates entities via osctl, so new/changed items appear without a reload).
async function refreshViews(){
  await renderRail();
  const v = STATE.view;
  if (v === "content") return renderContent(STATE.tab);
  if (v === "calendar") return renderTimeline();
  if (v === "day") return renderDay(STATE.day);
  if (v === "operations") return renderOperations();
  if (v === "team") return renderTeam();
  if (v === "loops") return renderLoops();
  if (v === "approvals") return renderApprovals();
  if (v === "briefing") return renderBriefing();
  // A background chat turn must not replace an owner's in-progress form.
  if (v === "settings") return;
  if (v === "folders") return renderFolders();
  if (v === "files") return renderFiles();
  if (v === "section") return renderProjectSection(STATE.project, STATE.section);
  if (v === "profile") return onProfileList(STATE.profile) ? renderProfile(STATE.profile) : undefined;
  if (v === "profileSetup") return renderProfileSetup(STATE.profile);
  if (v === "channelGuidelines") return renderChannelGuidelines(STATE.channelGuidelines);
  if (v === "canvas") return requestCanvasReload();   // waits while the viewer is mid-edit
  if (v === "canvases") return renderCanvasList();
  if (v === "needs") return renderNeeds();
  // Any other page (a form, the picture page) is left alone: a redraw would lose what is typed.
}

async function renderBriefing(){
  const inHQ = () => _ME.kind === "owner" && _WS === "hq";
  if (!inHQ()) return navigate(_ME.kind === "owner" ? "#/content" : "#/team");
  const stillOn = routeGuard();
  if (!$("#brief-list")) {
    $("#main").innerHTML = `<div class="topbar"><div><div class="crumbs">HQ · Only you · All projects</div>
      <h1 class="title">Daily briefing</h1></div><button class="btn" type="button" id="brief-refresh">Refresh</button></div>
      <div class="scroll" id="brief-list" aria-live="polite">Loading briefing…</div>`;
  }
  const box = $("#brief-list");
  const refresh = $("#brief-refresh");
  refresh.onclick = renderBriefing;
  const request = box.briefRequest = Symbol();
  let data;
  try { data = await api("/api/hq/briefing"); } catch {}
  if (!stillOn() || !inHQ() || !box.isConnected || box.briefRequest !== request) return;
  if (box.contains(document.activeElement)) refresh.focus();
  if (![data?.approvals, data?.failed, data?.deadlines].every(Array.isArray)) {
    box.innerHTML = `<p role="alert">Could not load the briefing. Select Refresh to try again.</p>`;
    return;
  }
  // Keep thread IDs out of the markup. Only escaped labels go into each button.
  const actions = [];
  const row = (title, meta, label, go) => {
    actions.push(go);
    return `<button class="arow" type="button"><span class="body"><span class="t">${esc(title)}</span>
      <span class="m">${esc(meta.filter(Boolean).join(" · "))}</span></span><span class="act">${esc(label)}</span></button>`;
  };
  const section = (title, items, empty) => `<section class="wk"><h2 class="label">${title} (${items.length})</h2>
    ${items.length ? `<div class="list">${items.join("")}</div>` : `<p class="help">${empty}</p>`}</section>`;
  const thread = (r, meta, label, fallback) => row(r.title, [wsById(r.ws)?.name || r.ws, ...meta],
    r.chat ? label : fallback, () => r.chat ? window.ChatRooms.openThread(r) : navigate(`#/${fallback.toLowerCase()}`));
  const waiting = data.approvals.map(a => thread(a, [a.bot && `@${a.bot}`], "Review", "Approvals"));
  const failed = data.failed.map(j => thread(j, [j.status, j.last_run && relAge(j.last_run)], "Open run", "Loops"));
  const deadlines = data.deadlines.map(r => {
    const project = _TREE.find(p => p.products?.some(x => x.slug === r.entity_slug) || p.profiles?.some(x => x.slug === r.entity_slug));
    const meta = [r.due === data.today ? "Today" : r.due, r.time, project?.name, r.entity_name || r.entity_slug, KIND_NAME[r.kind]];
    let [label, go] = ["Open day", () => navigate(`#/day/${r.date || r.due}`)];
    if (r.kind === "milestone" && r.ref_id) [label, go] = ["Edit", () => navigate(`#/milestone/${r.ref_id}/edit`, r)];
    if (r.kind === "feature" && project) [label, go] = ["Roadmap", () => navigate(`#/project/${project.slug}/product`)];
    if (r.kind === "activity" || (r.kind === "post" && r.ref_id)) [label, go] = [r.kind === "post" ? "Open post" : "Operations", dayItemGo(r)];
    return row(r.title || KIND_NAME[r.kind], meta, label, go);
  });
  box.innerHTML = `<p class="lead">${esc(new Date(data.today + "T00:00:00").toLocaleDateString(undefined, {dateStyle:"full"}))}</p>`
    + section("Pending approvals", waiting, "No pending approvals.")
    + section("Failed jobs", failed, "No jobs failed on their last run.")
    + section("Deadlines in the next 7 days", deadlines, "Nothing due in the next 7 days.");
  box.querySelectorAll(".arow").forEach((b, i) => b.onclick = actions[i]);
}

async function renderNeeds(){
  const stillOn = routeGuard();
  const [tl] = await Promise.all([api("/api/timeline").catch(()=>[]), ensureIdRegistry()]);
  if (!stillOn()) return;
  const iso=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
  const today=iso(new Date());
  const rows=[];
  const push=(prio,r,meta,go)=>{
    const act = r.kind==="activity"&&r.status!=="done" ? "Mark done" : r.kind==="post" ? "Open post" : "Open";
    rows.push({prio,kind:r.kind,ic:kindIcon(r.kind),t:r.title||r.kind,m:meta,act,go}); };
  const goFor = r => r.kind==="post"&&r.ref_id ? ()=>navigate(`#/post/${r.ref_id}`,{profileSlug:r.entity_slug})
    : r.kind==="activity" ? ()=>navigate("#/operations")
    : r.kind==="experiment" ? ()=>navigate(`#/project/${r.entity_slug}/experiments`)
    : ()=>navigate("#/calendar");
  // everything scheduled for today
  tl.filter(r=>r.date===today).forEach(r=>push(0,r,`${r.entity_name||r.kind} · today${r.status?` · ${esc(r.status)}`:""}`,goFor(r)));
  // activities that slipped past their date
  tl.filter(r=>r.kind==="activity"&&r.status!=="done"&&r.date&&r.date<today).forEach(r=>push(1,r,`${r.entity_name||"Portfolio"} · overdue since ${r.date}`,goFor(r)));
  rows.sort((a,b)=>a.prio-b.prio);
  const dateLabel=new Date().toLocaleDateString(undefined,{weekday:"long",month:"long",day:"numeric"});
  const body = rows.length ? `<div class="list">${rows.map((r,i)=>`
    <div class="arow tone-${esc(r.kind)}" data-need="${i}"><span class="stripe"></span>
      <span class="ig">${r.ic}</span>
      <span class="body"><span class="t">${esc(r.t)}</span><span class="m">${esc(r.m)}</span></span>
      <span class="act">${esc(r.act)}</span></div>`).join("")}</div>`
    : `<div class="sec-empty"><p>Nothing planned for today.</p><p class="sec-hint">Posts, activities, and milestones scheduled for today show up here.</p></div>`;
  $("#main").innerHTML=`<div class="topbar"><div><div class="crumbs">${esc(dateLabel)}</div><h1 class="title">Tasks of the day</h1></div></div>
    <div class="scroll"><p class="lead">${rows.length?`Due today or overdue: ${plural(rows.length,"item")}.`:"Everything planned for today."}</p>${body}</div>`;
  rows.forEach((r,i)=>{ const el=$("#main").querySelector(`[data-need="${i}"]`); if(el) el.onclick=r.go; });
}

async function renderOperations(){
  const stillOn = routeGuard();
  const all = await api("/api/timeline");
  if (!stillOn()) return;
  const items = all.filter(r=>r.kind==="activity");
  const statuses=["planned","running","blocked","done"];
  let FILT="active";
  function draw(){
    const list = FILT==="active" ? items.filter(r=>r.status!=="done") : FILT==="done" ? items.filter(r=>r.status==="done") : items;
    const projectOpts = _TREE.map(p=>`<option value="${esc(p.slug)}">${esc(p.name)}</option>`).join("");
    const rows = list.length ? list.map(r=>{
      const done=r.status==="done";
      return `<div class="post" style="${done?"opacity:.5":""}">
        <span class="stp ${done?"sched":"idea"}">${esc(r.status||"planned")}</span>
        <div class="t">${esc(r.title)}<small>${esc([r.entity_name||r.entity_slug, r.date].filter(Boolean).join(" · "))}</small></div>
        ${!done?`<button class="go" data-done-title="${esc(r.title)}" data-done-entity="${esc(r.entity_slug||"")}">Mark done</button>`:""}
        <button class="more" data-ev='${esc(JSON.stringify({...r,title:(r.title||"").slice(0,80)}))}'>Edit</button>
      </div>`;
    }).join("") : `<div class="empty">Nothing here.</div>`;
    const active=items.filter(r=>r.status!=="done").length;
    $("#ops-list").innerHTML=`
      <div class="filters" style="margin-bottom:14px">
        <button type="button" class="chip${FILT==="active"?" on":""}" data-of="active" aria-pressed="${FILT==="active"}">Active <span class="n">${active}</span></button>
        <button type="button" class="chip${FILT==="all"?" on":""}" data-of="all" aria-pressed="${FILT==="all"}">All <span class="n">${items.length}</span></button>
        <button type="button" class="chip${FILT==="done"?" on":""}" data-of="done" aria-pressed="${FILT==="done"}">Done <span class="n">${items.filter(r=>r.status==="done").length}</span></button>
      </div>
      <div class="rowc">${rows}</div>`;
    $("#ops-list").querySelectorAll(".chip").forEach(c=>c.onclick=()=>{ FILT=c.dataset.of; draw(); });
    $("#ops-list").querySelectorAll("[data-done-title]").forEach(b=>b.onclick=async()=>{
      try{ await jpost("/api/activity/done",{title:b.dataset.doneTitle,entity:b.dataset.doneEntity}); toast("Done ✓"); renderOperations(); }
      catch(e){ toast("✗ "+e.message); }
    });
    $("#ops-list").querySelectorAll("[data-ev]").forEach(el=>el.onclick=e=>{ e.stopPropagation(); try{toggleEvDetail(el,JSON.parse(el.dataset.ev));}catch(_){} });
  }
  $("#main").innerHTML=`
    <div class="topbar"><div><div class="crumbs">Across everything</div><h1 class="title">Operations</h1></div>
      <div style="margin-left:auto"><button class="btn primary" id="newOpBtn">${icon("plus")} Activity</button></div></div>
    <div class="scroll"><div id="ops-list"></div></div>`;
  draw();
  $("#newOpBtn").onclick=()=>navigate("#/activity/new");
}
// ── Team: bots as teammates, org chart + on/off. A switched-off bot's skills
// roll up to its manager (server decides); Chief of Staff is always on.
// People in this workspace (core.people) above its bots: roles, invites, leave.
const EXPIRY_LABEL = { "1d": "1 day", "7d": "7 days", "30d": "30 days" };
function peopleSection(pv, link){
  if (!pv) return "";
  const when = ts => ts ? new Date(ts * 1000).toLocaleDateString() : "";
  const rows = pv.people.map(r => `<div class="post person-row">
      <span class="av person-av" aria-hidden="true">${esc((r.name || "?")[0].toUpperCase())}</span>
      <div class="t"><b>${esc(r.name)}</b>${r.you ? ` <small class="inline">you</small>` : ""} <span class="tag">${esc(r.role)}</span>
        ${r.joined ? `<small>Joined ${esc(when(r.joined))}</small>` : ""}</div>
      ${r.removable ? `<button class="more" data-person-rm="${esc(r.id)}" data-you="${r.you ? 1 : 0}">${r.you ? "Leave" : "Remove"}</button>` : ""}
    </div>`).join("");
  let invite = "";
  if (pv.can_invite.length) {
    invite = pv.public_url ? `<div class="invite-box">
        <label>Role <select id="inv-role">${pv.can_invite.map(r => `<option value="${r}"${r === "member" ? " selected" : ""}>${r}</option>`).join("")}</select></label>
        <label>Expires after <select id="inv-exp">${Object.entries(EXPIRY_LABEL).map(([k, v]) => `<option value="${k}"${k === "7d" ? " selected" : ""}>${v}</option>`).join("")}</select></label>
        <button class="btn primary" id="inv-go">Create invite link</button>
      </div>
      ${link ? `<div class="invite-link"><input readonly value="${esc(link)}" aria-label="Invite link"><button class="btn" id="inv-copy">Copy</button>
        <small>Works once. Send it to one person; they open it, type their name and join.</small></div>` : ""}`
      : `<div class="help">To invite people, ${myRole() === "owner" ? "set the sharing address in Settings, General, Sharing first" : "the owner has to set a sharing address first"}.</div>`;
    const pend = pv.invites || [];
    if (pend.length) invite += `<div class="invite-pending">${pend.map(i => `<div class="invite-row"><span class="tag">${esc(i.role)}</span>
        <small>expires ${esc(when(i.expires))}</small><button class="btn sm ghost" data-inv-rm="${esc(i.id)}">Revoke</button></div>`).join("")}</div>`;
  }
  return `<section class="team-sec"><h3>People</h3>${invite}<div class="rowc">${rows}</div></section>`;
}
function sharingSection(url){
  return `<section class="team-sec"><h3>Sharing address</h3>
    <div class="help">The https address a tunnel gives this machine (Tailscale Serve or Funnel, Cloudflare Tunnel), like https://name.example (no path). Invite links use it. Setup: docs/sharing.md. The terminal stays on this machine only.</div>
    <form class="share-form" id="share-form"><input name="url" value="${esc(url || "")}" placeholder="https://" aria-label="Sharing address" autocomplete="off">
      <button class="btn" type="submit">Save</button></form></section>`;
}

function botPicturePicker(bot, pictures){
  if (!pictures.length) return "";
  const label = name => name ? name[0].toUpperCase() + name.slice(1) : "Default icon";
  return `<details class="bot-picture">
    <summary>Change picture · ${esc(label(bot.avatar))}</summary>
    <p>Saved as soon as you choose it.</p>
    <div class="av-grid bot-pics">${["", ...pictures].map(name => {
      const title = esc(label(name));
      return `<button type="button" class="av-pick" data-pic="${esc(name)}" aria-pressed="${(bot.avatar || "") === name}" aria-label="${title}" title="${title}">${botAvatar({ ...bot, avatar: name })}</button>`;
    }).join("")}</div>
    <small role="status"></small>
  </details>`;
}

function workspaceEngine(d, ws){
  if (ws === "hq") return "";
  if (!d) return `<p class="help">Engine settings unavailable.</p>`;
  const current = d.workspaces?.[ws] || "";
  const engines = d.engines.filter(e => e.ok || e.id === current);
  return `<div class="eng-choice eng-ws-all bot-setup"><label>Project engine
    <select data-choice="workspaces" data-scope="${esc(ws)}"><option value="">Each bot's own</option>
      ${engines.map(e => `<option value="${esc(e.id)}"${e.id === current ? " selected" : ""}>${esc(e.label)}</option>`).join("")}
    </select></label></div><p class="help">For every bot here that has no engine of its own in this project.</p>`;
}
const botCreationDraft = {};  // In-memory only: role text can be private.
function wireBotCreation(box, findBot, after){
  const form = box.querySelector("#bot-create");
  if (!form) return;
  const fields = Object.fromEntries(["id", "name", "role", "ws"].map(key => [key, form.querySelector(`#bot-new-${key}`)]));
  const template = form.querySelector("#bot-template");
  fields.template = template;
  const details = form.closest("details");
  const skillNote = () => {
    const skills = findBot(template.value)?.skills || [];
    form.querySelector("#bot-template-skills").textContent = skills.length ? `Skills: ${skills.join(", ")}` : "";
  };
  const status = (target, focus = false) => {
    if (!target) return;
    target.querySelector("fieldset").disabled = !!botCreationDraft.pending;
    const note = target.querySelector("#bot-new-error");
    note.textContent = botCreationDraft.error || "";
    for (const key of ["id", "name", "role", "ws"]) {
      target.querySelector(`#bot-new-${key}`).setAttribute("aria-invalid", String(botCreationDraft.invalid === key));
    }
    if (focus && botCreationDraft.error) (fields[botCreationDraft.invalid] || note).focus();
  };
  for (const [key, value] of Object.entries(botCreationDraft.values || {})) {
    if (fields[key].type !== "hidden") fields[key].value = value;   // a project's Add page always creates in that project
  }
  for (const key of ["name", "role"]) fields[key].dataset.prefill = botCreationDraft.prefill?.[key] || "";
  if (botCreationDraft.values && details) details.open = true;
  skillNote();
  status(form);
  const remember = () => {
    botCreationDraft.values = Object.fromEntries(Object.entries(fields).map(([key, el]) => [key, el.value]));
    botCreationDraft.prefill = { name: fields.name.dataset.prefill, role: fields.role.dataset.prefill };
    botCreationDraft.error = botCreationDraft.invalid = "";
    status(form);
  };
  form.oninput = remember;
  template.onchange = () => {
    const source = findBot(template.value);
    for (const [field, value] of [[fields.role, source?.body], [fields.name, source?.name]]) {
      if (!field.value || field.value === field.dataset.prefill) field.value = value || "";
      field.dataset.prefill = value || "";
    }
    skillNote();
    remember();
  };
  form.onsubmit = async e => {
    e.preventDefault();
    if (botCreationDraft.pending) return;
    remember();
    const name = fields.name.value.trim(), body = fields.role.value.trim(), ws = fields.ws.value;
    const id = fields.id.value.trim() || slugify(name).slice(0, 32).replace(/-+$/, "");
    const problems = {
      name: (!name || [...name].length > 60) && "Enter a name of 1 to 60 characters.",
      id: !/^[a-z0-9][a-z0-9-]{0,31}$/.test(id) && "Enter a handle: 1 to 32 lowercase letters, digits or dashes, starting with a letter or digit.",
      role: [...body].length > 8000 && "Use at most 8,000 characters for the role.",
      ws: !ws && "Choose a project to switch this bot on in.",
    };
    const invalid = Object.keys(problems).find(key => problems[key]);
    if (invalid) {
      Object.assign(botCreationDraft, { error: problems[invalid], invalid });
      return status(form, true);
    }
    botCreationDraft.pending = true;
    status(form);
    let made;
    try {
      made = await jpost("/api/bots/new", { ws, id, name, body, skills: findBot(template.value)?.skills || [] });
    } catch (e) {
      Object.assign(botCreationDraft, { pending: false, error: e.message });
      return status($("#bot-create"), form.isConnected);
    }
    Object.assign(botCreationDraft, { pending: false, values: null, prefill: null });
    if (!form.isConnected && $("#bot-create")) renderTeam();
    after({ id, name, ws, bots: made.bots });
  };
}
async function renderTeam(){
  const stillOn = routeGuard();
  const person = isPerson();
  const page = person ? { section: "team" } : settingsPage(STATE.tab);
  const globalBots = page.group === "bots", ws = person ? _WS : page.ws || settingsWorkspace();
  const projectName = wsById(ws)?.name || ws;
  const botPage = !person && !!page.bot;
  let roster = [], warnings = [], pictures = [];  // skill clashes between custom bots (owner only)
  const findBot = id => roster.find(b => b.id === id);
  let costs = { bots: {}, total: {}, days: 30 };
  let integ = { configured: false, connected: [] };
  let brw = null;  // this workspace's bot browser levels and modes (owner only)
  let installTimer = null;
  // While the engine downloads, look again every few seconds, then redraw once it ends.
  const watchInstall = () => {
    clearTimeout(installTimer);
    if (!brw?.engine?.installing) return;
    installTimer = setTimeout(async () => {
      if (!stillOn()) return;
      const view = await api(`/api/browser/settings?ws=${encodeURIComponent(ws)}`).catch(() => null);
      if (!stillOn() || !view) return;
      brw = view;
      view.engine?.installing ? watchInstall() : draw();
    }, 3000);
  };
  let eng = null;  // /api/engines: each bot's engine, model, access and instructions (owner only)
  let appsLoading = false, appsFailed = false;
  let pv = null, link = "";
  let chainLim = null;  // /api/chain: this workspace's own hops and cost per message (owner only)
  let restOpen = false;  // "More" on a bot's page, kept across redraws
  const opened = new Set();  // bots whose details are open: kept across redraws
  // Where the spend went: top models, skills and engines, the last 7 days, cache reads.
  const tsLine = (v, unit = ["reply", "replies"]) => [fmtCost(v.cost), `${v.turns} ${v.turns === 1 ? unit[0] : unit[1]}`].filter(Boolean).join(" · ");
  const spendDetails = c => {
    const top = (groups, label, unit) => {
      const rows = Object.entries(groups || {}).sort((a, b) => b[1].cost - a[1].cost || b[1].turns - a[1].turns).slice(0, 5);
      return rows.length ? `<div class="ts-group"><h4>${label}</h4>${rows.map(([k, v]) =>
        `<div class="ts-row"><span>${esc(v.label || k)}</span><span>${tsLine(v, unit)}${typeof v.cache_read_share === "number"
          ? ` · ${Math.round(v.cache_read_share * 100)}% cached` : ""}</span></div>`).join("")}</div>` : "";
    };
    const days = Object.entries(c.by_day || {}).sort((a, b) => a[0] < b[0] ? 1 : -1).slice(0, 7);
    const lines = [
      c.cache_read_share != null ? `Cache reads: ${Math.round(c.cache_read_share * 100)}% of input` : "",
      c.unmetered ? `${c.unmetered} ${c.unmetered === 1 ? "reply" : "replies"} on engines that report no cost` : "",
    ].filter(Boolean).map(x => `<small>${x}</small>`).join("");
    return `<details class="team-spend"><summary>Where it went (est.)</summary>
      ${top(c.by_model, "Models")}${top(c.by_reason, "Model picks")}${top(c.by_skill, "Skills")}${top(c.by_engine, "Engines")}${top(c.by_job, "Background jobs", ["run", "runs"])}
      ${days.length ? `<div class="ts-group"><h4>Last 7 days</h4>${days.map(([d, v]) =>
        `<div class="ts-row"><span>${esc(d)}</span><span>${tsLine(v)}</span></div>`).join("")}</div>` : ""}
      ${lines}</details>`;
  };
  // A bot's page. Settings, All bots: who it is and where it works. A project's: what it does there.
  // From "Every project", the other choice is a project the bot works in: the one you were in if it does.
  const scopeWs = b => {
    const at = (eng?.bot_list || []).filter(g => g.bots.some(x => x.id === b.id)).map(g => g.ws);
    return !globalBots || !at.length || at.includes(ws) ? ws : at[0];
  };
  // Who it reports to. A bot an invited person cannot see stays unnamed.
  const bossOf = b => b.reports_to === "ceo" ? (person ? "Project owner" : "You") : findBot(b.reports_to)?.name;
  const leadLabel = ws === "hq" ? "Leads HQ" : "Project lead";   // the lead is always on
  const botHeader = b => `${botAvatar(b)}<div class="t"><h2>${esc(b.name)}</h2>
      <small>@${esc(b.handle)}${b.title ? ` · ${esc(b.title)}` : ""}${bossOf(b) ? ` · Reports to ${esc(bossOf(b))}` : ""}</small></div>
      ${globalBots ? "" : b.lead ? `<span class="team-fixed">${leadLabel}</span>`
        : b.active ? `<button class="more" data-bot-toggle="${esc(b.id)}" data-on="1">Switch off here</button>` : `<span class="eng-state">Off here</span>`}
      <div class="scope"><nav aria-label="What you are editing">
          <a href="${esc(projectSettings(scopeWs(b), "team", b.id))}"${globalBots ? "" : ' class="on" aria-current="page"'}>Only in ${esc(wsById(scopeWs(b))?.name || scopeWs(b))}</a>
          <a href="${esc(botSettings(b.id))}"${globalBots ? ' class="on" aria-current="page"' : ""}>Every project</a></nav>
        <small>${globalBots ? "Changes here apply in every project." : `Changes here apply only in ${esc(projectName)}.`}</small></div>`;
  // What the bot can do here, in plain words, from the choices on this page.
  const paintCan = () => {
    const box = list.querySelector(".bot-can"), b = findBot(page.bot);
    if (!box || !b) return;
    const level = eng && (eng.access?.[`${ws}/${b.id}`] || eng.access?.[`*/${b.id}`] || eng.access_default || "full");
    const can = botCan(appsLoading || appsFailed ? null : appUses(integ, { ws, bot: b.id }), brw?.bots?.[b.id], u => `${appName(integ, u.a.toolkit)} (${u.a.label || u.account})`);
    if (level) can.push(FILES_CAN[level] || FILES_CAN.ask);
    box.textContent = can.length ? can.join(". ") + "." : "";
  };
  // Every project with this bot's state there: on or off, its instructions, the accounts it uses.
  const whereHtml = b => eng ? _WORKSPACES.map(w => {
    const here = eng.bot_list.find(g => g.ws === w.id)?.bots.find(x => x.id === b.id), on = !!here;
    const href = esc(projectSettings(w.id, "team", b.id)), text = eng.instructions?.[`${w.id}/${b.id}`];
    const uses = appUses(integ, { ws: w.id, bot: b.id }).map(u => `${appName(integ, u.a.toolkit)} (${u.a.label || u.account}): ${levelLabel(u.scope).toLowerCase()}`);
    return { on, html: `<div class="where-row${on ? "" : " off"}"><div class="t"><a href="${href}"><b>${esc(w.name)}</b></a> <span class="eng-state${on ? " on" : ""}">${on ? "On" : "Off"}</span>
        ${text ? `<small class="where-text">${esc(text)}</small>` : on ? `<small>No instructions for this project</small>` : ""}${on && uses.length ? `<small>${esc(uses.join(" · "))}</small>` : ""}</div>
        ${on ? `<a class="btn sm" href="${href}" aria-label="Customize ${esc(b.name)} in ${esc(w.name)}">Customize</a>` : ""}
        ${here?.lead ? `<span class="team-fixed">${w.id === "hq" ? "Leads HQ" : "Project lead"}</span>` : `<button class="btn sm${on ? " ghost" : ""}" data-where="${esc(w.id)}" data-on="${on ? 1 : 0}" aria-label="Switch ${on ? "off" : "on"} in ${esc(w.name)}">Switch ${on ? "off" : "on"}</button>`}</div>` };
  }).sort((a, z) => z.on - a.on).map(x => x.html).join("") : `<p class="help">Could not load its projects. Reload to retry.</p>`;
  const paintWhere = () => {
    const box = list.querySelector(".where-list"), b = findBot(page.bot);
    if (!box || !b) return;
    keepFocus(box, () => { box.innerHTML = whereHtml(b); });
    box.querySelectorAll("[data-where]").forEach(btn => btn.onclick = async () => {
      const to = btn.dataset.where, on = btn.dataset.on !== "1";
      btn.disabled = true;
      try {
        const d = await jpost(`/api/bots/${b.id}/active`, { ws: to, active: on });
        const bots = d.bots.filter(x => x.active);
        eng = { ...eng, bot_list: [...eng.bot_list.filter(g => g.ws !== to), { ws: to, ws_name: wsById(to)?.name || to, bots }] };
        showTeams(eng);
        toast(`${b.name} is ${on ? "on" : "off"} in ${wsById(to)?.name || to} ✓`);
        renderRail().catch(() => {});
      } catch (e) { btn.disabled = false; return toast("✗ " + e.message); }
      if (stillOn()) paintWhere();
    });
  };
  // The accounts this bot may use here: the same access as in Settings, Apps.
  const paintApps = () => {
    const box = list.querySelector(".bot-apps");
    if (!box) return;
    const at = { ws, bot: page.bot }, mine = integ.access?.[ws]?.[page.bot] || {};
    // Every connected account, the ones it uses first: Off is a level like the others.
    const rows = (integ.accounts || []).map(a => ({ ...at, account: a.id, scope: mine[a.id] || "", a })).sort((x, y) => !x.scope - !y.scope);
    keepFocus(box, () => {
      box.innerHTML = appsLoading ? `<p class="use-none" role="status">Loading accounts…</p>`
        : rows.length ? `${rows.map(u => useRowHtml(integ, u, "bot")).join("")}<small>${esc(APP_LEVEL_HELP)} <a href="#/settings/apps">Connect another account</a></small>`
        : `<p class="use-none">${appsFailed ? "Could not load the accounts. Reload to retry." : `No account is connected yet. <a href="#/settings/apps">Connect one in Apps</a>`}</p>`;
    });
    wireUses(box, integ, paintApps, at, paintCan);
  };
  const botEditHtml = b => {
    const mine = new Set(b.skills);
    const skills = _SKILLS.filter(x => x.kind !== "workflow" || mine.has(x.name));
    return `<div class="bot-edit" data-edit="${esc(b.id)}">
      ${botPicturePicker(b, pictures)}
      <div class="bot-identity">
      <div class="eng-choice"><label><span>Name</span> <input data-f="name" maxlength="60" value="${esc(b.name)}"></label></div>
      <div class="eng-choice"><label><span>Job title (optional)</span> <input data-f="title" maxlength="120" value="${esc(b.title || "")}"></label></div>
      </div>
      <div class="eng-choice"><label><span>What it does</span> <textarea data-f="body" rows="4" maxlength="8000">${esc(b.body || "")}</textarea></label></div>
      <div class="eng-choice"><label><span>Extra instructions (optional)</span> <textarea data-instr="*/${esc(b.id)}" rows="3" maxlength="${eng?.instructions_max || 2000}" placeholder="How it should work, in every project"${eng ? "" : " disabled"}>${esc(eng?.instructions?.[`*/${b.id}`] || "")}</textarea></label></div>
      <details class="bot-extra"><summary>Skills, reporting line and text icon</summary>
      <div class="eng-choice"><label><span>Skills (${b.skills.length})</span> <select data-f="skills" multiple size="6">
        ${skills.map(x => `<option value="${esc(x.name)}"${mine.has(x.name) ? " selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
        <small>Several bots can use a skill. Tag a bot to choose who answers. Otherwise one bot answers by default.</small></div>
      ${b.locked ? "" : `<div class="eng-choice"><label><span>Reports to</span> <select data-f="reports_to">
        <option value="ceo"${b.reports_to === "ceo" ? " selected" : ""}>You (CEO)</option>
        ${roster.filter(x => x.id !== b.id).map(x => `<option value="${esc(x.id)}"${b.reports_to === x.id ? " selected" : ""}>${esc(botDisplayLabel(x))}</option>`).join("")}</select></label></div>`}
      <div class="eng-choice"><label><span>Text icon</span> <input data-f="icon" maxlength="8" value="${esc(b.icon || "")}"></label><small>Shown where there is no picture.</small></div></details>
      <div class="bot-save"><button class="btn primary" data-edit-save>Save</button>
        <span class="edit-note" aria-live="polite"></span></div></div>`;
  };
  const botActions = b => `<details class="bot-extra"><summary>History, duplicate${b.custom ? ", delete" : ""}</summary>
      <div class="hist-box"></div>
      <div class="eng-choice"><label>Switch the copy on in <select data-copy-ws>${workspaceOptions(ws)}</select></label></div>
      <div class="rowc"><button class="more" data-edit-dup>Duplicate</button>
        ${b.custom ? "" : `<button class="more" data-edit-reset${b.edited ? "" : " hidden"}>Reset to the original</button>`}
        ${b.custom ? `<button class="more" data-edit-del>Delete bot everywhere</button>` : ""}</div></details>`;
  const botHistory = async (row, id) => {
    const box = row.querySelector(".hist-box");
    if (!box) return;
    const rows = (await api(`/api/bots/history?bot=${encodeURIComponent(id)}`).catch(() => ({}))).history || [];
    // A card a bot proposed ("<chat>:<msg>", never the owner's own edits) undoes from here too.
    const cardRef = r => { const g = /^([0-9a-f-]+):(\d+)$/.exec(r.card || ""); return g ? { chat: g[1], msg: +g[2] } : null; };
    const shown = rows.slice(-8).reverse();
    box.innerHTML = shown.length ? shown.map((r, i) => {
      const op = (r.ops || []).find(o => o.target === id) || {};
      const undo = cardRef(r) && !r.undone ? ` <button class="link-btn" type="button" data-hist-undo="${i}">Undo</button>` : "";
      return `<small>${esc((r.at || "").slice(0, 16).replace("T", " "))} · ${esc(op.op || "change")} · ${esc(r.card)}${r.undone ? " · undone" : ""}</small>${undo}`;
    }).join("<br>") + `<small class="hist-note" aria-live="polite"></small>` : "<small>No changes yet.</small>";
    box.querySelectorAll("[data-hist-undo]").forEach(b => b.onclick = async () => {
      try {
        const got = await jpost("/api/team-change/undo", cardRef(shown[+b.dataset.histUndo]));
        if (!stillOn()) return;
        renderRail().catch(() => {});
        reloadProfile(true);
        if (got.note) toast(got.note);
      } catch (e) { box.querySelector(".hist-note").textContent = "✗ " + e.message; }
    });
  };
  const profileChanges = root => {
    const fields = {};
    root.querySelectorAll("[data-f]").forEach(el => {
      const value = el.multiple ? [...el.selectedOptions].map(o => o.value) : el.value;
      if (JSON.stringify(el.multiple ? [...value].sort() : value) !== el.dataset.init) fields[el.dataset.f] = value;
    });
    return fields;
  };
  const restoreProfile = (root, edits) => {
    root.querySelectorAll("[data-f]").forEach(el => {
      const value = edits[el.dataset.f];
      if (value === undefined) return;
      if (el.multiple) [...el.options].forEach(o => { o.selected = value.includes(o.value); });
      else el.value = value;
    });
  };
  const reloadProfile = async (keepDrafts = false) => {
    try {
      const engAtStart = eng;
      const [r, setup] = await Promise.all([
        api(`/api/bots?ws=${encodeURIComponent(ws)}`),
        keepDrafts ? api("/api/engines") : null
      ]);
      if (!stillOn() || !list.isConnected) return;
      const edits = keepDrafts ? profileChanges(list) : {};
      roster = r.bots;
      warnings = r.warnings || [];
      if (keepDrafts && eng === engAtStart) eng = setup;
      draw();
      if (keepDrafts) restoreProfile(list, edits);
    } catch (e) { toast(e.message); }
  };
  const wireBotEdit = () => {
    const box = $("#team-list");
    const after = (keepDrafts = false) => {
      renderRail().catch(() => {});
      if (stillOn()) reloadProfile(keepDrafts);
    };
    box.querySelectorAll(".bot-page[data-edit]").forEach(sec => {
      const id = sec.dataset.edit, note = sec.querySelector(".edit-note");
      sec.querySelectorAll("[data-f]").forEach(el => {
        el.dataset.init = JSON.stringify(el.multiple ? [...el.selectedOptions].map(o => o.value).sort() : el.value);
      });
      if (profileDrafts.has(id)) restoreProfile(sec, profileDrafts.get(id));
      const rememberEdits = () => {
        const edits = profileChanges(sec);
        if (Object.keys(edits).length) profileDrafts.set(id, edits);
        else profileDrafts.delete(id);
        note.textContent = profileDrafts.has(id) || instructionDrafts.has(`*/${id}`) ? "Unsaved changes" : "";
      };
      const extra = sec.querySelector("[data-instr]");
      draftInstr(extra);
      rememberEdits();
      sec.querySelector(".bot-edit").oninput = e => { if (e.target === extra) draftInstr(extra, true); rememberEdits(); };
      const act = async (verb, body, done) => {
        try {
          const d = await jpost(`/api/bots/${id}/${verb}`, { ws, ...body });
          if (verb === "reset" || verb === "delete") profileDrafts.delete(id);
          if (verb === "edit") {
            const pending = profileDrafts.get(id) || {};
            for (const [key, value] of Object.entries(body.fields)) {
              if (JSON.stringify(pending[key]) === JSON.stringify(value)) delete pending[key];
            }
            if (!Object.keys(pending).length) profileDrafts.delete(id);
          }
          if (verb === "delete") for (const key of instructionDrafts.keys()) {
            if (key.endsWith(`/${id}`)) instructionDrafts.delete(key);
          }
          done?.(d); after(verb === "duplicate");
        }
        catch (e) { note.textContent = "✗ " + e.message; }
      };
      const picker = sec.querySelector(".bot-picture");
      picker?.querySelectorAll("[data-pic]").forEach(btn => btn.onclick = async () => {
        if (btn.getAttribute("aria-pressed") === "true") { picker.open = false; return; }
        const status = picker.querySelector('[role="status"]');
        const buttons = sec.querySelectorAll("[data-pic], [data-edit-save], [data-edit-reset], [data-edit-dup], [data-edit-del]");
        buttons.forEach(button => button.disabled = true);
        status.textContent = "Saving picture…";
        try {
          const d = await jpost(`/api/bots/${id}/edit`, { ws, fields: { avatar: btn.dataset.pic } });
          renderRail().catch(() => {});
          if (!stillOn() || !picker.isConnected) return;
          const updated = d.bots.find(b => b.id === id);
          if (updated?.avatar !== btn.dataset.pic) throw new Error("Picture not saved. Try again.");
          roster = d.bots;
          const summary = picker.querySelector("summary");
          summary.textContent = `Change picture · ${btn.title}`;
          picker.querySelectorAll("[data-pic]").forEach(x => x.setAttribute("aria-pressed", String(x === btn)));
          const row = sec.closest(".team-row");
          row.querySelector(":scope > .av").outerHTML = botAvatar(updated);
          if (reset) reset.hidden = !updated.edited;
          picker.open = false;
          summary.focus();
          status.textContent = "";
          toast("Picture saved ✓");
          botHistory(list, id);
        } catch (e) { status.textContent = e.message; }
        finally { buttons.forEach(button => button.disabled = false); }
      });
      sec.querySelector("[data-edit-save]").onclick = async () => {
        const fields = profileChanges(sec), more = instructionDrafts.has(`*/${id}`);
        if (more) {
          try { eng = await saveInstr(extra); }
          catch (e) { note.textContent = "✗ " + e.message; return; }
        }
        if (!Object.keys(fields).length) {
          if (more) toast("Saved ✓");
          note.textContent = more ? "Saved" : "No changes";
          return;
        }
        act("edit", { fields }, () => toast("Saved ✓"));
      };
      const reset = sec.querySelector("[data-edit-reset]");
      if (reset) twoClicks(reset, "Click again: your edits are lost", () => act("reset", {}, () => toast("Reset to the original ✓")));
      sec.querySelector("[data-edit-dup]").onclick = () => {
        const target = sec.querySelector("[data-copy-ws]").value;
        const nid = (prompt(`@handle for the copy in ${wsById(target).name} (lowercase letters, digits, dashes)`) || "").trim();
        if (nid) act("duplicate", { new_id: nid, ws: target }, () => toast("Duplicated ✓"));
      };
      const del = sec.querySelector("[data-edit-del]");
      if (del) twoClicks(del, "Click again to delete", () =>
        act("delete", {}, () => { if (stillOn()) navigate("#/settings/bots"); toast("Deleted ✓"); }));
    });
    wireBotCreation(box, findBot, made => {
      showTeam(made.ws, made.bots);
      renderRail().catch(() => {});
      toast(`${made.name} created, on in ${wsById(made.ws)?.name || made.ws} ✓`);
      if (stillOn()) navigate(page.add ? projectSettings(made.ws, "team", made.id) : botSettings(made.id));
    });
  };
  // On a project's Add page the bot is switched on there; under All bots you choose where.
  const newBotHtml = () => `<form id="bot-create" novalidate><fieldset>
      <div class="eng-choice"><label><span>Template</span> <select id="bot-template"><option value="">Start from scratch</option>
        ${roster.filter(b => !b.custom && !b.locked && !b.edited).map(b => `<option value="${esc(b.id)}">${esc(b.name)}</option>`).join("")}
      </select></label><small id="bot-template-skills" aria-live="polite"></small></div>
      <div class="eng-choice"><label><span>Name</span> <input id="bot-new-name" required placeholder="Data Analyst" autocomplete="off" aria-describedby="bot-new-error"></label></div>
      <div class="eng-choice bot-new-role"><label><span>What it does</span> <textarea id="bot-new-role" rows="4" placeholder="What this bot does and how" aria-describedby="bot-new-role-help bot-new-error"></textarea></label>
        <small id="bot-new-role-help">Leave it empty to set the bot up in its chat.</small></div>
      ${page.add ? `<input type="hidden" id="bot-new-ws" value="${esc(ws)}">` : `<div class="eng-choice"><label><span>Switch it on in</span> <select id="bot-new-ws" required aria-describedby="bot-new-error">${workspaceOptions(ws)}</select></label></div>`}
      <div class="eng-choice"><label><span>@handle (optional)</span> <input id="bot-new-id" maxlength="32" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="from its name" aria-describedby="bot-new-id-help bot-new-error"></label>
        <small id="bot-new-id-help">Lowercase letters, digits or dashes. It cannot change later.</small></div>
      <button class="btn primary" id="bot-new-go" type="submit">Create bot</button> <small>Reports to ${esc(findBot("cos")?.name || "the Chief of Staff")}. Changes files only when you tag it.</small>
      </fieldset><p id="bot-new-error" role="alert" tabindex="-1"></p></form>`;
  const globalPage = () => {
    const notes = warnings.map(w => `<div class="help">${esc(w)}</div>`).join("");
    if (!page.bot) {
      const at = b => (eng?.bot_list || []).filter(g => g.bots.some(x => x.id === b.id)).map(g => g.ws_name);
      const rows = bots => bots.map(b => `<a class="post team-row" href="${esc(botSettings(b.id))}">
        ${botAvatar(b)}<div class="t"><b>${esc(b.name)}</b> <span class="bot-handle">@${esc(b.handle)}</span>
        <small class="team-about">${esc(b.about)}</small>${eng ? `<small class="team-meta">${at(b).length ? `On in ${esc(at(b).join(", "))}` : "Off everywhere"}</small>` : ""}</div></a>`).join("");
      const mine = b => b.custom || b.locked || b.edited || (eng ? at(b).length > 0 : b.active);
      const others = roster.filter(b => !mine(b));
      return `<p class="help">Who each bot is, the same in every project. To say what a bot does in one project, open it under that project in the menu.</p>
        ${notes}<details class="team-spend"><summary>New bot</summary><p class="help">You can also describe the bot you need in a private chat with ${esc(findBot("cos")?.name || "the Chief of Staff")} or your project lead.</p>${newBotHtml()}</details>
        <h3>My bots</h3><div class="rowc">${rows(roster.filter(mine)) || "No bots yet."}</div>
        ${others.length ? `<h3>Ready to use</h3><p class="help">Built-in bots that are off everywhere.</p><div class="rowc">${rows(others)}</div>` : ""}`;
    }
    const b = findBot(page.bot);
    if (!b) return `<p class="empty">Bot not found.</p>`;
    const usage = costs.bots[b.id];
    return `${notes}<div class="post team-row bot-page" data-bot="${esc(b.id)}" data-edit="${esc(b.id)}">${botHeader(b)}
      <div class="team-detail">
        <section class="td-sec"><h3>Where it works</h3><div class="where-list"></div></section>
        <section class="td-sec"><h3>How it works everywhere</h3>${botEditHtml(b)}</section>
        <section class="td-sec"><h3>Engine and file access</h3>${eng ? botSetupHtml(eng, "*", b.id) : `<p class="help">Could not load. Reload to retry.</p>`}</section>
        <section class="td-sec"><h3>Usage</h3><p>All projects, last ${costs.days} days: ${usage ? tsLine(usage) : "No replies"}</p></section>
        ${botActions(b)}
      </div></div>`;
  };
  const draw = () => { if (stillOn() && list.isConnected) keepFocus(list, paint); };
  const paint = () => {
    if (globalBots) {
      list.innerHTML = globalPage();
      wireBotEdit();
      wireBotSetup(list, view => { eng = view; });
      paintWhere();
      if (page.bot && findBot(page.bot)) botHistory(list, page.bot);
      return;
    }
    const metaOf = b => {
      const can = botCan(appsLoading || appsFailed ? null : appUses(integ, { ws, bot: b.id }), brw?.bots?.[b.id], u => appName(integ, u.a.toolkit));
      if (person) return bossOf(b) ? `Reports to ${esc(bossOf(b))}` : "";
      return esc(can.join(" · "));
    };
    const skillsHtml = b => {
      const own = new Set(b.skills), covered = b.effective_skills.filter(s => !own.has(s));
      return `<div class="team-skills">${b.skills.map(s => `<span class="tag">${esc(s)}</span>`).join("")}${covered.map(s => `<span class="tag covered">${esc(s)}</span>`).join("")}</div>
            ${b.covering.length ? `<small>Outlined ones it covers for ${b.covering.map(x => esc(findBot(x)?.name || x)).join(", ")}, switched off.</small>` : ""}`;
    };
    // One quiet line per bot. An invited person opens its skills in place; the owner opens its page.
    const onRow = b => {
      const open = opened.has(b.id);
      if (!person) return `<div class="post team-row" data-bot="${esc(b.id)}">${botAvatar(b)}
        <div class="t"><a href="${esc(projectSettings(ws, "team", b.id))}"><b>${esc(b.name)}</b></a> <span class="bot-handle">@${esc(b.handle)}</span>
        <small class="team-about">${esc(eng?.instructions?.[`${ws}/${b.id}`] || b.about)}</small><small class="team-meta">${metaOf(b)}</small></div>
        ${b.lead ? `<span class="team-fixed">${leadLabel}</span>` : `<button class="more" data-bot-toggle="${esc(b.id)}" data-on="1">Switch off</button>`}</div>`;
      return `<div class="post team-row" data-bot="${esc(b.id)}">
        ${botAvatar(b)}<div class="t"><b>${esc(b.name)}</b> <span class="bot-handle">@${esc(b.handle)}</span>
          <small class="team-about">${esc(b.about)}</small><small class="team-meta">${metaOf(b)}</small></div>
          <button class="more team-more" data-bot-more="${esc(b.id)}" aria-expanded="${open}">Details</button>
        <div class="team-detail"${open ? "" : " hidden"}><div class="td-sec"><h4>Skills</h4>${skillsHtml(b)}</div></div></div>`;
    };
    // One bot in one project, switched on: what to do there, with which accounts, then the rest.
    const onPage = b => {
      const c = costs.bots[b.id], web = brw?.bots?.[b.id];
      return `<div class="post team-row bot-page" data-bot="${esc(b.id)}">${botHeader(b)}<p class="bot-can" role="status"></p><div class="team-detail">
        <section class="td-sec"><h3>What to do here</h3>${eng ? botInstrHtml(eng, ws, b.id) : `<p class="help">Could not load. Reload to retry.</p>`}</section>
        <section class="td-sec"><h3>Apps it may use here</h3><div class="bot-apps"></div></section>
        ${web ? `<section class="td-sec"><h3>Browser</h3><div class="app-grants">
            <label>It may <select data-brw-bot="${esc(b.id)}" data-brw-k="level">${browserOptionsHtml(brw.levels || ["off", "read", "write", "act"], levelLabel, web.level)}</select></label>
            ${web.level === "off" ? "" : `<label>Opens in <select data-brw-bot="${esc(b.id)}" data-brw-k="mode">${browserOptionsHtml(brw.modes || ["bot", "my_chrome"], browserModeLabel, web.mode)}</select></label>`}</div>
            ${web.level === "off" ? "" : `<small>${browserLevelHelp()}</small>`}${browserEngineNote(brw.engine, web)}</section>` : ""}
        <details class="bot-extra bot-rest"${restOpen ? " open" : ""}><summary>More: engine, files, memory, skills, usage</summary>
        <section class="td-sec"><h3>Engine and file access</h3>${eng ? botSetupHtml(eng, ws, b.id) : `<p class="help">Could not load. Reload to retry.</p>`}
          <small><a href="${esc(projectSettings(ws, "folders"))}">Choose the folders it may open</a></small></section>
        <section class="td-sec"><h3>What it remembers here</h3><div class="mem-box" hidden></div></section>
        <section class="td-sec"><h3>Skills</h3>${skillsHtml(b)}
          <h4>Private skills in ${esc(projectName)}</h4><p>${esc((b.private_skills || []).map(s => "/" + s).join(", ") || "None yet.")}</p>
          <small>Ask this bot in a private chat to create, change or share one. You approve it on a card.</small></section>
        <section class="td-sec"><h3>Usage</h3><p>${ws === "hq" ? "All projects, last" : "Last"} ${costs.days} days: ${c ? tsLine(c) : "No replies"}</p></section></details>
      </div></div>`;
    };
    // The bot that answers for a switched-off one. Nobody does for an add-on.
    const coverOf = b => roster.find(x => x.covering?.includes(b.id));
    const offPage = b => `<div class="post team-row bot-page" data-bot="${esc(b.id)}">${botHeader(b)}<div class="team-detail">
        <p>${esc(b.about)}</p>
        <p class="help">${coverOf(b) ? `While it is off, ${esc(coverOf(b).name)} does its work in ${esc(projectName)}.` : `While it is off, no other bot does its work in ${esc(projectName)}.`}</p>
        ${eng ? botInstrHtml(eng, ws, b.id, { save: false }) : ""}
        <button class="btn primary" data-switch-on="${esc(b.id)}">Switch on in ${esc(projectName)}</button></div></div>`;
    const offRow = b => `<div class="post team-row off">
        ${botAvatar(b)}
        <div class="t">${person ? `<b>${esc(b.name)}</b>` : `<a href="${esc(projectSettings(ws, "team", b.id))}"><b>${esc(b.name)}</b></a>`} <span class="bot-handle">@${esc(b.handle)}</span> <small class="team-about">${esc(b.about)}</small><small class="team-meta">${[coverOf(b) && `${esc(coverOf(b).name)} covers for it`, b.recommended && "recommended here"].filter(Boolean).join(" · ")}</small></div>
        ${person ? "" : `<button class="go" data-bot-toggle="${esc(b.id)}" data-on="0">Switch on</button>`}
      </div>`;
    const on = roster.filter(b => b.active), off = roster.filter(b => !b.active);
    const t = costs.total || {};
    const addPage = () => `${off.length ? `<h4 class="team-sub">Ready to switch on</h4><div class="rowc">${off.map(offRow).join("")}</div>` : `<p class="help">Every bot is already on in ${esc(projectName)}.</p>`}
      <h4 class="team-sub">Or make a new one</h4><div class="post bot-new-card">${newBotHtml()}</div>`;
    const leadPick = () => person || ws === "hq" || !on.length ? "" : `<div class="eng-choice"><label><span>Project lead</span>
      <select id="project-lead">${on.map(b => `<option value="${esc(b.id)}"${b.lead ? " selected" : ""}>${esc(botDisplayLabel(b))}</option>`).join("")}</select></label>
      <small>Answers new #general threads and can propose teammates for your approval. Saves right away.</small></div>`;
    const bots = () => `${leadPick()}<div class="rowc">${on.map(onRow).join("")}</div>
      ${person && off.length ? `<h4 class="team-sub">Switched off · ${off.length}</h4><div class="rowc">${off.map(offRow).join("")}</div>` : ""}`;
    if (person) list.innerHTML = peopleSection(pv, link) + `<section class="team-sec"><h3>Bots</h3>${bots()}</section>`;
    else if (page.section === "people") list.innerHTML = peopleSection(pv, link) || "People unavailable.";
    else if (page.section === "defaults") list.innerHTML = workspaceEngine(eng, ws) + chainSection();
    else if (page.section === "usage") list.innerHTML = `<div class="team-total">${ws === "hq" ? "All projects, last" : "Last"} ${costs.days} days: ${t.turns ? `${t.turns} ${t.turns === 1 ? "reply" : "replies"} · ${fmtUsage(t.tokens, t.cost)} (est.)` : "No replies"}</div>
      ${t.turns ? spendDetails(costs) : ""}${Object.entries(costs.bots).map(([id, v]) => `<div class="post"><div class="t">${esc(findBot(id)?.name || id)}</div>${tsLine(v)}</div>`).join("")}
      <p class="help"><a href="#/settings/spending">Daily spending caps</a> count every project together.</p>`;
    else if (page.bot) {
      const b = findBot(page.bot);
      const memory = list.querySelector(".mem-box");
      list.innerHTML = !b ? `<p class="empty">Bot not found.</p>` : b.active ? onPage(b) : offPage(b);
      if (memory) list.querySelector(".mem-box")?.replaceWith(memory);
      list.querySelector(".bot-rest")?.addEventListener("toggle", e => { restOpen = e.target.open; });
    } else if (page.add) {
      list.innerHTML = addPage();
      wireBotEdit();
    } else list.innerHTML = `<div class="team-add"><p class="help">Open a bot to say what it does in ${esc(projectName)} and which accounts it may use.</p>
      <a class="btn primary" href="${esc(projectSettings(ws, "add"))}">${icon("plus")} Add a bot</a></div>${bots()}`;
    paintCan();
    paintApps();
    wirePeople();
    wireChain();
    $("#team-list").querySelectorAll("[data-bot-more]").forEach(btn => btn.onclick = () => {
      const row = btn.closest(".team-row"), detail = row.querySelector(".team-detail"), id = btn.dataset.botMore;
      const open = detail.hidden;
      detail.hidden = !open;
      btn.setAttribute("aria-expanded", String(open));
      open ? opened.add(id) : opened.delete(id);
    });
    // Details left open survive a redraw: refill their memory.
    $("#team-list").querySelectorAll(".team-row[data-bot]").forEach(row => {
      if (row.querySelector(".mem-box[hidden]")) toggleMemory(row, row.dataset.bot, ws);
    });
    wireBotSetup($("#team-list"), view => { eng = view; paintCan(); });
    $("#team-list").querySelectorAll("[data-brw-bot]").forEach(sel => sel.onchange = async () => {
      const bot = sel.dataset.brwBot, cur = brw?.bots?.[bot] || { level: "off", mode: "bot" };
      try { brw = await jpost("/api/browser/settings", { ws, bot, ...cur, [sel.dataset.brwK]: sel.value }); toast("Saved ✓"); }
      catch (e) { toast("✗ " + e.message); }
      draw();
      watchInstall();
    });
    const switchBot = async (id, on) => {
      const d = await jpost(`/api/bots/${id}/active`, { ws, active: on });
      roster = d.bots || roster;
      showTeam(ws, d.bots);
      draw();
      renderRail().catch(() => {});
      toast(`${findBot(id)?.name || id} is ${on ? "on" : "off"} in ${projectName} ✓`);
    };
    const lead = list.querySelector("#project-lead");
    if (lead) lead.onchange = async () => {
      const id = lead.value;
      lead.disabled = true;
      try {
        const d = await jpost(`/api/bots/${encodeURIComponent(id)}/lead`, { ws });
        if (!d.bots?.some(b => b.id === id && b.lead)) throw Error("Could not confirm project lead");
        if (!stillOn() || !lead.isConnected) return;
        roster = d.bots; draw(); renderRail().catch(() => {});
        list.querySelector("#project-lead")?.focus();
      } catch (e) {
        lead.value = on.find(b => b.lead)?.id || ""; lead.disabled = false; toast(e.message);
      }
    };
    $("#team-list").querySelectorAll("[data-bot-toggle]").forEach(btn => btn.onclick = async () => {
      btn.disabled = true;
      try { await switchBot(btn.dataset.botToggle, btn.dataset.on !== "1"); }
      catch (e) { btn.disabled = false; toast("✗ " + e.message); }
    });
    const start = list.querySelector("[data-switch-on]");
    if (start) {
      const area = list.querySelector("[data-instr]");
      if (area) { draftInstr(area); area.oninput = () => draftInstr(area, true); }
      start.onclick = async () => {
        start.disabled = true;
        try {
          if (area && instructionDrafts.has(area.dataset.instr)) eng = await saveInstr(area);
          await switchBot(start.dataset.switchOn, true);
        } catch (e) { start.disabled = false; toast("✗ " + e.message); }
      };
    }
  };
  // Bot chains in this project (owner only): empty inherits Settings, General, Automation.
  const chainSection = () => {
    if (!chainLim) return "";
    const st = chainLim.settings || {};
    const hopsPh = st.hops ? `${st.hops}, as everywhere` : "No limit, as everywhere";
    const costPh = st.cost ? `$${st.cost}, as everywhere` : "No cap, as everywhere";
    return `<h4 class="team-sub">Bots passing work on</h4>
      <div class="help">How far bots may pass one message along in this project. Empty: the same as <a href="#/settings/automation">everywhere</a>. 0: no limit.</div>
      <div class="eng-choice"><label><span>Hops per message</span> <input id="ws-chain-hops" type="number" min="0" step="1" inputmode="numeric"
          value="${chainLim.hops ?? ""}" placeholder="${esc(hopsPh)}" aria-label="Hops per message in this project"></label></div>
      <div class="eng-choice"><label><span>Cost per message</span> <input id="ws-chain-cost" type="number" min="0" step="0.01" inputmode="decimal"
          value="${chainLim.cost ?? ""}" placeholder="${esc(costPh)}" aria-label="Cost cap per message in this project, dollars"></label></div>`;
  };
  const wireChain = () => {
    const hops = $("#ws-chain-hops"), cost = $("#ws-chain-cost");
    if (!hops || !cost) return;
    const val = el => el.value.trim() === "" ? null : Number(el.value);
    const save = async () => {
      const sent = { ws, hops: val(hops), cost: val(cost) };
      try { chainLim = await jpost("/api/chain", sent); toast("Chain limits saved ✓"); }
      catch (e) { toast("✗ " + e.message); }
      if (val(hops) === sent.hops) hops.value = chainLim.hops ?? "";
      if (val(cost) === sent.cost) cost.value = chainLim.cost ?? "";
    };
    hops.onchange = save; cost.onchange = save;
  };
  const wirePeople = () => {
    const box = $("#team-list");
    const go = box.querySelector("#inv-go");
    if (go) go.onclick = async () => {
      go.disabled = true;
      try {
        const out = await jpost("/api/invites", { ws, role: $("#inv-role").value, expiry: $("#inv-exp").value });
        pv = out; link = out.link; draw();
      } catch (e) { toast("✗ " + e.message); go.disabled = false; }
    };
    const copy = box.querySelector("#inv-copy");
    if (copy) copy.onclick = async () => {
      try { await navigator.clipboard.writeText(link); toast("Invite link copied ✓"); }
      catch { box.querySelector(".invite-link input").select(); }
    };
    box.querySelectorAll("[data-inv-rm]").forEach(b => b.onclick = async () => {
      try { pv = await jpost("/api/invites/revoke", { ws, id: b.dataset.invRm }); link = ""; draw(); }
      catch (e) { toast("✗ " + e.message); }
    });
    box.querySelectorAll("[data-person-rm]").forEach(b => twoClicks(b, b.dataset.you === "1" ? "Click again to leave" : "Click again to remove", async () => {
      try {
        const out = await jpost("/api/people/remove", { ws, id: b.dataset.personRm });
        if (out.left) { location.href = "/"; return; }
        pv = out; draw(); toast("Removed ✓");
      } catch (e) { toast("✗ " + e.message); }
    }));
  };
  $("#main").innerHTML = `${person
    ? `<div class="topbar"><div><div class="crumbs">${esc(projectName)}</div><h1 class="title">Team</h1></div></div>`
    : settingsTop()}
    <div class="scroll">${person ? `<div class="help">Who works in this project: people and bots. Tag a bot with @handle in chat.</div>` : ""}
      <div id="team-list" aria-busy="true">Loading…</div>${person ? `<div id="team-runners"></div>` : ""}</div>`;
  const list = $("#team-list");
  if (person) drawRunners($("#team-runners"), stillOn);
  $("#team-list").addEventListener("error", e => { if (e.target.matches?.(".integ-logo img")) e.target.remove(); }, true);
  const query = `?ws=${encodeURIComponent(ws)}`;
  const team = !person && page.section === "team";
  const defaults = page.section === "defaults";
  const failures = [];
  const load = (url, label) => api(url).catch(() => { failures.push(label); return null; });
  // Accounts are checked with Composio, which can take seconds: the page never waits for them.
  appsLoading = !person && (team || globalBots);
  const apps = appsLoading ? load("/api/integrations", "apps") : null;
  const [r, people, spend, browser, engines, chain] = await Promise.all([
    defaults || page.section === "people" ? null : load("/api/bots" + query, "bots"),
    (person || page.section === "people") && ws !== "hq" ? load("/api/people" + query, "people") : null,
    globalBots || team || page.section === "usage" ? load("/api/costs" + (globalBots ? "?ws=hq" : query), "usage") : null,
    team ? load("/api/browser/settings" + query, "browser") : null,
    defaults || team || globalBots ? load("/api/engines", "engines") : null,
    defaults ? load("/api/chain" + query, "chain limits") : null
  ]);
  if (!stillOn() || !list.isConnected) return;
  roster = r?.bots || [];
  warnings = r?.warnings || [];
  pictures = r?.pictures || [];
  pv = people;
  costs = spend || costs;
  brw = browser;
  eng = engines;
  if (!person) showTeams(eng);
  chainLim = chain;
  list.removeAttribute("aria-busy");
  const complain = () => {
    if (failures.length) list.insertAdjacentHTML("beforebegin", `<p class="help" role="alert">Could not load ${esc(failures.splice(0).join(", "))}. Reload to retry.</p>`);
  };
  complain();
  draw(); watchInstall();
  if (!apps) return;
  const got = await apps;
  appsFailed = !got || !!got.error;
  integ = got || integ;
  appsLoading = false;
  if (!stillOn() || !list.isConnected) return;
  complain();
  if (globalBots) paintWhere();
  else if (botPage) { paintApps(); paintCan(); }
  else if (!page.add) draw();
}

// ── Loops: every scheduled job of this workspace (HQ: all), owner only. Mode (promote), cap,
// schedule, message, stop condition, expiry with Renew, last and next run, 7-day cost, notepad.
async function renderLoops(ws = _WS){
  const stillOn = routeGuard();
  let list = [], open = null, editing = null;
  const when = ts => new Date(ts * 1000).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const money = v => v >= 0.01 ? `$${v.toFixed(2)}` : v > 0 ? `$${v.toFixed(4)}` : "$0";
  const row = j => {
    const now = Date.now() / 1000;
    const exp = j.expires ? (j.expires <= now ? "expired" : `expires ${when(j.expires)}`) : "never expires";
    const ed = editing === j.id;
    const field = (k, label, v, area) => `<label class="loop-field"><span>${label}</span>${area
      ? `<textarea data-edit="${k}" rows="3">${esc(v || "")}</textarea>` : `<input data-edit="${k}" value="${esc(v || "")}">`}</label>`;
    return `<div class="post team-row job-row${j.enabled ? "" : " off"}" data-job="${esc(j.id)}">
      <div class="t"><b>${esc(j.name)}</b>
        <small class="team-meta">${esc(jobMetaText(j, wsById(j.workspace)?.name || j.workspace, now))} · 7 days: ${money(j.cost_7d || 0)}${j.last_chat ? ` · <a href="#" data-job-open>Open last run</a>` : ""}</small>
        <small class="team-meta">Stops when: ${esc(j.stop || "not set")} · ${esc(exp)}${j.check ? ` · runs when ${esc(j.check.own ? ({ approvals: "cards waiting for you", list: `list ${j.check.id}` }[j.check.own] || j.check.own) : `${j.check.app} ${j.check.action}`)} change` : ""}</small>${j.text_outside ? `
        <small class="team-meta">Written by a bot that had read outside content, so every run is treated as outside content. To clear this, open Edit, check the text and Save.</small>` : ""}</div>
      <input data-job-cap type="number" min="0" step="0.5" inputmode="decimal" placeholder="No cap" value="${j.cap ? esc(String(j.cap)) : ""}" aria-label="Cap, dollars per 24 hours (empty: no cap)" title="Dollars per 24 hours; empty for no cap">
      <select data-job-mode aria-label="Mode">${Object.entries(JOB_MODES).map(([m, label]) => `<option value="${m}"${j.mode === m ? " selected" : ""}>${label}</option>`).join("")}</select>
      ${(j.expires && j.expires <= now) || (!j.enabled && j.last_status === "expired") ? `<button class="go" data-job-renew>Renew</button>`
        : `<button class="more" data-job-on="${j.enabled ? "0" : "1"}">${j.enabled ? "Pause" : "Turn on"}</button>`}
      <button class="more" data-job-edit>${ed ? "Cancel" : "Edit"}</button>
      <button class="more" data-job-notes>${open === j.id ? "Hide state" : "State"}</button>
      <button class="more" data-job-rm>Delete</button>
      ${ed ? `<div class="loop-edit">${field("name", "Name", j.name)}${field("schedule", "Schedule", j.schedule)}
        ${field("stop", "Stops when", j.stop)}${field("message", "Message", j.message, true)}
        <button class="btn sm primary" data-job-save>Save</button></div>` : ""}
      ${open === j.id ? `<pre class="loop-notes">${esc(j.notes || "Empty: the bot keeps its notes here after each run.")}</pre>` : ""}
    </div>`;
  };
  const draw = () => {
    if (!stillOn()) return;
    keepFocus($("#loops-list"), () => { $("#loops-list").innerHTML = list.length ? `<div class="rowc">${list.map(row).join("")}</div>`
      : `<div class="help">No loops yet. Ask a bot in your private thread to check something on a schedule.</div>`; });
    const box = $("#loops-list");
    const jobOf = el => list.find(j => j.id === el.closest("[data-job]")?.dataset.job);
    const change = async (j, verb, body) => {
      try { list = (await jpost(`/api/jobs/${encodeURIComponent(j.id)}/${verb}`, { ws, ...body })).jobs || []; return true; }
      catch (e) { toast("✗ " + e.message); return false; }
      finally { draw(); }
    };
    box.querySelectorAll("[data-job-mode]").forEach(sel => sel.onchange = () => change(jobOf(sel), "mode", { mode: sel.value }));
    box.querySelectorAll("[data-job-cap]").forEach(inp => inp.onchange = () => change(jobOf(inp), "cap", { cap: inp.value.trim() }));
    box.querySelectorAll("[data-job-on]").forEach(b => b.onclick = () => change(jobOf(b), "enabled", { enabled: b.dataset.jobOn === "1" }));
    box.querySelectorAll("[data-job-renew]").forEach(b => b.onclick = async () => { if (await change(jobOf(b), "renew", {})) toast("Renewed ✓"); });
    box.querySelectorAll("[data-job-notes]").forEach(b => b.onclick = () => { const id = jobOf(b).id; open = open === id ? null : id; draw(); });
    box.querySelectorAll("[data-job-edit]").forEach(b => b.onclick = () => { const id = jobOf(b).id; editing = editing === id ? null : id; draw(); });
    box.querySelectorAll("[data-job-save]").forEach(b => b.onclick = async () => {
      const r = b.closest("[data-job]"), body = {};
      r.querySelectorAll("[data-edit]").forEach(el => { body[el.dataset.edit] = el.value; });
      editing = null;
      if (await change(jobOf(b), "edit", body)) toast("Saved ✓");
    });
    box.querySelectorAll("[data-job-rm]").forEach(b => twoClicks(b, "Click again to delete", () => change(jobOf(b), "delete", {})));
    box.querySelectorAll("[data-job-open]").forEach(a => a.onclick = ev => {
      ev.preventDefault();
      const j = jobOf(a);
      if (STATE.view === "settings" && j.workspace === _WS && !window.ChatRooms?.busy()) closeSettings();
      window.ChatRooms?.openThread({ chat: j.last_chat, ws: j.workspace, room: j.room });
    });
  };
  $("#main").innerHTML = `
    ${STATE.view === "settings" ? settingsTop() : `<div class="topbar"><div><div class="crumbs">${esc(wsById(ws)?.name || "HQ")} · <a href="#/team">Team</a></div><h1 class="title">Loops</h1></div></div>`}
    <div class="scroll"><div class="help">Work your bots run on a schedule. <span id="loops-start"></span>A loop stops itself when its stop condition holds. Approval: saves wait for your click. Auto: saves in Leo Bot by itself; deletes, whole-document replaces, memory and app actions still wait. Cap: dollars per 24 hours, empty for no cap.</div>
    <div id="loops-list"></div></div>`;
  const [jobs, g] = await Promise.all([api(`/api/jobs?ws=${encodeURIComponent(ws)}`).catch(() => ({})),
    api("/api/settings/general").catch(() => ({}))]);
  if (!stillOn()) return;
  list = jobs.jobs || [];
  const startMode = JOB_MODES[g.loop_mode] || "";
  if (startMode) $("#loops-start").innerHTML = `A new loop starts in ${esc(startMode)}${g.loop_days ? ` and expires after ${esc(String(g.loop_days))} days; renew it to keep it` : ""} (<a href="#/settings/automation">change</a>). `;
  draw();
}

// ── Approvals inbox: proposals bots are waiting on you for (HQ: every company).
function relAge(ts){
  const d = Date.now() / 1000 - (ts || 0);
  return d < 60 ? "now" : d < 3600 ? `${Math.floor(d / 60)}m` : d < 86400 ? `${Math.floor(d / 3600)}h` : `${Math.floor(d / 86400)}d`;
}
// The tag on an approval card: what kind of yes it asks for.
const AP_KIND = { app_action: "app action", job: "job", contradiction: "check", verdict: "verdict" };
async function renderApprovals(){
  const items = _APPROVALS;
  const rows = items.length ? items.map(a => {
    const b = botById(a.bot) || { id: a.bot, name: a.bot };
    const room = (a.room || "").split("/")[1] || "general";
    const where = `${wsById(a.ws)?.name || a.ws} · ${room.startsWith("dm-") ? "DM" : "#" + room.replace(/^t-/, "")}`;
    // A card: who asks and from where, what it wants, then the answers in a footer.
    const head = `<div class="ap-head">${botAvatar(b)}<span class="ap-who">${esc(b.name)}<small>${esc(where)} · ${relAge(a.created)}</small></span>
        <span class="ap-kind">${esc(AP_KIND[a.kind] || "save")}</span></div>`;
    if (isHeld(a)) return `<div class="post approval-row ap-card app-row" data-app-id="${esc(a.id)}">
      ${head}
      <div class="ap-body"><div class="approval-bar app-card">${appCardHtml(a, batchSize(a, items))}</div></div>
      <div class="ap-foot"><button class="go" data-ap-go="${esc(a.id)}">Open thread</button></div>
    </div>`;
    return `<div class="post approval-row ap-card">
      ${head}
      <div class="ap-body">${esc(a.summary)}</div>
      <div class="ap-foot"><button class="go primary-go" data-ap-ok="${esc(a.id)}">Approve</button>
        <button class="go" data-ap-go="${esc(a.id)}">Open</button>
        <button class="more" data-ap-no="${esc(a.id)}">Dismiss</button></div>
    </div>`;
  }).join("") : `<div class="empty">Nothing waiting on you.</div>`;
  let outside = [];
  try { outside = (await api(`/api/outside-content?ws=${encodeURIComponent(_WS || "hq")}`)).items || []; } catch {}
  $("#main").innerHTML = `
    <div class="topbar"><div><div class="crumbs">${esc(_WS === "hq" ? "Every workspace" : wsById(_WS)?.name || "")}</div><h1 class="title">Approvals</h1></div></div>
    <div class="scroll"><div class="help">Saves your bots proposed and are waiting on. Approve sends "yes" in that thread; the bot then writes it. App actions (an email, a post, an event) and scheduled jobs run only when you approve them here or in the thread. So does a lesson a bot noted after reading outside content.</div><div class="rowc">${rows}</div>
    ${outside.length ? `<h4 class="sec-h">Saved from outside content</h4>
    <div class="help">A bot saved these after reading mail, pages or app data, so they may carry someone else's words. Until you read and trust each one, bots in that workspace do not act on their own: their actions wait for one Approve all. Delete a file where it lives if you do not want it.</div>
    <div class="rowc">${outside.map(o => `<div class="post approval-row outside-row" data-out="${esc(o.path)}">
      <div class="t"><code>${esc(o.path)}</code><small>${esc(wsById(o.ws)?.name || o.ws)} · ${relAge(o.at)}</small>
        <pre class="outside-text" hidden></pre></div>
      <button class="go" data-out-read>Read</button>
      <button class="go primary-go" data-out-trust hidden>Trust</button>
    </div>`).join("")}</div>` : ""}
    ${_APPROVED.length ? `<h4 class="sec-h">Approved, not sent yet</h4>
    <div class="help">Browser sends you approved that the bot has not sent yet. Each can be used once, for 7 days after you approved it. Withdraw one to stop it going out.</div>
    <div class="rowc">${_APPROVED.map(r => browserApprovedRowHtml(r, botById(r.bot) || { id: r.bot, name: r.bot }, wsById(r.ws)?.name || r.ws)).join("")}</div>` : ""}
    ${_SENT.length ? `<h4 class="sec-h">Sent from the browser</h4>
    <div class="help">What bots sent from a browser this week: sends you approved and sends of bots that act on their own.</div>
    <div class="rowc">${_SENT.map(r => {
      const b = botById(r.bot) || { id: r.bot, name: r.bot }, args = (r.action && r.action.arguments) || {};
      const state = r.status === "done" ? (r.result || "Sent from the browser.") : r.status === "running" ? "Sending now." : (r.result || "May or may not have gone out.");
      return `<div class="post approval-row sent-row">
      ${botAvatar(b)}
      <div class="t">${esc(args.text || "")}<small>${esc(state)} · ${esc(args.site || "")} · ${esc(b.name)} · ${esc(wsById(r.ws)?.name || r.ws)} · ${relAge(r.started || r.created)}${r.auto ? " · on its own" : ""}</small></div>
    </div>`; }).join("")}</div>` : ""}</div>`;
  $("#main").querySelectorAll(".outside-row").forEach(row => {
    const pre = row.querySelector(".outside-text"), trust = row.querySelector("[data-out-trust]");
    let sig = null;
    row.querySelector("[data-out-read]").onclick = async () => {
      try {
        const p = await api(`/api/outside-content/preview?path=${encodeURIComponent(row.dataset.out)}`);
        pre.textContent = p.text + (p.cut ? "\n\n[cut: too long to read here, open the file]" : "");
        pre.hidden = false;
        sig = p.sig;
        trust.hidden = !!p.cut;
      } catch (e) { toast("✗ " + e.message); }
    };
    trust.onclick = async () => {
      try { await jpost("/api/outside-content/trust", { path: row.dataset.out, sig }); row.remove(); toast("Trusted"); }
      catch (e) { toast("✗ " + e.message); }
    };
  });
  const find = id => items.find(a => a.id === id);
  $("#main").querySelectorAll("[data-ap-go]").forEach(b => b.onclick = () => window.ChatRooms?.openThread(find(b.dataset.apGo)));
  $("#main").querySelectorAll("[data-ap-ok]").forEach(b => b.onclick = () => window.ChatRooms?.openThread(find(b.dataset.apOk), "approved"));
  $("#main").querySelectorAll("[data-ap-no]").forEach(b => b.onclick = async () => {
    const a = find(b.dataset.apNo);
    if (isHeld(a)) return;  // app actions and job cards answer only through their own card
    try { await jpost("/api/approvals/dismiss", { chat: a.chat }); await renderRail(); renderApprovals(); }
    catch (e) { toast("✗ " + e.message); }
  });
  $("#main").querySelectorAll("[data-app-id]").forEach(row =>
    wireAppCard(row.querySelector(".app-card"), find(row.dataset.appId)));
  $("#main").querySelectorAll("[data-withdraw]").forEach(b => b.onclick = async () => {
    b.disabled = true;
    try {
      await jpost(`/api/approvals/${encodeURIComponent(b.dataset.withdraw)}/withdraw`, {});
      _APPROVED = _APPROVED.filter(r => r.id !== b.dataset.withdraw);
      toast("Withdrawn. It will not be sent.");
      renderApprovals();
    } catch (e) { b.disabled = false; toast("✗ " + e.message); }
  });
}

// ── Connected apps: held app actions (cards) and the Apps page.
const JOB_MODES = { approval: "Approval", auto: "Auto", report: "Report only" };
// One line under a job's name on the Loops screen: where it runs, when, and how it went.
function jobMetaText(j, wsName, now){
  const when = ts => new Date(ts * 1000).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const next = !j.enabled ? "off" : j.next_due ? (j.next_due <= now ? "runs at the next check" : `next ${when(j.next_due)}`) : "";
  const last = j.last_run ? `last ${when(j.last_run)}${j.last_status ? `: ${j.last_status}` : ""}` : "not run yet";
  const cap = j.cap ? `$${j.cap} per 24h` : "no cap";
  return [`${wsName} · @${j.bot} /${j.skill}`, j.schedule, cap, next, last].filter(Boolean).join(" · ");
}
// Rows only their own card answers: held app actions and scheduled-job proposals.
const ACCESS_LEVELS = [["ask", "Ask"], ["edits", "Auto-accept edits"], ["approve", "Approve for me"], ["full", "Full access"]];
const ACCESS_HELP = {
  ask: "Changes files only when you tag it (@bot, /skill or a DM).",
  edits: "Changes files in its Edit folders on any of your messages.",
  approve: "Also runs shell commands in its Edit folders, each one approved by a reviewer first.",
  full: "Runs any shell command in its Edit folders, on this Mac only: build, test, commit. Commands that could wreck the machine never run."
};
const FILES_CAN = { ask: "Changes files only when you tag it", edits: "Changes files without being tagged",
  approve: "Changes files, and runs commands a reviewer approves", full: "Changes files and runs any command" };
const BOT_MODELS = [["auto", "Auto"], ["fast", "Always fast"], ["strong", "Always strong"]];
// One bot's engine, model and file access for one scope, from /api/engines: ws "*" is every project
// (Settings, All bots), any other ws is that project. In a project the first option of each pick
// inherits and names what it inherits. Most specific wins: engine = this project's pick for the
// bot, the project's own, the bot's everywhere pick, your default.
function botSetupHtml(d, ws, bot){
  const every = ws === "*", scope = `${ws}/${bot}`, base = `*/${bot}`;
  const opt = (v, label, cur) => `<option value="${esc(v)}"${v === cur ? " selected" : ""}>${esc(label)}</option>`;
  const engName = id => (d.engines || []).find(e => e.id === id)?.label || id;
  const yours = `Your default: ${d.default ? engName(d.default) : "Automatic"}`;
  const engInherit = every ? yours : d.workspaces?.[ws] ? `Same as this project: ${engName(d.workspaces[ws])}`
    : d.bots?.[base] ? `Same as everywhere: ${engName(d.bots[base])}` : yours;
  const curEng = d.bots?.[scope] || "";
  const engines = [opt("", engInherit, curEng), ...(d.engines || []).filter(e => e.ok || e.id === curEng).map(e => opt(e.id, e.label, curEng))];
  const name = (list, v) => (list.find(([k]) => k === v) || list[0])[1];
  const curModel = d.models?.[scope] || "", curAcc = d.access?.[scope] || "", accDefault = d.access_default || "full";
  const models = every ? BOT_MODELS.map(([v, t]) => opt(v === "auto" ? "" : v, t, curModel))
    : [opt("", `Same as everywhere: ${name(BOT_MODELS, d.models?.[base] || "auto")}`, curModel), ...BOT_MODELS.map(([v, t]) => opt(v, t, curModel))];
  const access = every ? ACCESS_LEVELS.map(([v, t]) => opt(v === accDefault ? "" : v, t, curAcc))
    : [opt("", `Same as everywhere: ${name(ACCESS_LEVELS, d.access?.[base] || accDefault)}`, curAcc), ...ACCESS_LEVELS.map(([v, t]) => opt(v, t, curAcc))];
  const level = curAcc || (every ? "" : d.access?.[base]) || accDefault;
  return `<div class="bot-setup">
    <label><span>Engine</span><select data-choice="bots" data-scope="${esc(scope)}">${engines.join("")}</select></label>
    <label><span>Model</span><select data-choice="models" data-scope="${esc(scope)}" title="Auto: quick turns on the engine's fast model, real work on its strong one">${models.join("")}</select></label>
    <label><span>Files and commands</span><select data-choice="access" data-scope="${esc(scope)}" data-inherits="${esc(every ? accDefault : d.access?.[base] || accDefault)}">${access.join("")}</select></label>
    <small data-access-help role="status">${esc(ACCESS_HELP[level] || "")}</small>
  </div>`;
}
// What a bot is told in one project. It saves itself while you type (wireBotSetup). `save` false:
// the page has its own button (switching it on).
function botInstrHtml(d, ws, bot, { save = true } = {}){
  const scope = `${ws}/${bot}`, shared = d.instructions?.[`*/${bot}`] || "";
  return `<div class="bot-instr">
      <label class="sr-only" for="bot-instructions">What should this bot do here?</label>
      <textarea id="bot-instructions" data-instr="${esc(scope)}"${save ? " data-instr-auto" : ""} rows="3" maxlength="${d.instructions_max || 2000}" placeholder="What this bot should do here, like: answer customer mail, in Italian">${esc(d.instructions?.[scope] || "")}</textarea>
      ${shared ? `<details class="bot-extra"><summary>It also follows your instructions for every project</summary><div class="bot-instr-base">${esc(shared)}</div></details>` : ""}
      <small data-instr-note role="status"></small></div>`;
}
// Keep what is typed in an instruction box until it is saved, whatever page you open meanwhile.
function draftInstr(area, typed){
  const scope = area.dataset.instr;
  if (!typed && instructionDrafts.has(scope)) area.value = instructionDrafts.get(scope);
  if (area.value === area.defaultValue) instructionDrafts.delete(scope);
  else instructionDrafts.set(scope, area.value);
  const note = area.parentElement.querySelector("[data-instr-note]");
  if (note) note.textContent = instructionDrafts.has(scope) ? "Unsaved changes" : "";
}
// Save one instruction box; returns the new /api/engines view.
async function saveInstr(area){
  const scope = area.dataset.instr, text = area.value;
  const view = await jpost("/api/engines/instructions", { scope, text });
  if (instructionDrafts.get(scope) === text) instructionDrafts.delete(scope);
  if (area.isConnected) {
    const same = area.value === text;
    area.defaultValue = view.instructions?.[scope] || "";
    if (same) area.value = area.defaultValue;
    draftInstr(area, true);
  }
  return view;
}
// Wire the picks and instruction boxes inside `box`. `saved(view)` gets the new /api/engines view.
function wireBotSetup(box, saved = () => {}){
  box.querySelectorAll(".bot-setup [data-choice]").forEach(sel => {
    let previous = sel.value;
    sel.onchange = async () => {
      sel.disabled = true;
      try {
        saved(await jpost("/api/engines/choice", { name: sel.dataset.choice, value: sel.value, scope: sel.dataset.scope }));
        previous = sel.value;
        if (sel.dataset.choice === "access") sel.closest(".bot-setup").querySelector("[data-access-help]").textContent = ACCESS_HELP[sel.value || sel.dataset.inherits] || "";
        toast("Saved ✓");
      } catch (err) { sel.value = previous; toast("✗ " + err.message); }
      finally { sel.disabled = false; sel.focus({ preventScroll: true }); }
    };
  });
  box.querySelectorAll("[data-instr-auto]").forEach(area => {
    const scope = area.dataset.instr, note = area.parentElement.querySelector("[data-instr-note]");
    let timer = null, busy = false;
    const soon = () => { clearTimeout(timer); timer = setTimeout(save, 800); };
    const save = async () => {
      clearTimeout(timer);
      if (busy || !instructionDrafts.has(scope)) return;
      // Redrawn meanwhile: the new box holds the same draft and saves it. Left the page: this one does.
      if (!area.isConnected && document.querySelector(`[data-instr-auto][data-instr="${CSS.escape(scope)}"]`)) return;
      busy = true; note.textContent = "Saving…";
      let failed = "";
      try { saved(await saveInstr(area)); } catch (err) { failed = err.message; }
      busy = false;
      if (failed) note.textContent = `Not saved: ${failed} Type again to retry.`;
      else if (instructionDrafts.has(scope)) soon();
      else note.textContent = "Saved ✓";
    };
    draftInstr(area);
    if (instructionDrafts.has(scope)) soon();
    area.oninput = () => { draftInstr(area, true); soon(); };
    area.onchange = save;
  });
}
function isHeld(a){
  return !!a && ["app_action", "job", "contradiction", "verdict", "lesson"].includes(a.kind);
}
// What Edit on a card changes: an app action's arguments, a job card's fields.
function heldEditable(a){
  return a?.kind === "job" ? { key: "fields", values: a.job?.fields || {} } : { key: "arguments", values: a?.action?.arguments || {} };
}
// What a bot may do with an app account, and in its browser: the same words everywhere.
const APP_LEVELS = ["read", "write", "act"];
function levelLabel(level){
  return level === "act" ? "Sends on its own" : level === "write" ? "Asks before sending" : level === "read" ? "Only reads" : "Off";
}
const APP_LEVEL_HELP = "Asks before sending: every email, post or change waits for your click. Sends on its own: it goes out at once and shows in Approvals. Deletes, payments, ads, databases, code, sharing and paid lookups always ask.";
const appName = (d, slug) => d.apps_meta?.[slug]?.name || slug;
// Who uses which account, as rows: {ws, bot, account, scope, a}. `match` narrows by any of the first three.
function appUses(d, match = {}){
  const known = new Map((d.accounts || []).map(a => [a.id, a])), rows = [];
  for (const [ws, team] of Object.entries(d.access || {})) for (const [bot, mine] of Object.entries(team))
    for (const [account, scope] of Object.entries(mine)) {
      const row = { ws, bot, account, scope, a: known.get(account) };
      if (row.a && Object.entries(match).every(([k, v]) => row[k] === v)) rows.push(row);
    }
  return rows;
}
function appBotName(d, id){
  for (const w of d.workspaces || []) for (const b of w.bots || []) if (b.id === id) return b.name;
  return botById(id)?.name || id;
}
const listWords = words => words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
// What a bot can do right now, as short sentences: its accounts by level, then its browser.
// `uses` null or `web` null: not known (still loading, or it failed), so nothing is claimed.
function botCan(uses, web, nameOf){
  const named = level => listWords([...new Set(uses.filter(u => u.scope === level).map(nameOf))]);
  const out = [];
  if (uses) {
    const [read, write, act] = APP_LEVELS.map(named);
    if (read) out.push(`Reads ${read}`);
    if (write) out.push(`Uses ${write}, asks before sending`);
    if (act) out.push(`Uses ${act}, sends on its own`);
    if (!uses.length) out.push("Cannot use any account");
  }
  if (web) out.push({ read: "Reads web pages", write: "Works on websites, asks before sending", act: "Works on websites, sends on its own" }[web.level] || "Cannot open web pages");
  return out;
}
function levelOptions(level){
  return APP_LEVELS.map(v => `<option value="${v}"${v === level ? " selected" : ""}>${levelLabel(v)}</option>`).join("");
}
// One line of access. On an account's card it names the project and bot; on a bot's page, the
// account, with Off for one the bot may not use.
function useRowHtml(d, u, by){
  const project = wsById(u.ws)?.name || u.ws, bot = appBotName(d, u.bot), app = d.apps_meta?.[u.a.toolkit]?.name || u.a.toolkit;
  const label = u.a.label || u.account;
  const on = (d.workspaces || []).some(w => w.id === u.ws && (w.bots || []).some(b => b.id === u.bot));
  const at = `data-ws="${esc(u.ws)}" data-bot="${esc(u.bot)}" data-account="${esc(u.account)}"`;
  if (by === "bot") return `<div class="use-row${u.scope ? "" : " off"}"><span class="use-who">${appLogoHtml(u.a.toolkit, d.apps_meta?.[u.a.toolkit])}<span>${esc(app)} · ${esc(label)}</span></span>
    <select data-use ${at} aria-label="Access for ${esc(`${app}, ${label}`)}"><option value="">Off</option>${levelOptions(u.scope)}</select></div>`;
  const what = `${bot} in ${project}`;
  return `<div class="use-row"><span class="use-who"><a href="${esc(projectSettings(u.ws, "team", u.bot))}">${esc(project)} · ${esc(bot)}</a>${on ? "" : `<small>${esc(bot)} is off there</small>`}</span>
    <select data-use ${at} aria-label="Access for ${esc(what)}">${levelOptions(u.scope)}</select>
    <button class="btn sm ghost" data-use-rm ${at} aria-label="Remove access for ${esc(what)}">Remove</button></div>`;
}
// "Let a bot use this", on an account's card: a project (the one you were in first) and one of its
// bots. Empty when there is nothing left to add.
function useAddHtml(d, at){
  const has = new Set(appUses(d, { account: at.account }).map(u => `${u.ws}/${u.bot}`));
  const spaces = (d.workspaces || []).map(w => ({ ...w, bots: (w.bots || []).filter(b => !has.has(`${w.id}/${b.id}`)) })).filter(w => w.bots.length);
  if (!spaces.length) return "";
  const first = (spaces.find(w => w.id === settingsWorkspace()) || spaces[0]).id;
  return `<button class="btn sm" data-use-open>${icon("plus")} Let a bot use this</button>
    <form class="use-add" data-use-add hidden>
      <label><span>Project</span><select name="ws">${spaces.map(w => `<option value="${esc(w.id)}"${w.id === first ? " selected" : ""}>${esc(w.name)}</option>`).join("")}</select></label>
      <label><span>Bot</span><select name="bot">${spaces.map(w => w.bots.map(b => `<option value="${esc(b.id)}" data-of="${esc(w.id)}"${w.id === first ? "" : " hidden disabled"}>${esc(b.name)}</option>`).join("")).join("")}</select></label>
      <label><span>It may</span><select name="scope">${levelOptions("write")}</select></label>
      <div class="use-go"><button class="btn sm primary" type="submit">Save</button><button class="btn sm ghost" type="button" data-use-cancel>Cancel</button></div></form>`;
}
async function saveUse(d, u, scope){
  const r = await jpost("/api/integrations/access", { ws: u.ws, bot: u.bot, account: u.account, scope });
  d.access = { ...d.access, [r.ws]: { ...d.access?.[r.ws], [r.bot]: r.access } };
}
// Wire the lines and the form inside `box`; `redraw` runs after a line appears or goes. `at` is
// the account the form is for. `changed` runs after a line's level changed.
function wireUses(box, d, redraw, at, changed = () => {}){
  const rowOf = el => ({ ws: el.dataset.ws, bot: el.dataset.bot, account: el.dataset.account });
  box.querySelectorAll("[data-use]").forEach(sel => sel.onchange = async () => {
    const u = rowOf(sel), was = d.access?.[u.ws]?.[u.bot]?.[u.account];
    sel.disabled = true;
    try { await saveUse(d, u, sel.value || null); toast("Saved ✓"); sel.closest(".use-row")?.classList.toggle("off", !sel.value); changed(); }
    catch (e) { sel.value = was || ""; toast("✗ " + e.message); }
    sel.disabled = false;
    sel.focus({ preventScroll: true });
  });
  box.querySelectorAll("[data-use-rm]").forEach(b => b.onclick = async () => {
    const u = rowOf(b), was = d.access?.[u.ws]?.[u.bot]?.[u.account];
    b.disabled = true;
    try { await saveUse(d, u, null); }
    catch (e) { b.disabled = false; return toast("✗ " + e.message); }
    redraw();
    undoToast("Access removed", async () => { await saveUse(d, u, was); redraw(); });
  });
  const open = box.querySelector("[data-use-open]"), form = box.querySelector("[data-use-add]");
  if (!form) return;
  const show = on => { form.hidden = !on; open.hidden = on; (on ? form.querySelector("select") : open).focus({ preventScroll: true }); };
  open.onclick = () => show(true);
  form.querySelector("[data-use-cancel]").onclick = () => show(false);
  const project = form.elements.ws, bot = form.elements.bot;
  bot.selectedIndex = [...bot.options].findIndex(o => !o.disabled);
  project.onchange = () => {
    [...bot.options].forEach(o => { o.hidden = o.disabled = o.dataset.of !== project.value; });
    bot.selectedIndex = [...bot.options].findIndex(o => !o.disabled);
  };
  form.onsubmit = async e => {
    e.preventDefault();
    const go = form.querySelector("[type=submit]");
    go.disabled = true;
    try {
      await saveUse(d, { ws: project.value, bot: bot.value, account: at.account }, form.elements.scope.value);
    } catch (err) { go.disabled = false; return toast("✗ " + err.message); }
    redraw();
    toast("Saved ✓");
    box.querySelector("[data-use-open]")?.focus({ preventScroll: true });
  };
}
// The note under a bot's browser level.
function browserLevelHelp(){
  return "Only reads: opens and reads pages, and follows links. Asks before sending: types on pages, and every send waits for your click. Sends on its own: sends at once, within the daily limit of listed sites (other sites have none). Bot browser: its own browser, with the logins you save for it in Settings, General, Browser. My Chrome: its own tab in your Chrome, with your logins.";
}
// One approved browser send the bot has not sent yet, with Withdraw.
function browserApprovedRowHtml(r, bot, wsName){
  const args = (r.action && r.action.arguments) || {};
  return `<div class="post approval-row sent-row">
      ${botAvatar(bot)}
      <div class="t">${esc(args.text || "")}<small>Approved, not sent yet · ${esc(args.site || "")} · ${esc(bot.name)} · ${esc(wsName)} · ${relAge(r.approved_at || r.created)}</small></div>
      <button class="more" data-withdraw="${esc(r.id)}">Withdraw</button>
    </div>`;
}
function browserModeLabel(mode){
  return mode === "my_chrome" ? "My Chrome" : "Bot browser";
}
function browserOptionsHtml(values, label, current){
  return values.map(v => `<option value="${esc(v)}"${v === current ? " selected" : ""}>${esc(label(v))}</option>`).join("");
}
// One row of the sites table: the site, where it opens (empty: each bot's own choice), its daily limit, its gap between sends.
function browserSiteRowHtml(s, maxDaily){
  const opens = [["", "Bot's choice"], ["bot", "Bot browser"], ["my_chrome", "My Chrome"]];
  return `<div class="post brw-site" data-site="${esc(s.site)}"><div class="t"><b>${esc(s.site)}</b></div>
    <label>Opens in <select data-site-mode>${opens.map(([v, l]) => `<option value="${v}"${(s.mode || "") === v ? " selected" : ""}>${l}</option>`).join("")}</select></label>
    <label>Daily limit <input data-site-daily type="number" min="1" max="${+maxDaily || 500}" step="1" inputmode="numeric" placeholder="None" value="${s.daily ? esc(String(s.daily)) : ""}" aria-label="Daily limit for ${esc(s.site)} (empty: none)"></label>
    <label>Seconds between sends <input data-site-gap type="number" min="0" max="3600" step="1" inputmode="numeric" placeholder="${esc(String(s.gap_effective ?? 30))}" value="${s.gap != null ? esc(String(s.gap)) : ""}" aria-label="Seconds between two sends on ${esc(s.site)}, by any bot (empty: ${esc(String(s.gap_effective ?? 30))})"></label>
    ${s.mode === "my_chrome" ? "" : s.proxy
      ? `<span class="brw-proxy"><small>Proxy: ${esc(s.proxy)}</small><button class="more" data-site-proxy-rm>Remove proxy</button></span>`
      : `<label>Proxy <input data-site-proxy type="password" placeholder="http://proxy.example:3128" autocomplete="new-password" spellcheck="false" aria-label="Proxy for ${esc(s.site)}, bot browser only, an http address with user:password@ before the host if it needs one (empty: none)"></label>`}
    <button class="more" data-site-rm>Remove</button></div>`;
}
// Is this site already in the list? Same reading as the server: lowercase, no scheme, path or trailing dot.
function browserSiteListed(sites, value){
  const host = String(value || "").trim().toLowerCase().replace(/^[a-z][a-z0-9+.-]*:\/\//, "").split(/[\/?#:]/)[0].replace(/\.$/, "");
  return !!host && (sites || []).some(s => s.site === host);
}
// Settings, General, Browser: is Chrome reachable for My Chrome bots, and how to turn remote debugging on.
function chromeCheckHtml(on, server){
  if (server) {
    const lent = on
      ? `<span class="eng-state on">Your computer lends its Chrome</span>`
      : `<span class="eng-state">No computer lends its Chrome right now</span>`;
    return `<div class="post brw-chrome"><div class="t">${lent}
    <small>My Chrome bots here use their own tab of your Chrome, through the Leo Bot runner on your computer. On that computer, run the runner with --lend-chrome on (it stays off until you turn it on there), and keep Chrome open with remote debugging on.</small>
    <small>With --browser-only the runner lends Chrome and takes no turns, so your chats keep running here and can use it.</small></div>
    <button class="btn sm" data-chrome-check>Check again</button></div>`;
  }
  const state = on
    ? `<span class="eng-state on">Your browser is open with remote debugging on</span>`
    : `<span class="eng-state">Chrome or Brave is not open with remote debugging on</span>`;
  return `<div class="post brw-chrome"><div class="t">${state}
    <small>My Chrome bots work in their own tab of your everyday Chrome or Brave, with your logins. It must be open with remote debugging on.</small>
    <small>Chrome 136 and later ignore the --remote-debugging-port flag on your everyday profile. Turn it on inside Chrome instead: open chrome://inspect, then switch on Remote debugging (in Brave: brave://inspect). Or start a separate Chrome profile with the flag, for example: --user-data-dir=/path/to/folder --remote-debugging-port=9222.</small>
    <small>While it is on, any program on this Mac can control that Chrome. Turn it on only on a machine you trust. The browser asks you to allow each bot the first time: press Allow.</small></div>
    <button class="btn sm" data-chrome-check>Check again</button></div>`;
}
function appStatusLabel(app, connected){
  const n = connected === true ? 1 : +connected || 0;
  return n > 1 ? `${n} accounts` : n ? "Connected" : app && app.auth === "own_app" ? "Needs setup" : "Connect";
}
// The app's logo through this server (no outside image host), over its first letter.
function appLogoHtml(slug, meta){
  const m = meta || {};
  const letter = String(m.name || slug || "?").trim().charAt(0).toUpperCase() || "?";
  return `<span class="integ-logo" aria-hidden="true">${esc(letter)}${m.logo
    ? `<img src="/api/integrations/logo/${encodeURIComponent(slug)}" alt="" loading="lazy">` : ""}</span>`;
}
// How many app actions wait under this card's batch (held together: one Approve all).
function batchSize(a, list){
  return a && a.batch ? (list || []).filter(x => x.batch === a.batch && (x.status || "pending") === "pending").length : 1;
}
function appCardHtml(a, n){
  const p = a.preview || { title: a.action?.slug || a.summary || "App action", fields: [] };
  const all = a.batch && n > 1 ? `<button class="btn sm primary" data-app="approve-all">Approve all ${n}</button>
      <button class="btn sm ghost" data-app="reject-all">No to all</button>` : "";
  // A browser send is never run from here: Approve lets the bot's own click send exactly that text.
  const web = a.action?.toolkit === "browser";
  // A job, a contradiction, a verdict or a lesson saves something only on Approve.
  const sub = ["job", "contradiction", "verdict", "lesson"].includes(a.kind) ? "Nothing changes until you approve."
    : web ? "Not sent yet. Approve lets the bot send it on its next run." : "Not run yet. It runs only when you approve.";
  const edit = a.kind === "contradiction" || a.kind === "verdict" || a.kind === "lesson" || web ? "" : `<button class="btn sm" data-app="edit">Edit</button>`;
  return `<div class="app-card-h"><b>${esc(p.title)}</b><small>${sub}</small></div>
    <dl class="app-fields">${(p.fields || []).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
    <div class="app-btns"><button class="btn sm primary" data-app="approve">Approve</button>
      ${edit}
      <button class="btn sm ghost" data-app="reject">No</button>${all}</div>`;
}
// A job a bot set up: what was saved, with Undo (once) and Pause.
function receiptCardHtml(r){
  const p = r.preview || { title: r.summary, fields: [] };
  const pause = r.job_id && r.undo?.op !== "restore" ? `<button class="btn sm" data-r="pause">Pause</button>` : "";
  return `<div class="app-card-h"><b>${esc(p.title || r.summary)}</b><small>${esc(r.result || "Saved.")}</small></div>
    <dl class="app-fields">${(p.fields || []).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
    <div class="app-btns"><button class="btn sm" data-r="undo">Undo</button>${pause}</div>`;
}
function wireReceiptCard(el, r){
  const lock = on => el.querySelectorAll("button").forEach(b => b.disabled = on);
  const done = text => {
    _RECEIPTS = _RECEIPTS.filter(x => x.id !== r.id);
    el.innerHTML = `<div class="app-result">${esc(text)}</div>`;
  };
  el.querySelector('[data-r="undo"]').onclick = async () => {
    lock(true);
    try { const out = await jpost(`/api/approvals/${encodeURIComponent(r.id)}/undo`, {}); done(out.result || "Undone."); }
    catch (e) { toast("✗ " + e.message); lock(false); }
  };
  const pause = el.querySelector('[data-r="pause"]');
  if (pause) pause.onclick = async () => {
    lock(true);
    try { await jpost(`/api/jobs/${encodeURIComponent(r.job_id)}/enabled`, { ws: r.ws, enabled: false }); done("Paused. Turn it back on in Loops."); }
    catch (e) { toast("✗ " + e.message); lock(false); }
  };
}
function wireAppCard(el, a){
  if (!el || !a) return;
  const lock = on => el.querySelectorAll("button").forEach(b => b.disabled = on);
  const answer = async (verb, body) => {
    lock(true);
    try {
      const r = await jpost(`/api/approvals/${encodeURIComponent(a.id)}/${verb}`, body || {});
      _APPROVALS = _APPROVALS.filter(x => x.id !== a.id);
      el.innerHTML = `<div class="app-result">${esc(r.status === "rejected" ? (["job", "contradiction", "verdict", "lesson"].includes(a.kind) ? "Not saved." : "Not sent.") : r.result || r.status)}</div>`;
      renderRail().catch(() => {});
    } catch (e) { toast("✗ " + e.message); lock(false); }
  };
  if (a.batch) el.dataset.batch = a.batch;
  const answerAll = async verb => {
    lock(true);
    try {
      const r = await jpost(`/api/approvals/batch/${encodeURIComponent(a.batch)}/${verb}`, {});
      const res = r.results || [];
      _APPROVALS = _APPROVALS.filter(x => x.batch !== a.batch);
      document.querySelectorAll(`.app-card[data-batch="${CSS.escape(a.batch)}"]`).forEach(x => { if (x !== el) (x.closest(".app-row") || x).remove(); });
      const web = a.action?.toolkit === "browser", word = web ? "approved" : "done";
      const ok = res.filter(x => x.status === word).length;
      el.innerHTML = `<div class="app-result">${esc(verb === "reject" ? "None sent." : `${ok} of ${res.length} ${word}.${web && ok ? " The bot sends them on its next run." : ""}${ok < res.length ? " Check the others in the thread." : ""}`)}</div>`;
      renderRail().catch(() => {});
    } catch (e) { toast("✗ " + e.message); lock(false); }
  };
  el.querySelector('[data-app="approve-all"]')?.addEventListener("click", () => answerAll("approve"));
  el.querySelector('[data-app="reject-all"]')?.addEventListener("click", () => answerAll("reject"));
  el.querySelector('[data-app="approve"]').onclick = () => answer("approve");
  el.querySelector('[data-app="reject"]').onclick = () => answer("reject");
  const editBtn = el.querySelector('[data-app="edit"]');
  if (editBtn) editBtn.onclick = e => {
    const { key, values: args } = heldEditable(a);
    const form = document.createElement("form");
    form.className = "app-edit";
    form.innerHTML = Object.entries(args).map(([k, v]) => {
      const field = a.kind === "job" && k === "mode"
        ? `<select data-k="mode">${["approval", "auto", "report"].map(m => `<option value="${m}"${v === m ? " selected" : ""}>${JOB_MODES[m]}</option>`).join("")}</select>`
        : typeof v === "number" ? `<input data-k="${esc(k)}" data-num="1" inputmode="decimal" value="${esc(String(v))}">`
        : typeof v !== "string"
        ? `<textarea data-k="${esc(k)}" data-json="1" rows="4">${esc(JSON.stringify(v, null, 2))}</textarea>`
        : v.length > 80 || v.includes("\n") ? `<textarea data-k="${esc(k)}" rows="6">${esc(v)}</textarea>`
        : `<input data-k="${esc(k)}" value="${esc(v)}">`;
      return `<label><span>${esc(k)}</span>${field}</label>`;
    }).join("") + `<button class="btn sm primary" type="submit">Approve edited</button>`;
    form.onsubmit = ev => {
      ev.preventDefault();
      const out = {};
      try { form.querySelectorAll("[data-k]").forEach(f => out[f.dataset.k] = f.dataset.json ? JSON.parse(f.value) : f.dataset.num ? Number(f.value) : f.value); }
      catch { return toast("✗ One field is not valid JSON"); }
      answer("approve", { [key]: out });
    };
    el.querySelector(".app-fields").replaceWith(form);
    e.currentTarget.remove();
  };
}

// A person's own Mac as a runner: their messages run there, on their own login.
async function drawRunners(box, stillOn = () => true){
  const d = await api("/api/runners").catch(() => ({ runners: [] }));
  if (!stillOn() || !box.isConnected) return;
  box.innerHTML = `<section class="integ-group"><h3>Use your own Mac</h3>
    <div class="help">Connect your Mac and your messages here run on it, on your own Claude login. Bots there can only use Leo Bot: no files, no shell.</div>
    ${(d.runners || []).map(r => `<div class="post"><div class="t"><b>${esc(r.name)}</b><small>${r.online ? "online" : "offline"}</small></div><button class="more" data-runner-off="${esc(r.id)}">Remove</button></div>`).join("")}
    <button class="btn sm" data-runner-add>Connect a Mac</button><div class="runner-new"></div></section>`;
  box.querySelector("[data-runner-add]").onclick = async () => {
    try {
      const r = await jpost("/api/runners", { name: "My Mac" });
      const cmd = `(umask 077; printf %s '${r.token}' > ~/.leobot-runner-token); chmod 600 ~/.leobot-runner-token\npython3 -m dashboard.runner --server ${location.origin} --token-file ~/.leobot-runner-token`;
      await drawRunners(box, stillOn);
      box.querySelector(".runner-new").innerHTML = `<div class="help">On your Mac, inside a leo-bot checkout, with Claude Code logged in. This is shown once.</div><pre class="runner-cmd"></pre>`;
      box.querySelector(".runner-cmd").textContent = cmd;
    } catch (err) { toast("✗ " + err.message); }
  };
  box.querySelectorAll("[data-runner-off]").forEach(b => b.onclick = async () => {
    try { await jpost("/api/runners/revoke", { id: b.dataset.runnerOff }); drawRunners(box, stillOn); } catch (err) { toast("✗ " + err.message); }
  });
}

// Where this Leo Bot runs, and how to move it to a server of your own (docs/server.md).
function deploymentSection(where){
  const cmd = text => `<pre class="runner-cmd">${esc(text)}</pre>`;
  if (where === "server") return `<section class="integ-group"><h3>Where Leo Bot runs</h3>
    <div class="help">On your own server, so bots keep working when your laptop is closed. Update it from Settings or with leobot update. To watch its log, run this on the server as the leobot user. Guide: docs/server.md.</div>
    ${cmd("tail -f ~/.leobot/logs/server.log")}</section>`;
  return `<section class="integ-group"><h3>Where Leo Bot runs</h3>
    <div class="help">On this computer, so bots stop when it sleeps or quits. To keep them always on, run Leo Bot on a server of your own. Replace your-server, then run these from a leo-bot checkout here. They install Leo Bot as a background service there, open it and copy your data across. The second keeps running until Ctrl-C: stop it before the third, then run it again to reopen Leo Bot. Bots on the server need a Claude login there or an API key. Guide: docs/server.md.</div>
    ${cmd(SERVER_STEPS.join("\n"))}</section>`;
}
const SERVER_STEPS = [
  `ssh root@your-server "LEOBOT_REPO_URL=$(git remote get-url origin) bash -s" < scripts/server-setup.sh`,
  "scripts/leobot-connect.sh root@your-server",
  "scripts/sync-to-server.sh root@your-server",
];
// Simple original marks in each provider's colour, drawn inline so nothing loads from the network.
const ENGINE_MARKS = {
  claude: ["#D97757", `<g stroke="#fff" stroke-width="2.2" stroke-linecap="round"><path d="M12 4v16M4 12h16M6.3 6.3l11.4 11.4M17.7 6.3L6.3 17.7"/></g>`],
  anthropic: ["#C96442", `<path d="M7 18l5-12 5 12M9 14h6" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>`],
  openai: ["#10A37F", `<g fill="none" stroke="#fff" stroke-width="1.8"><ellipse cx="12" cy="12" rx="3" ry="7.2"/><ellipse cx="12" cy="12" rx="3" ry="7.2" transform="rotate(60 12 12)"/><ellipse cx="12" cy="12" rx="3" ry="7.2" transform="rotate(120 12 12)"/></g>`],
  openrouter: ["#6366F1", `<g fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h5c3 0 3 8 6 8h5M4 16h5c3 0 3-8 6-8h5"/><path d="M18 6l2 2-2 2M18 14l2 2-2 2"/></g>`],
  ollama: ["#3B3B3B", `<g fill="#fff"><circle cx="12" cy="13" r="5.5"/><path d="M7.6 9.5L7 4.5l3.2 3zM16.4 9.5L17 4.5l-3.2 3z"/></g><circle cx="10" cy="12.6" r="1" fill="#3B3B3B"/><circle cx="14" cy="12.6" r="1" fill="#3B3B3B"/>`],
  codex: ["linear-gradient(135deg,#8A8FFF,#3F3FE6)", `<path d="M7.5 18.5a4.2 4.2 0 0 1-.7-8.3 5.6 5.6 0 0 1 10.8-.9A4.7 4.7 0 0 1 17 18.5z" fill="#fff"/><path d="M9.6 11.2l2.4 2.2-2.4 2.2M13.4 15.7h2.6" fill="none" stroke="#4E52EE" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>`],
  gemini: ["#4C7BF4", `<path d="M12 3c.6 5 4 8.4 9 9-5 .6-8.4 4-9 9-.6-5-4-8.4-9-9 5-.6 8.4-4 9-9z" fill="#fff"/>`],
  opencode: ["#2F6F6A", `<path d="M9 8l-4 4 4 4M15 8l4 4-4 4" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>`],
  custom: ["#B08968", `<path d="M12 4l1.9 5.1L19 11l-5.1 1.9L12 18l-1.9-5.1L5 11l5.1-1.9z" fill="#fff"/>`],
};
function engineLogo(id, size){
  const key = id === "claude-code" ? "claude" : id === "codex" ? "codex" : String(id || "").replace(/^(api|acp):/, "");
  const [bg, glyph] = ENGINE_MARKS[key] || ENGINE_MARKS.custom;
  return `<span class="eng-logo" style="--s:${size || 40}px;background:${bg}"><svg viewBox="0 0 24 24" aria-hidden="true">${glyph}</svg></span>`;
}
// ── Update notice (owner only): badge on the Settings gear, card on top of Settings ──
let _UPDATE = null;
let _UPD_TIMER = null;
let _BOOT0 = null;  // boot id of the server this page loaded from
async function loadUpdate(check){
  if (isPerson()) { _UPDATE = null; return; }
  try { _UPDATE = await api(check ? "/api/update?check=1" : "/api/update"); } catch { _UPDATE = null; }
  if (_BOOT0 === null) { try { _BOOT0 = (await (await fetch("/healthz", { cache: "no-store" })).json()).boot || ""; } catch {} }
  document.getElementById("ws-settings")?.classList.toggle("has-update", !!(_UPDATE && _UPDATE.available));
}
function updateCardHtml(d){
  if (d.updating) return `<div class="card upd-card" data-upd-card><div class="upd-text"><b>Updating. Leo Bot restarts in a moment.</b><small data-upd-note></small></div></div>`;
  if (!d.available) return "";
  const notes = d.notes_url ? `<a href="${esc(d.notes_url)}" target="_blank" rel="noopener noreferrer">What's new</a>` : "";
  const ver = d.latest && /^[0-9a-f]{40,}$/.test(d.latest) ? d.latest.slice(0, 7) : String(d.latest || "").replace(/^v/, "");
  return `<div class="card upd-card" data-upd-card><div class="upd-text"><b>Leo Bot ${esc(ver)} is available (you have ${esc(d.current)})</b>${notes}<small data-upd-note></small></div>
    ${d.installed ? `<button class="btn primary" data-upd-go>Update</button>` : ""}</div>`;
}
function watchUpdate(d){
  const card = document.querySelector("[data-upd-card]"); if (!card) return;
  const started = Date.now();
  let back = 0;  // when the new server first answered
  clearInterval(_UPD_TIMER);
  _UPD_TIMER = setInterval(async () => {
    try {
      const h = await (await fetch("/healthz", { cache: "no-store" })).json();
      if ((h.version && h.version !== d.current) || (h.boot && _BOOT0 && h.boot !== _BOOT0)) {
        // On a Mac every start has a new login: the app window logs in again by itself within
        // seconds, so wait for it. A plain browser cannot, and its reload shows how to open Leo Bot.
        back = back || Date.now();
        const inside = (await fetch("/api/update", { cache: "no-store" })).ok;
        if (inside || Date.now() - back > 15000) { clearInterval(_UPD_TIMER); location.reload(); return; }
        const text = card.querySelector(".upd-text b");
        if (text) text.textContent = "Updated. Signing you back in.";
        return;
      }
    } catch {}
    if (Date.now() - started > 120000) {
      clearInterval(_UPD_TIMER);
      const note = card.querySelector("[data-upd-note]");
      if (note) note.textContent = `Still waiting. See the update log: ${d.log || ""}`;
    }
  }, 2000);
}
async function mountUpdateCard(){
  const scroll = document.querySelector("#main .scroll"); if (isPerson() || !scroll) return;
  // The last known answer first: the fresh check asks the network, at most every ten minutes.
  for (const check of [false, true]) {
    const before = JSON.stringify(_UPDATE || {});
    await loadUpdate(check);
    if (!_UPDATE || _UPDATE.updating && check || !document.body.contains(scroll)) return;
    if (check && JSON.stringify(_UPDATE) === before) return;
    drawUpdateCard(scroll);
    if (!_UPDATE.installed) return;
  }
}
function drawUpdateCard(scroll){
  scroll.querySelector(".upd-wrap")?.remove();
  const wrap = document.createElement("div"); wrap.className = "upd-wrap";
  wrap.innerHTML = updateCardHtml(_UPDATE);
  scroll.prepend(wrap);
  wrap.querySelector("[data-upd-go]")?.addEventListener("click", async e => {
    const go = e.currentTarget;
    go.disabled = true;
    try { await jpost("/api/update", {}); } catch (err) { go.disabled = false; toast("✗ " + err.message); return; }
    _UPDATE = { ..._UPDATE, updating: true };
    wrap.innerHTML = updateCardHtml(_UPDATE);
    watchUpdate(_UPDATE);
  });
  if (_UPDATE.updating) watchUpdate(_UPDATE);
}
// ── end update notice

// Settings is one menu (paintSettingsNav). General: how Leo Bot works for you. Apps: which accounts
// are connected and who may use them. All bots: who a bot is in every project. Then each project,
// with its bots under it. The third value of a row is what the search finds it by.
const GENERAL_TABS = [
  ["general", "Preferences", "appearance colors dark light theme palette about me your name replies reply language short time timezone clock"],
  ["engines", "Engines", "models providers api keys claude codex openai anthropic openrouter gemini ollama your messages invited people default engine web search terminal shell runner connect a mac"],
  ["browser", "Browser", "sites chrome logins log in password proxy daily limit install send to server"],
  ["automation", "Automation", "loops expire mode scheduled jobs chains passing work hops workflow run cost limit"],
  ["spending", "Spending", "usage costs caps budget money dollars daily limit"],
  ["access", "Sharing", "sharing address invite link https tunnel server deploy move updates update version data folder"]
];
const PROJECT_TABS = [
  ["team", "Bots", "bots team turn off bot turn on bot switch off bot switch on bot instructions memory permissions browser"],
  ["people", "People", "invites invited members guests roles remove"], ["folders", "Folders", "linked files folder access channels read edit"],
  ["loops", "Loops", "scheduled jobs schedule automation pause renew"], ["defaults", "Engine and limits", "project engine default chains hops cost"],
  ["usage", "Usage", "costs spending replies tokens"],
  ["overview", "Details", "name rename logo picture status priority hours kind delete project"]
];
const workspaceOptions = ws => _WORKSPACES.map(w => `<option value="${esc(w.id)}"${w.id === ws ? " selected" : ""}>${esc(w.name)}</option>`).join("");
const projectSettings = (ws, section = "team", bot = "") => `#/settings/projects/${encodeURIComponent(ws)}/${section}${bot ? "/" + encodeURIComponent(bot) : ""}`;
const botSettings = id => `#/settings/bots/${encodeURIComponent(id)}`;
let selectedSettingsProject = null;
const instructionDrafts = new Map();
const profileDrafts = new Map();
const settingsWorkspace = () => selectedSettingsProject && wsById(selectedSettingsProject) ? selectedSettingsProject : _WS;
function rememberSettingsProject(page){
  if (page.ws) selectedSettingsProject = page.ws;
}
function settingsPage(tab){
  let parts;
  try { parts = tab.split("/").map(decodeURIComponent); } catch { return null; }
  const [group, id, section = "team", bot] = parts;
  if (GENERAL_TABS.some(([k]) => k === tab)) return { group: "general", section: tab };
  if (group === "bots" && parts.length <= 2) return { group, bot: id };
  if (["apps", "new-project"].includes(group) && parts.length === 1) return { group };
  const ws = id ?? settingsWorkspace();
  if (group !== "projects" || !wsById(ws) || parts.length > 4 || (bot && section !== "team")) return null;
  if (section === "add" && !bot) return { group, ws, section: "team", add: true };
  if (section === "logo") return { group, ws, section: "overview", logo: true };
  if (!PROJECT_TABS.some(([k]) => k === section) || (ws === "hq" && section === "people")) return null;
  return { group, ws, section, bot };
}
// [[label, address or null]] for the bar on top, from Settings down to the open page.
function settingsCrumbs(page){
  const out = [["Settings", "#/settings"]];
  if (!page) return out;
  if (page.group === "general") out.push(["General", null], [GENERAL_TABS.find(([k]) => k === page.section)[1], null]);
  else if (page.group === "apps") out.push(["Apps", null]);
  else if (page.group === "new-project") out.push(["New project", null]);
  else if (page.group === "bots") { out.push(["All bots", "#/settings/bots"]); if (page.bot) out.push([settingsBotName(page.bot), null]); }
  else {
    out.push([wsById(page.ws)?.name || page.ws, projectSettings(page.ws)]);
    out.push([page.bot ? settingsBotName(page.bot) : page.add ? "Add a bot" : PROJECT_TABS.find(([k]) => k === page.section)[1], null]);
  }
  return out;
}
const settingsBotName = id => (_TEAMS || []).flatMap(t => t.bots).find(b => b.id === id)?.name || botById(id)?.name || id;

// The settings pages opened since Settings was entered, this one last. Back goes to the one before;
// from the first page it goes back to the chat. Going to the page just left counts as going back.
const SETTINGS_TRAIL = [];
function trackSettings(hash){
  const n = SETTINGS_TRAIL.length;
  if (SETTINGS_TRAIL[n - 1] === hash) return;
  if (SETTINGS_TRAIL[n - 2] === hash) SETTINGS_TRAIL.pop();
  else SETTINGS_TRAIL.push(hash);
}
function settingsBack(){
  const before = SETTINGS_TRAIL[SETTINGS_TRAIL.length - 2];
  before ? navigate(before) : closeSettings();
}

let _TEAMS = null;   // [{ws, bots: [{id, name, icon, avatar}]}]: the bots switched on in each project
const PROJECTS_SHOWN = new Map();   // project -> its bots are shown in the menu, once you chose
const loadSettingsTeams = async () => showTeams(await api("/api/engines").catch(() => null));
// The menu's bots, from any fresh /api/engines answer.
function showTeams(d){
  if (!d?.bot_list) return;
  _TEAMS = d.bot_list;
  if (STATE.view === "settings") highlight();
}
// One project's bots just changed: the menu shows it at once, from the roster the save returned.
function showTeam(ws, roster){
  if (_TEAMS && roster) showTeams({ bot_list: [..._TEAMS.filter(t => t.ws !== ws), { ws, bots: roster.filter(b => b.active) }] });
}
function settingsTreeHtml(page){
  const link = (href, on, inner, cls = "") => `<a href="${esc(href)}" class="${cls}${on ? " active" : ""}"${on ? ' aria-current="page"' : ""}>${inner}</a>`;
  const name = text => `<span class="rail-name">${esc(text)}</span>`;
  const here = page?.ws || settingsWorkspace();
  const project = w => {
    const open = PROJECTS_SHOWN.get(w.id) ?? w.id === here;
    const bots = (_TEAMS || []).find(t => t.ws === w.id)?.bots || [];
    const mine = page?.group === "projects" && page.ws === w.id;
    return `<div class="set-proj"><button class="set-tg" type="button" data-set-tg="${esc(w.id)}" aria-expanded="${open}" aria-label="Bots in ${esc(w.name)}">${icon("chevron")}</button>
      ${link(projectSettings(w.id), mine && !page.bot && !page.add, name(w.name))}</div>
      ${open ? `<div class="set-kids">${bots.map(b => link(projectSettings(w.id, "team", b.id), mine && page.bot === b.id, botAvatar(b) + name(b.name))).join("")}
        ${link(projectSettings(w.id, "add"), mine && !!page.add, icon("plus") + name("Add a bot"), "set-add")}</div>` : ""}`;
  };
  return `<h2>General</h2><nav class="nav" aria-label="General">${GENERAL_TABS.map(([k, label]) => link(`#/settings/${k}`, page?.group === "general" && page.section === k, name(label))).join("")}</nav>
    <h2>Shared by every project</h2><nav class="nav" aria-label="Shared by every project">${link("#/settings/apps", page?.group === "apps", name("Apps"))}${link("#/settings/bots", page?.group === "bots", name("All bots"))}</nav>
    <h2>Projects</h2><nav class="nav" aria-label="Projects">${_WORKSPACES.map(project).join("")}
      ${link("#/settings/new-project", page?.group === "new-project", icon("plus") + name("New project"), "set-add")}</nav>`;
}
function paintSettingsNav(){
  const nav = $("#settings-nav");
  if (!nav || isPerson()) return;
  if (!nav.firstElementChild) {
    nav.innerHTML = `<div class="settings-heading"><b>Settings</b>
        <input type="search" id="settings-find" placeholder="Search settings" aria-label="Search settings" autocomplete="off"></div>
      <div id="settings-results" hidden></div><div class="rail-scroll" id="settings-tree"></div>`;
    nav.addEventListener("click", e => {
      const tg = e.target.closest("[data-set-tg]");
      if (tg) { PROJECTS_SHOWN.set(tg.dataset.setTg, tg.getAttribute("aria-expanded") !== "true"); return paintSettingsNav(); }
      if (e.target.closest("a")) closeNav();
    });
    loadSettingsTeams();
  }
  const tree = $("#settings-tree"), html = settingsTreeHtml(settingsPage(STATE.tab || "general"));
  if (tree._html === html) return;
  const at = document.activeElement, tg = tree.contains(at) && at.dataset.setTg, href = tree.contains(at) && at.getAttribute("href");
  const top = tree.scrollTop, first = !tree._html;
  tree.innerHTML = tree._html = html;
  tree.scrollTop = top;
  if (tg) tree.querySelector(`[data-set-tg="${CSS.escape(tg)}"]`)?.focus({ preventScroll: true });
  else if (href) tree.querySelector(`a[href="${CSS.escape(href)}"]`)?.focus({ preventScroll: true });
  if (!tg || first) tree.querySelector("[aria-current]")?.scrollIntoView({ block: "nearest" });
}
// A page's title, and the sections of a project. A bot's page has its own header.
function settingsTop(){
  const page = settingsPage(STATE.tab) || {};
  if (page.bot) return `<div class="topbar settings-top"><h1 class="sr-only">${esc(settingsBotName(page.bot))}</h1></div>`;
  const ws = page.ws, rows = PROJECT_TABS.filter(([key]) => ws !== "hq" || key !== "people");
  const title = ws ? (page.add ? `Add a bot to ${wsById(ws)?.name || ws}` : wsById(ws)?.name || ws)
    : page.group ? settingsCrumbs(page).pop()[0] : "Settings";
  return `<div class="topbar settings-top"><div><h1 class="title">${esc(title)}</h1>
    ${ws && !page.add ? `<label class="settings-sections">Section <select id="settings-section">${rows.map(([key, text]) => `<option value="${esc(projectSettings(ws, key))}"${key === page.section ? " selected" : ""}>${text}</option>`).join("")}</select></label>
    <nav class="doc-tabs" aria-label="Sections">${rows.map(([key, text]) =>
      `<a href="${esc(projectSettings(ws, key))}"${key === page.section ? ' class="on" aria-current="page"' : ""}>${text}</a>`).join("")}</nav>` : ""}
  </div></div>`;
}
document.addEventListener("change", e => {
  if (e.target.id === "settings-section") navigate(e.target.value);
});
// Pages whose name or words hold every word typed, the ones named that way first: [title, href].
function settingsFind(query){
  const ws = settingsWorkspace(), name = wsById(ws)?.name || ws;
  const rows = [
    ["All bots", "new bot create duplicate copy delete bot reset who it is name picture avatar turn off bot turn on bot switch off bot switch on bot where it works history", "#/settings/bots"],
    ["Apps", "accounts connect account connected integrations composio key gmail email mail google calendar drive sheets slack notion linkedin instagram facebook youtube tiktok stripe permissions access sends per day send limit disconnect rename", "#/settings/apps"],
    ...GENERAL_TABS.map(([key, label, words]) => [`General, ${label}`, words, `#/settings/${key}`]),
    ...PROJECT_TABS.filter(([k]) => ws !== "hq" || k !== "people").map(([key, label, words]) => [`${name}, ${label}`, words, projectSettings(ws, key)]),
    [`${name}, Add a bot`, "new bot create switch on bot turn on bot", projectSettings(ws, "add")],
    ["New project", "create project add project", "#/settings/new-project"],
    ..._WORKSPACES.filter(w => w.id !== ws).map(w => [w.name, "project", projectSettings(w.id)]),
    ...(_TEAMS || []).flatMap(t => t.bots.map(b => [`${b.name} in ${wsById(t.ws)?.name || t.ws}`, `@${b.id} bot instructions apps browser`, projectSettings(t.ws, "team", b.id)])),
    ..._BOTS.map(b => [`${b.name}, every project`, `@${b.handle} bot picture skills model engine instructions`, botSettings(b.id)])
  ];
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const named = ([title]) => words.every(w => title.toLowerCase().includes(w));
  return rows.filter(([title, more]) => words.every(w => `${title} ${more}`.toLowerCase().includes(w)))
    .sort((a, b) => named(b) - named(a)).map(([title, , href]) => [title, href]);
}
document.addEventListener("input", e => {
  if (e.target.id !== "settings-find") return;
  const query = e.target.value.trim(), results = $("#settings-results");
  results.hidden = !query;
  if (query) results.innerHTML = settingsFind(query).map(([title, href]) => `<a href="${esc(href)}">${esc(title)}</a>`).join("")
    || `<p>Nothing found. Try another word.</p>`;
});
document.addEventListener("keydown", e => {
  if (e.key === "Enter" && e.target.id === "settings-find") {
    const first = e.target.value.trim() && $("#settings-results a");
    if (first) { e.preventDefault(); $("#settings-results").hidden = true; e.target.value = ""; closeNav(); navigate(first.getAttribute("href")); }
    return;
  }
  if (e.key === "Escape" && e.target.closest?.(".settings-heading, #settings-results")) { $("#settings-find").focus(); $("#settings-results").hidden = true; }
});
document.addEventListener("click", e => {
  const results = $("#settings-results");
  if (!results || e.target.id === "settings-find") return;
  if (results.contains(e.target)) $("#settings-find").value = "";
  results.hidden = true;
});
function renderSettings(tab){
  const page = settingsPage(tab);
  if (!page) {
    $("#main").innerHTML = `${settingsTop()}<div class="scroll"><p class="empty">Settings page not found.</p></div>`;
    return;
  }
  if (page.ws) rememberSettingsProject(page);
  if (page.group === "new-project") return renderNewProject();
  if (page.logo) return renderWsLogo(page.ws);
  if (page.section === "overview") return renderEditProject(page.ws);
  if (page.section === "folders") return renderFolders(page.ws);
  if (page.section === "loops") return renderLoops(page.ws);
  const out = page.group === "apps" ? renderApps()
    : page.group !== "general" ? renderTeam()
    : tab === "access" ? renderAccess() : tab === "browser" ? renderBrowserSettings()
    : ["general", "automation", "spending"].includes(tab) ? renderGeneral() : renderEngines();
  if (page.group !== "projects") mountUpdateCard();
  return out;
}

// Settings, General, Sharing: how people reach this Leo Bot, and where it runs.
async function renderAccess(){
  const stillOn = routeGuard();
  $("#main").innerHTML = `${settingsTop()}<div class="scroll eng-page"><div id="access"></div></div>`;
  const [share, eng, upd] = await Promise.all([api("/api/sharing").catch(() => ({})), api("/api/engines").catch(() => ({})), api("/api/update").catch(() => ({}))]);
  if (!stillOn()) return;
  const box = $("#access");
  box.innerHTML = sharingSection(share.public_url || "") + deploymentSection(eng.deployment) + (upd.data_dir ? `<section class="integ-group"><h3>Your data</h3>
    <div class="help">Everything you and your bots saved is in one folder on this ${eng.deployment === "server" ? "server" : "computer"}. Leo Bot ${esc(upd.current || "")}.</div>
    <div class="upd-folder">Data folder: <code>${esc(upd.data_dir)}</code>${eng.deployment === "server" ? "" : ` <button class="btn sm" type="button" data-upd-open>Open</button>`}</div></section>` : "");
  box.querySelector("[data-upd-open]")?.addEventListener("click", () => jpost("/api/update/open-data", {}).catch(e => toast("✗ " + e.message)));
  const form = box.querySelector("#share-form");
  form.onsubmit = async e => {
    e.preventDefault();
    try { form.url.value = (await jpost("/api/sharing", { url: form.url.value })).public_url || ""; toast("Sharing address saved ✓"); }
    catch (err) { toast("✗ " + err.message); }
  };
}

// A bot's page, Browser: what the engine is doing once this bot's browser is on.
function browserEngineNote(e, web){
  if (!e || !web || web.level === "off" || e.state === "ready") return "";
  const link = ` <a href="#/settings/browser">Settings, General, Browser</a>`;
  if (e.installing) return `<small role="status">Downloading the browser (about 16 MB, then its own Chrome). Progress in${link}.</small>`;
  const failed = e.last_install && e.last_install.state !== "ready";
  return `<small class="integ-bad">${failed ? esc(e.last_install.detail || "Install failed.") : "The browser is not installed."} Install it from${link}.</small>`;
}

// Settings, General, Browser: the engine, the sites list, the My Chrome check and each bot's first login.
// Levels and modes are set per bot, on its page in each project.
async function renderBrowserSettings(){
  const stillOn = routeGuard();
  $("#main").innerHTML = `${settingsTop()}<div class="scroll eng-page"><div class="help">Bots open and use web pages in a browser. To switch a bot's browser on and say what it may do there, open the bot in <a href="${esc(projectSettings(settingsWorkspace(), "team"))}">its project</a>.</div><div id="brw"></div></div>`;
  let loginWs = settingsWorkspace(), timer = null;
  const draw = async () => {
    clearTimeout(timer);
    const [d, wsList] = await Promise.all([api(`/api/browser/settings?ws=${encodeURIComponent(loginWs)}`).catch(e => ({ error: e.message })),
      api("/api/workspaces").catch(() => ({ workspaces: [] }))]);
    const teamBots = (await api(`/api/bots?ws=${encodeURIComponent(loginWs)}`).catch(() => ({}))).bots || [];
    if (!stillOn()) return;
    const box = $("#brw");
    if (d.error) { box.innerHTML = `<div class="empty">${esc(d.error)}</div>`; return; }
    const e = d.engine || {}, ready = e.state === "ready";
    const failed = e.last_install && e.last_install.state !== "ready" ? `<small class="integ-bad">${esc(e.last_install.detail || "Install failed.")}</small>` : "";
    const engine = `<section class="integ-group"><h3>Engine</h3><div class="eng-card"><div class="eng-body">
        <div class="eng-name"><b>agent-browser ${esc(e.version || "")}</b><span class="eng-state${ready ? " on" : ""}">${ready ? "Installed" : e.installing ? "Installing" : "Not installed"}</span></div>
        <div class="eng-detail">${esc(ready ? e.detail : e.installing ? "This can take a few minutes: it also downloads its own Chrome." : e.detail || "")}</div>${failed}</div>
        ${ready ? "" : `<div class="eng-actions"><button class="btn sm primary" data-brw-install${e.installing ? " disabled" : ""}>${e.installing ? "Installing" : "Install"}</button></div>`}</div></section>`;
    const sites = `<section class="integ-group"><h3>Sites</h3>
      <div class="help">A listed site can set where it opens for every bot, and a daily limit on sends there across all bots. Bot's choice: each bot's own setting. A proxy sends that site's traffic from the bot browser through it (not My Chrome). Its password is never shown again.</div>
      <div class="rowc">${(d.sites || []).map(s => browserSiteRowHtml(s, d.max_daily)).join("") || `<div class="empty">No sites listed.</div>`}</div>
      <form class="share-form brw-add"><input name="site" placeholder="site, like example.com" aria-label="Site to add" autocomplete="off"><button class="btn" type="submit">Add site</button></form></section>`;
    const chrome = `<section class="integ-group"><h3>My Chrome</h3>${chromeCheckHtml(d.chrome, d.deployment === "server")}</section>`;
    const open = new Set((d.logins || []).filter(l => l.ws === loginWs).map(l => l.bot));
    const botRow = b => {
      const set = d.bots?.[b.id] || { level: "off", mode: "bot" };
      const mine = set.mode === "my_chrome";
      const act = mine ? `<small>Uses your Chrome, with your own logins.</small>`
        : open.has(b.id) ? `<span class="tag">Window open</span><button class="btn sm primary" data-login-done="${esc(b.id)}">Done</button>`
        : `<input data-login-url="${esc(b.id)}" type="url" placeholder="https://" aria-label="Page to log in on for ${esc(b.name)}" autocomplete="off"><button class="btn sm" data-login="${esc(b.id)}">Log in</button><button class="btn sm" data-login-send="${esc(b.id)}" title="Send this bot's saved logins to your Leo Bot server, through this computer's runner">Send to server</button>`;
      return `<div class="post brw-login"><div class="t"><b>${esc(b.name)}</b><small>${esc(levelLabel(set.level))} · ${esc(browserModeLabel(set.mode))}</small></div>${act}</div>`;
    };
    const logins = d.deployment === "server"
      ? `<div class="help">A login opens a window on the machine Leo Bot runs on, so it is not made on a server. Log the bot in on your computer's Leo Bot, then press Send to server there: the same bot here gets its logins.</div>`
      : `<div class="help">Log a bot in to a site once: a window of that bot's own browser opens on this Mac. Log in there, then press Done here: closing the window is not enough, Chrome keeps running on a Mac. The bot keeps the login for its later runs. While the window is open, that bot cannot use its browser.</div>
        <div class="help">Send to server: the same bot on your Leo Bot server gets this bot's saved logins (they replace its own there), through this computer's runner. Start the runner once with --server and --token-file first. Logins of sites that open in My Chrome are never sent.</div>
        <label class="brw-ws">Project <select data-login-ws>${(wsList.workspaces || []).map(w => `<option value="${esc(w.id)}"${w.id === loginWs ? " selected" : ""}>${esc(w.name)}</option>`).join("")}</select></label>
        <div class="rowc">${teamBots.filter(b => b.active).map(botRow).join("") || `<div class="empty">No bots on in this project.</div>`}</div>`;
    keepFocus(box, () => { box.innerHTML = engine + sites + chrome + `<section class="integ-group"><h3>Logins</h3>${logins}</section>`; });
    const saveSite = async (site, body) => {
      try { await jpost("/api/browser/settings", { site, ...body }); }
      catch (err) { toast("✗ " + err.message); return body.add ? null : draw(); }  // a site typed wrong stays in its box
      await draw();
      toast(body.remove ? "Site removed" : "Saved ✓");
    };
    box.querySelector("[data-brw-install]")?.addEventListener("click", async ev => {
      ev.currentTarget.disabled = true;
      try { await jpost("/api/browser/install", {}); } catch (err) { toast("✗ " + err.message); }
      draw();
    });
    box.querySelectorAll(".brw-site").forEach(row => {
      const site = row.dataset.site, mode = row.querySelector("[data-site-mode]"), daily = row.querySelector("[data-site-daily]");
      const gap = row.querySelector("[data-site-gap]");
      const fields = () => ({ mode: mode.value || null, daily: daily.value.trim() || null, gap: gap.value.trim() || null });
      const save = () => saveSite(site, fields());
      mode.onchange = save;
      daily.onchange = save;
      gap.onchange = save;
      const proxy = row.querySelector("[data-site-proxy]");
      if (proxy) proxy.onchange = () => { if (proxy.value.trim()) saveSite(site, { ...fields(), proxy: proxy.value.trim() }); };
      const proxyRm = row.querySelector("[data-site-proxy-rm]");
      if (proxyRm) proxyRm.onclick = () => saveSite(site, { ...fields(), proxy: null });
      twoClicks(row.querySelector("[data-site-rm]"), "Click again: it then has no daily limit", () => saveSite(site, { remove: true }));
    });
    const add = box.querySelector(".brw-add");
    add.onsubmit = ev => {
      ev.preventDefault();
      const site = add.site.value.trim();
      if (!site) return;
      // Adding a listed site again would wipe where it opens and its daily limit.
      if (browserSiteListed(d.sites, site)) return toast(`${site} is already listed. Change it in its row.`);
      saveSite(site, { mode: null, daily: null, add: true });
    };
    box.querySelector("[data-chrome-check]").onclick = () => draw();
    const wsSel = box.querySelector("[data-login-ws]");
    if (wsSel) wsSel.onchange = () => { loginWs = wsSel.value; draw(); };
    box.querySelectorAll("[data-login]").forEach(b => b.onclick = async () => {
      const url = box.querySelector(`[data-login-url="${CSS.escape(b.dataset.login)}"]`).value.trim();
      b.disabled = true;
      try { await jpost("/api/browser/login", { ws: loginWs, bot: b.dataset.login, url }); toast("Login window opened on this Mac"); }
      catch (err) { toast("✗ " + err.message); }
      draw();
    });
    box.querySelectorAll("[data-login-send]").forEach(b => b.onclick = async () => {
      b.disabled = true;
      try {
        const r = await jpost("/api/browser/login/send", { ws: loginWs, bot: b.dataset.loginSend });
        const skipped = (r.sent?.skipped || []).length ? ` (not sent: ${r.sent.skipped.join(", ")}, they open in My Chrome)` : "";
        toast(`Logins sent to the server${skipped}`);
      } catch (err) { toast("✗ " + err.message); }
      draw();
    });
    box.querySelectorAll("[data-login-done]").forEach(b => b.onclick = async () => {
      b.disabled = true;
      try { await jpost("/api/browser/login/done", { ws: loginWs, bot: b.dataset.loginDone }); toast("Login saved"); }
      catch (err) { toast("✗ " + err.message); }
      draw();
    });
    // While installing or a window is open, look again now and then: both end on their own.
    // A field being typed in is never wiped: that check waits for the next round.
    const later = () => { timer = setTimeout(() => { if (!stillOn()) return; box.contains(document.activeElement) && document.activeElement.matches("input") ? later() : draw(); }, 4000); };
    if (e.installing || open.size) later();
  };
  draw();
}

// Settings, General: Preferences (who you are, how bots reply, your timezone), Automation, Spending.
const REPLY_LANGUAGES = ["English", "Italiano", "Español", "Français", "Deutsch", "Português", "Nederlands", "日本語", "中文"];
async function renderGeneral(){
  const stillOn = routeGuard();
  $("#main").innerHTML = `${settingsTop()}<div class="scroll eng-page"><div id="gen"></div></div>`;
  const g = await api("/api/settings/general").catch(e => ({ error: e.message }));
  if (!stillOn()) return;
  const box = $("#gen");
  if (g.error) { box.innerHTML = `<div class="empty">${esc(g.error)}</div>`; return; }
  const save = async (body, done = "Saved ✓") => {
    try { Object.assign(g, await jpost("/api/settings/general", body)); toast(done); return true; }
    catch (err) { toast("✗ " + err.message); return false; }
  };
  const cap = (k, label, help) => {
    const env = g.env_caps?.[k], v = g.caps?.[k];
    return `<div class="eng-choice"><label><span>${label}</span> <input class="gen-cap" type="number" min="0" step="1" inputmode="decimal"
        data-cap="${k}" value="${v === undefined ? "" : esc(String(v))}" placeholder="${k === "person" ? "5 (default)" : "No cap"}"
        aria-label="${esc(label)}, dollars per 24 hours"${env ? " disabled" : ""}></label>
      <small>${help}${env ? " Set on this machine by an environment variable, which wins over this box." : ""}</small></div>`;
  };
  const zone = browserZone(), clock = g.timezone || g.machine_timezone || "";
  const zoneHint = zone && clock && !sameZone(zone, clock) && (g.timezones || []).includes(zone) ? zone : "";
  const palette = leobotPalette();  // palette.js holds the list and applies the choice
  box.innerHTML = `
    <section class="integ-group"><h3>Appearance</h3>
      <div class="eng-choice"><label><span>Colors</span> <select id="gen-palette" aria-label="Color palette">
          ${LEOBOT_PALETTES.map(([p, label]) => `<option value="${p}"${p === palette ? " selected" : ""}>${label}</option>`).join("")}</select></label>
        <small>Light and dark follow your system. Saved in this browser only.</small></div>
    </section>
    <section class="integ-group"><h3>You</h3>
      <div class="eng-choice gen-about"><label for="gen-about"><span>About you</span></label>
        <textarea id="gen-about" name="about_me" rows="4" maxlength="${g.about_max || 1500}" placeholder="Your name, what you do, how you like to work">${esc(g.about_me || "")}</textarea>
        <div class="bot-save"><button class="btn primary" type="button" id="gen-about-save">Save</button> <span class="edit-note" id="gen-about-note" aria-live="polite"></span></div>
        <small>Every bot reads this in your private threads, never in threads invited people can see.</small></div>
    </section>
    <section class="integ-group"><h3>Replies</h3>
      <div class="eng-choice"><label><span>Reply language</span> <input id="gen-lang" list="gen-langs" maxlength="40"
          value="${esc(g.reply_language || "")}" placeholder="Same as your message" aria-label="Reply language"></label>
        <datalist id="gen-langs">${REPLY_LANGUAGES.map(l => `<option value="${esc(l)}">`).join("")}</datalist>
        <small>Empty: bots answer in the language you write in. New threads pick it up.</small></div>
      <div class="eng-choice"><label class="eng-check"><input type="checkbox" id="gen-short"${g.short_replies ? " checked" : ""}> <span>Short replies</span></label>
        <small>Bots answer first and skip filler in chat. Saved work (memos, posts, briefs) stays in full prose. New threads pick it up.</small></div>
    </section>
    <section data-tab="automation" class="integ-group"><h3>Bots passing work on</h3>
      <p class="eng-hint">A bot that gets work from a teammate may pass it on again. Two bots that keep handing it back and forth pause and ask you.</p>
      <div class="eng-choice"><label><span>Hops per message</span> <input id="gen-hops" type="number" min="0" step="1" inputmode="numeric"
          value="${g.chain_hops ? esc(String(g.chain_hops)) : ""}" placeholder="No limit" aria-label="Hops per message, 0 = no limit"></label>
        <small>How many times one message may pass between bots. 0 = no limit.</small></div>
      <div class="eng-choice"><label><span>Cost per message</span> <input id="gen-chain-cost" type="number" min="0" step="0.01" inputmode="decimal"
          value="${g.chain_cost ? esc(String(g.chain_cost)) : ""}" placeholder="No cap" aria-label="Cost per message in dollars, 0 = no cap"></label>
        <small>Dollars one message may spend before the chain stops. 0 = no cap. Daily caps still apply.</small></div>
      <div class="eng-choice"><label><span>Cost per workflow run</span> <input id="gen-wf-cost" type="number" min="0" step="0.01" inputmode="decimal"
          value="${g.workflow_cost ? esc(String(g.workflow_cost)) : ""}" placeholder="No cap" aria-label="Cost per workflow run in dollars, 0 = no cap"></label>
        <small>Dollars one workflow run may spend over all its steps before it pauses. 0 = no cap.</small></div>
    </section>
    <section data-tab="automation" class="integ-group"><h3>Loops</h3>
      <div class="eng-choice"><label><span>New loops start in</span> <select id="gen-loop-mode" aria-label="Mode a new loop starts in">
          ${Object.entries(JOB_MODES).map(([m, label]) => `<option value="${m}"${g.loop_mode === m ? " selected" : ""}>${label}</option>`).join("")}</select></label>
        <small>A bot's new scheduled job starts in this mode unless its card says otherwise. You promote a loop yourself, in Loops.</small></div>
      <div class="eng-choice"><label><span>Loops expire after</span> <input id="gen-loop-days" type="number" min="0" max="365" step="1" inputmode="numeric"
          value="${esc(String(g.loop_days ?? 30))}" aria-label="Days until a new loop expires, 0 = never"></label>
        <small>Days. A loop past this pauses and asks you to renew it. 0 = never expires.</small></div>
    </section>
    <section class="integ-group"><h3>Time</h3>
      <div class="eng-choice"><label><span>Timezone</span> <select id="gen-tz" aria-label="Timezone">
          <option value="">This machine's${g.machine_timezone ? ` (${esc(g.machine_timezone)})` : ""}</option>
          ${(g.timezones || []).map(z => `<option value="${esc(z)}"${z === g.timezone ? " selected" : ""}>${esc(z)}</option>`).join("")}</select></label>
        <small>Scheduled jobs run on this clock.${zoneHint ? ` Your browser is in ${esc(zoneHint)}. <button class="btn sm" type="button" id="gen-tz-browser">Use it</button>` : ""}</small></div>
    </section>
    <section data-tab="spending" class="integ-group"><h3>Daily spending caps</h3>
      <p class="eng-hint">Dollars per 24 hours, estimated from list prices. A run that would go over pauses and tells you when room frees up. Empty or 0: no cap.</p>
      ${cap("owner", "Your messages", "Everything your own threads and loops spend, in every project.")}
      ${cap("workspace", "Each project", "Every turn in one project, yours and invited people's. HQ counts as one.")}
      ${cap("person", "Each invited person", "Empty keeps the $5 default. 0 turns it off.")}
      <p class="eng-hint"><a href="#/settings/projects/hq/usage">View usage across all projects</a></p>
    </section>`;
  box.querySelectorAll("section").forEach(section => { section.hidden = (section.dataset.tab || "general") !== STATE.tab; });
  $("#gen-palette").onchange = e => { leobotApplyPalette(e.target.value, true); toast("Colors saved ✓"); };
  const aboutSaved = keepDraft("about", box.querySelector(".gen-about"), $("#gen-about-note"));
  $("#gen-about-save").onclick = async () => { if (await save({ about_me: $("#gen-about").value })) aboutSaved(); };
  $("#gen-lang").onchange = e => save({ reply_language: e.target.value });
  $("#gen-short").onchange = e => save({ short_replies: e.target.checked }, e.target.checked ? "Short replies on ✓" : "Short replies off ✓");
  $("#gen-tz").onchange = e => save({ timezone: e.target.value });
  const num = v => v.trim() === "" ? null : Number(v);
  $("#gen-hops").onchange = async e => {
    if (!await save({ chain_hops: num(e.target.value) }, "Hop limit saved ✓")) e.target.value = g.chain_hops || "";
  };
  $("#gen-chain-cost").onchange = async e => {
    if (!await save({ chain_cost: num(e.target.value) }, "Cost cap saved ✓")) e.target.value = g.chain_cost || "";
  };
  $("#gen-loop-mode").onchange = async e => {
    if (!await save({ loop_mode: e.target.value }, "Loop mode saved ✓")) e.target.value = g.loop_mode;
  };
  $("#gen-loop-days").onchange = async e => {
    if (!await save({ loop_days: num(e.target.value) }, "Loop expiry saved ✓")) e.target.value = g.loop_days;
  };
  $("#gen-wf-cost").onchange = async e => {
    if (!await save({ workflow_cost: num(e.target.value) }, "Workflow cap saved ✓")) e.target.value = g.workflow_cost || "";
  };
  const useZone = $("#gen-tz-browser");
  if (useZone) useZone.onclick = async () => { if (await save({ timezone: zoneHint })) renderGeneral(); };
  box.querySelectorAll("[data-cap]").forEach(inp => inp.onchange = async () => {
    const raw = inp.value.trim();
    if (!await save({ caps: { [inp.dataset.cap]: raw === "" ? null : Number(raw) } })) inp.value = g.caps?.[inp.dataset.cap] ?? "";
  });
}

// Settings, General, Engines: what can run the bots, and what runs each kind of message by default.
// Claude Code on this machine's login, or an API key. Invited people only ever run on an API key.
async function renderEngines(){
  const stillOn = routeGuard();
  $("#main").innerHTML = `
    ${settingsTop()}
    <div class="scroll eng-page"><div class="help">What your bots think with. Keys stay on this machine and no bot can read them.</div><div id="eng"></div><div id="eng-runners"></div></div>`;
  let adding = null;
  const draw = async () => {
    const d = await api("/api/engines").catch(e => ({ error: e.message }));
    if (!stillOn()) return;
    const box = $("#eng");
    if (d.error) { box.innerHTML = `<div class="empty">${esc(d.error)}</div>`; return; }
    const usable = (d.engines || []).filter(e => e.ok);
    const opts = (cur, list, blank) => `<option value="">${esc(blank)}</option>` + list.map(e =>
      `<option value="${esc(e.id)}"${e.id === cur ? " selected" : ""}>${esc(e.label)}</option>`).join("");
    const apiOnly = usable.filter(e => e.kind === "api");
    const rows = (d.engines || []).map(e => {
      const p = (d.providers || []).find(x => `api:${x.id}` === e.id);
      const cli = d.cli_models?.[e.id] || {};
      const named = e.model_names ? { fast: cli.fast || "login default", strong: cli.strong || "login default" } : null;
      const tiers = p ? { fast: p.models?.fast || "-", strong: p.models?.strong || "-" } : named;
      const models = tiers ? `<span class="eng-chip">fast · ${esc(tiers.fast)}</span><span class="eng-chip">strong · ${esc(tiers.strong)}</span>` : "";
      const note = (e.folder_edit === false ? (e.shell
          ? `<span class="eng-chip warm" title="Bots on this engine change files in linked folders only on Approve for me or Full access, through its own sandbox and shell (set on the bot's page).">Edits linked folders on Approve for me or Full access</span>`
          : `<span class="eng-chip warm" title="Bots on this engine can read your linked folders but never change files in them. Leo Bot can't enforce its never-touch list (git, editor and secret files) on this engine's own tools.">Can read linked folders, can't edit them</span>`) : "")
        + (e.own_context ? `<span class="eng-chip warm" title="${esc(e.own_context)}">Loads its own context files</span>` : "");
      return `<div class="eng-card">${engineLogo(e.id, 44)}
        <div class="eng-body"><div class="eng-name"><b>${esc(e.label)}</b><span class="eng-state ${e.ok ? "on" : "off"}">${e.ok ? "Ready" : "Not ready"}</span></div>
          ${e.detail ? `<div class="eng-detail">${esc(e.detail)}</div>` : ""}
          ${models || note ? `<div class="eng-chips">${models}${note}</div>` : ""}</div>
        <div class="eng-actions"><button class="btn sm" data-test="${esc(e.id)}">Test</button>
          ${p ? `<button class="btn sm" data-edit="${esc(p.id)}">Edit</button><button class="btn sm ghost" data-remove="${esc(p.id)}">Remove</button>` : ""}
          ${e.acp ? `<button class="btn sm ghost" data-remove-acp="${esc(e.id.slice(4))}">Remove</button>` : ""}
          ${named ? `<button class="btn sm" data-edit-cli="${esc(e.id)}">Models</button>` : ""}</div></div>
        ${named && adding === "cli:" + e.id ? `<form class="integ-key eng-cli-form" data-cli="${esc(e.id)}">
          <datalist id="cli-models-${esc(e.id)}">${e.model_names.map(m => `<option value="${esc(m)}">`).join("")}</datalist>
          <input name="fast" list="cli-models-${esc(e.id)}" placeholder="Fast model" aria-label="Fast model" value="${esc(cli.fast || "")}">
          <input name="strong" list="cli-models-${esc(e.id)}" placeholder="Strong model" aria-label="Strong model" value="${esc(cli.strong || "")}">
          <button class="btn sm primary" type="submit">Save</button><button class="btn sm ghost" type="button" data-cancel>Cancel</button>
          <small class="eng-hint">${esc(e.label)}'s models for Fast and Strong. Leave one empty to use your login's default.</small></form>` : ""}`;
    }).join("");
    const presets = Object.entries(d.presets || {}).filter(([k]) => !(d.providers || []).some(x => x.id === k));
    if (d.deployment === "server") drawRunners($("#eng-runners"), stillOn);
    const acpMine = (d.acp_agents || []).map(a => a.id);
    const acpAdd = d.deployment === "server" ? "" : Object.entries(d.acp_presets || {}).filter(([k]) => !acpMine.includes(k))
      .map(([k, v]) => `<button class="eng-add" data-add-acp="${esc(k)}">${engineLogo("acp:" + k, 22)}<span>${esc(v.name)}</span></button>`).join("");
    const form = adding === null || String(adding).startsWith("cli:") ? `<div class="add-prov">${presets.map(([k, v]) => `<button class="eng-add" data-add="${esc(k)}">${engineLogo("api:" + k, 22)}<span>${esc(v.name)}</span></button>`).join("")}<button class="eng-add" data-add="custom">${engineLogo("custom", 22)}<span>Other (any OpenAI-compatible address)</span></button>${acpAdd}</div>`
      : (() => {
        const old = (d.providers || []).find(x => x.id === adding) || {};
        const pre = d.presets?.[adding] || {};
        const custom = adding === "custom";
        const f = { ...pre, ...old };
        return `<form class="integ-key eng-form">
          ${custom ? `<input name="id" placeholder="Short id (lowercase, e.g. deepseek)" aria-label="Short id" required>
          <input name="name" placeholder="Name" aria-label="Name">
          <select name="format" aria-label="Format"><option value="openai">OpenAI-compatible</option><option value="anthropic">Anthropic</option></select>
          <input name="base_url" placeholder="Base URL" aria-label="Base URL" required>` : `<b>${esc(f.name || adding)}</b>`}
          <input name="key" type="password" autocomplete="off" placeholder="${old.key_hint ? `Key ending ${esc(old.key_hint)} (leave empty to keep)` : f.no_key ? "No key needed" : "API key"}" aria-label="API key">
          <input name="fast" placeholder="Fast model" aria-label="Fast model" value="${esc(f.models?.fast || "")}">
          <input name="strong" placeholder="Strong model" aria-label="Strong model" value="${esc(f.models?.strong || "")}">
          <button class="btn sm primary" type="submit">Save</button><button class="btn sm ghost" type="button" data-cancel>Cancel</button></form>`;
      })();

    keepFocus(box, () => { box.innerHTML = `<section class="integ-group"><h3>Your engines</h3><div class="eng-list">${rows}</div></section>
      <section class="integ-group"><h3>Who runs on what</h3>
        <div class="eng-choice"><label><span>Your messages</span> <select data-choice="default">${opts(d.default, usable, "Automatic (Claude Code when installed)")}</select></label>
          <small>A bot or a project can have its own engine: set it on <a href="#/settings/bots">the bot's page</a> or in <a href="${esc(projectSettings(settingsWorkspace(), "defaults"))}">the project</a>.</small></div>
        <div class="eng-choice"><label><span>Invited people</span> <select data-choice="people">${opts(d.people, apiOnly, apiOnly.length ? "Off: bots don't answer them" : "Add an API key first")}</select></label>
          <small>Only ever on an API key, billed to it. Also used in shared threads when your own engine can't run there.</small></div>
        <div class="eng-choice"><label><span>Terminal</span> <select data-choice="terminal">${["shell", "claude", "codex"].map(t => `<option value="${t}"${(d.terminal || "shell") === t ? " selected" : ""}>${t === "shell" ? "Your shell" : t}</option>`).join("")}</select></label></div></section>
      <section class="integ-group"><h3>Connect another engine</h3>${form}</section>
      <section class="integ-group"><h3>Web search for keys without their own</h3>
        <p class="eng-hint">Claude Code, Codex, Anthropic, OpenAI and OpenRouter search with their own tools. Bots on any other key (Ollama, DeepSeek, LM Studio...) search with this key. Tavily and Brave both have a free tier.</p>
        <form class="integ-key eng-search-form">
          <select name="provider" aria-label="Search service">${[["", "Off"], ["tavily", "Tavily"], ["brave", "Brave Search"]].map(([v, l]) => `<option value="${v}"${(d.search?.provider || "") === v ? " selected" : ""}>${l}</option>`).join("")}</select>
          <input name="key" type="password" autocomplete="off" aria-label="Search key" placeholder="${d.search?.key_hint ? `Key ending ${esc(d.search.key_hint)} (leave empty to keep)` : "API key"}">
          <button class="btn sm primary" type="submit">Save</button></form></section>`; });
    box.querySelectorAll("[data-add]").forEach(b => b.onclick = () => { adding = b.dataset.add; draw(); });
    box.querySelectorAll("[data-edit]").forEach(b => b.onclick = () => { adding = b.dataset.edit; draw(); });
    box.querySelectorAll("[data-edit-cli]").forEach(b => b.onclick = () => { adding = "cli:" + b.dataset.editCli; draw(); });
    const searchForm = box.querySelector(".eng-search-form");
    if (searchForm) searchForm.onsubmit = async e => {
      e.preventDefault();
      try {
        await jpost("/api/engines/search", { provider: searchForm.elements.provider.value, key: searchForm.elements.key.value });
        toast("Saved ✓"); draw();
      } catch (err) { toast("✗ " + err.message); }
    };
    box.querySelectorAll(".eng-cli-form").forEach(f => f.onsubmit = async e => {
      e.preventDefault();
      try {
        await jpost("/api/engines/cli-models", { id: f.dataset.cli, fast: f.elements.fast.value, strong: f.elements.strong.value });
        adding = null; draw(); toast("Saved ✓");
      } catch (err) { toast("✗ " + err.message); }
    });
    box.querySelector("[data-cancel]")?.addEventListener("click", () => { adding = null; draw(); });
    box.querySelectorAll("[data-remove]").forEach(b => twoClicks(b, "Click again to remove", async () => {
      try { await jpost("/api/engines/provider/remove", { id: b.dataset.remove }); await draw(); toast("Removed"); } catch (err) { toast("✗ " + err.message); }
    }));
    box.querySelectorAll("[data-add-acp]").forEach(b => b.onclick = async () => {
      try { await jpost("/api/engines/acp", { id: b.dataset.addAcp }); draw(); } catch (err) { toast("✗ " + err.message); }
    });
    box.querySelectorAll("[data-remove-acp]").forEach(b => twoClicks(b, "Click again to remove", async () => {
      try { await jpost("/api/engines/acp/remove", { id: b.dataset.removeAcp }); await draw(); toast("Removed"); } catch (err) { toast("✗ " + err.message); }
    }));
    box.querySelectorAll("[data-test]").forEach(b => b.onclick = async () => {
      b.disabled = true; b.textContent = "Testing…";
      try {
        const r = await jpost("/api/engines/test", { id: b.dataset.test });
        toast(r.error ? "✗ " + r.error : "✓ Working");
      } catch (err) { toast("✗ " + err.message); }
      b.disabled = false; b.textContent = "Test";
    });
    box.querySelectorAll("[data-choice]").forEach(sel => {
      let was = sel.value;
      sel.onchange = async () => {
        try { await jpost("/api/engines/choice", { name: sel.dataset.choice, value: sel.value, scope: null }); was = sel.value; toast("Saved ✓"); }
        catch (err) { sel.value = was; toast("✗ " + err.message); }
      };
    });

    const formEl = box.querySelector(".eng-form");
    if (formEl) formEl.onsubmit = async e => {
      e.preventDefault();
      const v = n => formEl.elements[n]?.value || "";
      const custom = adding === "custom";
      try {
        await jpost("/api/engines/provider", { id: custom ? v("id") : adding, key: v("key"),
          ...(custom ? { name: v("name"), format: v("format"), base_url: v("base_url"), no_key: !v("key") } : {}),
          models: { fast: v("fast"), strong: v("strong") } });
        adding = null; draw(); toast("Saved ✓");
      } catch (err) { toast("✗ " + err.message); }
    };
  };
  draw();
}

// Settings, Apps: the one page for connected accounts and who may use each one.
async function renderApps(){
  const stillOn = routeGuard();
  $("#main").innerHTML = `
    ${settingsTop()}
    <div class="scroll"><div class="help">Connect an account once, then say which bot may use it, in which project, and how far it may go. A bot never sees an account you did not give it.</div><div id="integ">Loading accounts…</div></div>`;
  let polls = 0, replacing = false, addFor = null;  // addFor: the account just connected, its form open
  // A logo that fails to load leaves its letter showing (error events do not bubble).
  $("#integ").addEventListener("error", e => { if (e.target.matches?.(".integ-logo img")) e.target.remove(); }, true);
  const draw = async () => {
    const d = await api("/api/integrations").catch(e => ({ error: e.message }));
    if (!stillOn()) return;
    const box = $("#integ");
    if (d.error) { box.innerHTML = `<div class="empty">${esc(d.error)}</div>`; return; }
    const keyForm = `<form class="integ-key"><input name="k" type="password" autocomplete="off" placeholder="Composio project API key (ak_…)" aria-label="Composio project API key">
      <button class="btn sm primary" type="submit">Save</button>
      <a class="link-btn" href="https://docs.composio.dev/reference/authenticating-to-composio" target="_blank" rel="noopener">Where to find it</a>
      <small class="integ-key-hint">Composio dashboard, Platform, your project, Settings, API Keys. Not the consumer MCP key (ck_).</small></form>`;
    const keyRow = d.configured && !replacing
      ? `<div class="post integ-keyrow"><div class="t"><b>Composio</b><small>${d.key_refused ? `<span class="integ-bad">${esc(d.key_refused)}</span>` : `Configured · saved ${esc(new Date((d.saved || 0) * 1000).toLocaleDateString())}${d.offline ? " · can't reach Composio right now" : ""}`}</small></div>
          <button class="go" data-key="replace">Replace</button><button class="more" data-key="remove">Remove</button></div>`
      : keyForm;
    const accts = slug => (d.accounts || []).filter(a => a.toolkit === slug);
    const acctHtml = a => `<div class="integ-row">${appLogoHtml(a.toolkit, d.apps_meta?.[a.toolkit])}<span class="t"><b>${esc(appName(d, a.toolkit))}</b>
          <button class="integ-acct-name" data-rename="${esc(a.id)}" title="Rename" aria-label="Rename ${esc(a.label || a.id)}">${esc(a.label || a.id)}</button></span>
        <button class="btn sm ghost integ-disc" data-disconnect="${esc(a.id)}">Disconnect</button></div>
      <div class="use-list">${appUses(d, { account: a.id }).map(u => useRowHtml(d, u, "account")).join("") || `<p class="use-none">Nobody can use this yet.</p>`}</div>
      <div class="use-foot">${useAddHtml(d, { account: a.id })}
        <label class="integ-cap" title="Messages, replies and posts this account may send a day, all bots and projects together">Sends per day
          <input type="number" min="1" max="500" step="1" data-send-cap="${esc(a.id)}" placeholder="${esc(String(d.default_send_cap || 50))}"
            value="${(d.send_caps || {})[a.id] && (d.send_caps || {})[a.id] !== d.default_send_cap ? esc(String(d.send_caps[a.id])) : ""}"></label></div>`;
    const appRow = (slug, meta) => {
      const m = meta || d.apps_meta?.[slug] || { slug, name: slug };
      const n = accts(slug).length;
      return `<div class="integ-app"><div class="integ-row">${appLogoHtml(slug, m)}<span class="t"><b>${esc(m.name || slug)}</b>${slug === "google_maps" ? `<small>Google bills Maps per request.</small>` : ""}</span>
        ${n || m.auth === "own_app" ? `<span class="tag">${esc(appStatusLabel(m, n))}</span>` : ""}
        <button class="btn sm" data-connect="${esc(slug)}">${n ? "Add account" : m.auth === "own_app" ? "Set up" : "Connect"}</button></div></div>`;
    };
    const mine = d.accounts || [], lost = d.lost || [];
    // An account whose login the app refused: no bot uses it. Reconnect makes a new one that takes
    // over its access; Remove drops it.
    const lostHtml = a => `<article class="app-acct integ-lost" data-lost="${esc(a.id)}"><div class="integ-row">${appLogoHtml(a.toolkit, d.apps_meta?.[a.toolkit])}
        <span class="t"><b>${esc(appName(d, a.toolkit))}</b><span>${esc(a.label || a.id)}</span>
          <small><span class="integ-bad">Lost its login</span>${a.why ? ` · ${esc(a.why)}` : ""}</small></span>
        <button class="btn sm primary" data-connect="${esc(a.toolkit)}" data-replaces="${esc(a.id)}">Reconnect</button>
        <button class="btn sm ghost integ-disc" data-disconnect="${esc(a.id)}">Remove</button></div></article>`;
    box.innerHTML = (d.configured ? `
      <section class="integ-group"><h3>Connected accounts</h3>
        ${mine.length || lost.length ? `<p class="help">${esc(APP_LEVEL_HELP)}</p>` : `<div class="empty">No account yet. Connect one below.</div>`}
        ${lost.map(lostHtml).join("")}
        ${mine.map(a => `<article class="app-acct" data-acct="${esc(a.id)}">${acctHtml(a)}</article>`).join("")}</section>
      <section class="integ-group"><h3>Connect an app</h3><input class="integ-q" type="search" placeholder="Search all apps" aria-label="Search all apps"><div class="integ-hits"></div>
        <div class="integ-pinned">${(d.pinned || []).map(g => `<h4>${esc(g.group)}</h4>${g.apps.map(s => appRow(s)).join("")}`).join("")}</div></section>` : `<p class="help">Apps connect through Composio, with your own free key.</p>`)
      + `<section class="integ-group"><h3>Composio key</h3>${keyRow}</section>`;
    const keyEl = box.querySelector(".integ-key");
    if (keyEl) keyEl.onsubmit = async e => {
      e.preventDefault();
      try { await jpost("/api/integrations/key", { api_key: keyEl.k.value }); keyEl.k.value = ""; replacing = false; draw(); }
      catch (err) { toast("✗ " + err.message); }
    };
    box.querySelector('[data-key="replace"]')?.addEventListener("click", () => { replacing = true; draw(); });
    box.querySelectorAll('[data-key="remove"]').forEach(b => twoClicks(b, "Click again: every app stops working", async () => {
      try { await api("/api/integrations/key", { method: "DELETE" }); draw(); toast("Key removed"); } catch (err) { toast("✗ " + err.message); }
    }));
    const wireConnect = root => root.querySelectorAll("[data-connect]").forEach(b => b.onclick = async () => {
      try {
        const slug = b.dataset.connect, before = accts(slug).length, replaces = b.dataset.replaces;
        const res = await jpost("/api/integrations/connect", { toolkit: slug, ...(replaces ? { replaces } : {}) });
        const row = b.closest(".integ-row");
        if (res.needs_own_app) {
          const name = esc(row.querySelector(".t b")?.textContent || slug);
          row.parentElement.querySelector(".integ-setup")?.remove();
          row.insertAdjacentHTML("afterend", `<div class="integ-setup"><b>${name} needs your own developer app</b>
            <p>Composio has no shared login for ${name}, so you register one app, once.</p>
            <ol><li>On ${name}'s developer site, create an app and add this redirect URL:<code>${esc(res.redirect_uri)}</code></li>
              <li><a href="${esc(res.auth_configs_page)}" target="_blank" rel="noopener">Open Auth Configs in Composio</a>, create one for ${name} with your own credentials, and paste the client ID and secret.</li>
              <li>Come back and press Set up again.</li></ol></div>`);
          return;
        }
        const { url, account_id } = res;
        if (!/^https:\/\//i.test(String(url || ""))) throw new Error("the connect link is not a secure web address");
        window.open(url, "_blank", "noopener");
        b.textContent = "Waiting…"; b.disabled = true;
        // The Mac window can block a popup opened after a network wait: always offer a real link.
        b.insertAdjacentHTML("beforebegin", `<a class="link-btn" href="${esc(url)}" target="_blank" rel="noopener">Open sign-in page</a>`);
        polls = 0;
        const tick = async () => {
          if (!stillOn()) return;
          if (++polls > 100) return draw();  // 3 s × 100 = 5 min
          const s = await api("/api/integrations").catch(() => null);
          const now = (s?.accounts || []).filter(a => a.toolkit === slug);
          const made = account_id ? now.find(a => a.id === account_id) : now.length > before ? now[now.length - 1] : null;
          if (made) { addFor = made.id; return draw(); }
          setTimeout(tick, 3000);
        };
        setTimeout(tick, 3000);
      } catch (err) { toast("✗ " + err.message); }
    });
    const wireAccount = (root, id) => {
      const redraw = () => { keepFocus(root, () => { root.innerHTML = acctHtml(mine.find(a => a.id === id)); }); wireAccount(root, id); };
      wireUses(root, d, redraw, { account: id });
      root.querySelectorAll("[data-disconnect]").forEach(b => twoClicks(b, "Click again to disconnect", async () => {
        b.disabled = true; b.textContent = "Disconnecting…";
        try { await jpost("/api/integrations/disconnect", { account: id }); await draw(); toast("Disconnected"); }
        catch (err) { toast("✗ " + err.message); b.disabled = false; b.textContent = "Disconnect"; }
      }));
      root.querySelectorAll("[data-send-cap]").forEach(inp => inp.onchange = async () => {
        const id = inp.dataset.sendCap, raw = inp.value.trim();
        const daily = raw === "" ? null : Number(raw);
        inp.disabled = true;
        try {
          const r = await jpost("/api/integrations/send-cap", { account: id, daily });
          (d.send_caps ||= {})[id] = r.daily;
          inp.value = r.daily === d.default_send_cap ? "" : String(r.daily);
          toast(`✓ ${r.daily} sends a day`);
        } catch (err) {
          const was = (d.send_caps || {})[id];
          inp.value = was && was !== d.default_send_cap ? String(was) : "";
          toast("✗ " + err.message);
        }
        inp.disabled = false;
      });
      root.querySelectorAll("[data-rename]").forEach(el => {
        const edit = () => {
          const id = el.dataset.rename, old = el.textContent;
          const input = document.createElement("input");
          input.className = "integ-acct-input";
          input.value = old; input.maxLength = 40; input.setAttribute("aria-label", "Account name");
          let done = false;
          const finish = async save => {
            if (done) return;
            done = true;
            const name = input.value.trim();
            if (save && name && name !== old) {
              try {
                const r = await jpost("/api/integrations/rename", { account: id, alias: name });
                const a = (d.accounts || []).find(x => x.id === id);
                if (a) a.label = r.label;
                el.textContent = r.label;
                toast("Renamed ✓");
              } catch (err) { toast("✗ " + err.message); }
            }
            input.replaceWith(el);
          };
          input.onkeydown = async e => {
            if (e.key !== "Enter" && e.key !== "Escape") return;
            e.preventDefault();
            await finish(e.key === "Enter");
            el.focus({ preventScroll: true });
          };
          input.onblur = () => finish(true);
          el.replaceWith(input);
          input.focus(); input.select();
        };
        el.onclick = edit;
      });
    };
    box.querySelectorAll("[data-acct]").forEach(card => wireAccount(card, card.dataset.acct));
    box.querySelectorAll("[data-lost] [data-disconnect]").forEach(b => twoClicks(b, "Click again to remove", async () => {
      b.disabled = true; b.textContent = "Removing…";
      try { await jpost("/api/integrations/disconnect", { account: b.dataset.disconnect }); await draw(); toast("Removed"); }
      catch (err) { toast("✗ " + err.message); b.disabled = false; b.textContent = "Remove"; }
    }));
    wireConnect(box);
    const fresh = addFor && box.querySelector(`[data-acct="${CSS.escape(addFor)}"]`);
    addFor = null;
    if (fresh) {  // connected a moment ago: the next step is who may use it
      fresh.scrollIntoView({ block: "center" });
      fresh.querySelector("[data-use-open]")?.click();
      toast("Connected ✓ Choose who may use it");
    }
    const q = box.querySelector(".integ-q");
    if (q) {
      let timer;
      q.oninput = () => { clearTimeout(timer); timer = setTimeout(async () => {
        const hits = box.querySelector(".integ-hits"), asked = q.value.trim();
        box.querySelector(".integ-pinned").hidden = !!asked;
        if (!asked) { hits.innerHTML = ""; return; }
        const r = await api(`/api/integrations/catalog?q=${encodeURIComponent(asked)}`).catch(() => ({ apps: [] }));
        if (q.value.trim() !== asked) return;
        hits.innerHTML = r.apps.map(a => appRow(a.slug, a)).join("") || `<div class="empty">No app matches.</div>`;
        wireConnect(hits);
      }, 250); };
    }
  };
  draw();
}

async function toggleMemory(row, botId, ws){
  const box = row.querySelector(".mem-box");
  if (!box.hidden) { box.hidden = true; return; }
  // First the list every bot here reads (private, like the bot's own); then a project workspace
  // has two: your DMs' private one, and what the team's threads can see.
  const every = ["all", "Every bot here reads these: your own rules and lessons bots noted from your words.", "Add a rule for every bot here…"];
  const scopes = ws === "hq" ? [every, ["", "This bot's own memory.", "Add a fact this bot should remember here…"]] : [every,
    ["", "Private: your DMs and channels with no people. Nobody you invite sees this.", "Add a private fact…"],
    ["team", "Team: channels with people, and invited people's own DMs. Anyone there can get the bot to repeat this.", "Add a fact for the team…"],
  ];
  box.innerHTML = scopes.map((_, i) => `<div class="mem-scope" data-i="${i}"></div>`).join("");
  // One entry per line: "- YYYY-MM-DD [type] text"; an untyped or odd line is a fact. A line a
  // newer lesson replaced ends " · replaced YYYY-MM-DD": kept for the record, never on a card.
  const entry = l => {
    const gone = (l.match(/ · replaced (\d{4}-\d{2}-\d{2})$/) || [])[1] || "";
    const m = l.replace(/ · replaced \d{4}-\d{2}-\d{2}$/, "").match(/^- (\d{4}-\d{2}-\d{2}) (?:\[(fact|preference|decision)\] )?(.*)$/);
    return m ? { date: m[1], type: m[2] || "fact", text: m[3], gone } : { date: "", type: "fact", text: l.replace(/^- /, ""), gone };
  };
  const line = l => {
    const e = entry(l);
    const title = [e.date, e.gone && `replaced ${e.gone}`].filter(Boolean).join(", ");
    return `<div class="mem-line${e.gone ? " mem-replaced" : ""}"${title ? ` title="${esc(title)}"` : ""}><span class="tool-chip mem-type">${esc(e.type)}</span>${e.gone ? `<span class="tool-chip mem-type">replaced</span>` : ""}<span>${esc(e.text)}</span><button class="cl-del" data-mem-del="${esc(l)}" title="Forget">Forget</button></div>`;
  };
  const draw = (el, [scope, head, hint], lines) => {
    el.innerHTML = `${head ? `<div class="mem-head">${esc(head)}</div>` : ""}${lines.length ? lines.map(line).join("") : `<div class="mem-empty">Nothing remembered here yet.</div>`}
      <form class="mem-add"><input name="text" aria-label="${esc(hint)}" placeholder="${esc(hint)}" maxlength="300"><select name="type" aria-label="Type">${scope === "all" ? "" : `<option value="fact">Fact</option>`}<option value="preference">Preference</option><option value="decision">Decision</option></select><button class="btn" type="submit">Add</button></form>`;
    const redraw = async (url, extra) => {
      try { draw(el, [scope, head, hint], (await jpost(url, { ws, bot: botId, scope, ...extra })).lines); } catch (e) { toast("✗ " + e.message); }
    };
    el.querySelectorAll("[data-mem-del]").forEach(b => twoClicks(b, "Click again to forget", () => redraw("/api/memory/delete", { line: b.dataset.memDel })));
    el.querySelector(".mem-add").onsubmit = e => {
      e.preventDefault();
      const text = e.target.text.value.trim(); if (!text) return;
      redraw("/api/memory", { text, type: e.target.type.value });
    };
  };
  box.hidden = false;
  await Promise.all(scopes.map(async (sc, i) => {
    try {
      const d = await api(`/api/memory?ws=${encodeURIComponent(ws)}&bot=${encodeURIComponent(botId)}&scope=${encodeURIComponent(sc[0])}`);
      draw(box.querySelector(`[data-i="${i}"]`), sc, d.lines || []);
    } catch (e) { toast("✗ " + e.message); }
  }));
}


function latestMemo(project, type){
  return (project.memos || []).filter(m => m.type === type).sort((a, b) => b.version - a.version)[0] || null;
}

// Profile/channel tab ids (…pf1.sec00, …ch1.sec00) add no discrimination when the
// entity is already named in nav — drop only that suffix, never shared-prefix stripping.
const PROFILE_TAB_ID_RE = /^((?:pr\d+\.)+pf\d+)\.sec\d{2}$/;
const CHANNEL_TAB_ID_RE = /^((?:pr\d+\.)+pf\d+\.ch\d+)\.sec\d{2}$/;

function entityId(id){
  if (!id) return "";
  let m = id.match(PROFILE_TAB_ID_RE);
  if (m) return m[1];
  m = id.match(CHANNEL_TAB_ID_RE);
  if (m) return m[1];
  return id;
}

function idDisplay(id, opts={}){
  if (!id) return "";
  let s = opts.dropTabSuffix ? entityId(id) : id;
  // Tab subsections: show pr2.sec06.ss1 not pr2.sec06.doc1.ss1 (doc = file layer, redundant in UI).
  if (/\.doc\d+\.ss\d+/i.test(s)) s = s.replace(/\.doc\d+(\.ss\d+)/i, "$1");
  return s;
}

function sectionIdChip(id, opts=null){
  if (!id) return "";
  const o = (opts && typeof opts === "object") ? opts : {};
  const shown = idDisplay(id, o);
  if (!shown) return "";
  return `<span class="sec-id" role="button" tabindex="0" data-os-id="${esc(id)}" title="Copy @mention">${esc(shown)}</span>`;
}

function renderArtifactHead(title, id, trailing=""){
  const chip = sectionIdChip(id);
  if (!chip && !trailing) return `<h4>${esc(title)}</h4>`;
  return `<div class="sec-artifact-head"><h4>${esc(title)}</h4><div class="artifact-head-end">${chip}${trailing}</div></div>`;
}

function metaPlain(label, value){
  if(value==null||value==="") return "";
  return `<span class="meta-plain"><b>${esc(label)}:</b> ${esc(value)}</span>`;
}

function titledWithId(title, id=null, opts={}){
  const label = esc(title);
  if (!id) return label;
  const chip = sectionIdChip(id, {dropTabSuffix:true, ...opts});
  if (!chip) return label;
  return `${label} <span class="titled-id">${chip}</span>`;
}

function fallbackCopyText(text){
  const ta = document.createElement("textarea");
  ta.value = text; ta.style.cssText = "position:fixed;left:-9999px;top:0";
  document.body.appendChild(ta); ta.focus(); ta.select();
  let copied = false;
  try { copied = document.execCommand("copy") !== false; } catch { /* ignore */ }
  finally { document.body.removeChild(ta); }
  return copied;
}

function copyText(text, doneMessage){
  const done = () => toast(doneMessage);
  const failed = () => toast("Copy failed");
  const fallback = () => fallbackCopyText(text) ? done() : failed();
  if (navigator.clipboard && window.isSecureContext) {
    try { navigator.clipboard.writeText(text).then(done, fallback); }
    catch { fallback(); }
  } else { fallback(); }
}

function copyMentionId(id){
  const token = "@" + id;
  copyText(token, "Copied " + token);
}

function wireIdChips(){
  /* delegated — see boot() */
}

document.addEventListener("click", e => {
  const el = e.target.closest(".sec-id[data-os-id]");
  if (!el) return;
  e.preventDefault(); e.stopPropagation();
  copyMentionId(el.dataset.osId);
});
document.addEventListener("keydown", e => {
  if (e.key !== "Enter" && e.key !== " ") return;
  const el = e.target.closest(".sec-id[data-os-id]");
  if (!el) return;
  e.preventDefault();
  copyMentionId(el.dataset.osId);
});

function sectionEmptyState(sectionKey){
  const hints = sectionSkills(sectionKey).map(s => `/${s}`);
  const hint = hints.length
    ? `<p class="sec-hint">Fill via chat: ${hints.map(h => `<code>${esc(h)}</code>`).join(" ")}</p>`
    : "";
  return `<div class="sec-empty"><p>Nothing here yet.</p>${hint}</div>`;
}

/** Composed IDs only (pr2.sec04.mm1) — never show lookup keys (memo:proj:…) in UI. */
function composedIdOnly(...candidates){
  for (const id of candidates) {
    if (id && /^pr\d+\./.test(String(id))) return id;
  }
  return "";
}

function renderSecGroup(label, inner, id=null, actions=""){
  const chip = sectionIdChip(composedIdOnly(id));
  const act = actions ? `<div class="sec-group-actions">${actions}</div>` : "";
  const head = chip || act
    ? `<div class="sec-group-head"><h3>${esc(label)}</h3><div class="sec-group-end">${chip}${act}</div></div>`
    : `<h3>${esc(label)}</h3>`;
  return `<div class="sec-group">${head}${inner}</div>`;
}

function docArtifactId(projectSlug, artifact){
  const p = artifact?.path || "";
  let key = "";
  if (p.endsWith("strategy/intake.md")) key = "intake";
  else if (p.endsWith("technical.md")) key = "technical";
  else if (p.endsWith("project.md")) key = "project";
  return composedIdOnly(artifact?.id, key ? OSID.doc(projectSlug, key) : "");
}

function parseMdSections(text){
  if (!text) return [];
  const sections = [];
  let cur = null;
  for (const line of String(text).split("\n")) {
    if (line.startsWith("## ")) {
      if (cur) sections.push(cur);
      cur = { title: line.slice(3).trim(), body: "" };
    } else if (cur) {
      cur.body += (cur.body ? "\n" : "") + line;
    }
  }
  if (cur) sections.push(cur);
  return sections;
}

function projectDocSubsections(p, docKey){
  const fromProj = p?.subsections?.docs?.[docKey];
  if (fromProj && fromProj.length) return fromProj;
  const fromMeta = _SCHEMAS?.subsections?.docs?.[docKey]?.default_subsections;
  if (fromMeta && fromMeta.length) return fromMeta;
  const fromApi = _SCHEMAS?.[docKey]?.default_subsections || _SCHEMAS?.[docKey]?.sections;
  if (fromApi && fromApi.length) return fromApi;
  if (docKey === "intake") return ["What it is", "Stage & evidence", "Market", "Resources", "Goals", "Evidence log"];
  if (docKey === "technical") return ["Stack", "Architecture", "Infrastructure", "APIs & integrations", "Data & storage", "Deployment", "Open questions"];
  return ["Now", "Next", "Later / Ideas", "Shipped"];
}

function validationTabSubsections(p){
  const fromProj = p?.subsections?.validation_tab;
  if (fromProj && fromProj.length) return fromProj;
  const fromMeta = _SCHEMAS?.subsections?.validation_tab_default;
  if (fromMeta && fromMeta.length) return fromMeta;
  const fromApi = _SCHEMAS?.intake?.validation_tab_sections;
  if (fromApi && fromApi.length) return fromApi;
  return ["Stage & evidence", "Market", "Resources", "Goals", "Evidence log"];
}

function roadmapSectionOrder(p){
  const titles = p ? projectDocSubsections(p, "roadmap") : [];
  const order = titles.length
    ? titles.map(title => [roadmapSectionKey(title), title])
    : ROADMAP_SECTION_ORDER_FALLBACK;
  return order;
}

function docSubsectionId(projectSlug, p, docKey, title){
  const fromApi = p?.subsection_ids?.[docKey]?.[title];
  if (fromApi && /^pr\d+\./i.test(String(fromApi))) return String(fromApi).toLowerCase();
  return composedIdOnly(OSID.docSubsection(projectSlug, docKey, title));
}

function renderMdSubsections(projectSlug, p, docKey, text, opts = {}){
  const order = opts.titles || projectDocSubsections(p, docKey);
  const parsed = Object.fromEntries(parseMdSections(text || "").map(s => [s.title, s.body]));
  let html = "";
  order.forEach(title => {
    const body = (parsed[title] || "").trim();
    const inner = body ? formatMdDoc(body) : `<p class="memo-empty">Empty — click Edit to add content.</p>`;
    const subId = docSubsectionId(projectSlug, p, docKey, title);
    const titleKey = OSID.slugKey(title);
    const editBtn = opts.editable
      ? `<button type="button" class="btn sm" data-edit-doc-sub="${esc(docKey)}" data-sub-title="${esc(title)}" data-sub-key="${esc(titleKey)}">${icon("compose")} Edit</button>`
      : "";
    html += renderSecGroup(title, `<div class="pcard"><div class="sec-body memo-body">${inner}</div></div>`, subId, editBtn);
  });
  return html;
}

function wireDocSubsectionEditButtons(projectSlug){
  $("#main").querySelectorAll("[data-edit-doc-sub]").forEach(btn => {
    btn.onclick = () => navigate(
      `#/project/${projectSlug}/${btn.dataset.editDocSub}/subsection/edit/${btn.dataset.subKey}`,
      { subTitle: btn.dataset.subTitle },
    );
  });
}

function memoArtifactId(projectSlug, memo){
  return composedIdOnly(memo.id, OSID.memo(projectSlug, memo.type, memo.version));
}

function memoCardActions(slug, memo){
  if (!memo) return "";
  return `<button type="button" class="btn" data-edit-memo="${esc(slug)}" data-memo-type="${esc(memo.type)}" data-memo-version="${esc(memo.version)}" style="padding:4px 10px;font-size:11px">Edit</button>` +
         `<button type="button" class="btn danger-btn" data-del-memo="${esc(slug)}" data-memo-type="${esc(memo.type)}" data-memo-version="${esc(memo.version)}" style="padding:4px 10px;font-size:11px">Delete</button>`;
}

function wireMemoCardButtons(){
  $("#main").querySelectorAll("[data-edit-memo]").forEach(btn => {
    btn.onclick = () => navigate(`#/project/${btn.dataset.editMemo}/memo/${btn.dataset.memoType}/${btn.dataset.memoVersion}/edit`);
  });
  $("#main").querySelectorAll("[data-del-memo]").forEach(btn => {
    btn.onclick = () => renderConfirmDeleteMemo(btn.dataset.delMemo, btn.dataset.memoType, btn.dataset.memoVersion);
  });
}

function memoBackSection(memoType){
  return memoType === "problem-validation" ? "validation" : memoType === "assessment" ? "overview" : "pricing";
}

async function renderEditMemo(projectSlug, memoType, version){
  await ensureSchemas();
  const projName = (_TREE.find(p => p.slug === projectSlug) || {}).name || projectSlug;
  const label = memoTypeLabel(memoType);
  const p = await api(`/api/project/${projectSlug}`);
  const memo = (p.memos || []).find(m => m.type === memoType && String(m.version) === String(version));
  if (!memo) { $("#main").innerHTML = `<div class="scroll"><p class="memo-empty">Memo not found.</p></div>`; return; }
  const fields = schemaFields("memo", memoType);
  const values = memo.body || {};
  const formHtml = fields.map(f => renderSchemaField(f, values)).join("");
  $("#main").innerHTML = `${pageHeader(`Edit · ${label}`, projName, `<button class="btn primary" id="em2-save">Save</button>`, memoArtifactId(projectSlug, memo))}
    <div class="scroll"><div class="fpage">${formHtml}</div></div>`;
  document.getElementById("em2-save").onclick = async () => {
    try {
      await jpost(`/api/project/${projectSlug}/memo/${memoType}/${version}/update`, formVals($("#main")));
      toast("Saved ✓");
      await renderRail(); navigate(`#/project/${projectSlug}/${memoBackSection(memoType)}`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

async function renderConfirmDeleteMemo(projectSlug, memoType, version){
  const label = memoTypeLabel(memoType);
  confirmPage(`Delete ${label}`, `Delete this ${label.toLowerCase()} memo (v${version})? This cannot be undone.`, async () => {
    try {
      await jpost(`/api/project/${projectSlug}/memo/${memoType}/${version}/delete`, {});
      toast("Deleted ✓");
      await renderRail(); navigate(`#/project/${projectSlug}/${memoBackSection(memoType)}`);
    } catch (e) { toast("✗ " + e.message); }
  });
}

const ROADMAP_SECTION_ORDER_FALLBACK = [
  ["now", "Now"],
  ["next", "Next"],
  ["later", "Later / Ideas"],
  ["shipped", "Shipped"],
];
function roadmapSectionKey(sec){
  const s = String(sec || "").toLowerCase();
  if (s.includes("now") || s.includes("building")) return "now";
  if (s.includes("next") || s.includes("planned")) return "next";
  if (s.includes("later") || s.includes("ideas")) return "later";
  if (s.includes("shipped")) return "shipped";
  return "other";
}

function featureStatusPill(status){
  const k = ({ shipped: "sched", building: "draft", planned: "idea", idea: "idea" })[status] || "draft";
  return `<span class="stp ${k}">${esc(status || "idea")}</span>`;
}

// A memo that rests on a contradicted assumption says so, and names the evidence.
function renderMemoStale(memo){
  if (!memo.stale || !(memo.stale_why || []).length) return "";
  const rows = memo.stale_why.map(w => `<li>${esc(w.text)} <span class="memo-stale-id">${esc(w.assumption)}</span>`
    + (w.evidence ? ` · evidence <span class="memo-stale-id">${esc(w.evidence)}</span>` : "") + `</li>`).join("");
  return `<div class="memo-stale"><b>Stale</b>: this memo rests on contradicted assumptions.<ul>${rows}</ul></div>`;
}

function renderMemoCard(projectSlug, memo, opts = {}){
  const b = memo.body || {};
  const title = opts.title || `${memoTypeLabel(memo.type)} v${memo.version}`;
  const id = memoArtifactId(projectSlug, memo);
  let body = renderMemoBody(b, memo.type || "");
  if (!body) body = `<p>${esc(memo.status || EMPTY)}</p>`;
  body = renderMemoStale(memo) + body;
  if (opts.headless) {
    return `<div class="pcard"><div class="sec-body memo-body">${body}</div></div>`;
  }
  return `<div class="pcard">${renderArtifactHead(title, id)}<div class="sec-body memo-body">${body}</div></div>`;
}

function renderOverviewSection(slug, p, sec){
  const e = p.entity || {};
  const pv = latestMemo(p, "problem-validation");
  const as = latestMemo(p, "assessment");
  const vb = pv && pv.body || {};
  const ab = as && as.body || {};
  const kv = (k, v) => `<div class="kv"><span>${esc(k)}</span><b>${esc(v)}</b></div>`;
  let html = "";
  html += renderSecGroup("Project snapshot", `<div class="grid2">
    ${kv("Stage", e.status || "—")}${kv("Priority", e.priority || "—")}${kv("Hours/week", e.hours_per_week ?? "—")}
    ${kv("Validation", vb.validation_status || "—")}${kv("Pace", ab.pace_recommendation || "—")}
    ${kv("Profiles", (p.profiles || []).map(c => c.name).join(", ") || "—")}</div>`);
  html += renderSecGroup("GTM assessment",
    (as && ab.riskiest_assumption) ? renderMemoCard(slug, as, { title: "GTM assessment", headless: true })
      : `<div class="sec-missing">No assessment memo · <span class="sec-hint"><code>/gtm-assessment</code></span></div>`,
    (as && ab.riskiest_assumption) ? memoArtifactId(slug, as) : null,
    (as && ab.riskiest_assumption) ? memoCardActions(slug, as) : "");
  return html;
}

function renderValidationSection(slug, p, sec){
  const intake = (sec.artifacts || []).find(a => a.kind === "file" && (a.path || "").endsWith("strategy/intake.md"));
  const pv = latestMemo(p, "problem-validation");
  let html = "";
  html += intake
    ? `<div class="sec-subsections">${renderMdSubsections(slug, p, "intake", intake.text, { editable: true, titles: validationTabSubsections(p) })}</div>`
    : renderSecGroup("Venture intake", `<div class="sec-missing">No validation intake yet · <span class="sec-hint"><code>/venture-intake</code></span></div>`, docArtifactId(slug, intake));
  html += renderSecGroup("Problem validation",
    pv ? renderMemoCard(slug, pv, { headless: true }) : `<div class="sec-missing">No memo yet · <span class="sec-hint"><code>/problem-validation</code></span></div>`,
    pv ? memoArtifactId(slug, pv) : null,
    pv ? memoCardActions(slug, pv) : "");
  return html;
}

function renderTechnicalSection(slug, p, sec){
  const tech = (sec.artifacts || []).find(a => a.kind === "file" && (a.path || "").endsWith("technical.md"));
  if (!tech) return sectionEmptyState("technical");
  return `<div class="sec-subsections">${renderMdSubsections(slug, p, "technical", tech.text, { editable: true })}</div>`;
}

function renderExperimentCard(slug, x){
  const stem = x.stem || (x.file_path || "").split("/").pop().replace(/\.json$/, "") || x.id;
  const id = composedIdOnly(x.id, OSID.experiment(slug, stem));
  const b = x.body || {};
  let body = `<div><b>Status</b> · ${esc(x.status || "?")}`;
  if (x.decision) body += ` · decision <b>${esc(x.decision)}</b>`;
  if (x.duration_days) body += ` · ${esc(x.duration_days)}d`;
  if (x.started_on) body += ` · started ${esc(x.started_on)}`;
  body += `</div>`;
  if (x.result) body += `<div>${"<b>Result</b> · "}${esc(x.result)}</div>`;
  if (x.metric) body += `<div class="metric-chip"><b>Metric</b> · ${esc(x.metric.app)} ${esc(x.metric.action)} → ${esc(x.metric.path)} (${esc(x.metric.window_days)}d)`
    + (x.metric.last ? ` · last ${esc(x.metric.last.date)}: ${esc(x.metric.last.text)}` : " · not scored yet") + `</div>`;
  // success / kill lines → paired call-out blocks (mockup experiment record)
  if (b.success_criteria || b.kill_criteria){
    body += `<div class="crit-grid">`
      + (b.success_criteria ? `<div class="crit ok"><span class="crit-h">✓ Success looks like</span><p>${esc(b.success_criteria)}</p></div>` : "")
      + (b.kill_criteria ? `<div class="crit kill"><span class="crit-h">✕ Kill if</span><p>${esc(b.kill_criteria)}</p></div>` : "")
      + `</div>`;
  }
  return `<div class="pcard">${renderArtifactHead(x.assumption || stem, id, experimentCardActions(slug, stem))}<div class="sec-body">${body}</div></div>`;
}

function experimentCardActions(slug, stem){
  return `<button type="button" class="btn" data-edit-exp="${esc(slug)}" data-exp-stem="${esc(stem)}" style="padding:4px 10px;font-size:11px">Edit</button>` +
         `<button type="button" class="btn danger-btn" data-del-exp="${esc(slug)}" data-exp-stem="${esc(stem)}" style="padding:4px 10px;font-size:11px">Delete</button>`;
}

function wireExperimentCardButtons(){
  $("#main").querySelectorAll("[data-edit-exp]").forEach(btn => {
    btn.onclick = () => navigate(`#/project/${btn.dataset.editExp}/experiment/${btn.dataset.expStem}/edit`);
  });
  $("#main").querySelectorAll("[data-del-exp]").forEach(btn => {
    btn.onclick = () => renderConfirmDeleteExperiment(btn.dataset.delExp, btn.dataset.expStem);
  });
}

async function renderEditExperiment(projectSlug, stem){
  await ensureSchemas();
  const projName = (_TREE.find(p => p.slug === projectSlug) || {}).name || projectSlug;
  const p = await api(`/api/project/${projectSlug}`);
  const exp = (p.experiments || []).find(x => (x.stem || "") === stem);
  if (!exp) { $("#main").innerHTML = `<div class="scroll"><p class="memo-empty">Experiment not found.</p></div>`; return; }
  const values = exp.body || {};
  const formHtml = schemaFields("experiment").map(f => renderSchemaField(f, values)).join("");
  $("#main").innerHTML = `${pageHeader("Edit experiment", projName, `<button class="btn primary" id="ee-save">Save</button>`, composedIdOnly(exp.id, OSID.experiment(projectSlug, stem)))}
    <div class="scroll"><div class="fpage">${formHtml}</div></div>`;
  document.getElementById("ee-save").onclick = async () => {
    const data = formVals($("#main"));
    if (!data.assumption?.trim()) return toast("Assumption is required");
    try {
      await jpost(`/api/project/${projectSlug}/experiment/${stem}/update`, data);
      toast("Saved ✓");
      await renderRail(); navigate(`#/project/${projectSlug}/experiments`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

async function renderConfirmDeleteExperiment(projectSlug, stem){
  confirmPage("Delete experiment", "Delete this experiment? This cannot be undone.", async () => {
    try {
      await jpost(`/api/project/${projectSlug}/experiment/${stem}/delete`, {});
      toast("Deleted ✓");
      await renderRail(); navigate(`#/project/${projectSlug}/experiments`);
    } catch (e) { toast("✗ " + e.message); }
  });
}

function renderExperimentsSection(slug, p, sec){
  const exps = p.experiments || [];
  if (!exps.length) return sectionEmptyState("experiments");
  const cards = exps.map(x => renderExperimentCard(slug, x)).join("");
  return renderSecGroup("Experiments", cards);
}

// ---- GTM (sec07): phases (time-boxed bets) → strategies (channel-motions) --- #
const GTM_STRAT_STATUS = { proposed:"proposed", active:"active", paused:"paused", killed:"killed" };

function projectChannels(slug){
  const p = (_TREE || []).find(x => x.slug === slug);
  const out = [];
  for (const prof of (p?.profiles || []))
    for (const c of (prof.channels || [])) out.push(c);
  return out;
}

function gtmPill(status){
  const s = esc(status || "");
  return s ? `<span class="prio-tag gtm-pill gtm-${s}">${s}</span>` : "";
}

function strategyCard(slug, st){
  const id = composedIdOnly(st.id);
  const star = st.primary ? `<span class="gtm-star" title="Primary channel-motion">★</span>` : "";
  const chan = st.channel_slug
    ? `<span class="meta-plain"><b>channel:</b> ${esc(st.channel_slug)}</span>` : "";
  const exps = (st.experiments || []).map(x =>
    `<button class="gtm-exp" data-gtm-exp="${esc(slug)}" title="${esc(x.assumption || x.stem)}">${icon("flask")} ${esc(x.stem)}${
      x.status ? ` · ${esc(x.status)}` : ""}</button>`).join("");
  const lens = exps
    ? `<div class="gtm-lens"><span class="gtm-lens-h">Experiments</span>${exps}</div>`
    : `<div class="gtm-lens gtm-lens-empty">No experiments tagged yet · <code>osctl create-experiment --strategy ${esc(st.stem)}</code></div>`;
  const acts = `<button class="btn" data-edit-strat="${esc(slug)}" data-strat-stem="${esc(st.stem)}" style="padding:4px 10px;font-size:11px">Edit</button>`
    + `<button class="btn danger-btn" data-del-strat="${esc(slug)}" data-strat-stem="${esc(st.stem)}" style="padding:4px 10px;font-size:11px">Delete</button>`;
  const head = `<div class="sec-artifact-head"><h4>${star}${esc(st.name)}</h4>`
    + `<div class="artifact-head-end">${gtmPill(st.status)}${sectionIdChip(id)}${acts}</div></div>`;
  const hyp = st.hypothesis ? `<div class="gtm-hyp">${esc(st.hypothesis)}</div>` : "";
  return `<div class="pcard gtm-strat">${head}<div class="sec-body">${chan}${hyp}${lens}</div></div>`;
}

function phaseGroup(slug, ph){
  const id = composedIdOnly(ph.id);
  const meta = [ph.timebox, ph.goal ? `goal: ${ph.goal}` : ""].filter(Boolean).join(" · ");
  const acts = `<button class="btn" data-edit-phase="${esc(slug)}" data-phase-id="${esc(ph.phase_id)}" style="padding:4px 10px;font-size:11px">Edit</button>`
    + `<button class="btn danger-btn" data-del-phase="${esc(slug)}" data-phase-id="${esc(ph.phase_id)}" style="padding:4px 10px;font-size:11px">Delete</button>`;
  const strategies = (ph.strategies || []).length
    ? ph.strategies.map(st => strategyCard(slug, st)).join("")
    : `<div class="sec-missing">No strategies in this phase yet · <span class="sec-hint"><code>/channel-strategy</code></span></div>`;
  const head = `<div class="sec-group-head gtm-phase-head"><h3>${esc(ph.name)}${
      meta ? `<span class="gtm-phase-meta">${esc(meta)}</span>` : ""}</h3>`
    + `<div class="sec-group-end">${gtmPill(ph.status)}${sectionIdChip(id)}${acts}</div></div>`;
  return `<div class="sec-group gtm-phase">${head}${strategies}</div>`;
}

function renderGtmSection(slug, p){
  const gtm = p.gtm || { phases: [], unphased: [] };
  const memoTypes = sectionMemoTypes("gtm");
  let memoHtml = "";
  memoTypes.forEach(type => {
    const m = latestMemo(p, type);
    if (m) memoHtml += renderSecGroup(memoTypeLabel(type), renderMemoCard(slug, m, { headless: true }),
      memoArtifactId(slug, m), memoCardActions(slug, m));
  });
  const hasAny = (gtm.phases || []).length || (gtm.unphased || []).length || memoHtml;
  if (!hasAny) return sectionEmptyState("gtm");
  let html = (gtm.phases || []).map(ph => phaseGroup(slug, ph)).join("");
  if ((gtm.unphased || []).length){
    const cards = gtm.unphased.map(st => strategyCard(slug, st)).join("");
    html += `<div class="sec-group gtm-phase"><div class="sec-group-head gtm-phase-head"><h3>Unphased strategies</h3></div>${cards}</div>`;
  }
  return html + memoHtml;
}

function wireGtmButtons(slug){
  const m = $("#main");
  m.querySelectorAll("[data-edit-phase]").forEach(b =>
    b.onclick = () => navigate(`#/project/${b.dataset.editPhase}/gtm/phase/${b.dataset.phaseId}/edit`));
  m.querySelectorAll("[data-del-phase]").forEach(b =>
    b.onclick = () => renderConfirmDeletePhase(b.dataset.delPhase, b.dataset.phaseId));
  m.querySelectorAll("[data-edit-strat]").forEach(b =>
    b.onclick = () => navigate(`#/project/${b.dataset.editStrat}/gtm/strategy/${b.dataset.stratStem}/edit`));
  m.querySelectorAll("[data-del-strat]").forEach(b =>
    b.onclick = () => renderConfirmDeleteStrategy(b.dataset.delStrat, b.dataset.stratStem));
  m.querySelectorAll("[data-gtm-exp]").forEach(b =>
    b.onclick = () => navigate(`#/project/${b.dataset.gtmExp}/experiments`));
}

const PRICING_SKILL_HINT = {
  positioning: "positioning",
  pricing: "pricing-strategy",
  competitors: "competitor-scan",
  icp: "icp-research",
  channels: "channel-strategy",
};

function renderPricingSection(slug, p){
  const types = sectionMemoTypes("pricing");
  let html = "";
  types.forEach(type => {
    const m = latestMemo(p, type);
    const label = memoTypeLabel(type);
    const skill = PRICING_SKILL_HINT[type] || type;
    const inner = m
      ? renderMemoCard(slug, m, { headless: true })
      : `<div class="sec-missing">No ${esc(label.toLowerCase())} memo yet · <span class="sec-hint"><code>/${esc(skill)}</code></span></div>`;
    html += renderSecGroup(label, inner, m ? memoArtifactId(slug, m) : null, m ? memoCardActions(slug, m) : "");
  });
  return html;
}

function renderFeatureCard(prod, f){
  const fid = composedIdOnly(f.id, OSID.feat(prod.slug, OSID.slugKey(f.title)));
  const badges = `<div class="artifact-badges">${featureStatusPill(f.status)}${
    f.priority ? `<span class="prio-tag">${esc(f.priority)}</span>` : ""}${
    f.target_date ? `<span class="prio-tag">${esc(f.target_date)}</span>` : ""}</div>`;
  const body = f.why
    ? `<div class="sec-body">${esc(f.why)}</div>`
    : `<div class="sec-body memo-empty">No description — add after title in roadmap: <code>Title — one-line why</code></div>`;
  return `<div class="pcard">${renderArtifactHead(f.title, fid, featureCardActions(prod.slug, f))}${badges}${body}</div>`;
}

function featureCardActions(productSlug, feature){
  const fid = OSID.slugKey(feature.title);
  return `<button type="button" class="btn" data-edit-feat="${esc(productSlug)}" data-feat-id="${esc(fid)}" style="padding:4px 10px;font-size:11px">Edit</button>` +
         `<button type="button" class="btn danger-btn" data-del-feat="${esc(productSlug)}" data-feat-id="${esc(fid)}" style="padding:4px 10px;font-size:11px">Delete</button>`;
}

function wireFeatureCardButtons(projectSlug){
  $("#main").querySelectorAll("[data-edit-feat]").forEach(btn => {
    btn.onclick = () => navigate(`#/product/${btn.dataset.editFeat}/feature/${btn.dataset.featId}/edit`, { projectSlug });
  });
  $("#main").querySelectorAll("[data-del-feat]").forEach(btn => {
    btn.onclick = () => renderConfirmDeleteFeature(btn.dataset.delFeat, btn.dataset.featId, projectSlug);
  });
}

async function renderEditFeature(productSlug, featureId, projectSlug){
  await ensureSchemas();
  const back = projectSlug ? `#/project/${projectSlug}/product` : "#/calendar";
  let fields = schemaFields("feature");
  let p = null;
  if (projectSlug) {
    try { p = await api(`/api/project/${projectSlug}`); if (p.feature?.length) fields = p.feature; } catch (_) { /* global schema defaults */ }
  }
  const feat = (p?.features || []).find(f => OSID.slugKey(f.title) === featureId && f.product_slug === productSlug);
  if (!feat) { $("#main").innerHTML = `<div class="scroll"><p class="memo-empty">Feature not found.</p></div>`; return; }
  const values = { title: feat.title, why: feat.why || "", section: feat.roadmap_section || "", priority: feat.priority || "" };
  const formHtml = fields.map(f => renderSchemaField(f, values)).join("");
  $("#main").innerHTML = `${pageHeader("Edit feature", productSlug, `<button class="btn primary" id="ef-save">Save</button>`, composedIdOnly(feat.id, OSID.feat(productSlug, featureId)))}
    <div class="scroll"><div class="fpage">${formHtml}</div></div>`;
  document.getElementById("ef-save").onclick = async () => {
    const data = formVals($("#main"));
    if (!data.title?.trim()) return toast("Title is required");
    try {
      await jpost(`/api/product/${productSlug}/feature/${featureId}/update`, data);
      toast("Saved ✓");
      await renderRail(); navigate(back);
    } catch (e) { toast("✗ " + e.message); }
  };
}

async function renderConfirmDeleteFeature(productSlug, featureId, projectSlug){
  const back = projectSlug ? `#/project/${projectSlug}/product` : "#/calendar";
  confirmPage("Delete feature", "Delete this feature from the roadmap? This cannot be undone.", async () => {
    try {
      await jpost(`/api/product/${productSlug}/feature/${featureId}/delete`, {});
      toast("Deleted ✓");
      await renderRail(); navigate(back);
    } catch (e) { toast("✗ " + e.message); }
  });
}

function renderProductSection(slug, p){
  let html = "";
  const products = p.products || [];
  if (!products.length) return html + sectionEmptyState("product");
  products.forEach(prod => {
    const feats = (p.features || []).filter(f => f.product_slug === prod.slug);
    const prodId = composedIdOnly(OSID.prod(prod.slug));
    const addBtn = `<button class="btn sm" type="button" data-add-feat="${esc(prod.slug)}">${icon("plus")} Feature</button>`;
    const sectionOrder = roadmapSectionOrder(p);
    const buckets = Object.fromEntries(sectionOrder.map(([k]) => [k, []]));
    buckets.other = [];
    feats.forEach(f => {
      const k = roadmapSectionKey(f.roadmap_section);
      (buckets[k] || buckets.other).push(f);
    });
    let inner = `<p class="help">${feats.length} feature${feats.length !== 1 ? "s" : ""} in roadmap</p>`;
    sectionOrder.forEach(([key, label]) => {
      const group = buckets[key] || [];
      if (!group.length) return;
      inner += renderSecGroup(label, `<div class="rowc">${group.map(f => renderFeatureCard(prod, f)).join("")}</div>`);
    });
    if (buckets.other.length) {
      inner += renderSecGroup("Roadmap", `<div class="rowc">${buckets.other.map(f => renderFeatureCard(prod, f)).join("")}</div>`);
    }
    if (!feats.length) inner += `<div class="sec-missing">No features yet.</div>`;
    html += `<div class="pcard" style="margin-bottom:14px">${renderArtifactHead(prod.name, prodId, addBtn)}${inner}</div>`;
  });
  return html;
}

function wireProductFeatureButtons(slug){
  $("#main").querySelectorAll("[data-add-feat]").forEach(btn => {
    btn.onclick = () => navigate(`#/product/${btn.dataset.addFeat}/feature/new`, { projectSlug: slug });
  });
}

function hasProjectIntake(p){
  return ((p.sections || {}).validation?.artifacts || []).some(
    a => a.kind === "file" && (a.path || "").endsWith("strategy/intake.md"));
}

function hasProjectTechnical(p){
  return ((p.sections || {}).technical?.artifacts || []).some(
    a => a.kind === "file" && (a.path || "").endsWith("technical.md"));
}

function sectionAddButtons(slug, section, p){
  const out = [];
  if (section === "validation") {
    if (!hasProjectIntake(p)) out.push({ label: "Intake", route: `#/project/${slug}/intake/new` });
    out.push({ label: "Memo", route: `#/project/${slug}/memo/new/problem-validation` });
  } else if (section === "experiments") {
    out.push({ label: "Experiment", route: `#/project/${slug}/experiment/new` });
  } else if (section === "pricing") {
    out.push({ label: "Memo", route: `#/project/${slug}/memo/new/positioning`, pickType: true });
  } else if (section === "product") {
    out.push({ label: "Product", route: `#/project/${slug}/product/new` });
    if ((p.products || []).length === 1)
      out.push({ label: "Feature", route: `#/product/${p.products[0].slug}/feature/new`, projectSlug: slug });
    else if ((p.products || []).length > 1)
      out.push({ label: "Feature", route: `#/project/${slug}/product`, pickProduct: true });
  } else if (section === "technical") {
    if (!hasProjectTechnical(p)) out.push({ label: "Technical", route: `#/project/${slug}/technical/new` });
    else out.push({ label: "Subsection", route: `#/project/${slug}/technical/subsection/new` });
  } else if (section === "gtm") {
    out.push({ label: "Memo", route: `#/project/${slug}/memo/new/channels`, pickType: true });
    out.push({ label: "Phase", route: `#/project/${slug}/gtm/phase/new` });
    out.push({ label: "Strategy", route: `#/project/${slug}/gtm/strategy/new` });
  }
  return out;
}

// One project section's body as HTML (the section page, and a canvas view block).
function sectionBodyHtml(slug, p, section){
  const sec = (p.sections || {})[section] || {};
  const renderers = {
    overview: () => renderOverviewSection(slug, p, sec),
    validation: () => renderValidationSection(slug, p, sec),
    experiments: () => renderExperimentsSection(slug, p, sec),
    pricing: () => renderPricingSection(slug, p),
    product: () => renderProductSection(slug, p),
    technical: () => renderTechnicalSection(slug, p, sec),
    gtm: () => renderGtmSection(slug, p),
  };
  return (renderers[section] || (() => `<div class="empty">Unknown section.</div>`))();
}

async function renderProjectSection(slug, section){
  const stillOn = routeGuard();
  const [p] = await Promise.all([api(`/api/project/${slug}`), refreshIdRegistry()]);
  if (!stillOn()) return;
  const title = (SECTIONS.find(s => s.key === section) || {}).label || section;
  const body = sectionBodyHtml(slug, p, section);
  const adds = sectionAddButtons(slug, section, p);
  const addHtml = adds.map((a, i) =>
    `<button class="btn${i === adds.length - 1 ? " primary" : ""}" data-sec-add="${i}">${icon("plus")} ${esc(a.label)}</button>`
  ).join("");
  const tabId = composedIdOnly(OSID.tabProj(slug, section));
  $("#main").innerHTML = `<div class="topbar"><div><div class="crumbs">${esc(p.entity.name)} · <b>${esc(title)}</b></div>
      <div class="sec-meta" style="margin-top:6px"><h1 class="title" style="margin:0">${esc(title)}</h1>${sectionIdChip(tabId)}</div></div>
    ${addHtml ? `<div style="margin-left:auto;display:flex;gap:8px">${addHtml}</div>` : ""}</div>
    <div class="scroll">${body}</div>`;
  adds.forEach((a, i) => {
    const btn = $("#main").querySelector(`[data-sec-add="${i}"]`);
    if (!btn) return;
    btn.onclick = () => {
      if (a.pickType) {
        const types = sectionMemoTypes(section);
        const pick = prompt(`Memo type:\n${types.map((t, n) => `${n + 1}. ${memoTypeLabel(t)}`).join("\n")}\n\nEnter number or type slug:`);
        if (!pick) return;
        const n = parseInt(pick, 10);
        const mtype = (!isNaN(n) && n >= 1 && n <= types.length) ? types[n - 1] : pick.trim();
        if (!types.includes(mtype)) return toast("Unknown memo type");
        navigate(`#/project/${slug}/memo/new/${mtype}`);
        return;
      }
      if (a.pickProduct) {
        const prods = p.products || [];
        const pick = prompt(prods.map((pr, n) => `${n + 1}. ${pr.name}`).join("\n") + "\n\nProduct number:");
        const n = parseInt(pick, 10);
        if (isNaN(n) || n < 1 || n > prods.length) return;
        navigate(`#/product/${prods[n - 1].slug}/feature/new`, { projectSlug: slug });
        return;
      }
      navigate(a.route, a.projectSlug ? { projectSlug: a.projectSlug } : {});
    };
  });
  if (section === "product") wireProductFeatureButtons(slug);
  if (section === "product") wireFeatureCardButtons(slug);
  if (section === "technical" || section === "validation") wireDocSubsectionEditButtons(slug);
  if (section === "experiments") wireExperimentCardButtons();
  if (section === "gtm") wireGtmButtons(slug);
  if (["overview", "validation", "pricing", "gtm"].includes(section)) wireMemoCardButtons();
  wireIdChips($("#main"));
}

let CAL = (function(){ const d=new Date(); return {y:d.getFullYear(), m:d.getMonth(), filter:"all", mode:"month"}; })();
const MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
function calShift(delta){ let m=CAL.m+delta,y=CAL.y; if(m<0){m=11;y--;} if(m>11){m=0;y++;} CAL={...CAL,y,m}; }
function calToday(){ const d=new Date(); CAL={...CAL,y:d.getFullYear(),m:d.getMonth()}; }

function evDone(r){
  return (r.kind==="post"&&r.status==="published")||(r.kind==="activity"&&r.status==="done");
}

function evDetail(r){
  // Returns an .ev-detail element for inline expansion in calendar cells and ops list.
  const d=document.createElement("div"); d.className="ev-detail"; d.dataset.forEv=JSON.stringify(r);
  const meta=[r.kind, r.entity_name||r.entity_slug, r.date, r.status].filter(Boolean).join(" · ");
  let acts="";
  if(r.kind==="activity"&&r.status!=="done")
    acts+=`<button class="btn primary" data-ev-done>Mark done ✓</button>`;
  if(r.kind==="post")
    acts+=`<button class="btn primary" data-ev-go>Open post →</button>`;
  if(r.kind==="activity")
    acts+=`<button class="btn danger-btn" data-ev-del>Delete</button>`;
  if(r.kind==="milestone"&&r.ref_id){
    acts+=`<button class="btn primary" data-ev-edit>Edit</button>`;
    acts+=`<button class="btn danger-btn" data-ev-del>Delete</button>`;
  }
  d.innerHTML=`<div class="ev-meta">${esc(meta)}</div><div class="ev-acts">${acts}</div>`;
  const doneBtn=d.querySelector("[data-ev-done]");
  if(doneBtn) doneBtn.onclick=async()=>{
    try{ await jpost("/api/activity/done",{title:r.title,entity:r.entity_slug}); toast("Marked done ✓"); refreshViews(); }
    catch(e){ toast("✗ "+e.message); }
  };
  const goBtn=d.querySelector("[data-ev-go]");
  if(goBtn) goBtn.onclick=()=>navigate(`#/post/${r.ref_id}`,{profileSlug:r.entity_slug});
  const delBtn=d.querySelector("[data-ev-del]");
  if(delBtn) delBtn.onclick=async()=>{
    d.remove();
    if(r.kind==="activity"){
      try{
        await jpost("/api/activity/delete",{title:r.title,entity:r.entity_slug||""});
        undoToast(`Activity "${r.title}" deleted`, async()=>{
          await jpost("/api/activity/new",{title:r.title,entity:r.entity_slug,date:r.date,time:r.time||"",time_end:r.time_end||"",type:r.type||"task"});
          refreshViews();
        });
        refreshViews();
      }catch(e){ toast("✗ "+e.message); }
    } else if(r.kind==="milestone"&&r.ref_id){
      try{
        await jpost(`/api/milestone/${r.ref_id}/delete`,{});
        undoToast(`Milestone "${r.title}" deleted`, async()=>{
          await jpost("/api/milestone/new",{title:r.title,date:r.date,entity:r.entity_slug,notes:r.notes||""});
          refreshViews();
        });
        refreshViews();
      }catch(e){ toast("✗ "+e.message); }
    }
  };
  const editBtn=d.querySelector("[data-ev-edit]");
  if(editBtn) editBtn.onclick=()=>navigate(`#/milestone/${r.ref_id}/edit`,{title:r.title,date:r.date,date_end:r.date_end||""});
  return d;
}
function toggleEvDetail(el, r){
  const existing=el.parentNode.querySelector(".ev-detail");
  if(existing&&existing.dataset.forEv===JSON.stringify(r)){ existing.remove(); return; }
  if(existing) existing.remove();
  el.parentNode.insertBefore(evDetail(r), el.nextSibling);
}

// The calendar across every workspace, or (Content view's Calendar tab) only
// the rows of `scope` (entity slugs) under the given `head`.
async function renderTimeline({ scope = null, head = null } = {}){
  const again = () => renderTimeline({ scope, head });
  const stillOn = routeGuard();
  const all = (await api("/api/timeline")).filter(r => !scope || scope.has(r.entity_slug));
  if (!stillOn()) return;
  const kinds=["post","activity","milestone","experiment","feature"];
  const filtered = CAL.filter==="all" ? all : all.filter(r=>r.kind===CAL.filter);
  const byDay={}; filtered.forEach(r=>{ if(r.date){ (byDay[r.date]=byDay[r.date]||[]).push(r); } });
  const iso=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
  const today=iso(new Date());
  const first=new Date(CAL.y,CAL.m,1), lead=(first.getDay()+6)%7, start=new Date(CAL.y,CAL.m,1-lead);
  let cells="";
  for(let i=0;i<42;i++){
    const d=new Date(start.getFullYear(),start.getMonth(),start.getDate()+i), k=iso(d), out=d.getMonth()!==CAL.m;
    const evs=(byDay[k]||[]).map(r=>{
      const cls = r.kind==="post" ? `ev post-${STATUS_PILL_CLASS[r.status]||"idea"}` : `ev k-${esc(r.kind)}`;
      const title=r.title||r.kind, mark=kindIcon(r.kind), label=`${KIND_NAME[r.kind]||r.kind}: ${r.time?r.time+" ":""}${title}`;
      return `<div class="${cls}" role="button" tabindex="0" aria-label="${esc(label)}" title="${esc((r.time?`${r.time}-${r.time_end||""} `:"")+title)}" data-ev='${esc(JSON.stringify({...r,title:title.slice(0,80)}))}'><span class="ev-mark" aria-hidden="true">${mark}</span><span class="ev-title">${esc(title)}</span></div>`;
    }).join("");
    cells+=`<div class="day${out?" out":""}${k===today?" today":""}" data-day="${k}" title="Double-click to open this day"><div class="n">${d.getDate()}</div>${evs}</div>`;
    if(i>=34&&d.getMonth()!==CAL.m&&(i+1)%7===0) break;
  }
  const counts=k=>all.filter(r=>r.kind===k).length;
  const kindLabels={post:"Posts",activity:"Activities",milestone:"Milestones",experiment:"Experiments",feature:"Features"};
  const chips=[["all","All",all.length],...kinds.map(k=>[k,kindLabels[k]||k,counts(k)])]
    .map(([k,l,n])=>`<button type="button" class="kchip k-${k}${CAL.filter===k?" on":""}" data-kf="${k}" aria-pressed="${CAL.filter===k}">${l} <span style="opacity:.6">${n}</span></button>`).join("");
  const dow=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"].map(x=>`<div class="dow">${x}</div>`).join("");
  const projectOpts = _TREE.map(p=>`<option value="${esc(p.slug)}">${esc(p.name)}</option>`).join("");
  // agenda (list) view — items grouped by week, mockup Timeline style
  const dated = filtered.filter(r=>r.date).sort((a,b)=>a.date.localeCompare(b.date));
  const wkKey=ds=>{ const d=new Date(ds+"T00:00:00"); const off=(d.getDay()+6)%7; d.setDate(d.getDate()-off); return iso(d); };
  const wkLabel=mk=>{ const mo=new Date(mk+"T00:00:00"); const su=new Date(mo); su.setDate(mo.getDate()+6);
    const f=x=>x.toLocaleDateString(undefined,{month:"short",day:"numeric"}); return `${f(mo)} – ${f(su)}`; };
  const dayLabel=ds=>new Date(ds+"T00:00:00").toLocaleDateString(undefined,{weekday:"long",month:"short",day:"numeric"});
  const grp={}; dated.forEach(r=>{ (grp[r.date]=grp[r.date]||[]).push(r); });
  const listHtml = Object.keys(grp).sort().map(dk=>{
    const rws = grp[dk].map(r=>{
      return `<div class="post postcard calcard" data-ev='${esc(JSON.stringify({...r,title:(r.title||"").slice(0,80)}))}'>
        <div class="pc-top"><span class="plat tone-${esc(r.kind)}">${esc(KIND_NAME[r.kind]||r.kind)}</span>${r.status?`<span class="when">${esc(r.status)}</span>`:""}</div>
        <div class="t">${r.time?`<span class="cal-time">${esc(r.time)}-${esc(r.time_end||"")}</span>`:""}${esc(r.title||r.kind)}</div>
        <div class="pc-sub">${esc(r.entity_name||r.kind)}</div></div>`;
    }).join("");
    return `<div class="wk">${esc(dayLabel(dk))}</div><div class="cards postcards calcards">${rws}</div>`;
  }).join("") || `<div class="sec-empty"><p>Nothing scheduled yet.</p></div>`;
  const isList = CAL.mode==="list";
  const seg = `<div class="seg" style="margin:0"><button type="button" class="${isList?"":"on"}" data-mode="month" aria-pressed="${!isList}">Month</button><button type="button" class="${isList?"on":""}" data-mode="list" aria-pressed="${isList}">List</button></div>`;
  const tools = `${seg}<button class="btn" id="newActBtn">${icon("plus")} Activity</button><button class="btn" id="newMsBtn">${icon("plus")} Milestone</button>`;
  const body = `<div class="cal-filters">${chips}</div>
      ${CAL_LEGEND}
      ${isList ? listHtml : `<div class="cal-head"><span class="mlabel">${MONTHS[CAL.m]} ${CAL.y}</span>
        <div class="cal-nav"><button id="cprev" aria-label="Previous month">‹</button><button id="ctoday">Today</button><button id="cnext" aria-label="Next month">›</button></div></div>
      <div class="cal">${dow}${cells}</div>`}`;
  $("#main").innerHTML = head
    ? `<div class="scroll"><div class="doc">${head}<div class="cal-tools">${tools}</div>${body}</div></div>`
    : `<div class="topbar"><div><div class="crumbs">Across everything</div><h1 class="title">Calendar</h1></div>
      <div class="topbar-end">${tools}</div></div>
    <div class="scroll">${body}</div>`;
  $("#main").querySelectorAll("[data-mode]").forEach(s=>s.onclick=()=>{ CAL.mode=s.dataset.mode; again(); });
  if(!isList){ $("#cprev").onclick=()=>{ calShift(-1); again(); }; $("#cnext").onclick=()=>{ calShift(1); again(); }; $("#ctoday").onclick=()=>{ calToday(); again(); }; }
  $("#main").querySelectorAll(".kchip").forEach(c=>c.onclick=()=>{ CAL.filter=c.dataset.kf; again(); });
  $("#main").querySelectorAll("[data-ev]").forEach(el=>el.onclick=e=>{ e.stopPropagation(); try{showEventPopup(JSON.parse(el.dataset.ev));}catch(_){} });
  $("#main").querySelectorAll("[data-ev]").forEach(el=>el.onkeydown=e=>{ if(e.key==="Enter"||e.key===" "){ e.preventDefault(); el.click(); } });
  $("#main").querySelectorAll(".day[data-day]").forEach(el=>el.ondblclick=()=>navigate(`#/day/${el.dataset.day}`));
  $("#newActBtn").onclick=()=>navigate("#/activity/new",{date:iso(new Date()),from:"calendar"});
  $("#newMsBtn").onclick=()=>navigate("#/milestone/new");
}

// Pipeline rules (buckets, pills, labels, next step) live in content-view.js.
const { STAGE_GROUP, STATUS_PILL: STATUS_PILL_CLASS, statusLabel: plainStatus, nextActionFor } = ContentView;

// Carry out a post's next step. Review and Schedule only open the post (or its
// date editor); the rest change it on the server and resolve true so the
// caller re-renders.
async function runNextAction(post, profileSlug){
  const na = nextActionFor(post); if (!na) return false;
  const id = post.id;
  if (na.kind === "review") { navigate(`#/post/${id}`, {profileSlug}); return false; }
  if (na.kind === "schedule") { navigate(`#/post/${id}/edit`, {profileSlug}); return false; }
  try {
    if (na.kind === "brief") {
      toast("Writing via claude -p… (a few seconds)", true);
      await api(postUrl(id, profileSlug, "/brief"), {method:"POST"});
      toast("Draft ready ✓");
    } else {
      const status = na.kind === "publish" ? "published" : "planned";
      await jpost(postUrl(id, profileSlug, "/status"), {status});
      toast("✓ " + plainStatus(status));
    }
    return true;
  } catch (e) { toast("✗ " + e.message); return false; }
}

const PLATFORM_ICON = {instagram:"instagram",tiktok:"tiktok",x:"x-brand",linkedin:"linkedin",youtube:"youtube",facebook:"facebook"};
const platIcon = platform => icon(PLATFORM_ICON[platform] || "hash");
const PLAT_NAME = {instagram:"Instagram",tiktok:"TikTok",x:"X",linkedin:"LinkedIn",youtube:"YouTube",facebook:"Facebook"};
const KIND_NAME = {post:"Post",experiment:"Experiment",milestone:"Milestone",activity:"Activity",feature:"Feature"};
const KIND_ICON = {post:"doc",experiment:"flask",milestone:"flag",activity:"clock",feature:"layers"};
const kindIcon = kind => icon(KIND_ICON[kind] || "doc");
// one calendar/day card, shared by the List view and the per-day view
function calCard(r){
  const isPost = r.kind==="post";
  const tone = isPost ? STATUS_PILL_CLASS[r.status]||"idea" : r.kind;
  const label = isPost ? plainStatus(r.status) : (KIND_NAME[r.kind]||r.kind);
  return `<div class="post postcard calcard" data-ev='${esc(JSON.stringify({...r,title:(r.title||"").slice(0,80)}))}'>
    <div class="pc-top"><span class="plat tone-${esc(tone)}">${esc(label)}</span></div>
    <div class="t">${r.time?`<span class="cal-time">${esc(r.time)}-${esc(r.time_end||"")}</span>`:""}${esc(r.title||r.kind)}</div>
    <div class="pc-sub">${esc(r.entity_name||r.kind)}</div></div>`;
}
const CAL_LEGEND = `<div class="cal-legend">
  <span class="lg-grp">Posts</span>
  <span class="lg"><i class="tone-idea"></i>Idea</span>
  <span class="lg"><i class="tone-draft"></i>Draft</span>
  <span class="lg"><i class="tone-ready"></i>Ready</span>
  <span class="lg"><i class="tone-published"></i>Published</span>
  <span class="lg-sep"></span>
  <span class="lg-grp">Type</span>
  <span class="lg"><i class="tone-experiment"></i>Experiment</span>
  <span class="lg"><i class="tone-milestone"></i>Milestone</span>
  <span class="lg"><i class="tone-activity"></i>Activity</span>
  <span class="lg"><i class="tone-feature"></i>Feature</span>
</div>`;
// full-screen list of a single day's scheduled items (double-click a calendar day).
// Rows navigate straight to the item — no intermediate detail card.
function dayItemGo(r){
  if(r.kind==="post"&&r.ref_id) return ()=>navigate(`#/post/${r.ref_id}`,{profileSlug:r.entity_slug});
  if(r.kind==="experiment") return ()=>navigate(`#/project/${r.entity_slug}/experiments`);
  if(r.kind==="feature") return ()=>navigate(`#/project/${r.entity_slug}/product`);
  if(r.kind==="activity") return ()=>navigate("#/operations");
  return ()=>navigate("#/calendar");
}
// clicking a calendar event opens a popup sheet (not an inline card)
function showEventPopup(r){
  const openLabel = r.kind==="post" ? "Open post →" : r.kind==="experiment" ? "Open experiment →"
    : r.kind==="feature" ? "Open roadmap →" : r.kind==="activity" ? "Open operations →" : null;
  const bg=document.createElement("div"); bg.className="popup-bg";
  bg.innerHTML=`<div class="popup" id="ev-popup">
    <button class="popup-close" data-close>×</button>
    <h3>${esc(r.title||r.kind)}</h3>
    <div class="meta">
      <span class="mk">Kind</span><span class="mv">${esc(KIND_NAME[r.kind]||r.kind)}</span>
      ${r.entity_name?`<span class="mk">Where</span><span class="mv">${esc(r.entity_name)}</span>`:""}
      ${r.date?`<span class="mk">Date</span><span class="mv">${esc(r.date)}</span>`:""}
      ${r.status?`<span class="mk">Status</span><span class="mv">${esc(r.status)}</span>`:""}
    </div>
    <div class="pacts">${openLabel?`<button class="btn primary" data-go>${openLabel}</button>`:""}<button class="btn" data-close2>Close</button></div>
  </div>`;
  document.body.appendChild(bg);
  const close=()=>bg.remove();
  bg.onclick=e=>{ if(e.target===bg) close(); };
  bg.querySelector("#ev-popup").onclick=e=>e.stopPropagation();
  bg.querySelector("[data-close]").onclick=close;
  bg.querySelector("[data-close2]").onclick=close;
  const go=bg.querySelector("[data-go]");
  if(go){ const nav=dayItemGo(r); go.onclick=()=>{ close(); nav(); }; }
  document.addEventListener("keydown", function esc(e){ if(e.key==="Escape"){ close(); document.removeEventListener("keydown",esc); } });
}
async function renderDay(dateStr){
  const stillOn = routeGuard();
  const all = await api("/api/timeline").catch(()=>[]);
  if (!stillOn()) return;
  const items = all.filter(r=>r.date===dateStr).sort((a,b)=>(a.kind||"").localeCompare(b.kind||""));
  const label = new Date(dateStr+"T00:00:00").toLocaleDateString(undefined,{weekday:"long",month:"long",day:"numeric",year:"numeric"});
  const body = items.length
    ? `<div class="list">${items.map((r,i)=>{
        return `<div class="arow tone-${esc(r.kind)}" data-day-row="${i}"><span class="stripe"></span>
          <span class="ig">${kindIcon(r.kind)}</span>
          <span class="body"><span class="t">${esc(r.title||r.kind)}</span><span class="m">${esc(KIND_NAME[r.kind]||r.kind)}${r.entity_name?` · ${esc(r.entity_name)}`:""}${r.status?` · ${esc(r.status)}`:""}</span></span>
          <span class="act">${r.kind==="post"?"Open post":"Open"}</span></div>`;
      }).join("")}</div>`
    : `<div class="sec-empty"><p>Nothing scheduled for this day.</p></div>`;
  $("#main").innerHTML=`<div class="topbar"><div><div class="crumbs"><a id="dayBack" class="text-link">Calendar</a> &nbsp;›&nbsp; <b>${esc(label)}</b></div>
      <h1 class="title" style="margin-top:6px">${esc(label)}</h1></div>
      <div style="margin-left:auto;display:flex;gap:8px">
        <button class="btn" id="dayAct">${icon("plus")} Activity</button>
        <button class="btn" id="dayBackBtn">← Calendar</button></div></div>
    <div class="scroll"><p class="lead">${items.length} item${items.length===1?"":"s"} scheduled for this day.</p>${body}</div>`;
  $("#dayBack").onclick=()=>navigate("#/calendar");
  $("#dayBackBtn").onclick=()=>navigate("#/calendar");
  $("#dayAct").onclick=()=>navigate("#/activity/new",{date:dateStr,from:"calendar"});
  items.forEach((r,i)=>{ const el=$("#main").querySelector(`[data-day-row="${i}"]`); if(el) el.onclick=dayItemGo(r); });
}
const PROFILE_SCROLL = {};  // slug -> last scrollTop of the post list, so back-navigation restores position
const PROFILE_FILTER = {};  // slug -> selected post filter, so async refreshes do not reset the active tab
const PROFILE_CHAN = {};    // slug -> selected channel filter, same reason
// Profile filter chips: [key, label]. Scheduled/Unscheduled cut by date; the
// rest are ContentView buckets.
const PROFILE_FILTERS = [["scheduled", "Scheduled"], ["all", "All"], ["ideas", "Ideas"], ["drafts", "Drafts"],
  ["ready", "Ready"], ["published", "Published"], ["unscheduled", "Unscheduled"]];
const unscheduled = p => p.status !== "published" && !p.date;
const inProfileFilter = (p, f) => f === "unscheduled" ? unscheduled(p)
  : f === "scheduled" ? !!p.date
  : f === "all" || STAGE_GROUP[p.status] === f;

// The full profile page: one profile card (header with every profile action,
// channel filters, status filters) over the shared post rows, with bulk select.
async function renderProfile(slug, initChanFilter){
  CURRENT_PROFILE_SLUG = slug;
  const stillOn = routeGuard();
  const [posts, profData] = await Promise.all([
    api(`/api/profile/${slug}/posts`),
    api(`/api/profile/${slug}`),
    ensureIdRegistry(),
  ]);
  if (!stillOn()) return;
  const profile = contentProjects().flatMap(p => p.profiles).find(pr => pr.slug === slug)
    || { slug, name: profData.name, channels: [] };
  const channels = profile.channels || [];
  let FILTER = PROFILE_FILTER[slug] || "all";
  let CHAN_FILTER = initChanFilter || PROFILE_CHAN[slug] || null;
  const matchFilter = p => inProfileFilter(p, FILTER) && (!CHAN_FILTER || (p.channels || []).includes(CHAN_FILTER));
  const SELECTED = new Set();  // post ids ticked for bulk actions
  const actions = `<button class="btn sm" id="addIdea">${icon("plus")} Add idea</button>
    <button class="btn sm primary" id="genIdeas">${icon("zap")} Generate ideas</button>
    <details class="profile-more"><summary class="btn sm ghost" title="More profile actions" aria-label="More profile actions">${icon("more")}</summary>
      <div class="profile-more-menu"><button id="setupBtn">Setup</button><button id="logPosted">Log posted</button><button id="writeAll">Write all ideas</button></div></details>`;
  const chanPills = channels.map(ch => `<span class="chan-pill-wrap${CHAN_FILTER === ch.slug ? " on" : ""}">
      <button class="chan-pill${CHAN_FILTER === ch.slug ? " on" : ""}" data-cf="${esc(ch.slug)}">${platIcon(ch.platform)}${titledWithId(PLAT_NAME[ch.platform] || ch.platform)}${ch.handle ? `<span class="chan-handle">${esc(ch.handle)}</span>` : ""}</button>
      <button class="chan-gear" data-cg="${esc(ch.slug)}" title="Channel setup" aria-label="Channel setup">${icon("gear")}</button></span>`).join("");
  const count = f => posts.filter(p => inProfileFilter(p, f)).length;
  $("#main").innerHTML = `<div class="scroll"><div class="doc">
    <section class="pf pf-page">
      ${profileHeadHtml(profile, { chips: false, sub: profData.topic ? `<span class="profile-topic">${esc(profData.topic)}</span>` : "", end: `<div class="profile-actions">${actions}</div>` })}
      <div class="pf-tools">
        <div class="profile-channels">${chanPills}<button class="profile-text-btn" id="addChanBtn">${icon("plus")} Add channel</button></div>
        <div class="profile-list-head"><span class="profile-count">${plural(posts.length, "post")}</span><div class="filters">
          ${PROFILE_FILTERS.map(([k, label]) => `<button type="button" class="chip${FILTER === k ? " on" : ""}" data-f="${k}" aria-pressed="${FILTER === k}">${label} <span class="n">${count(k)}</span></button>`).join("")}
        </div></div>
        <div id="selbar"></div>
      </div>
      <div id="list"></div>
    </section></div></div>`;

  function drawSelBar(){
    const bar = $("#selbar"); if(!bar) return;
    const visible = posts.filter(matchFilter);
    // prune selections no longer visible so the count is honest
    [...SELECTED].forEach(id=>{ if(!visible.some(p=>p.id===id)) SELECTED.delete(id); });
    if(!SELECTED.size){ bar.innerHTML=""; return; }
    bar.innerHTML=`<div class="selbar"><b>${SELECTED.size} selected</b>
      <button class="btn sm" id="selAll">Select all ${visible.length}</button>
      <button class="btn sm ghost" id="selClear">Clear</button>
      <button class="btn sm danger-btn" id="selDel">Delete ${SELECTED.size}</button></div>`;
    $("#selAll").onclick=()=>{ visible.forEach(p=>SELECTED.add(p.id)); drawList(); };
    $("#selClear").onclick=()=>{ SELECTED.clear(); drawList(); };
    $("#selDel").onclick=()=>renderConfirmBulkDelete([...SELECTED],slug);
  }

  function drawList(){
    const list = ContentView.sortPosts(posts.filter(matchFilter));
    const el = $("#list");
    drawSelBar();
    el.innerHTML = list.map(p => postRowHtml(p, channels, { selectable: true, selected: SELECTED.has(p.id) })).join("")
      || `<div class="empty">Nothing here. Add an idea or generate a batch.</div>`;
    el.querySelectorAll("[data-sel]").forEach(b=>b.onclick=e=>{ e.stopPropagation();
      b.checked ? SELECTED.add(b.dataset.sel) : SELECTED.delete(b.dataset.sel);
      b.closest(".post-row")?.classList.toggle("sel",b.checked); drawSelBar(); });
    el.querySelectorAll("[data-act]").forEach(b=>b.onclick=()=>doNext(b.dataset.act));
    el.querySelectorAll("[data-edit]").forEach(b=>b.onclick=()=>navigate(`#/post/${b.dataset.edit}/edit`,{profileSlug:slug}));
    el.querySelectorAll("[data-view]").forEach(b=>b.onclick=()=>navigate(`#/post/${b.dataset.view}`,{profileSlug:slug}));
  }
  function byId(id){ return posts.find(p=>p.id===id)||{}; }
  async function doNext(id){
    if(!await runNextAction(byId(id), slug)) return;
    if(onProfileList(slug)) renderProfile(slug); renderRail(); }

  $("#main").querySelectorAll(".chip").forEach(c=>c.onclick=()=>{ FILTER=c.dataset.f; PROFILE_FILTER[slug] = FILTER;
    $("#main").querySelectorAll(".chip").forEach(x=>{ const on=x===c; x.classList.toggle("on",on); x.setAttribute("aria-pressed",String(on)); }); drawList(); });
  $("#main").querySelectorAll(".chan-pill").forEach(p=>p.onclick=()=>{
    CHAN_FILTER = PROFILE_CHAN[slug] = CHAN_FILTER===p.dataset.cf ? null : p.dataset.cf;
    $("#main").querySelectorAll(".chan-pill").forEach(x=>x.classList.toggle("on",x.dataset.cf===CHAN_FILTER));
    $("#main").querySelectorAll(".chan-pill-wrap").forEach(x=>x.classList.toggle("on",x.querySelector(".chan-pill")?.dataset.cf===CHAN_FILTER));
    drawList(); });
  $("#main").querySelectorAll(".chan-gear").forEach(btn=>btn.onclick=e=>{
    e.stopPropagation(); navigate(`#/channel/${btn.dataset.cg}/setup`,{profileSlug:slug});
  });
  $("#writeAll").onclick=()=>writeAllIdeas(slug);
  $("#addChanBtn").onclick=e=>{ e.stopPropagation(); openNewChannel(slug); };
  $("#setupBtn").onclick=()=>navigate(`#/profile/${slug}/setup`);
  $("#addIdea").onclick=()=>navigate(`#/profile/${slug}/add`);
  $("#logPosted").onclick=()=>navigate(`#/profile/${slug}/log`);
  $("#genIdeas").onclick=()=>navigate(`#/profile/${slug}/generate`);
  drawList();

  const scrollEl = $("#main .scroll");
  if(scrollEl){
    if(PROFILE_SCROLL[slug]!=null) scrollEl.scrollTop = PROFILE_SCROLL[slug];
    scrollEl.addEventListener("scroll", ()=>{ PROFILE_SCROLL[slug]=scrollEl.scrollTop; });
  }
}

// Write every idea-stage post into a full brief, ONE AT A TIME, refreshing the
// list after each so drafts appear as they land (instead of all at the end).
// Each brief is a Sonnet `claude -p` job (~10-15s); the endpoint re-indexes per
// call, so a re-render reflects the new Draft immediately.
let _writingAll = false;
async function writeAllIdeas(slug){
  if(_writingAll) return;
  const isIdea = p => p.status==="planned" || p.status==="approved_slot";
  let done = 0;
  _writingAll = true;
  try{
    while(true){
      const posts = await api(`/api/profile/${slug}/posts`);
      const left = posts.filter(isIdea);
      const next = left[0];
      if(!next){ toast(done? `All ideas written ✓ (${done})` : "No ideas to write — generate some first"); break; }
      toast(`✍ Writing briefs… ${left.length} left (Sonnet, ~15s each)`, true);
      try{ await api(postUrl(next.id,slug,"/brief"),{method:"POST"}); }
      catch(e){ toast("✗ stopped: "+e.message); break; }
      done++;
      if(onProfileList(slug)) await renderProfile(slug);     // the just-written post now shows as a Draft
    }
  } finally {
    _writingAll = false;
    renderRail();
  }
}

function selectProfileSetup(slug){ navigate(`#/profile/${slug}/setup`); }

async function renderProfileSetup(slug){
  CURRENT_PROFILE_SLUG = slug;
  const [profData, specsRes, voicesRes, platformsRes] = await Promise.all([
    api(`/api/profile/${slug}`),
    api(`/api/profile/${slug}/brief-specs`),
    api(`/api/profile/${slug}/voices`),
    api(`/api/profile/${slug}/platforms`),
    ensureIdRegistry(),
  ]);
  const profName = profData.name||slug;
  const setupTabId = composedIdOnly(OSID.tabProf(slug, "setup"));
  const platformOpts = ["all", ...(platformsRes.platforms||[])];

  function row(kind, item){ // kind: "voice" | "brief"
    const composedId = kind==="voice" ? composedIdOnly(OSID.profVoice(slug, item.id)) : composedIdOnly(OSID.profBriefSpec(slug, item.id));
    // The dropdown only lists single platforms + "all", but the backend allows
    // a comma list (e.g. "instagram,tiktok"). If the stored tag isn't one of
    // the listed options, add it as its own option so Save can't silently
    // downgrade it to "all" just because the user never touched the dropdown.
    const knownOpts = item.platforms && platformOpts.includes(item.platforms) ? platformOpts : [...platformOpts, item.platforms].filter(Boolean);
    const opts = knownOpts.map(p=>`<option value="${esc(p)}" ${item.platforms===p?"selected":""}>${esc(p)}</option>`).join("");
    return `<div class="setup-row" data-kind="${kind}" data-id="${esc(item.id)}">
      <div class="setup-row-head">
        ${flabel(item.id, composedId)}
        <div class="setup-row-actions">
          <select class="setup-platform">${opts}</select>
          <button class="btn danger-btn setup-delete">Delete</button>
        </div>
      </div>
      <textarea class="setup-text">${esc(item.text||"")}</textarea>
    </div>`;
  }

  $("#main").innerHTML = `${pageHeader("Profile setup", profName, `<button class="btn danger-btn" id="delProfBtn">Delete profile</button><button class="btn primary" id="saveProfBtn">Save</button>`, setupTabId || OSID.prof(slug))}
    <div class="scroll">
      <div class="form-shell">
        <div class="setup-profile-grid">
          <div>
            ${flabel("Display name")}
            <input class="setup-input" id="ps-name" value="${esc(profName)}">
          </div>
          <div>
            ${flabel("Topic / niche")}
            <input class="setup-input" id="ps-topic" value="${esc(profData.topic||"")}" placeholder="e.g. Weekly tips for home cooks">
          </div>
        </div>

        <div class="setup-section-head">
          <div>${flabel("Brand voice & tone")}</div>
          <button class="btn" id="addVoiceBtn">+ Add voice</button>
        </div>
        <p class="setup-help">Describe how this brand speaks. Add a second voice if you want a distinct one for specific platforms — nothing auto-switches between them, you pick which to use each time you generate.</p>
        <div id="voiceRows">${voicesRes.voices.map(v=>row("voice", v)).join("")}</div>

        <div class="setup-section-head spaced">
          <div>${flabel("Post brief spec")}</div>
          <button class="btn" id="addBriefBtn">+ Add brief-spec</button>
        </div>
        <p class="setup-help">Per-profile output rules for new posts. Changing one does not alter briefs already written. Add a second one if you want separate rules for a platform — selection is always manual.</p>
        <div id="briefRows">${specsRes.specs.map(s=>row("brief", s)).join("")}</div>
      </div>
    </div>`;
  wireIdChips($("#main"));

  $("#addVoiceBtn").onclick = async()=>{
    try{ await jpost(`/api/profile/${slug}/voices`, {text:"", platforms:"all"}); renderProfileSetup(slug); }
    catch(e){ toast("✗ "+e.message); }
  };
  $("#addBriefBtn").onclick = async()=>{
    try{ await jpost(`/api/profile/${slug}/brief-specs`, {text:"", platforms:"all"}); renderProfileSetup(slug); }
    catch(e){ toast("✗ "+e.message); }
  };
  $$(".setup-delete").forEach(btn=>{
    btn.onclick = async()=>{
      const rowEl = btn.closest(".setup-row");
      const kind = rowEl.dataset.kind, id = rowEl.dataset.id;
      const path = kind==="voice" ? `voices/${id}/delete` : `brief-specs/${id}/delete`;
      try{ await jpost(`/api/profile/${slug}/${path}`, {}); renderProfileSetup(slug); }
      catch(e){ toast("✗ "+e.message); }
    };
  });

  $("#saveProfBtn").onclick = async()=>{
    const profile={name:$("#ps-name").value, topic:$("#ps-topic").value};
    try{
      await jpost(`/api/profile/${slug}/update`, profile);
      for(const rowEl of $$(".setup-row")){
        const kind = rowEl.dataset.kind, id = rowEl.dataset.id;
        const text = rowEl.querySelector(".setup-text").value;
        const plat = rowEl.querySelector(".setup-platform").value;
        const path = kind==="voice" ? `voices/${id}/update` : `brief-specs/${id}/update`;
        await jpost(`/api/profile/${slug}/${path}`, {text, platforms:plat});
      }
      toast("Saved ✓"); renderRail();
    }
    catch(e){ toast("✗ "+e.message); }
  };
  $("#delProfBtn").onclick = ()=>renderConfirmDeleteProfile(slug);
}

async function renderChannelGuidelines(slug){
  $("#main").innerHTML = `${pageHeader("Channel guidelines", slug, `<button class="btn" id="refineBtn">${icon("zap")} Refine with AI</button><button class="btn primary" id="saveBtn">Save</button>`, OSID.chan(slug))}
    <div class="help">Injected into every generation for this channel</div>
    <div class="scroll">
      <p class="help">Use <code>## General</code> + per-platform sections. These guidelines are injected into every generation for this channel.</p>
      <textarea id="glText" class="code-editor" rows="22" placeholder="Add guidelines here…"></textarea>
    </div>`;
  try{
    const d = await api(`/api/channel/${slug}/guidelines`);
    const t = $("#glText"); if(t) t.value = d.text||"";
  }catch(e){ toast("Could not load guidelines: "+e.message); }
  $("#saveBtn").onclick = async()=>{
    const text = $("#glText").value;
    try{ await api(`/api/channel/${slug}/guidelines`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text})}); toast("Guidelines saved ✓"); }
    catch(e){ toast("✗ "+e.message); }
  };
  $("#refineBtn").onclick = async()=>{
    const btn = $("#refineBtn"), t = $("#glText");
    btn.textContent = "refining…"; btn.disabled = true;
    try{
      const d = await api(`/api/channel/${slug}/guidelines/refine`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:t.value})});
      t.value = d.refined;
      toast("Refined — review and Save when ready");
    }catch(e){ toast("✗ "+e.message); }
    finally{ btn.innerHTML = `${icon("zap")} Refine with AI`; btn.disabled = false; }
  };
}

// ── Brief content renderer (shared by post detail + revise pages) ───────────

// "cover_overlay" → "Cover overlay". Field labels come from the brief itself.
function humanizeKey(k){ return String(k).replace(/[_-]+/g," ").replace(/^\w/,c=>c.toUpperCase()); }

function sentenceCase(s){
  const t=String(s||"").trim();
  if(!t) return t;
  const words=t.split(/\s+/), first=words[0]||"";
  if(first.length>=2&&first.length<=4&&first===first.toUpperCase()&&/^[A-Z]+$/.test(first)){
    const rest=words.slice(1).join(" ").toLowerCase();
    return rest?first+" "+rest:first;
  }
  return t.charAt(0).toUpperCase()+t.slice(1).toLowerCase();
}

function isSlideOverlayItem(o){
  return o&&typeof o==="object"&&("overlay" in o||"slide" in o);
}

function renderSlideOverlayList(items, postId, opts = {}){
  const rows = items.map((o, i) => {
    const n = o.slide ?? (i + 1);
    const text = o.overlay ?? "";
    const fld = OSID.briefFld(postId, `slide-${n}`);
    return `<div style="display:flex;align-items:flex-start;gap:8px">`
      + `<span class="slide-n">${esc(String(n))}</span>`
      + `<div style="flex:1">`
      + `<div style="margin-bottom:4px">${sectionIdChip(fld)}</div>`
      + `<div class="pre-box">${esc(text)}</div>`
      + `</div></div>`;
  }).join("");
  const addBtn = opts.showAdd
    ? `<button type="button" class="btn" id="pd-add-slide">${icon("plus")} Slide</button>`
    : "";
  return `<div style="display:flex;flex-direction:column;gap:8px">${rows}${addBtn}</div>`;
}

function renderGenPromptList(prompts, postId){
  return `<div style="display:flex;flex-direction:column;gap:10px">` + prompts.map((text, i) => {
    const n = i + 1;
    const fld = `gen-prompt-${n}`;
    const chipId = OSID.briefFld(postId, fld);
    return `<div style="display:flex;gap:10px;align-items:flex-start">`
      + `<span class="slide-n">${esc(String(n))}</span>`
      + `<div style="flex:1">`
      + `<div style="margin-bottom:4px">${sectionIdChip(chipId)}</div>`
      + `<div class="pre-box">${esc(text)}</div>`
      + `</div></div>`;
  }).join("") + `</div>`;
}

// Render ONE brief value by its shape — no hardcoded field names. This is what
// makes each profile's brief render its OWN output: whatever fields that
// profile's brief-spec produced get shown, in authored order, nothing assumed.
function renderBriefValue(v){
  if(v==null||v==="") return "";
  if(Array.isArray(v)){
    if(!v.length) return "";
    if(typeof v[0]==="object"&&v[0]!==null){
      if(v.every(isSlideOverlayItem)) return renderSlideOverlayList(v);
      return `<div style="display:flex;flex-direction:column;gap:6px">`+v.map(o=>
        `<div class="pre-box">`
        +Object.entries(o).filter(([,val])=>val!=null&&val!=="")
          .map(([kk,val])=>`<b>${esc(humanizeKey(kk))}:</b> ${esc(Array.isArray(val)?val.join(" · "):val)}`).join("&nbsp; · &nbsp;")
        +`</div>`).join("")+`</div>`;
    }
    return `<div class="accent-text">${v.map(esc).join(" · ")}</div>`;
  }
  if(typeof v==="object"){                              // nested object, e.g. visual_brief
    return Object.entries(v).filter(([,val])=>val!=null&&val!=="").map(([kk,val])=>
      `<div style="font-size:12.5px;line-height:1.55;margin-bottom:4px"><b>${esc(humanizeKey(kk))}:</b> ${renderBriefValue(val)}</div>`
    ).join("");
  }
  return `<div class="pre-box">${esc(v)}</div>`;
}

// Identity fields stored on the brief JSON but shown elsewhere in the post UI.
const BRIEF_UI_SKIP = new Set(["id", "channels"]);

function briefSect(h, b, fldId){
  const chip = fldId ? sectionIdChip(fldId) : "";
  return `<div style="margin-top:16px">
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px">
      <div class="eyebrow">${esc(h)}</div>${chip}
    </div>${b}</div>`;
}

function renderBriefEditField(key, value, postId){
  const label = humanizeKey(key);
  const fldId = OSID.briefFld(postId, key);
  if (key === "slide_overlays" && Array.isArray(value) && value.every(isSlideOverlayItem)) {
    return value.map((o, i) => {
      const n = o.slide ?? (i + 1);
      return `${flabel(`${label} ${n}`)}${fta(
        `brief.slide.${i}`, o.overlay || "", 4,
        `data-brief-field="slide_overlays" data-brief-idx="${i}"`,
        OSID.briefFld(postId, `slide-${n}`),
      )}`;
    }).join("");
  }
  if (key === "gen_prompts" && Array.isArray(value) && value.length && typeof value[0] === "string") {
    return value.map((text, i) => `${flabel(`${label} ${i + 1}`)}${fta(
      `brief.gen.${i}`, text, 5,
      `data-brief-field="gen_prompts" data-brief-idx="${i}"`,
      OSID.briefFld(postId, `gen-prompt-${i + 1}`),
    )}`).join("");
  }
  if (typeof value === "string" || value == null || typeof value === "number") {
    const text = value == null ? "" : String(value);
    const rows = text.length > 140 ? 6 : text.includes("\n") ? 5 : 3;
    return `${flabel(label)}${fta(`brief.${key}`, text, rows, `data-brief-field="${esc(key)}"`, fldId)}`;
  }
  if (Array.isArray(value) && value.every(v => typeof v === "string")) {
    return `${flabel(label)}${fta(
      `brief.${key}`, value.join("\n"), Math.max(3, value.length + 1),
      `data-brief-field="${esc(key)}" data-brief-type="lines"`, fldId,
    )}`;
  }
  return `${flabel(label)}${fta(
    `brief.${key}`, JSON.stringify(value, null, 2), 8,
    `data-brief-field="${esc(key)}" data-brief-type="json"`, fldId,
  )}`;
}

function renderBriefEditSection(brief, postId){
  if (!brief || brief._error) return "";
  const fields = Object.entries(brief)
    .filter(([k]) => !k.startsWith("_") && !BRIEF_UI_SKIP.has(k))
    .map(([k, v]) => renderBriefEditField(k, v, postId))
    .join("");
  if (!fields) return "";
  const brId = sectionIdChip(OSID.brief(postId));
  return `<div class="section-split">
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:16px">
      <div class="eyebrow">Brief</div>${brId}
    </div>${fields}</div>`;
}

function briefFromEditForm(root, originalBrief){
  const out = JSON.parse(JSON.stringify(originalBrief || {}));
  root.querySelectorAll("[data-brief-field]:not([data-brief-idx])").forEach(el => {
    const key = el.dataset.briefField;
    const type = el.dataset.briefType;
    if (type === "json") {
      const raw = el.value.trim();
      if (!raw) { delete out[key]; return; }
      try { out[key] = JSON.parse(raw); }
      catch { throw new Error(`Invalid JSON in ${humanizeKey(key)}`); }
      return;
    }
    if (type === "lines") {
      const lines = el.value.split("\n").map(s => s.trim()).filter(Boolean);
      if (lines.length) out[key] = lines;
      else delete out[key];
      return;
    }
    const v = el.value.trim();
    if (v) out[key] = v;
    else delete out[key];
  });
  if (Array.isArray(out.slide_overlays)) {
    const slides = out.slide_overlays.map((item, i) => ({ ...item }));
    root.querySelectorAll('[data-brief-field="slide_overlays"]').forEach(el => {
      const i = +el.dataset.briefIdx;
      if (!slides[i] || typeof slides[i] !== "object") return;
      slides[i] = { ...slides[i], overlay: el.value };
    });
    out.slide_overlays = slides;
  }
  if (Array.isArray(out.gen_prompts)) {
    const prompts = [...out.gen_prompts];
    root.querySelectorAll('[data-brief-field="gen_prompts"]').forEach(el => {
      const i = +el.dataset.briefIdx;
      if (i < 0 || i >= prompts.length) return;
      prompts[i] = el.value;
    });
    out.gen_prompts = prompts;
  }
  return out;
}

// Schema-agnostic: render exactly the fields the profile's brief contains.
function renderBriefBody(slot, brief, n, postId){
  let body="";
  if(slot.concept&&!brief) body+=briefSect("Concept",`<div style="font-size:13px;line-height:1.6">${esc(slot.concept)}</div>`);
  if(slot.notes) body+=briefSect("Notes",`<div style="font-size:13px;line-height:1.6;white-space:pre-wrap">${esc(slot.notes)}</div>`);
  if(slot.working_title&&!brief) body+=briefSect("Working title",`<div style="font-size:13px;line-height:1.6">${esc(slot.working_title)}</div>`);
  if(brief&&brief._error) body+=briefSect("Brief",`<div class="error-text">${esc(brief._error)}</div>`);
  else if(brief){
    const brId = postId ? OSID.brief(postId) : null;
    if(brId) body+=`<div style="display:flex;align-items:center;gap:8px;margin-top:16px;margin-bottom:8px;flex-wrap:wrap">
      <div class="eyebrow">Brief</div>${sectionIdChip(brId)}</div>`;
    for(const [k,v] of Object.entries(brief)){
      if(k.startsWith("_")||BRIEF_UI_SKIP.has(k)) continue;
      const shown=k==="cover_overlay"?sentenceCase(v):v;
      let html;
      if(k==="slide_overlays"&&Array.isArray(shown)&&shown.every(isSlideOverlayItem))
        html=renderSlideOverlayList(shown, postId, { showAdd: true });
      else if(k==="gen_prompts"&&Array.isArray(shown)&&shown.length&&typeof shown[0]==="string")
        html=renderGenPromptList(shown, postId);
      else html=renderBriefValue(shown);
      const fldId = postId ? OSID.briefFld(postId, k) : null;
      if(html) body+=briefSect(humanizeKey(k), html, fldId);
    }
  } else {
    body+=`<div class="empty">Not written yet${n&&n.kind==="brief"?` — click <b>${esc(n.label)}</b> to generate.`:"."}</div>`;
  }
  return body;
}

// ── Post detail (replaces showDetail modal) ──────────────────────────────────
async function renderPostDetail(id, profileSlug){
  const stillOn = routeGuard();
  let detail;
  try{
    [detail] = await Promise.all([api(postUrl(id,profileSlug)), ensureIdRegistry()]);
  }catch(e){ return toast("✗ "+e.message); }
  if (!stillOn()) return;
  const slot=detail.slot||{}, brief=detail.brief||null;
  CURRENT_PROFILE_SLUG = profileSlug || detail.profile_slug || null;
  CURRENT_POST = { id, slot, brief };
  const st=slot.status||"planned", na=nextActionFor({...slot, status:st});
  const title=slot.working_title||slot.pillar||id;
  const canRevise=["planned","approved_slot","briefed","approved"].includes(st);
  const postContent=PostCopy.formatPostContent(slot, brief);
  const meta=[["Format",slot.format],["Pillar",slot.pillar],["Objective",slot.objective]]
    .filter(([,v])=>v!=null&&v!=="").map(([k,v])=>metaPlain(k,v)).join("");
  const channels=(_TREE.flatMap(p=>p.profiles).find(pr=>pr.slug===CURRENT_PROFILE_SLUG)||{}).channels||[];
  const platforms=[...new Set((slot.channels||[]).map(sl=>channels.find(c=>c.slug===sl)).filter(Boolean))];
  // A draft is approved only here, explicitly; every other status gets its next step.
  const btns=[
    st==="briefed"?`<button class="btn primary" id="approvePost">${icon("check")} Approve</button>`
      : na?`<button class="btn primary" id="pd-next">${esc(na.label)}</button>`:"",
    `<button class="btn" id="pd-edit">Edit</button>`,
    canRevise?`<button class="btn" id="pd-revise">Revise</button>`:"",
    postContent?`<button class="btn ghost" id="pd-copy">Copy post</button>`:"",
    `<details class="profile-more"><summary class="btn ghost" title="More post actions" aria-label="More post actions">${icon("more")}</summary><div class="profile-more-menu"><button class="danger-btn" id="pd-del">Delete</button></div></details>`,
  ].filter(Boolean).join("");
  $("#main").innerHTML=`<div class="scroll"><div class="doc post-page">
      <header class="pp-head">
        <div class="pr-top"><span class="stp ${STATUS_PILL_CLASS[st]||"idea"}">${esc(plainStatus(st))}</span>${channelChips(platforms)}
          <span class="when">${icon("clock")}${esc(slot.date||"No date")}</span></div>
        <h1 class="pp-title">${esc(title)}</h1>
        <div class="pp-meta">${meta}${sectionIdChip(OSID.post(id))}</div>
        <div class="pp-actions">${btns}</div>
      </header>
      ${renderBriefBody(slot,brief,na,id)}</div></div>`;
  renderCanvasNav();   // the breadcrumb now knows the post's profile
  wireIdChips($("#main"));
  const addSlide=document.getElementById("pd-add-slide");
  if(addSlide) addSlide.onclick=async()=>{
    const overlay=prompt("Slide overlay (3 lines: show name / season+year / one-line description):");
    if(!overlay||!overlay.trim()) return;
    try{
      const out=await jpost(postUrl(id,profileSlug,"/slide/new"),{overlay:overlay.trim()});
      toast(`Slide ${out.slide} added · ${out.field_id||""}`);
      navigate(`#/post/${id}`,{profileSlug});
    }catch(e){ toast("✗ "+e.message); }
  };
  document.getElementById("pd-del").onclick=()=>renderConfirmDelete(id,profileSlug);
  document.getElementById("pd-edit").onclick=()=>navigate(`#/post/${id}/edit`,{profileSlug});
  const copyBtn=document.getElementById("pd-copy");
  if(copyBtn) copyBtn.onclick=()=>copyText(postContent,"Post copied ✓");
  const rdBtn=document.getElementById("pd-revise"); if(rdBtn) rdBtn.onclick=()=>navigate(`#/post/${id}/revise`,{profileSlug});
  const ap=document.getElementById("approvePost"); if(ap) ap.onclick=async()=>{
    ap.disabled=true;
    try{ await jpost(postUrl(id,profileSlug,"/status"),{status:"approved"}); toast("✓ Ready");
      navigate(`#/post/${id}`,{profileSlug}); }
    catch(e){ ap.disabled=false; toast("✗ "+e.message); }
  };
  const nb=document.getElementById("pd-next"); if(nb) nb.onclick=async()=>{
    nb.disabled=true;
    if(await runNextAction({...slot, id, status:st}, profileSlug)) navigate(`#/post/${id}`,{profileSlug});
    else nb.disabled=false;
  };
}

// ── Edit post (replaces rowMenu modal) ───────────────────────────────────────
async function renderEditPost(id, profileSlug){
  let detail; try{ detail=await api(postUrl(id,profileSlug)); }catch(e){ return toast("✗ "+e.message); }
  const slot=detail.slot||{}, brief=detail.brief||null;
  CURRENT_PROFILE_SLUG = profileSlug || detail.profile_slug || null;
  CURRENT_POST = { id, slot, brief };
  const profNode=_TREE.flatMap(p=>p.profiles).find(pr=>pr.slug===(profileSlug||detail.profile_slug))||{channels:[]};
  const chanHint=(profNode.channels||[]).map(c=>c.slug).join(", ")||"e.g. my-profile-tiktok";
  const crumb=profNode.name||profileSlug||"Back";
  const briefSection = brief && !brief._error ? renderBriefEditSection(brief, id) : "";
  // a "logged post" is one recorded via Log posted: published with no brief.
  // It has no concept/objective/format — show only what applies, plus notes.
  const isLogged = slot.status==="published" && !brief;
  const notesField = `${flabel("Notes")}${fta("notes",slot.notes||"",3,'placeholder="anything worth remembering about this post"')}`;
  const slotFields = isLogged
    ? `${flabel("Title")}${finput("working_title",slot.working_title||"",'placeholder="short internal label"')}
      ${flabel("Date posted")}${finput("date",slot.date||"",'type="date"')}
      ${flabel("Channels")}${fchannels(profNode.channels,(slot.channels||[]))}
      ${notesField}`
    : `${flabel("Title")}${finput("working_title",slot.working_title||"",'placeholder="short internal label"')}
      ${flabel("Concept")}${fta("concept",slot.concept||"",3,'placeholder="what this post does and why"')}
      ${flabel("Date")}<div style="display:flex;gap:8px;align-items:center">${finput("date",slot.date||"",'type="date"')}${slot.status!=="published"?`<button type="button" class="btn" id="ep-clear-date" style="flex:none">Clear date</button>`:""}</div>
      ${flabel("Format")}${finput("format",slot.format||"carousel",'placeholder="carousel | reel | short"')}
      ${flabel("Pillar")}${finput("pillar",slot.pillar||"")}
      ${flabel("Objective")}${finput("objective",slot.objective||"")}
      ${flabel("Channels")}${fchannels(profNode.channels,(slot.channels||[]))}
      ${notesField}
      ${briefSection}`;
  $("#main").innerHTML=`${pageHeader("Edit post",crumb,`<button class="btn danger-btn" id="ep-del">Delete</button><button class="btn primary" id="ep-save">Save</button>`, OSID.post(id))}
    <div class="scroll"><div class="fpage">
      <div class="eyebrow">${isLogged?"Logged post":"Slot"}</div>
      ${slotFields}
    </div></div>`;
  wireIdChips($("#main"));
  document.getElementById("ep-save").onclick=async()=>{
    const data=formVals($("#main"));
    data.channels=checkedChannels($("#main"));
    const payload={...data};
    if (brief && !brief._error) {
      try{ payload.brief=briefFromEditForm($("#main"), brief); }
      catch(e){ return toast("✗ "+e.message); }
    }
    try{ await api(postUrl(id,profileSlug,"/update"),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
      toast("Saved ✓");
      // pop the edit page off history so the post detail's back button returns
      // to where you came from (profile/calendar), not back into edit.
      history.back(); }
    catch(e){ toast("✗ "+e.message); }
  };
  document.getElementById("ep-del").onclick=()=>renderConfirmDelete(id,profileSlug);
  const clearDateBtn=document.getElementById("ep-clear-date");
  if(clearDateBtn) clearDateBtn.onclick=()=>{ $("#main input[name=date]").value=""; };
}

// ── Revise with AI ───────────────────────────────────────────────────────────
async function renderRevise(id){
  let detail; try{ detail=await api(`/api/post/${id}`); }catch(e){ return toast("✗ "+e.message); }
  const slot=detail.slot||{}, brief=detail.brief||null;
  const kind=brief?"draft":"idea", title=slot.working_title||slot.pillar||id;
  const profileSlug=detail.profile_slug||"";
  CURRENT_PROFILE_SLUG = profileSlug || null;
  CURRENT_POST = { id, slot, brief };
  $("#main").innerHTML=`${pageHeader("Revise with AI",title,`<button class="btn primary" id="rv-go">Revise</button>`, OSID.post(id))}
    <div class="scroll"><div class="fpage">
      <p class="help">
        Describe what should change in this ${kind}. The AI will apply your instruction and preserve everything else.
      </p>
      ${flabel("Instruction")}${fta("instruction","",4,'placeholder="e.g. punchier hook, caption under 200 chars, focus on 90s thrillers" required')}
    </div></div>`;
  document.getElementById("rv-go").onclick=async()=>{
    const btn=document.getElementById("rv-go"), instruction=$("#main textarea[name=instruction]").value.trim();
    if(!instruction) return toast("Enter an instruction first");
    btn.disabled=true; btn.textContent="Revising…"; toast("Revising via claude -p…",true);
    try{ await jpost(`/api/post/${id}/revise`,{instruction}); toast("Revised ✓");
      history.back(); }
    catch(e){ btn.disabled=false; btn.textContent="Revise"; toast("✗ "+e.message); }
  };
}

// ── New / edit project ───────────────────────────────────────────────────────
// One screen to a project ready to work: its name, its bots, the accounts they may use.
async function renderNewProject(){
  const stillOn = routeGuard();
  $("#main").innerHTML = `${settingsTop()}<div class="scroll"><form class="fpage" id="np">Loading…</form></div>`;
  const form = $("#np");
  const team = await api("/api/bots?ws=hq").catch(() => null);
  if (!stillOn()) return;
  const bots = (team?.bots || []).filter(b => !b.locked), leo = team?.bots.find(b => b.locked)?.name || "Leo";
  form.innerHTML = `
      ${flabel("Name")}${finput("name", "", 'placeholder="My project" required autocomplete="off" aria-label="Name"')}
      <h3>Bots</h3><p class="help">${bots.length ? `${esc(leo)} leads every new project. Tick the bots to switch on too, or add them later.` : "Could not load the bots. You can add them once the project exists."}</p>
      <div class="np-bots">${bots.map(b => `<label class="np-bot"><input type="checkbox" data-np-bot="${esc(b.id)}">${botAvatar(b)}<span><b>${esc(b.name)}</b><small>${esc(b.about)}</small></span></label>`).join("")}</div>
      <h3>Accounts</h3><div id="np-apps"><p class="help" role="status">Loading accounts…</p></div>
      <details class="bot-extra"><summary>More: folder, kind, status, short name</summary>
      ${localFolderField()}
      ${flabel("Kind")}${fsel("kind", [["venture", "Venture"], ["brand", "Brand"]], "venture")}
      ${flabel("Status")}${fsel("status", [["idea", "Idea"], ["prototype", "Prototype"], ["live", "Live"], ["revenue", "Revenue"]], "idea")}
      ${flabel("Priority")}${fsel("priority", [["primary", "Primary"], ["secondary", "Secondary"], ["experiment", "Experiment"]], "primary")}
      ${flabel("Short name, used in file names. It cannot change later")}${finput("slug", "", 'placeholder="my-project"')}</details>
      <div class="bot-save"><button class="btn primary" type="submit">Create project</button></div>`;
  form.querySelectorAll("details [name]").forEach(el => { const l = el.closest(".folder-link-control")?.previousElementSibling || el.previousElementSibling; if (l) el.setAttribute("aria-label", l.textContent.trim()); });
  wireLocalFolderControls(form);
  const { name, slug } = form.elements, boxes = [...form.querySelectorAll("[data-np-bot]")];
  name.oninput = () => { if (!slug.dataset.manual) slug.value = slugify(name.value); };
  slug.oninput = () => { slug.dataset.manual = slug.value ? "1" : ""; };
  name.focus({ preventScroll: true });
  let apps = {};
  form.onsubmit = async e => {
    e.preventDefault();
    const go = form.querySelector("[type=submit]");
    go.disabled = true;
    let ws;
    try { ws = (await jpost("/api/project/new", formVals(form))).slug || slug.value; }
    catch (err) { go.disabled = false; return toast("✗ " + err.message); }
    // The project exists from here on: what fails is named, and can be set on its page.
    const missed = [];
    for (const c of boxes) if (c.checked) {
      const id = c.dataset.npBot;
      try { await jpost(`/api/bots/${id}/active`, { ws, active: true }); } catch { missed.push(bots.find(b => b.id === id).name); }
    }
    for (const sel of form.querySelectorAll("[data-np-account]")) if (sel.value) {
      try { await saveUse(apps, { ws, bot: sel.value, account: sel.dataset.npAccount }, "write"); } catch { missed.push(sel.dataset.label); }
    }
    await window.Workspaces.switchTo(ws);
    toast(missed.length ? `Project created. Not set: ${missed.join(", ")}. Set it in the project's settings.` : "Project created ✓");
  };
  apps = await api("/api/integrations").catch(() => ({ error: true }));
  const box = $("#np-apps");
  if (!stillOn() || !box) return;
  const accounts = apps.accounts || [];
  box.innerHTML = apps.error ? `<p class="help">Could not load the accounts. You can set them once the project exists.</p>`
    : !accounts.length ? `<p class="help">No account is connected yet. You can connect one later in Apps.</p>`
    : `<p class="help">Who may use each account here. The bot asks you before it sends anything.</p>${accounts.map(a => {
      const label = `${appName(apps, a.toolkit)} · ${a.label || a.id}`;
      return `<div class="use-row"><span class="use-who">${appLogoHtml(a.toolkit, apps.apps_meta?.[a.toolkit])}<span>${esc(label)}</span></span>
        <select data-np-account="${esc(a.id)}" data-label="${esc(label)}" aria-label="Who may use ${esc(label)}"><option value="">Nobody</option>${(team?.bots || []).map(b => `<option value="${esc(b.id)}">${esc(b.name)}</option>`).join("")}</select></div>`; }).join("")}`;
  // A bot given an account is switched on too.
  box.querySelectorAll("[data-np-account]").forEach(sel => sel.onchange = () => {
    const c = boxes.find(x => x.dataset.npBot === sel.value);
    if (c && !c.checked) { c.checked = true; toast(`${sel.selectedOptions[0].textContent} will be on too`); }
  });
}

async function renderEditProject(slug){
  const stillOn = routeGuard();
  const logo = `<a class="text-link" id="ep2-logo" href="${esc(projectSettings(slug, "logo"))}">Change logo</a>`;
  $("#main").innerHTML = `${settingsTop()}<div class="scroll"><div class="fpage" id="project-overview">Loading project…</div></div>`;
  const box = $("#project-overview");
  if (slug === "hq") {
    box.innerHTML = `<h2>HQ</h2><p class="help">HQ coordinates all projects. People join individual projects, not HQ.</p>${logo}`;
    return;
  }
  let e;
  try { e = (await api(`/api/project/${encodeURIComponent(slug)}`)).entity; }
  catch (err) { box.textContent = err.message; return; }
  if (!stillOn()) return;
  if (!e) { box.textContent = "Project unavailable."; return; }
  box.innerHTML = `${sectionIdChip(OSID.proj(slug), {dropTabSuffix:true})}
      ${flabel("Name")}${finput("name",e.name||"",'required')}
      ${flabel("Kind")}${fsel("kind",[["venture","Venture"],["brand","Brand"]],e.subtype||"venture")}
      ${flabel("Priority")}${fsel("priority",[["primary","Primary"],["secondary","Secondary"],["experiment","Experiment"]],e.priority||"primary")}
      ${flabel("Status")}${fsel("status",[["idea","Idea"],["prototype","Prototype"],["live","Live"],["revenue","Revenue"]],e.status||"idea")}
      ${flabel("Hours / week")}${finput("hours_per_week",String(e.hours_per_week??0),'type="number" min="0"')}
      ${flabel("Folders")}<p class="help"><a class="text-link" href="${esc(projectSettings(slug, "folders"))}">Linked folders and access</a></p>
      ${flabel("Logo")}<p class="help">${logo}</p>
      <p class="help">Short name: <b>${esc(slug)}</b>. Files use it, so it cannot change.</p>
      <div class="bot-save"><button class="btn primary" id="ep2-save">Save</button><span class="edit-note" id="ep2-note" aria-live="polite"></span></div>
      <div class="fpage-end"><button class="btn danger-btn" id="ep2-del">Delete project</button></div>`;
  // Each field is named by the label drawn above it.
  box.querySelectorAll("[name]").forEach(el => { const l = el.previousElementSibling; if (l) el.setAttribute("aria-label", l.firstChild?.textContent.trim() || el.name); });
  const saved = keepDraft(`project:${slug}`, box, $("#ep2-note"));
  document.getElementById("ep2-save").onclick=async()=>{
    const data=formVals(box);
    if (!data.name.trim()) { toast("✗ A project needs a name"); return box.querySelector("[name=name]").focus(); }
    try{ await jpost(`/api/project/${slug}/update`,data); saved(); toast("Project updated ✓"); await renderRail();
      if (stillOn()) $(".settings-top .title").textContent = wsById(slug)?.name || slug; }
    catch(e){ toast("✗ "+e.message); }
  };
  document.getElementById("ep2-del").onclick=()=>renderConfirmDeleteProject(slug);

}

// ── Workspace logo ───────────────────────────────────────────────────────────
// The picked image is redrawn on a 256px canvas and sent as PNG: small, square,
// and free of camera metadata (EXIF location) whatever the source file held.
const LOGO_PX = 256;
function logoPng(file){
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      const c = document.createElement("canvas"); c.width = c.height = LOGO_PX;
      const k = Math.min(LOGO_PX / img.naturalWidth, LOGO_PX / img.naturalHeight);
      const w = img.naturalWidth * k, h = img.naturalHeight * k;
      c.getContext("2d").drawImage(img, (LOGO_PX - w) / 2, (LOGO_PX - h) / 2, w, h);
      resolve(c.toDataURL("image/png").split(",")[1]);
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("not an image this browser can read")); };
    img.src = url;
  });
}

async function renderWsLogo(id){
  const stillOn = routeGuard();
  const settings = STATE.view === "settings";
  if (!settings) {
    try {
      const data = await api("/api/workspaces");
      if (!stillOn()) return;
      _WORKSPACES = data.workspaces || _WORKSPACES;
    } catch { if (!stillOn()) return; }
  }
  const w = wsById(id);
  if (!w) { $("#main").innerHTML = `${pageHeader("Workspace logo", "Back")}<div class="scroll"><div class="fpage"><p class="help">Unknown workspace.</p></div></div>`; return; }
  const url = wsLogoUrl(w);
  $("#main").innerHTML = `${settings ? settingsTop() : pageHeader("Workspace logo", w.name)}
    <div class="scroll"><div class="fpage">
      <div class="logo-edit">
        ${url ? `<img class="logo-preview" src="${esc(url)}" alt="">` : `<span class="logo-preview t-${hueFor(w.id)}" aria-hidden="true">${esc(wsBadge(w))}</span>`}
        <div class="logo-actions">
          <label class="btn primary">${icon("plus")} Upload image<input type="file" id="logo-file" accept="image/png,image/jpeg,image/webp" hidden></label>
          ${w.logo ? `<button class="btn" id="logo-remove">${w.id === "hq" ? "Use the Leo Bot logo" : "Remove"}</button>` : ""}
        </div>
      </div>
      <p class="help">PNG, JPEG or WebP. Shown in the workspace bar and at the top of the sidebar, resized to ${LOGO_PX}px square. ${w.id === "hq" ? "Without one, HQ shows the Leo Bot logo." : "Without one, the project shows its initials."}</p>
    </div></div>`;
  const done = async msg => { toast(msg); await renderRail(); if (stillOn()) renderWsLogo(id); };
  $("#logo-file").onchange = async e => {
    const file = e.target.files?.[0]; if (!file) return;
    try { await jpost("/api/workspace-logo", { ws: w.id, data: await logoPng(file) }); await done("Logo updated ✓"); }
    catch (err) { toast("✗ " + err.message); }
  };
  $("#logo-remove")?.addEventListener("click", async () => {
    try { await jpost("/api/workspace-logo/remove", { ws: w.id }); await done("Logo removed"); }
    catch (err) { toast("✗ " + err.message); }
  });
}

// ── Profile picture: upload an image or pick an icon and a color ────────────
async function renderAvatar(){
  await loadAvatars();
  const me = myAvatarId(), name = _ME.name || "You", cur = _AVATARS[me];
  const preset = cur?.icon ? cur : null;
  $("#main").innerHTML = `${pageHeader("Profile picture", "Back")}
    <div class="scroll"><div class="fpage">
      <div class="logo-edit">
        ${userAvatar(me, name, "av-xl")}
        <div class="logo-actions">
          <label class="btn primary">${icon("plus")} Upload image<input type="file" id="av-file" accept="image/png,image/jpeg,image/webp" hidden></label>
          ${cur ? `<button class="btn" id="av-remove">Use my initial</button>` : ""}
        </div>
      </div>
      <p class="help">Or pick one:</p>
      <div class="av-grid">${ID_HUES.map(h => PICK_ICONS.map(ic =>
        `<button class="av-pick${preset?.icon === ic && preset?.hue === h ? " on" : ""}" data-icon="${ic}" data-hue="${h}" aria-label="${ic} ${h}"><span class="av t-${h}">${icon(ic)}</span></button>`).join("")).join("")}</div>
      <p class="help">PNG, JPEG or WebP, resized to ${LOGO_PX}px square. Shown next to your messages.</p>
    </div></div>`;
  const done = async msg => { toast(msg); await loadAvatars(); await renderRail(); repaintMsgAvatars(); renderAvatar(); };
  $("#av-file").onchange = async e => {
    const file = e.target.files?.[0]; if (!file) return;
    try { await jpost("/api/avatar", { data: await logoPng(file) }); await done("Picture updated ✓"); }
    catch (err) { toast("✗ " + err.message); }
  };
  $("#av-remove")?.addEventListener("click", async () => {
    try { await jpost("/api/avatar", { remove: true }); await done("Picture removed"); }
    catch (err) { toast("✗ " + err.message); }
  });
  $("#main").querySelectorAll(".av-pick").forEach(b => b.onclick = async () => {
    try { await jpost("/api/avatar", { icon: b.dataset.icon, hue: b.dataset.hue }); await done("Picture updated ✓"); }
    catch (err) { toast("✗ " + err.message); }
  });
}

// ── Project section artifacts (files → reindex → IDs stay in sync) ───────────
function renderNewIntake(projectSlug){
  const projName = (_TREE.find(p => p.slug === projectSlug) || {}).name || projectSlug;
  $("#main").innerHTML = `${pageHeader("New intake", projName, `<button class="btn primary" id="ni-save">Create intake</button>`)}
    <div class="scroll"><div class="fpage">
      <p class="help">
        Creates <code>strategy/intake.md</code> with starter headings. Edit in chat or your editor; IDs update on save via reindex.
      </p>
    </div></div>`;
  document.getElementById("ni-save").onclick = async () => {
    try {
      const out = await jpost(`/api/project/${projectSlug}/intake/new`, {});
      toast(`Intake created · ${out.path || ""}`);
      await renderRail(); navigate(`#/project/${projectSlug}/validation`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

function renderNewTechnical(projectSlug){
  const projName = (_TREE.find(p => p.slug === projectSlug) || {}).name || projectSlug;
  $("#main").innerHTML = `${pageHeader("New technical", projName, `<button class="btn primary" id="nt-save">Create technical</button>`)}
    <div class="scroll"><div class="fpage">
      <p class="help">
        Creates <code>technical.md</code> with starter sections. Edit each with Edit on the Technical tab.
      </p>
    </div></div>`;
  document.getElementById("nt-save").onclick = async () => {
    try {
      const out = await jpost(`/api/project/${projectSlug}/technical/new`, {});
      toast(`Technical created · ${out.path || ""}`);
      await renderRail(); navigate(`#/project/${projectSlug}/technical`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

async function renderNewDocSubsection(projectSlug, docKey){
  const projName = (_TREE.find(p => p.slug === projectSlug) || {}).name || projectSlug;
  const tab = docKey === "technical" ? "technical" : docKey;
  $("#main").innerHTML = `${pageHeader("New subsection", projName, `<button class="btn primary" id="ns-save">Add subsection</button>`)}
    <div class="scroll"><div class="fpage">
      ${flabel("Section title")}${finput("title", "", 'placeholder="e.g. Security" required')}
      <p class="help">Adds a heading to this project&apos;s ${esc(docKey)} list and <code>${esc(docKey)}.md</code>.</p>
    </div></div>`;
  document.getElementById("ns-save").onclick = async () => {
    const title = ($("#main input[name=title]").value || "").trim();
    if (!title) return toast("Title required");
    try {
      await jpost(`/api/project/${projectSlug}/subsections/add`, { doc: docKey, title });
      toast(`Subsection added · ${title}`);
      await renderRail(); navigate(`#/project/${projectSlug}/${tab}`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

async function renderEditDocSubsection(projectSlug, docKey, titleKey, extras = {}){
  const projName = (_TREE.find(p => p.slug === projectSlug) || {}).name || projectSlug;
  const tab = docKey === "intake" ? "validation" : docKey;
  const p = await api(`/api/project/${projectSlug}`);
  const order = projectDocSubsections(p, docKey);
  const title = extras.subTitle
    || order.find(t => OSID.slugKey(t) === titleKey)
    || order.find(t => t.toLowerCase() === String(titleKey || "").replace(/-/g, " "));
  if (!title) {
    $("#main").innerHTML = `<div class="scroll"><p class="memo-empty">Subsection not found.</p></div>`;
    return;
  }
  const sec = (p.sections || {})[tab] || {};
  const art = (sec.artifacts || []).find(a => {
    if (a.kind !== "file") return false;
    const p = a.path || "";
    if (docKey === "intake") return p.endsWith("strategy/intake.md");
    return p.endsWith(`${docKey}.md`);
  });
  const parsed = Object.fromEntries(parseMdSections(art?.text || "").map(s => [s.title, s.body]));
  const body = (parsed[title] || "").trim();
  const subId = docSubsectionId(projectSlug, p, docKey, title);
  $("#main").innerHTML = `${pageHeader(`Edit · ${title}`, projName, `<button class="btn primary" id="es-save">Save</button>`, subId)}
    <div class="scroll"><div class="fpage">
      <p class="help">Markdown for <b>${esc(title)}</b> only.</p>
      <textarea id="es-body" class="doc-editor">${esc(body)}</textarea>
    </div></div>`;
  document.getElementById("es-save").onclick = async () => {
    try {
      await jpost(`/api/project/${projectSlug}/doc/${docKey}/section`, { title, body: $("#es-body").value });
      toast(`Saved · ${title}`);
      await renderRail(); navigate(`#/project/${projectSlug}/${tab}`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

async function renderNewMemo(projectSlug, memoType){
  await ensureSchemas();
  const projName = (_TREE.find(p => p.slug === projectSlug) || {}).name || projectSlug;
  const label = memoTypeLabel(memoType);
  const fields = schemaFields("memo", memoType);
  const formHtml = fields.map(renderSchemaField).join("");
  $("#main").innerHTML = `${pageHeader("New memo", `${projName} · ${label}`, `<button class="btn primary" id="nm-save">Create memo</button>`)}
    <div class="scroll"><div class="fpage">
      <p class="help">Next version: <code>${esc(memoType)}-vN.json</code> — same schema as chat/osctl writes.</p>
      ${formHtml}
    </div></div>`;
  document.getElementById("nm-save").onclick = async () => {
    const data = { ...formVals($("#main")), type: memoType };
    try {
      const out = await jpost(`/api/project/${projectSlug}/memo/new`, data);
      toast(`Memo created · ${out.id || ""}`);
      await renderRail();
      const back = (_SCHEMAS?.memo_section || {})[memoType] || "pricing";
      navigate(`#/project/${projectSlug}/${back}`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

async function renderNewExperiment(projectSlug){
  await ensureSchemas();
  const projName = (_TREE.find(p => p.slug === projectSlug) || {}).name || projectSlug;
  const formHtml = schemaFields("experiment").map(renderSchemaField).join("");
  $("#main").innerHTML = `${pageHeader("New experiment", projName, `<button class="btn primary" id="ne-save">Create experiment</button>`)}
    <div class="scroll"><div class="fpage">${formHtml}</div></div>`;
  document.getElementById("ne-save").onclick = async () => {
    const data = formVals($("#main"));
    if (!data.assumption?.trim()) return toast("Assumption is required");
    try {
      const out = await jpost(`/api/project/${projectSlug}/experiment/new`, data);
      toast(`Experiment created · ${out.id || ""}`);
      await renderRail(); navigate(`#/project/${projectSlug}/experiments`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

// ---- GTM forms: phases + strategies -------------------------------------- #
function _projName(slug){ return (_TREE.find(p => p.slug === slug) || {}).name || slug; }

const PHASE_STATUS_OPTS = [["planned","planned"],["active","active"],["done","done"]];
const STRAT_STATUS_OPTS = [["proposed","proposed"],["active","active"],["paused","paused"],["killed","killed"]];

function renderNewPhase(projectSlug){
  $("#main").innerHTML = `${pageHeader("New GTM phase", _projName(projectSlug), `<button class="btn primary" id="np-save">Create phase</button>`)}
    <div class="scroll"><div class="fpage">
      <p class="help">A time-boxed bet (e.g. "First 10 customers"). Strategies sit under it.</p>
      ${flabel("Name")}${finput("name","",'placeholder="First 10 customers" required')}
      ${flabel("Goal")}${finput("goal","",'placeholder="10 paying users"')}
      ${flabel("Timebox")}${finput("timebox","",'placeholder="Q3 2026 / 6 weeks"')}
      ${flabel("Status")}${fsel("status",PHASE_STATUS_OPTS,"planned")}
    </div></div>`;
  document.getElementById("np-save").onclick = async () => {
    const data = formVals($("#main"));
    if (!data.name?.trim()) return toast("Name is required");
    try {
      await jpost(`/api/project/${projectSlug}/phase/new`, data);
      toast("Phase created ✓");
      await renderRail(); navigate(`#/project/${projectSlug}/gtm`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

async function renderEditPhase(projectSlug, phaseId){
  const p = await api(`/api/project/${projectSlug}`);
  const ph = ((p.gtm || {}).phases || []).find(x => x.phase_id === phaseId);
  if (!ph) { $("#main").innerHTML = `<div class="scroll"><p class="memo-empty">Phase not found.</p></div>`; return; }
  $("#main").innerHTML = `${pageHeader("Edit phase", _projName(projectSlug), `<button class="btn primary" id="ep-save">Save</button>`, composedIdOnly(ph.id))}
    <div class="scroll"><div class="fpage">
      ${flabel("Name")}${finput("name",ph.name,'required')}
      ${flabel("Goal")}${finput("goal",ph.goal||"")}
      ${flabel("Timebox")}${finput("timebox",ph.timebox||"")}
      ${flabel("Status")}${fsel("status",PHASE_STATUS_OPTS,ph.status||"planned")}
    </div></div>`;
  document.getElementById("ep-save").onclick = async () => {
    const data = formVals($("#main"));
    try {
      await jpost(`/api/project/${projectSlug}/phase/${phaseId}/update`, data);
      toast("Saved ✓");
      await renderRail(); navigate(`#/project/${projectSlug}/gtm`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

function renderConfirmDeletePhase(projectSlug, phaseId){
  confirmPage("Delete phase", "Delete this phase? Strategies under it become unphased (not deleted).", async () => {
    try {
      await jpost(`/api/project/${projectSlug}/phase/${phaseId}/delete`, {});
      toast("Deleted ✓");
      await renderRail(); navigate(`#/project/${projectSlug}/gtm`);
    } catch (e) { toast("✗ " + e.message); }
  });
}

function _phaseOpts(p){
  return [["","(unphased)"], ...(((p.gtm || {}).phases) || []).map(ph => [ph.phase_id, ph.name])];
}
function _channelOpts(slug){
  return [["","(no channel)"], ...projectChannels(slug).map(c => [c.slug, PLAT_NAME[c.platform] ? `${c.slug} · ${PLAT_NAME[c.platform]}` : c.slug])];
}

async function renderNewStrategy(projectSlug){
  const p = await api(`/api/project/${projectSlug}`);
  $("#main").innerHTML = `${pageHeader("New GTM strategy", _projName(projectSlug), `<button class="btn primary" id="ns-save">Create strategy</button>`)}
    <div class="scroll"><div class="fpage">
      <p class="help">A channel-motion (e.g. "LinkedIn founder-led outbound"). Tag experiments to it to build the lens.</p>
      ${flabel("Name")}${finput("name","",'placeholder="LinkedIn founder-led outbound" required')}
      ${flabel("Phase")}${fsel("phase",_phaseOpts(p),"")}
      ${flabel("Channel")}${fsel("channel",_channelOpts(projectSlug),"")}
      ${flabel("Hypothesis")}${fta("hypothesis","",3,'placeholder="Founders reply to personalized DMs at >10%"')}
      <label class="flabel" style="display:flex;align-items:center;gap:8px;margin-top:12px"><input type="checkbox" id="ns-primary"> Primary channel-motion</label>
    </div></div>`;
  document.getElementById("ns-save").onclick = async () => {
    const data = formVals($("#main"));
    if (!data.name?.trim()) return toast("Name is required");
    data.primary = document.getElementById("ns-primary").checked;
    try {
      await jpost(`/api/project/${projectSlug}/strategy/new`, data);
      toast("Strategy created ✓");
      await renderRail(); navigate(`#/project/${projectSlug}/gtm`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

function _findStrategy(p, stem){
  for (const ph of ((p.gtm || {}).phases || []))
    for (const st of (ph.strategies || [])) if (st.stem === stem) return st;
  return ((p.gtm || {}).unphased || []).find(st => st.stem === stem);
}

async function renderEditStrategy(projectSlug, stem){
  const p = await api(`/api/project/${projectSlug}`);
  const st = _findStrategy(p, stem);
  if (!st) { $("#main").innerHTML = `<div class="scroll"><p class="memo-empty">Strategy not found.</p></div>`; return; }
  const curPhase = ((p.gtm || {}).phases || []).find(ph => (ph.strategies || []).some(s => s.stem === stem));
  $("#main").innerHTML = `${pageHeader("Edit strategy", _projName(projectSlug), `<button class="btn primary" id="es-save">Save</button>`, composedIdOnly(st.id))}
    <div class="scroll"><div class="fpage">
      ${flabel("Name")}${finput("name",st.name,'required')}
      ${flabel("Phase")}${fsel("phase",_phaseOpts(p),curPhase ? curPhase.phase_id : "")}
      ${flabel("Channel")}${fsel("channel",_channelOpts(projectSlug),st.channel_slug||"")}
      ${flabel("Hypothesis")}${fta("hypothesis",st.hypothesis||"",3)}
      ${flabel("Status")}${fsel("status",STRAT_STATUS_OPTS,st.status||"proposed")}
      ${flabel("Notes")}${fta("notes",st.notes||"",2)}
      <label class="flabel" style="display:flex;align-items:center;gap:8px;margin-top:12px"><input type="checkbox" id="es-primary"${st.primary?" checked":""}> Primary channel-motion</label>
    </div></div>`;
  document.getElementById("es-save").onclick = async () => {
    const data = formVals($("#main"));
    data.primary = document.getElementById("es-primary").checked;
    try {
      await jpost(`/api/project/${projectSlug}/strategy/${stem}/update`, data);
      toast("Saved ✓");
      await renderRail(); navigate(`#/project/${projectSlug}/gtm`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

function renderConfirmDeleteStrategy(projectSlug, stem){
  confirmPage("Delete strategy", "Delete this strategy? Tagged experiments keep living in Experiments (only the tag is dropped).", async () => {
    try {
      await jpost(`/api/project/${projectSlug}/strategy/${stem}/delete`, {});
      toast("Deleted ✓");
      await renderRail(); navigate(`#/project/${projectSlug}/gtm`);
    } catch (e) { toast("✗ " + e.message); }
  });
}

function renderNewProduct(projectSlug){
  const projName = (_TREE.find(p => p.slug === projectSlug) || {}).name || projectSlug;
  const typeOpts = [["app","App"],["physical","Physical"],["service","Service"]];
  $("#main").innerHTML = `${pageHeader("New product", projName, `<button class="btn primary" id="npd-save">Create product</button>`)}
    <div class="scroll"><div class="fpage">
      ${flabel("Name")}${finput("name","",'placeholder="Acme App" required')}
      ${flabel("Slug")}${finput("slug","",'placeholder="acme-app" required')}
      ${flabel("Type")}${fsel("type",typeOpts,"app")}
    </div></div>`;
  const n = $("#main input[name=name]"), s = $("#main input[name=slug]");
  n.oninput = () => { if (!s.dataset.manual) s.value = slugify(n.value); };
  s.oninput = () => { s.dataset.manual = s.value ? "1" : ""; };
  document.getElementById("npd-save").onclick = async () => {
    const data = formVals($("#main"));
    try {
      const out = await jpost(`/api/project/${projectSlug}/product/new`, data);
      toast(`Product created · ${out.id || ""}`);
      await renderRail(); navigate(`#/project/${projectSlug}/product`);
    } catch (e) { toast("✗ " + e.message); }
  };
}

async function renderNewFeature(productSlug, projectSlug){
  await ensureSchemas();
  const back = projectSlug ? `#/project/${projectSlug}/product` : "#/calendar";
  let fields = schemaFields("feature");
  if (projectSlug) {
    try {
      const proj = await api(`/api/project/${projectSlug}`);
      if (proj.feature?.length) fields = proj.feature;
    } catch (_) { /* global schema defaults */ }
  }
  const formHtml = fields.map(renderSchemaField).join("");
  $("#main").innerHTML = `${pageHeader("New feature", productSlug, `<button class="btn primary" id="nf-save">Add feature</button>`)}
    <div class="scroll"><div class="fpage">${formHtml}</div></div>`;
  document.getElementById("nf-save").onclick = async () => {
    const data = formVals($("#main"));
    if (!data.title?.trim()) return toast("Title is required");
    try {
      const out = await jpost(`/api/product/${productSlug}/feature/new`, data);
      toast(`Feature added · ${out.id || ""}`);
      await renderRail(); navigate(back);
    } catch (e) { toast("✗ " + e.message); }
  };
}

// ── New profile ──────────────────────────────────────────────────────────────
function renderNewProfile(projectSlug){
  const projName=(_TREE.find(p=>p.slug===projectSlug)||{}).name||projectSlug;
  $("#main").innerHTML=`${pageHeader("New profile",projName,`<button class="btn primary" id="nr-save">Create profile</button>`)}
    <div class="scroll"><div class="fpage">
      ${flabel("Name")}${finput("name","",'placeholder="My Brand" required')}
      ${flabel("Slug (auto-filled)")}${finput("slug","",'placeholder="my-brand" required')}
      ${flabel("Topic / niche")}${finput("topic","",'placeholder="e.g. sustainable fashion for Gen-Z"')}
    </div></div>`;
  const n=$("#main input[name=name]"), s=$("#main input[name=slug]");
  n.oninput=()=>{ if(!s.dataset.manual) s.value=slugify(n.value); };
  s.oninput=()=>{ s.dataset.manual=s.value?"1":""; };
  document.getElementById("nr-save").onclick=async()=>{
    const data=formVals($("#main"));
    try{ await jpost(`/api/project/${projectSlug}/profile/new`,data);
      OPEN.projects.add(projectSlug); if(data.slug) OPEN.profiles.add(data.slug); saveOpen();
      toast("Profile created ✓"); await renderRail(); navigate(`#/profile/${data.slug}`); }
    catch(e){ toast("✗ "+e.message); }
  };
}

// ── New channel ──────────────────────────────────────────────────────────────
function renderNewChannel(profileSlug){
  const profName=(_TREE.flatMap(p=>p.profiles).find(pr=>pr.slug===profileSlug)||{}).name||profileSlug;
  const platOpts=[["instagram","Instagram"],["tiktok","TikTok"],["x","X / Twitter"],["linkedin","LinkedIn"],["youtube","YouTube"],["facebook","Facebook"]];
  $("#main").innerHTML=`${pageHeader("New channel",profName,`<button class="btn primary" id="nc-save">Add channel</button>`)}
    <div class="scroll"><div class="fpage">
      ${flabel("Platform")}${fsel("platform",platOpts,"instagram")}
      ${flabel("Handle (optional)")}${finput("handle","",'placeholder="@handle"')}
    </div></div>`;
  document.getElementById("nc-save").onclick=async()=>{
    const data=formVals($("#main"));
    try{ await jpost(`/api/profile/${profileSlug}/channel/new`,data);
      OPEN.profiles.add(profileSlug); saveOpen(); toast("Channel created ✓"); await renderRail(); history.back(); }
    catch(e){ toast("✗ "+e.message); }
  };
}

// ── Channel setup (replaces gear modal) ─────────────────────────────────────
async function renderChannelSetup(channelSlug, profileSlug){
  let ch={}, gl={text:""};
  const profNode=_TREE.flatMap(p=>p.profiles).find(pr=>pr.slug===profileSlug)||{channels:[]};
  ch=(profNode.channels||[]).find(c=>c.slug===channelSlug)||{};
  try{ gl=await api(`/api/channel/${channelSlug}/guidelines`); }catch(_){}
  const platOpts=[["instagram","Instagram"],["tiktok","TikTok"],["x","X / Twitter"],["linkedin","LinkedIn"],["youtube","YouTube"],["facebook","Facebook"]];
  const crumb=profNode.name||profileSlug||"Back";
  $("#main").innerHTML=`${pageHeader(`${PLAT_NAME[ch.platform]||ch.platform||channelSlug} setup`,crumb,`<button class="btn danger-btn" id="cs-del">Delete channel</button><button class="btn primary" id="cs-save">Save</button>`, OSID.chan(channelSlug))}
    <div class="scroll"><div class="fpage">
      ${flabel("Platform")}${fsel("platform",platOpts,ch.platform||"instagram")}
      ${flabel("Handle (optional)")}${finput("handle",ch.handle||"",'placeholder="@handle"')}
      ${flabel("Voice & guidelines")}
      <p class="help">Injected into every generation for this channel.</p>
      ${fta("text",gl.text||"",10,'style="font-family:ui-monospace,Menlo,monospace;font-size:12px"')}
    </div></div>`;
  document.getElementById("cs-save").onclick=async()=>{
    const data=formVals($("#main"));
    try{ await jpost(`/api/channel/${channelSlug}/update`,{platform:data.platform,handle:data.handle});
      await jpost(`/api/channel/${channelSlug}/guidelines`,{text:data.text});
      toast("Saved ✓"); await renderRail(); history.back(); }
    catch(e){ toast("✗ "+e.message); }
  };
  document.getElementById("cs-del").onclick=()=>renderConfirmDeleteChannel(channelSlug,profileSlug);
}

// ── Add idea ─────────────────────────────────────────────────────────────────
async function renderAddIdea(slug){
  CURRENT_PROFILE_SLUG = slug;
  const profNode=_TREE.flatMap(p=>p.profiles).find(pr=>pr.slug===slug)||{channels:[]};
  const chanHint=(profNode.channels||[]).map(c=>c.slug).join(", ")||"e.g. my-profile-tiktok";
  const crumb=profNode.name||slug;
  $("#main").innerHTML=`${pageHeader("Add idea",crumb,`<button class="btn primary" id="ai-save">Add idea</button>`)}
    <div class="scroll"><div class="fpage">
      ${flabel("Title")}${finput("working_title","",'placeholder="short internal label"')}
      ${flabel("Concept")}${fta("concept","",3,'placeholder="what this post does and why"')}
      ${flabel("Date")}${finput("date","",'type="date"')}
      ${flabel("Pillar")}${finput("pillar","",'placeholder="e.g. Example Topic"')}
      ${flabel("Channels")}${fchannels(profNode.channels)}
    </div></div>`;
  document.getElementById("ai-save").onclick=async()=>{
    const data=formVals($("#main"));
    data.channels=checkedChannels($("#main"));
    try{ await api(`/api/profile/${slug}/posts`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
      toast("Idea added ✓"); await renderRail(); navigate(`#/profile/${slug}`); }
    catch(e){ toast("✗ "+e.message); }
  };
}

// ── Log posted ───────────────────────────────────────────────────────────────
// Manually record a post that already went out (never on the calendar): lands
// straight at published on the given date, skipping the idea→draft pipeline.
async function renderLogPosted(slug){
  CURRENT_PROFILE_SLUG = slug;
  const profNode=_TREE.flatMap(p=>p.profiles).find(pr=>pr.slug===slug)||{channels:[]};
  const chanHint=(profNode.channels||[]).map(c=>c.slug).join(", ")||"e.g. my-profile-tiktok";
  const crumb=profNode.name||slug;
  const isoDay=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
  $("#main").innerHTML=`${pageHeader("Log posted",crumb,`<button class="btn primary" id="lp-save">Log posted</button>`)}
    <div class="scroll"><div class="fpage">
      <p class="help">
        Record something you already posted (not on the calendar). It lands as
        Published on the date below.</p>
      ${flabel("Title")}${finput("working_title","",'placeholder="short internal label"')}
      ${flabel("Date posted")}${finput("date",isoDay(new Date()),'type="date" required')}
      ${flabel("Channels")}${fchannels(profNode.channels)}
      ${flabel("Notes")}${fta("notes","",3,'placeholder="anything worth remembering about this post"')}
    </div></div>`;
  document.getElementById("lp-save").onclick=async()=>{
    const data=formVals($("#main"));
    data.channels=checkedChannels($("#main"));
    if(!(data.date||"").trim()){ toast("✗ Date required"); return; }
    data.status="published";
    try{ await api(`/api/profile/${slug}/posts`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
      toast("Logged ✓"); await renderRail(); navigate(`#/profile/${slug}`); }
    catch(e){ toast("✗ "+e.message); }
  };
}

// ── Generate ideas ───────────────────────────────────────────────────────────
async function renderGenerateIdeas(slug){
  CURRENT_PROFILE_SLUG = slug;
  const profNode=_TREE.flatMap(p=>p.profiles).find(pr=>pr.slug===slug)||{channels:[]};
  const channels=profNode.channels||[];
  const crumb=profNode.name||slug;
  const isoDay=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
  const start=new Date(), end=new Date(Date.now()+14*864e5);
  $("#main").innerHTML=`${pageHeader("Generate ideas",crumb,`<button class="btn primary" id="gi-save">${icon("zap")} Generate</button>`)}
    <div class="scroll"><div class="fpage">
      <p class="help">
        Claude will generate a batch of content ideas for this profile. Takes ~15–30s.
      </p>
      ${flabel("Period start")}${finput("period_start",isoDay(start),'type="date" required')}
      ${flabel("Period end")}${finput("period_end",isoDay(end),'type="date" required')}
      <div style="display:flex;align-items:center;gap:8px;margin:2px 0 16px">
        <input type="checkbox" id="gi-dates" style="width:16px;height:16px;cursor:pointer">
        <label for="gi-dates" class="chan-check">Assign dates to posts (spread across the period above)</label>
      </div>
      ${flabel("Platforms")}${finput("platforms",channels.map(c=>c.platform).join(","),'placeholder="tiktok,instagram"')}
      ${flabel("Cadence (posts per platform / week)")}${finput("cadence","",'placeholder="3"')}
      ${flabel("Focus (optional)")}${finput("focus","",'placeholder="push the launch"')}
    </div></div>`;
  document.getElementById("gi-save").onclick=async()=>{
    const btn=document.getElementById("gi-save"), data=formVals($("#main"));
    btn.disabled=true; btn.textContent="Generating…";
    const payload={period:`${data.period_start} to ${data.period_end}`,platforms:data.platforms,cadence:data.cadence,focus:data.focus};
    if(document.getElementById("gi-dates").checked) payload.dates = true;
    toast("⏳ Generating ideas via claude -p… (10–30s)",true);
    navigate(`#/profile/${slug}`);  // navigate away immediately; job runs in background
    try{ await api(`/api/profile/${slug}/plan`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
      toast("Ideas generated ✓"); await renderRail(); if(onProfileList(slug)) await renderProfile(slug); }
    catch(e){ toast("✗ "+e.message); }
  };
}

// ── New activity / milestone / edit milestone ────────────────────────────────
async function renderNewActivity(extras={}){
  const pick=extras.entity||(_WS!=="hq"?_WS:"");
  const projectOpts=_TREE.map(p=>`<option value="${esc(p.slug)}"${pick===p.slug?" selected":""}>${esc(p.name)}</option>`).join("");
  const typeOpts=["task","meeting","call","review","launch"].map(t=>`<option>${t}</option>`).join("");
  // From the calendar a date is required (an undated activity lives in Operations, not on the calendar).
  const onCal=extras.from==="calendar";
  $("#main").innerHTML=`${pageHeader("New activity",onCal?"Calendar":"Operations",`<button class="btn primary" id="na-save">Add activity</button>`)}
    <div class="scroll"><div class="fpage">
      ${flabel("Title")}${finput("title","",'placeholder="e.g. Record intro video" required')}
      ${flabel("Project")}<select name="entity">${projectOpts}</select>
      ${flabel(onCal?"Date":"Date (leave empty for an undated task in Operations)")}${finput("date",extras.date||"",onCal?'type="date" required':'type="date"')}
      ${flabel("Start time (optional)")}${finput("time","",'type="time"')}
      ${flabel("End time")}${finput("time_end","",'type="time"')}
      <p class="field-help">One calendar across every workspace. Bots can't book over a timed slot; you can, with a warning.</p>
      ${flabel("Type")}<select name="type">${typeOpts}</select>
    </div></div>`;
  document.getElementById("na-save").onclick=async()=>{
    const data=formVals($("#main"));
    if(onCal&&!data.date) return toast("✗ Pick a date to put it on the calendar");
    try{
      const out=await jpost("/api/activity/new",data);
      const clash=(out.overlaps||[]).map(o=>`${o.time}-${o.time_end} ${o.title} (${o.entity})`).join(", ");
      toast(clash?`Added ✓ · overlaps ${clash}`:data.date?"Activity added ✓":"Added to Operations ✓ (no date, so not on the calendar)"); history.back();
    }
    catch(e){ toast("✗ "+e.message); }
  };
}

async function renderNewMilestone(extras={}){
  const projectOpts=_TREE.map(p=>`<option value="${esc(p.slug)}"${extras.entity===p.slug?" selected":""}>${esc(p.name)}</option>`).join("");
  $("#main").innerHTML=`${pageHeader("New milestone","Calendar",`<button class="btn primary" id="nm-save">Add milestone</button>`)}
    <div class="scroll"><div class="fpage">
      ${flabel("Title")}${finput("title","",'placeholder="e.g. Launch v1" required')}
      ${flabel("Date")}${finput("date",extras.date||"",'type="date" required')}
      ${flabel("Project")}<select name="entity">${projectOpts}</select>
      ${flabel("Notes")}${finput("notes",extras.notes||"",'placeholder="optional"')}
    </div></div>`;
  document.getElementById("nm-save").onclick=async()=>{
    const data=formVals($("#main"));
    try{ await jpost("/api/milestone/new",data); toast("Milestone added ✓"); history.back(); }
    catch(e){ toast("✗ "+e.message); }
  };
}

async function renderEditMilestone(ref_id, extras={}){
  $("#main").innerHTML=`${pageHeader("Edit milestone","Calendar",`<button class="btn primary" id="em-save">Save</button>`)}
    <div class="scroll"><div class="fpage">
      ${flabel("Title")}${finput("title",extras.title||"",'required')}
      ${flabel("Date")}${finput("date",extras.date||"",'type="date"')}
      ${flabel("End date (optional)")}${finput("date_end",extras.date_end||"",'type="date"')}
    </div></div>`;
  document.getElementById("em-save").onclick=async()=>{
    const data=formVals($("#main"));
    try{ await jpost(`/api/milestone/${ref_id}/update`,data); toast("Milestone updated ✓"); history.back(); }
    catch(e){ toast("✗ "+e.message); }
  };
}

// ── Confirm / delete pages ───────────────────────────────────────────────────
// A confirm as a popup overlay (like the calendar event sheet) — no navigation.
function confirmPage(title, msg, deleteFn){
  const bg=document.createElement("div"); bg.className="popup-bg";
  bg.innerHTML=`<div class="popup" id="cd-popup">
    <button class="popup-close" data-x>×</button>
    <h3>${esc(title)}</h3>
    <p class="lead">${esc(msg)}</p>
    <div class="pacts">
      <button class="btn danger-btn" id="cd-del" style="font-weight:600">Delete</button>
      <button class="btn" id="cd-cancel">Cancel</button>
    </div></div>`;
  document.body.appendChild(bg);
  function onKey(e){ if(e.key==="Escape") close(); }
  function close(){ bg.remove(); document.removeEventListener("keydown",onKey); }
  bg.onclick=e=>{ if(e.target===bg) close(); };
  bg.querySelector("#cd-popup").onclick=e=>e.stopPropagation();
  bg.querySelector("[data-x]").onclick=close;
  document.getElementById("cd-cancel").onclick=close;
  document.getElementById("cd-del").onclick=async()=>{ close(); await deleteFn(); };
  document.addEventListener("keydown",onKey);
}

async function renderConfirmDelete(id, profileSlug){
  let title=id; try{ const d=await api(postUrl(id,profileSlug)); title=(d.slot||{}).working_title||(d.slot||{}).pillar||id; }catch(_){}
  confirmPage("Delete post","Delete this post and its written content? This cannot be undone.",async()=>{
    try{ await api(postUrl(id,profileSlug,"/delete"),{method:"POST"}); toast("Deleted ✓"); await renderRail(); navigate(`#/profile/${profileSlug}`); }
    catch(e){ toast("✗ "+e.message); }
  });
}

async function renderConfirmBulkDelete(ids, profileSlug){
  const n=ids.length;
  confirmPage("Delete posts",`Delete ${n} post${n!==1?"s":""} and their written content? This cannot be undone.`,async()=>{
    try{ const r=await api("/api/posts/delete",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ids,profile:profileSlug||undefined})});
      toast(`Deleted ✓ (${r.count})`); await renderRail(); navigate(`#/profile/${profileSlug}`); }
    catch(e){ toast("✗ "+e.message); }
  });
}

async function renderConfirmDeleteProject(slug){
  let name=slug; try{ name=((await api(`/api/project/${slug}`)).entity||{}).name||slug; }catch(_){}
  confirmPage("Delete project",`Delete project "${name}" and all its files? This cannot be undone.`,async()=>{
    try{ await jpost(`/api/project/${slug}/delete`,{}); OPEN.projects.delete(slug); saveOpen();
      toast("Project deleted ✓"); await renderRail(); navigate("#/calendar"); }
    catch(e){ toast("✗ "+e.message); }
  });
}

async function renderConfirmDeleteProfile(slug){
  let name=slug; try{ name=(await api(`/api/profile/${slug}`)).name||slug; }catch(_){}
  confirmPage("Delete profile",`Delete "${name}" and all its posts? This cannot be undone.`,async()=>{
    try{ await jpost(`/api/profile/${slug}/delete`,{}); toast("Profile deleted ✓"); await renderRail(); navigate("#/calendar"); }
    catch(e){ toast("✗ "+e.message); }
  });
}

async function renderConfirmDeleteChannel(channelSlug, profileSlug){
  const profNode=_TREE.flatMap(p=>p.profiles).find(pr=>pr.slug===profileSlug)||{channels:[]};
  const ch=(profNode.channels||[]).find(c=>c.slug===channelSlug)||{};
  const name=PLAT_NAME[ch.platform]||ch.platform||channelSlug;
  confirmPage("Delete channel",`Delete the ${name} channel? Guidelines will be lost.`,async()=>{
    try{ await jpost(`/api/channel/${channelSlug}/delete`,{}); toast("Channel deleted ✓"); await renderRail(); navigate(`#/profile/${profileSlug}`); }
    catch(e){ toast("✗ "+e.message); }
  });
}

// ── AI Consultant (bottom terminal) ────────────────────────────────────────
(function(){
  const stream    = document.getElementById("chat-stream");
  const input     = document.getElementById("chat-input");
  const sendBtn   = document.getElementById("chat-send");
  const statusEl  = document.getElementById("chat-status");
  const attachBtn = document.getElementById("attach-btn");
  const fileInput = document.getElementById("file-input");
  const attachEl  = document.getElementById("attachments");
  const appEl     = document.getElementById("app");
  document.getElementById("nav-toggle").onclick = () => appEl.classList.add("nav-open");
  document.getElementById("nav-scrim").onclick = closeNav;

  // ── canvas pane: right of the chat, resizable, hideable (persisted) ────────
  const cssValue = (name, fallback) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
  const cssPx = (name, fallback) => parseInt(cssValue(name, ""), 10) || fallback;
  const CANVAS_W_MIN = cssPx("--ui-shell-center-min", 440);
  const CHAT_W_MIN = cssPx("--ui-shell-assistant-min", 320);
  const CANVAS_W_DEFAULT = cssPx("--canvas-w", 540);
  // At or below this width the canvas floats over the chat; above it, it shares the row (see app.css).
  const CANVAS_OVERLAY_BP = cssPx("--ui-breakpoint-canvas-overlay", 860);
  // Like a Slack canvas: closed until you need it (the panel button, a sidebar view, or a bot
  // saving something). Only its width is remembered.
  let canvasW = CANVAS_W_DEFAULT, canvasHidden = true;
  try { canvasW = parseInt(localStorage.getItem("canvasW"), 10) || CANVAS_W_DEFAULT; } catch {}
  // Widest the canvas can go right now: keep the chat column >= CHAT_W_MIN,
  // or, as an overlay, leave a strip of chat visible.
  function canvasWMax(){
    if (window.innerWidth <= CANVAS_OVERLAY_BP) return Math.max(CANVAS_W_MIN, window.innerWidth - 40);
    const dock = document.getElementById("chat-dock");
    const canvas = document.querySelector(".right-col");
    const shared = (dock ? dock.getBoundingClientRect().width : 0)
                 + (canvas && !canvasHidden ? canvas.getBoundingClientRect().width : 0);
    return Math.max(CANVAS_W_MIN, Math.floor(shared - CHAT_W_MIN));
  }
  function applyCanvas(){
    appEl.classList.toggle("canvas-hidden", canvasHidden);
    if (typeof highlight === "function") highlight();
    appEl.style.setProperty("--canvas-w", Math.max(CANVAS_W_MIN, Math.min(canvasW, canvasWMax())) + "px");
    document.getElementById("canvas-toggle").classList.toggle("on", !canvasHidden);
    try { localStorage.setItem("canvasW", String(canvasW)); } catch {}
  }
  function showCanvas(){ if (canvasHidden) { canvasHidden = false; applyCanvas(); } }
  function hideCanvas(){ if (!canvasHidden) { canvasHidden = true; applyCanvas(); } }
  (function bindCanvasResize(){
    const handle = document.getElementById("canvas-resize");
    let dragging = false, start = 0, startSize = 0;
    const onMove = e => {
      if (!dragging) return;
      const pt = e.touches ? e.touches[0] : e;
      canvasW = Math.min(canvasWMax(), Math.max(CANVAS_W_MIN, startSize + (start - pt.clientX)));
      applyCanvas();
      e.preventDefault();
    };
    const onEnd = () => {
      if (!dragging) return;
      dragging = false;
      handle.classList.remove("active");
      document.body.classList.remove("chat-resizing");
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onEnd);
      window.removeEventListener("touchmove", onMove);
      window.removeEventListener("touchend", onEnd);
    };
    const onStart = e => {
      const pt = e.touches ? e.touches[0] : e;
      dragging = true; start = pt.clientX;
      startSize = document.querySelector(".right-col").getBoundingClientRect().width;
      handle.classList.add("active");
      document.body.classList.add("chat-resizing");
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onEnd);
      window.addEventListener("touchmove", onMove, { passive: false });
      window.addEventListener("touchend", onEnd);
      e.preventDefault();
    };
    handle.addEventListener("mousedown", onStart);
    handle.addEventListener("touchstart", onStart, { passive: false });
  })();
  applyCanvas();
  window.addEventListener("resize", applyCanvas);
  document.getElementById("canvas-toggle").onclick = () => { canvasHidden = !canvasHidden; applyCanvas(); };

  // ── rooms (Slack channels + DMs) of the current workspace ────────────────
  // A thread is a saved chat; each room remembers its last open thread and
  // each workspace remembers its last open room. Room ids are "<ws>/<local>".
  let activeRoomId = `${_WS}/general`;
  let roomThreads = {}, wsRooms = {};
  try {
    roomThreads = JSON.parse(localStorage.getItem("roomThreads") || "{}") || {};
    wsRooms = JSON.parse(localStorage.getItem("wsRooms") || "{}") || {};
  } catch {}
  activeRoomId = wsRooms[_WS] || `${_WS}/general`;
  const roomTitleEl = document.getElementById("room-title");
  const roomEditBtn = document.getElementById("room-edit"), roomBotBtn = document.getElementById("room-bot");

  function paintRoomHeader(){
    const room = roomById(activeRoomId);
    roomBotBtn.hidden = isPerson() || !room || room.kind === "self";
    if (!room) { roomTitleEl.textContent = "# general"; return; }
    const lead = botById(room.lead);
    const self = room.kind === "self";
    roomBotBtn.title = room.kind === "dm" ? `Settings of ${room.name} here` : "Bots and settings of this project";
    roomBotBtn.setAttribute("aria-label", roomBotBtn.title);
    roomTitleEl.textContent = self ? `${_ME.name || "You"} (you)` : room.kind === "dm" ? (lead ? botDisplayLabel(lead) : room.name) : `# ${room.name}`;
    roomEditBtn.hidden = self ? false : room.kind !== "topic" || !["owner", "admin"].includes(myRole());
    roomEditBtn.title = self ? "Profile picture" : "Edit channel"; roomEditBtn.setAttribute("aria-label", roomEditBtn.title);
    input.placeholder = self ? "Jot something down…" : room.kind === "dm"
      ? `Message ${room.name}…`
      : `Message #${room.name} (@ to tag a teammate)`;
  }
  // A bot's chat opens that bot's page for this project; a channel opens the project's bots.
  roomBotBtn.onclick = () => { const r = roomById(activeRoomId); if (r) openSettings(projectSettings(_WS, "team", r.kind === "dm" ? r.lead : "")); };
  roomEditBtn.onclick = () => { const r = roomById(activeRoomId); if (r) { showCanvas(); navigate(r.kind === "self" ? "#/avatar" : `#/room/${r.name}/edit`); } };

  function selectRoom(id){
    if (busy) return busyNote();
    if (_ROOMS.length && !roomById(id)) id = `${_WS}/general`;
    if (id !== activeRoomId) closeMenu();
    activeRoomId = id;
    wsRooms[_WS] = id;
    try { localStorage.setItem("wsRooms", JSON.stringify(wsRooms)); } catch {}
    chatListEl.hidden = true;
    paintRoomHeader();
    const thread = roomThreads[id];
    let opened = Promise.resolve();
    if (roomById(id)?.kind === "self") opened = openSelf();
    else if (!activeChatId || activeChatId !== thread) opened = thread ? openChat(thread) : Promise.resolve(newChat());
    highlight();
    return opened;
  }
  // Opens a new thread in a teammate's private chat and sends it the task: its answer comes there.
  async function askPeer(botId, task){
    if (busy) return busyNote();
    await selectRoom(`${_WS}/dm-${botId}`);
    newThread();
    send(task, { canned: true });   // the bot's words, not the owner's: no lesson rests on them
  }
  // Jump to an approval's thread (any workspace); optionally answer it.
  async function openThread(a, answer){
    if (!a || busy) return busyNote();
    roomThreads[a.room] = a.chat;
    wsRooms[a.ws] = a.room;   // so entering the workspace lands on this thread
    if (a.ws !== _WS) await window.Workspaces.switchTo(a.ws);
    else await selectRoom(a.room);
    // The room may be gone (bot switched off): never answer in another thread.
    if (activeChatId !== a.chat) { statusEl.textContent = "That thread is no longer open here"; return; }
    if (answer === "approved") send("Yes, approved.", { approval: "approved" });
  }
  // A loop offered a workflow (its START line): a new thread in this workspace's #general with
  // `/workflow brief` typed in. The owner reads it and sends it; nothing starts by itself.
  async function startWorkflow(offer){
    if (!offer || busy) return busyNote();
    await selectRoom(`${_WS}/general`);
    newThread();
    input.value = `/${offer.name}${offer.brief ? " " + offer.brief : ""}`;
    input.dispatchEvent(new Event("input"));
    input.focus();
  }
  window.ChatRooms = {
    select: selectRoom,
    startWorkflow,
    openThread,
    newThread: () => newThread(),
    current: () => activeRoomId,
    busy: () => busy,
    showCanvas: () => showCanvas(),
    hideCanvas: () => hideCanvas(),
    // After a workspace switch: reopen that workspace's last room.
    enterWorkspace: () => selectRoom(wsRooms[_WS] || `${_WS}/general`),
    refresh: () => {
      if (_ROOMS.length && !roomById(activeRoomId)) return selectRoom(wsRooms[_WS] || `${_WS}/general`);
      paintRoomHeader();
      if (!activeChatId && !history.length && !busy) showChat([]);   // welcome now knows the room
      // The last thread is restored at load, before the roster: repaint once it is here (bot names).
      else if (paintedBlind && _BOTS.length && !busy && history.length) {
        const keep = stream.scrollTop, atEnd = stream.scrollHeight - keep - stream.clientHeight < 40;
        showChat(history.slice());
        if (!atEnd) stream.scrollTop = keep;
      }
    },
  };

  // ── saved chats: each is its own claude session (server chat_store) ─────
  // Active chat id survives reloads; its transcript is loaded from the server.
  let activeChatId = null;
  let seenSig = null;   // messages + reactions of the open thread last shown from the server (pollThread)
  const threadSig = msgs => `${msgs.length}:` + msgs.map(m =>
    (m.reactions || []).map(r => `${r.emoji}${r.bot || r.by}`).join(",")).join("|");
  let threadUsage = { tokens: 0, cost: 0 };   // running total of the open thread
  const chatListEl = document.getElementById("chat-list");
  const chatTitleEl = document.getElementById("chat-title");

  function setActiveChat(id, title, project){
    const moved = (id || null) !== activeChatId;
    activeChatId = id || null;
    if (moved) loadWorkflow();
    if (!id) threadUsage = { tokens: 0, cost: 0 };
    chatTitleEl.textContent = (id && title) || "New thread";
    chatTitleEl.title = chatTitleEl.textContent;
    if (activeChatId) roomThreads[activeRoomId] = activeChatId;
    else delete roomThreads[activeRoomId];
    try { localStorage.setItem("roomThreads", JSON.stringify(roomThreads)); } catch {}
  }
  let paintedBlind = false;   // the open thread was drawn before the bot roster loaded
  function showChat(msgs){
    closeReactPicker();
    stopDictation(true);   // another thread: the words heard so far stay, no more come in
    paintedBlind = !_BOTS.length;
    history.length = 0; stream.innerHTML = "";
    if (!msgs || !msgs.length) return showWelcome();
    msgs.forEach((m, i) => {
      history.push(m);
      const row = addMsg(m.role, m.content, m.bot, m.asked_by, m.ts, m.by, m.by_name, m.handoff_from, m.hop).closest(".msg");
      row.dataset.i = i;   // its index in the saved thread: what a reaction points at
      if (m.role === "assistant") decorateReply(row, m);
      // A reply with nothing to show (only an emoji, or an approval since answered): kept for its index and spend.
      row.hidden = m.role !== "user" && !m.content && !row.querySelector(".approval-bar, .deliv-list, .msg-notices");
      paintReactions(row, m.reactions);
    });
    renderAppCards();
    stream.scrollTop = stream.scrollHeight;
  }
  // Held app actions of this thread, at its end, until answered.
  function renderAppCards(){
    stream.querySelectorAll(".app-card").forEach(el => el.remove());
    _APPROVALS.filter(a => isHeld(a) && a.chat && a.chat === activeChatId).forEach(a => {
      const el = document.createElement("div");
      el.className = "approval-bar app-card";
      el.innerHTML = appCardHtml(a, batchSize(a, _APPROVALS));
      wireAppCard(el, a);
      stream.appendChild(el);
    });
    _RECEIPTS.filter(r => r.chat && r.chat === activeChatId).slice().reverse().forEach(r => {
      const el = document.createElement("div");
      el.className = "approval-bar app-card job-receipt";
      el.innerHTML = receiptCardHtml(r);
      wireReceiptCard(el, r);
      stream.appendChild(el);
    });
  }
  // A new thread, another thread or room waits for the running reply: say so where it is seen.
  function busyNote(){
    statusEl.textContent = "Reply in progress · Esc to stop";
    toast("A reply is still running. Wait for it, or press Esc to stop it.");
  }

  // ── workflow run bar: the open thread's run (dashboard/workflow_turns.py) ──
  // The server keeps the run and runs each next step itself, tab open or not; this bar shows
  // where it is (pollThread reads it again while it runs). Stop workflow ends it; Continue
  // picks up a paused one.
  const wfBar = document.getElementById("wf-bar");
  let wfView = null;
  function paintWorkflow(v){
    wfView = v && v.name && !["done", "stopped"].includes(v.status) ? v : null;
    wfBar.hidden = !wfView;
    if (!wfView) { wfBar.innerHTML = ""; return; }
    // A step that asked the owner a question: the next message in this thread is the answer.
    const auto = wfView.mode ? ` · ${{ auto: "Auto", approval: "Approval", report: "Report only" }[wfView.mode] || wfView.mode}` : "";
    const state = wfView.status === "running" ? "running" + auto
      : wfView.asked ? `asks: ${wfView.asked} (reply here to answer, or Continue without one)`
      : `paused: ${wfView.why || "waiting"}`;
    wfBar.innerHTML = `<span class="wf-sum"><b>${wfView.plan ? "" : "/"}${esc(wfView.name)}</b> · step ${wfView.step} of ${wfView.total} · ${esc(state)}</span>
      <span class="wf-btns">${!busy && wfView.status === "paused" ? `<button class="btn sm primary" type="button" data-wf="go">Continue</button>` : ""}
      <button class="btn sm" type="button" data-wf="stop">Stop workflow</button></span>`;
    wfBar.querySelector('[data-wf="go"]')?.addEventListener("click", wfContinue);
    wfBar.querySelector('[data-wf="stop"]').addEventListener("click", wfStop);
  }
  async function loadWorkflow(){
    const id = activeChatId;
    if (!id) return paintWorkflow(null);
    const v = await api(`/api/workflow?chat=${encodeURIComponent(id)}`).catch(() => null);
    if (id === activeChatId && !busy) paintWorkflow(v);
  }
  function wfContinue(){
    if (wfView && !busy && wfView.status === "paused") send(wfView.label || `Continue ${wfView.plan ? "" : "/"}${wfView.name}`, { workflow: "next" });
  }
  async function wfStop(){
    const id = activeChatId;
    if (busy) stopChat();
    paintWorkflow(null);
    if (id) await jpost("/api/workflow/stop", { chat: id }).catch(e => { statusEl.textContent = "✗ " + e.message; });
  }
  // Bumped by every thread switch: a slow load drops out once you moved on.
  let chatSeq = 0, chatLoading = false;
  async function openChat(id){
    if (busy) return busyNote();
    const seq = ++chatSeq;
    chatLoading = true;
    const rec = await fetch(`/api/chats/${encodeURIComponent(id)}`).then(r => r.ok ? r.json() : null).catch(() => null);
    if (seq !== chatSeq) return;
    chatLoading = false;
    if (!rec) { setActiveChat(null); showChat([]); return; }
    setActiveChat(rec.id, rec.title, rec.scope && rec.scope[0]); showChat(rec.messages);
    seenSig = threadSig(rec.messages || []);
    threadUsage = { tokens: rec.tokens || 0, cost: rec.cost || 0 };
    statusEl.textContent = "Ready";
  }
  // Notes to self: always the one thread of this person in this workspace.
  async function openSelf(){
    const seq = ++chatSeq;
    chatLoading = true;
    const { id } = await fetch(`/api/self-chat?ws=${encodeURIComponent(_WS)}`).then(r => r.json()).catch(() => ({}));
    if (seq !== chatSeq) return;
    if (!id) { chatLoading = false; setActiveChat(null); showChat([]); return; }
    const rec = await fetch(`/api/chats/${encodeURIComponent(id)}`).then(r => r.ok ? r.json() : null).catch(() => null);
    if (seq !== chatSeq) return;
    chatLoading = false;
    setActiveChat(id, "Notes to self"); showChat(rec?.messages || []);
    seenSig = threadSig(rec?.messages || []);
    statusEl.textContent = "Ready";
  }
  async function sendNote(text){
    input.value = ""; input.style.height = "";
    try {
      const r = await jpost("/api/self-note", { ws: _WS, text });
      setActiveChat(r.id, "Notes to self"); showChat(r.messages); seenSig = threadSig(r.messages);
    } catch (e) { input.value = text; statusEl.textContent = "✗ " + e.message; }
  }
  function newChat(){
    if (roomById(activeRoomId)?.kind === "self") return openSelf();
    if (busy) return busyNote();
    chatSeq++;
    chatLoading = false;
    setActiveChat(null); showChat([]); statusEl.textContent = "Ready";
    fetch("/api/chat-reset", { method: "POST" }).catch(() => {});
  }
  function relTime(ts){
    const d = (Date.now() / 1000) - (ts || 0);
    if (d < 60) return "now";
    if (d < 3600) return Math.floor(d / 60) + "m";
    if (d < 86400) return Math.floor(d / 3600) + "h";
    return Math.floor(d / 86400) + "d";
  }
  async function renderChatList(){
    const { chats = [] } = await fetch(`/api/chats?room=${encodeURIComponent(activeRoomId)}`).then(r => r.json()).catch(() => ({}));
    chatListEl.innerHTML = chats.length ? chats.map(c =>
      `<div class="cl-row${c.id === activeChatId ? " active" : ""}" data-chat="${esc(c.id)}">
         <span class="cl-title">${esc(c.title || "New chat")}</span>
         ${c.tokens || c.cost ? `<span class="cl-when">${esc(fmtUsage(c.tokens, c.cost))}</span>` : ""}
         <span class="cl-when">${relTime(c.updated)}</span>
         <button class="cl-del" data-del="${esc(c.id)}" title="Delete chat" aria-label="Delete chat">${icon("x")}</button>
       </div>`).join("") : `<div class="cl-empty">No threads in this channel yet.</div>`;
  }
  chatListEl.addEventListener("click", async e => {
    const del = e.target.closest("[data-del]");
    if (del) {
      e.stopPropagation();
      if (busy && del.dataset.del === activeChatId) return busyNote();
      if (!del.classList.contains("armed")) {
        // Two-step delete: first click arms, second (within 3s) deletes.
        del.classList.add("armed"); del.textContent = "Delete?";
        setTimeout(() => { del.classList.remove("armed"); del.innerHTML = icon("x"); }, 3000);
        return;
      }
      await fetch(`/api/chats/${encodeURIComponent(del.dataset.del)}/delete`, { method: "POST" }).catch(() => {});
      if (del.dataset.del === activeChatId) { setActiveChat(null); showChat([]); }
      return renderChatList();
    }
    const row = e.target.closest("[data-chat]");
    if (row) { chatListEl.hidden = true; openChat(row.dataset.chat); }
  });
  document.getElementById("chat-list-btn").onclick = async e => {
    e.stopPropagation();
    if (chatListEl.hidden) await renderChatList();
    chatListEl.hidden = !chatListEl.hidden;
  };
  // Close the list on any outside click or Esc, like other dropdowns.
  document.addEventListener("click", e => {
    if (!chatListEl.hidden && !chatListEl.contains(e.target)) chatListEl.hidden = true;
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !chatListEl.hidden) chatListEl.hidden = true;
  });
  function newThread(){ chatListEl.hidden = true; newChat(); }
  // Others write in shared threads too: re-read the open one while idle.
  let polling = false;
  async function pollThread(){
    if (polling || busy || chatLoading || !activeChatId || document.visibilityState !== "visible") return;
    if (wfView && wfView.status === "running") loadWorkflow();   // the server runs its steps: follow it
    polling = true;
    const id = activeChatId, seq = chatSeq;
    try {
      const rec = await fetch(`/api/chats/${encodeURIComponent(id)}`).then(r => r.ok ? r.json() : null).catch(() => null);
      if (!rec || busy || id !== activeChatId || seq !== chatSeq) return;
      const msgs = rec.messages || [];
      const sig = threadSig(msgs);
      if (sig !== seenSig) {
        seenSig = sig;
        const atEnd = stream.scrollHeight - stream.scrollTop - stream.clientHeight < 40;
        const keep = stream.scrollTop;
        showChat(msgs);
        if (!atEnd) stream.scrollTop = keep;
        threadUsage = { tokens: rec.tokens || 0, cost: rec.cost || 0 };
      }
    } finally { polling = false; }
  }
  setInterval(pollThread, 5000);
  document.getElementById("chat-new").onclick = newThread;
  // Pre-saved-chats builds kept one transcript in localStorage; drop it.
  try { localStorage.removeItem("chatHistory"); localStorage.removeItem("chatSessionId"); } catch {}

  // ── integrated terminal (lazy WS connect + PTY spawn on first open) ───────
  let term, termSock, termFit;
  function initTerminal(){
    term = new Terminal({ fontFamily: cssValue("--ui-font-mono", "ui-monospace, SFMono-Regular, Menlo, monospace"),
                          fontSize: cssPx("--ui-terminal-font-size", 12),
                          theme: { background: cssValue("--ui-color-terminal", "black") } });
    termFit = new FitAddon.FitAddon();
    term.loadAddon(termFit);
    term.open(document.getElementById("term"));
    termFit.fit();
    termSock = new WebSocket(`ws://${location.host}/ws/terminal`);
    termSock.binaryType = "arraybuffer";
    termSock.onopen = () => sendResize();
    termSock.onmessage = e => term.write(new Uint8Array(e.data));
    termSock.onclose = () => { if (term) term.write("\r\n[session ended — toggle the terminal to reconnect]\r\n"); };
    term.onData(d => { if (termSock && termSock.readyState === 1) termSock.send(d); });
    window.addEventListener("resize", () => { if (termFit) { termFit.fit(); sendResize(); } });
    term.attachCustomKeyEventHandler(e => {
      if (e.type !== "keydown" || !e.metaKey || e.key !== "v") return true;
      (async () => {
        try {
          const items = await navigator.clipboard.read();
          const imgItem = items.find(i => i.types.some(t => t.startsWith("image/")));
          if (imgItem) {
            const imgType = imgItem.types.find(t => t.startsWith("image/"));
            const blob = await imgItem.getType(imgType);
            const b64 = await new Promise(res => {
              const r = new FileReader(); r.onload = () => res(r.result.split(",")[1]); r.readAsDataURL(blob);
            });
            const ext = imgType.split("/")[1] || "png";
            const { path } = await jpost("/api/upload-temp", { data: b64, ext, ws: _WS });
            if (termSock && termSock.readyState === 1) termSock.send(path);
            return;
          }
        } catch {}
        const text = await navigator.clipboard.readText().catch(() => "");
        if (text && termSock && termSock.readyState === 1) termSock.send(text);
      })();
      return false;
    });
  }
  function sendResize(){
    if (termSock && termSock.readyState === 1 && term)
      termSock.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
  }
  function toggleTerminal(){
    if (isPerson()) return;   // the terminal is the owner's, on this machine only
    const panel = document.getElementById("term-panel");
    const opening = panel.classList.toggle("open");
    document.getElementById("term-close").textContent = opening ? "close" : "open ⌃`";
    if (opening && !term) initTerminal();
    // fit after the height transition settles, else xterm sizes to 0 rows
    if (opening) setTimeout(() => { if (termFit) { termFit.fit(); sendResize(); } }, 160);
  }
  document.getElementById("term-tab").onclick   = e => { if (!e.target.closest("#term-close")) toggleTerminal(); };
  document.getElementById("term-close").onclick = e => { e.stopPropagation(); toggleTerminal(); };
  // Cursor-style toggle: Ctrl+`
  document.addEventListener("keydown", e => {
    if (e.ctrlKey && e.key === "`") { e.preventDefault(); toggleTerminal(); }
  });

  // ── file attachments (button · paste · drag-drop) ─────────────────────────
  let attachedFiles = [];

  async function readFile(file){
    if (file.type.startsWith("image/")) {
      // Saved in this workspace's private upload folder; the bot opens the file to see it.
      try {
        const b64 = await new Promise((res, rej) => {
          const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1]); r.onerror = rej; r.readAsDataURL(file);
        });
        const { path } = await jpost("/api/upload-temp", { data: b64, ext: (file.type.split("/")[1] || "png").replace("jpeg", "jpg"), ws: _WS });
        return `[image: ${file.name}, saved at ${path}. Open that file with your file-read tool to see it.]`;
      } catch (e) {
        toast("✗ Image not attached: " + (e.message || "upload failed"));
        return `[image: ${file.name}, could not be attached]`;
      }
    }
    try {
      let t = await file.text();
      if (t.indexOf(String.fromCharCode(0)) !== -1) return `[binary: ${file.name}]`;  // NUL byte => not text
      if (t.length > CTX_ATTACH_CAP) {
        t = t.slice(0, CTX_ATTACH_CAP)
            + `\n[…truncated ${t.length - CTX_ATTACH_CAP} chars — use osctl read-file for full doc]`;
      }
      return t;
    } catch { return `[binary: ${file.name}]`; }
  }

  async function refreshChatStatus(base){
    try {
      const { turn_count } = await fetch("/api/chat-session").then(r => r.json());
      const n = turn_count || 0;
      const usage = fmtUsage(threadUsage.tokens, threadUsage.cost);
      statusEl.textContent = (base || "Ready") + ` · turn ${n}` + (usage ? ` · ${usage}` : "");
    } catch {
      if (base) statusEl.textContent = base;
    }
  }
  async function addFiles(fileList){
    for (const file of fileList) {
      attachedFiles.push({ name: file.name, content: await readFile(file) });
    }
    renderAttachments();
  }

  // The + button opens the manual picker (skills · web search · attach file); file attach
  // is reachable from inside it, plus paste & drag-drop still work directly.
  attachBtn.onclick = () => openPicker();
  fileInput.onchange = async e => { await addFiles(e.target.files); fileInput.value = ""; };

  // Cmd+V of a file/image lands in clipboardData.files; plain text falls through.
  input.addEventListener("paste", e => {
    const files = e.clipboardData && e.clipboardData.files;
    if (files && files.length) { e.preventDefault(); addFiles(files); }
  });

  // Drag a file anywhere onto the composer to attach it.
  const composeEl = attachBtn.closest(".compose");
  composeEl.addEventListener("dragover", e => { e.preventDefault(); composeEl.classList.add("drag"); });
  composeEl.addEventListener("dragleave", e => { if (e.target === composeEl) composeEl.classList.remove("drag"); });
  composeEl.addEventListener("drop", e => {
    e.preventDefault(); composeEl.classList.remove("drag");
    if (e.dataTransfer.files.length) addFiles(e.dataTransfer.files);
  });

  // ── voice: dictate into the composer (the browser's speech recognition) ───
  // The words land in the message box; nothing is sent until you press Send.
  const micBtn = document.getElementById("mic-btn");
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  let rec = null;       // the recognizer listening now
  let lastRec = null;   // the latest one: it can still deliver words for a moment after stopping
  // WebKit fires no "end" after an error, so the button is reset here, never only in onend.
  function micOff(r){
    if (rec !== r) return;
    rec = null;
    micBtn.classList.remove("rec"); micBtn.setAttribute("aria-pressed", "false");
    micBtn.title = "Dictate (speak, then click again to stop)";
  }
  // drop: a send, a keypress or another thread took over, so late results must not write into the box.
  function stopDictation(drop){
    const r = lastRec; if (!r) return;
    if (drop) r.onresult = null;
    if (rec === r) { try { r.stop(); } catch {} micOff(r); }
  }
  function startDictation(){
    const r = rec = lastRec = new Speech();
    r.lang = navigator.language || "en-US";   // the language you speak, not the page's
    r.continuous = true; r.interimResults = true;
    const pos = input.selectionStart, before = input.value.slice(0, pos), after = input.value.slice(pos);
    const sep = before && !/\s$/.test(before) ? " " : "";
    let finalText = "";
    r.onresult = e => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        if (e.results[i].isFinal) finalText += e.results[i][0].transcript;
        else interim += e.results[i][0].transcript;
      }
      const said = (finalText + interim).trim();
      input.value = before + (said ? sep + said : "") + after;
      const caret = (before + (said ? sep + said : "")).length;
      input.setSelectionRange(caret, caret);
      input.dispatchEvent(new Event("input"));   // keep textarea autosize in sync
    };
    r.onerror = e => {
      micOff(r);
      if (e.error === "not-allowed" || e.error === "service-not-allowed")
        toast("✗ Microphone or speech recognition blocked: allow Leo Bot in System Settings, Privacy & Security");
      else if (e.error !== "no-speech" && e.error !== "aborted") toast("✗ Dictation stopped: " + e.error);
    };
    r.onend = () => { const listening = rec === r; micOff(r); if (listening) input.focus(); };
    try { r.start(); } catch { rec = null; return; }
    micBtn.classList.add("rec"); micBtn.setAttribute("aria-pressed", "true");
    micBtn.title = "Stop dictation";
  }
  if (Speech) {
    micBtn.hidden = false;
    micBtn.onclick = () => rec ? stopDictation() : startDictation();
    // Typing takes over: late results would otherwise write over the keys you press.
    input.addEventListener("keydown", e => { if (lastRec && !e.isComposing) stopDictation(true); });
  }

  function renderAttachments(){
    attachEl.innerHTML = attachedFiles.map((f, i) =>
      `<span class="att-chip">${esc(f.name)}<button data-ai="${i}" title="Remove">✕</button></span>`
    ).join("");
    attachEl.querySelectorAll("[data-ai]").forEach(b =>
      b.onclick = () => { attachedFiles.splice(+b.dataset.ai, 1); renderAttachments(); }
    );
  }

  // ── @-mention autocomplete (references real entities from _TREE) ───────────
  let mentions = [];                       // {token, type, slug, name}
  let menuItems = [], menuIdx = 0;
  const menu = document.createElement("div");
  menu.className = "mention-menu"; menu.style.display = "none";
  composeEl.appendChild(menu);

  // @  → entities (project/profile/channel/post) — their content is inlined.
  // /  → skills + tools (web search, attach file) — routing tokens, not inlined.
  function mentionCandidates(trigger, privateSkills = []){
    const out = [];
    if (trigger === "/") {
      out.push({ type:"action", slug:"__attach", name:"Attach file…", meta:"upload a document" });
      out.push({ type:"tool",   slug:"web",      name:"Web search",   meta:"let the OS research online this turn" });
      if (!isPerson()) out.push({ type:"skill", slug:"plan", name:"plan", meta:"ask for a plan: steps for the teammates this needs" });
      for (const s of _SKILLS)
        out.push({ type:"skill", slug:s.name, name:s.name,
                   meta:(s.kind === "workflow" ? "workflow · " : "") + (s.description||"").replace(/^Workflow\.\s*/, "").slice(0, 90) });
      const known = new Set(out.map(c => c.slug));
      for (const name of privateSkills)
        if (!known.has(name)) out.push({ type:"skill", slug:name, name, meta:"private workspace skill" });
      return out;
    }
    const members = roomById(activeRoomId)?.members || [];
    const ranked = _BOTS.filter(b => b.active).sort((a, b) => members.includes(b.id) === members.includes(a.id) ? 0 : members.includes(a.id) ? -1 : 1);
    for (const b of ranked)
      out.push({ type:"bot", id:b.id, slug:b.handle, name:b.name, meta:"@" + b.handle });
    // A company's chat only references that company (HQ sees every one).
    const tree = _WS === "hq" ? _TREE : _TREE.filter(p => p.slug === _WS);
    const ownProfiles = new Set(tree.flatMap(p => (p.profiles || []).map(x => x.slug)));
    for (const p of tree) {
      out.push({ type:"project", slug:p.slug, osId:OSID.proj(p.slug), name:p.name, meta:(p.kind||p.type||"project") });
      for (const s of PROJECT_SECTIONS)
        out.push({
          type:"section",
          slug:`${p.slug}/${s.key}`,
          osId:OSID.tabProj(p.slug, s.key),
          name:`${p.name} · ${s.label}`,
          meta:"section",
        });
      for (const prof of (p.profiles||[])) {
        out.push({ type:"profile", slug:prof.slug, osId:OSID.prof(prof.slug), name:prof.name, meta:"profile" });
        for (const ch of (prof.channels||[]))
          out.push({ type:"channel", slug:ch.slug, osId:OSID.chan(ch.slug), name:(PLAT_NAME[ch.platform]||ch.platform), meta:(ch.platform||"channel") });
      }
    }
    for (const post of _POSTS.filter(x => _WS === "hq" || ownProfiles.has(x.profile_slug))) {
      out.push({
        type:"post",
        slug:post.id,
        osId:OSID.post(post.id),
        name:(post.working_title || post.pillar || post.id),
        meta:`${post.profile_name||post.profile_slug} · ${post.status||""}`.trim(),
      });
    }
    return out;
  }
  // the @- or /-query immediately left of the caret, or null
  function activeQuery(){
    const pos = input.selectionStart;
    const before = input.value.slice(0, pos);
    const m = before.match(/(^|\s)([@/])([\w.-]*)$/);
    return m ? { q: m[3].toLowerCase(), trigger: m[2], start: pos - m[3].length - 1, end: pos } : null;
  }
  let menuVersion = 0;
  let skillLookup = null;
  let pickAfterLookup = false;
  function closeMenu(){
    menuVersion++;
    skillLookup = null;
    pickAfterLookup = false;
    menu.style.display = "none";
    menuItems = [];
    menuIdx = 0;
  }
  async function openMenu(){
    const aq = activeQuery();
    if (!aq) return closeMenu();
    const version = ++menuVersion;
    const room = activeRoomId;
    pickAfterLookup = false;
    let privateSkills = [];
    if (aq.trigger === "/" && !isPerson() && roomById(room)?.kind !== "self") {
      const draft = input.value;
      // Match core/bots.py's mention boundaries, including Unicode word characters.
      const tags = (draft.toLowerCase().match(/(?<![\p{L}\p{N}_@/])@[a-z0-9][a-z0-9-]*(?![\p{L}\p{N}_-])/gu) || []).join(" ");
      const url = `/api/private-skills?${new URLSearchParams({ room, tags })}`;
      if (skillLookup?.url !== url) {
        const lookup = { url, result: api(url, { cache: "no-store" }).catch(() => []) };
        skillLookup = lookup;
        lookup.result.then(() => { if (skillLookup === lookup) skillLookup = null; });
      }
      menu.style.display = "none";
      privateSkills = await skillLookup.result;
      if (version !== menuVersion || room !== activeRoomId) return;
      if (input.value !== draft || input.selectionStart !== aq.end) return closeMenu();
    } else {
      skillLookup = null;
    }
    const candidates = mentionCandidates(aq.trigger, privateSkills)
      .filter(c => c.slug.toLowerCase().includes(aq.q) || c.name.toLowerCase().includes(aq.q)
        || (c.osId||"").toLowerCase().includes(aq.q));
    if (aq.trigger === "/" && aq.q)
      candidates.sort((a, b) => Number(b.slug.toLowerCase() === aq.q) - Number(a.slug.toLowerCase() === aq.q));
    menuItems = candidates.slice(0, 8);
    if (!menuItems.length) return closeMenu();
    menuIdx = 0;
    paintMenu();
    if (pickAfterLookup) pickMention(menuIdx);
  }
  function paintMenu(){
    const ICON = { project:"folder", profile:"users", channel:"hash", post:"doc", section:"layers", skill:"zap", tool:"globe", action:"clip" };
    menu.innerHTML = menuItems.map((c, i) =>
      `<div class="mi${i===menuIdx?" sel":""}" data-i="${i}">
         <span class="mi-ic">${c.type === "bot" ? botAvatar(botById(c.id)) : icon(ICON[c.type] || "hash")}</span><b>${esc(c.name)}</b>
         <span class="mi-meta">${esc(c.type)} · ${esc(c.meta)}</span></div>`
    ).join("");
    menu.querySelectorAll(".mi").forEach(el =>
      el.onmousedown = e => { e.preventDefault(); pickMention(+el.dataset.i); });
    menu.style.display = "block";
  }
  function pickMention(i){
    const c = menuItems[i]; if (!c) return;
    const aq = activeQuery(); if (!aq) return;
    // "Attach file" action: drop the typed "/" and open the file picker.
    if (c.type === "action" && c.slug === "__attach") {
      input.value = input.value.slice(0, aq.start) + input.value.slice(aq.end);
      input.setSelectionRange(aq.start, aq.start);
      closeMenu(); fileInput.click(); input.dispatchEvent(new Event("input"));
      return;
    }
    // Skills/tools (/slug) and bots (@handle) are routing tokens read server-side,
    // never inlined, so they are NOT tracked in mentions[]. Entities use @slug and ARE tracked.
    const sigil = (c.type === "skill" || c.type === "tool") ? "/" : "@";
    const token = sigil + (c.osId || c.slug);
    const routing = c.type === "skill" || c.type === "tool" || c.type === "bot";
    input.value = input.value.slice(0, aq.start) + token + " " + input.value.slice(aq.end);
    const caret = aq.start + token.length + 1;
    input.setSelectionRange(caret, caret);
    if (!routing && !mentions.some(m => m.token === token))
      mentions.push({ token, type:c.type, slug:mentionBare(c), osId:c.osId||null, name:c.name });
    closeMenu(); input.focus();
    input.dispatchEvent(new Event("input"));   // keep textarea autosize in sync
  }
  // + button = manual picker: insert "/" at the caret and open the skill/tool menu.
  function openPicker(){
    const pos = input.selectionStart;
    const before = input.value.slice(0, pos);
    const sep = (pos === 0 || /\s$/.test(before)) ? "" : " ";
    input.value = before + sep + "/" + input.value.slice(pos);
    const caret = pos + sep.length + 1;
    input.setSelectionRange(caret, caret);
    input.focus(); openMenu();
  }
  // Runs before the send handler below; swallows nav keys while the menu is open.
  input.addEventListener("keydown", e => {
    if (skillLookup && (e.key === "Escape" || e.key === "Enter" || e.key === "Tab")) {
      if (e.key === "Escape") closeMenu();
      else pickAfterLookup = true;
      e.preventDefault(); e.stopImmediatePropagation(); return;
    }
    if (menu.style.display === "none") return;
    if (e.key === "ArrowDown") { menuIdx = (menuIdx + 1) % menuItems.length; paintMenu(); e.preventDefault(); e.stopImmediatePropagation(); }
    else if (e.key === "ArrowUp") { menuIdx = (menuIdx - 1 + menuItems.length) % menuItems.length; paintMenu(); e.preventDefault(); e.stopImmediatePropagation(); }
    else if (e.key === "Enter" || e.key === "Tab") { pickMention(menuIdx); e.preventDefault(); e.stopImmediatePropagation(); }
    else if (e.key === "Escape") { closeMenu(); e.preventDefault(); e.stopImmediatePropagation(); }
  });
  input.addEventListener("input", openMenu);
  input.addEventListener("blur", () => setTimeout(closeMenu, 120));

  // ── chat ─────────────────────────────────────────────────────────────────
  const history = [];
  let busy = false;
  selectRoom(activeRoomId);   // restore last room + its open thread
  let chatAbort = null;   // AbortController for the in-flight /api/ask stream

  // ESC stops the current turn: abort the SSE stream client-side AND tell the
  // server to kill the claude subprocess (otherwise it keeps burning tokens).
  function stopChat(){
    if (!busy) return false;
    if (chatAbort) chatAbort.abort();
    fetch("/api/chat-stop", { method: "POST" }).catch(() => {});
    return true;
  }

  function setMsgContent(el, role, text){
    if (role === "user" || role === "assistant") el.innerHTML = formatChatText(text);
    else el.textContent = text;
  }

  // Sender line of a message row: avatar, bold name, a muted note, the time.
  function paintSender(div, { avatar, name, note = "" }){
    div.querySelector(":scope > .av").outerHTML = avatar;
    div.querySelector(".mh-name").textContent = name;
    div.querySelector(".mh-note").textContent = note;
  }
  function clock(ts){ return ts ? new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : ""; }

  // askedBy: a teammate pulled this bot in ("asked by @cmo"); "user" = co-tagged.
  // handoffFrom: a teammate passed the work to this bot (HANDOFF line, or a tag it does not own).
  function botLabel(div, bot, handoffFrom, askedBy, hop){
    // A streamed bot record is short (no picture): complete it from the bot the page knows.
    const b = typeof bot === "string" ? botById(bot) : { ...bot, ...botById(bot?.id) };
    if (!b?.id && !b?.name) return;
    const from = handoffFrom ? botById(handoffFrom) : null;
    const asker = askedBy && askedBy !== "user" ? botById(askedBy) : null;
    const via = from ? `from @${from.handle}` + (hop > 1 ? ` · hop ${hop}` : "") : "";   // a chain's later links
    paintSender(div, { avatar: botAvatar(b), name: botDisplayLabel(b),
      note: asker ? `asked by @${asker.handle}` : via });
    div.classList.toggle("consulted", !!asker);
    div.classList.remove("unnamed");
  }

  // Under a bot reply: what it saved (one slim row each) and the approval it
  // asks for. Token use sits in the time's tooltip.
  function decorateReply(div, m){
    const main = div.querySelector(".msg-main");
    main.querySelector(".deliv-list")?.remove();
    main.querySelectorAll(".approval-bar").forEach(e => e.remove());
    main.querySelector(".msg-notices")?.remove();
    if (m.notices?.length) {   // spending cap notes, saved on the reply
      const box = document.createElement("div");
      box.className = "msg-notices";
      m.notices.forEach(t => {
        const chip = document.createElement("div");
        chip.className = "tool-chip";
        chip.textContent = t;
        box.appendChild(chip);
      });
      main.appendChild(box);
    }
    const usage = fmtUsage(m.tokens, m.cost);
    const via = m.engine_label ? `via ${m.engine_label}` : "";
    div.querySelector(".mh time").title = [usage && `${usage} (tokens · estimated cost)`, via].filter(Boolean).join(" · ");
    main.querySelector(".msg-via")?.remove();
    if (via && m.engine !== "claude-code") {
      const tag = document.createElement("small");
      tag.className = "msg-via";
      tag.textContent = via;
      main.appendChild(tag);
    }
    const botId = typeof m.bot === "object" ? m.bot?.id : m.bot;
    if (m.deliverables?.length) {
      const box = document.createElement("div");
      box.className = "deliv-list";
      box.innerHTML = m.deliverables.map((d, i) => `<div class="deliv-row">
          <span class="deliv-ic">${icon(KIND_META[d.kind]?.[0] || "doc")}</span>
          <span class="deliv-t"><b>${esc(d.label)}</b><small>${esc([KIND_META[d.kind]?.[2] || d.kind, d.profile && profileName(d.profile), delivChannels(d)].filter(Boolean).join(" · "))}</small></span>
          ${d.status ? `<span class="tag">${esc(d.status)}</span>` : ""}
          <button class="link-btn" data-deliv="${i}">Open in canvas</button></div>`).join("");
      box.querySelectorAll("[data-deliv]").forEach(b => b.onclick = () =>
        openDeliverable({ ...m.deliverables[+b.dataset.deliv], bot: botId }));
      main.appendChild(box);
    }
    if (m.workflow_offer?.name) {
      const bar = document.createElement("div");
      bar.className = "approval-bar";
      bar.innerHTML = `<span class="ap-sum">${m.job ? "This loop suggests a workflow" : "Suggested workflow"}: /${esc(m.workflow_offer.name)}</span>
        <button class="btn sm primary" data-wf-offer>Start /${esc(m.workflow_offer.name)}</button>`;
      bar.querySelector("[data-wf-offer]").onclick = () => startWorkflow(m.workflow_offer);
      main.appendChild(bar);
    }
    // A private chat's handoff: only its bot answers here, so the user asks the teammate in theirs.
    const peer = m.suggest?.bot && botById(m.suggest.bot);
    if (peer) {
      const bar = document.createElement("div");
      bar.className = "approval-bar";
      bar.innerHTML = `<span class="ap-sum">Suggests asking @${esc(peer.handle)}: ${esc(m.suggest.task)}</span>
        <button class="btn sm primary" data-ask-peer>Ask @${esc(peer.handle)}</button>`;
      bar.querySelector("[data-ask-peer]").onclick = () => askPeer(peer.id, m.suggest.task);
      main.appendChild(bar);
    }
    if (m.plan?.title) main.appendChild(planCard(div, m));
    if (m.team?.title) main.appendChild(teamCard(div, m));
    if (m.approval && _APPROVALS.some(a => a.id === (m.approval.id || m.approval))) {
      const a = typeof m.approval === "object" ? m.approval : _APPROVALS.find(x => x.id === m.approval);
      const bar = document.createElement("div");
      bar.className = "approval-bar";
      bar.innerHTML = `<span class="ap-sum">${esc(a.summary)}</span>
        <button class="btn sm primary" data-ap="approved">Approve</button>
        <button class="btn sm" data-ap="edit">Edit first</button>
        <button class="btn sm ghost" data-ap="rejected">Skip</button>`;
      bar.querySelectorAll("[data-ap]").forEach(b => b.onclick = () => {
        if (b.dataset.ap === "edit") { input.value = "Change before saving: "; input.focus(); input.dispatchEvent(new Event("input")); return; }
        bar.remove();
        send(b.dataset.ap === "approved" ? "Yes, approved." : "No, skip it.", { approval: b.dataset.ap });
      });
      main.appendChild(bar);
    }
  }

  // A bot's drafted plan (dashboard/workflow_turns.py): Approve starts its run once, Reject sends the
  // bot your note, a started plan can be saved as a template. Only the owner gets the buttons; the
  // server reads the steps from the saved message, never from here.
  function planStepLine(line){
    const f = {};
    line.split("|").forEach(p => { const k = p.indexOf(":"); if (k > 0) f[p.slice(0, k).trim().toLowerCase()] = p.slice(k + 1).trim(); });
    const bot = (f.bot || "").replace(/^@/, "");
    const bits = [`@${bot}`, f.skill && `/${f.skill.replace(/^\//, "")}`, f.output,
      (f.gate || "").toLowerCase() === "approval" && "gate: approval", f.checker && `checker @${f.checker.replace(/^@/, "")}`,
      f.consult && `consult ${f.consult}`, (f.team || "").toLowerCase() === "yes" && "team", f.debate && f.debate !== "0" && `debate ${f.debate}`];
    return bits.filter(Boolean).join(" · ");
  }
  async function rejectWithFeedback(url, ref, note, fallback, markRejected, sameThread){
    const got = await jpost(url, ref);
    markRejected();
    // A rejection is saved on the original card. Never send its note in a new context.
    if (!sameThread()) return;
    const handle = botById(got.bot)?.handle || got.bot;
    send(`@${handle} ${note || fallback}`, { reply_in_thread: true, ...(note ? {} : { canned: true }) }, sameThread);
  }
  function cardStillInThread(){
    const ws = _WS, room = activeRoomId, chat = activeChatId, seq = chatSeq;
    return () => !chatLoading && _WS === ws && activeRoomId === room && activeChatId === chat && chatSeq === seq;
  }
  function planCard(row, m){
    const p = m.plan, owner = !isPerson();
    const box = document.createElement("div");
    box.className = "approval-bar plan-card";   // not .app-card: renderAppCards clears those
    // A step that named its own bot as checker was corrected by the server (core/plans.py).
    const steps = (p.lines || []).map((l, i) => {
      const fix = (p.fixed || [])[i];
      return `<li>${esc(planStepLine(l))}${fix ? ` <small class="plan-fix">(${esc(fix)})</small>` : ""}</li>`;
    }).join("");
    let foot = "";
    if (owner && p.status === "offered") {
      foot = `<div class="app-btns"><button class="btn sm primary" type="button" data-plan="approve">Approve</button>
        <button class="btn sm" type="button" data-plan="reject">Reject</button></div>
        <div class="app-edit" hidden><label>What should change? (optional)<input type="text" maxlength="500" data-plan-note></label>
        <div class="app-btns"><button class="btn sm" type="button" data-plan="send-reject">Send</button></div></div>`;
    } else if (p.status === "started") {
      foot = `<div class="app-result">Started${owner && p.run_chat && p.run_chat !== activeChatId ? ` · <button class="link-btn" type="button" data-plan="open">Open the run</button>` : ""}</div>`
        + (owner && !p.saved_as ? `<div class="app-edit plan-save"><label>Save as template (name)<input type="text" maxlength="60" placeholder="vendor-pick" data-plan-name></label>
          <div class="app-btns"><button class="btn sm" type="button" data-plan="save">Save</button></div></div>` : "")
        + (p.saved_as ? `<div class="app-result">Saved as /${esc(p.saved_as)}</div>` : "");
    } else if (p.status === "rejected") {
      foot = `<div class="app-result">Rejected</div>`;
    }
    box.innerHTML = `<div class="app-card-h"><b>Plan: ${esc(p.title)}</b><small>${esc(p.brief || "")}</small></div>
      <ol class="plan-steps">${steps}</ol>${foot}<div class="app-result" data-plan-msg hidden></div>`;
    const say = t => { const el = box.querySelector("[data-plan-msg]"); el.textContent = t; el.hidden = !t; };
    const sameThread = cardStillInThread();
    const ref = () => {
      const i = Number(row.dataset.i);
      if (!sameThread() || !row.isConnected || !activeChatId || !Number.isInteger(i) || row.dataset.i === undefined) { say("Reload the thread, then try again."); return null; }
      return { chat: activeChatId, msg: i };
    };
    const redraw = () => decorateReply(row, m);
    box.querySelectorAll("[data-plan]").forEach(b => b.onclick = async () => {
      const what = b.dataset.plan;
      if (what === "open") {
        // The run is in this thread, or in a new one in #general (see workflow_turns._approve).
        if (p.run_chat === activeChatId) return;
        return openThread({ ws: _WS, room: `${_WS}/general`, chat: p.run_chat });
      }
      if (busy) return busyNote();
      if (what === "reject") { box.querySelector(".app-edit").hidden = false; box.querySelector("[data-plan-note]").focus(); return; }
      const r = ref();
      if (!r) return;
      try {
        if (what === "approve") {
          // A DM, or a thread that already runs a workflow: the run gets a new thread in #general.
          const room = roomById(activeRoomId);
          if (room?.kind === "dm" || wfView) { await selectRoom(`${_WS}/general`); newThread(); }
          send(`Approved plan: ${p.title}`, { workflow: "plan", plan_ref: r });
        } else if (what === "send-reject") {
          const note = box.querySelector("[data-plan-note]")?.value.trim();
          await rejectWithFeedback("/api/workflow/plan/reject", r, note,
            "No plan: answer the request yourself.", () => { p.status = "rejected"; if (sameThread()) redraw(); }, sameThread);
        } else if (what === "save") {
          const name = box.querySelector("[data-plan-name]").value.trim();
          if (!name) return say("Give the template a name.");
          const got = await jpost("/api/workflow/plan/save", { ...r, name });
          p.saved_as = got.name;
          if (!_SKILLS.some(x => x.name === got.name)) _SKILLS.push({ name: got.name, description: p.brief || "", kind: "workflow" });
          redraw();
        }
      } catch (e) { say(e.message); }
    });
    return box;
  }

  // A bot's proposed team change (core/team_changes.py): per operation its before/after rows, the
  // role-text diff (full text for a new bot), access raises and skill moves marked. Approve applies it
  // once (the server reads the block from the saved message), Reject sends the bot your note, Undo
  // restores what it set. The server works the rows out; this only draws them. Owner-only buttons.
  function teamOpHtml(o){
    const head = o.op === "channel" ? `#${o.target}` : o.op === "skill" ? `/${o.target}` : `@${o.target}`;
    const marks = (o.marks || []).map(x => `<span class="tag">${esc(x)}</span>`).join(" ");
    const rows = (o.rows || []).map(r => `<div>${esc(r)}</div>`).join("");
    const diff = o.diff?.length ? `<pre class="team-diff">${esc(o.diff.join("\n"))}</pre>` : "";
    const full = o.full ? `<pre class="team-diff">${esc(o.full)}</pre>` : "";
    const tpl = o.templates?.length ? `<small>Saved templates this move breaks: ${esc(o.templates.map(t => "/" + t).join(", "))}</small>` : "";
    return `<li><b>${esc(o.op)} ${esc(head)}</b> ${marks}${rows}${diff}${full}${tpl}</li>`;
  }
  function teamCard(row, m){
    const t = m.team, owner = !isPerson();
    const box = document.createElement("div");
    box.className = "approval-bar plan-card team-card";   // not .app-card: renderAppCards clears those
    let foot = "";
    if (owner && t.status === "offered") {
      foot = `<div class="app-btns"><button class="btn sm primary" type="button" data-team="approve">Approve</button>
        <button class="btn sm" type="button" data-team="reject">Reject</button></div>
        <div class="app-edit" hidden><label>What should change? (optional)<input type="text" maxlength="500" data-team-note></label>
        <div class="app-btns"><button class="btn sm" type="button" data-team="send-reject">Send</button></div></div>`;
    } else if (t.status === "applied") {
      foot = `<div class="app-result">Applied${owner ? ` · <button class="link-btn" type="button" data-team="undo">Undo</button>` : ""}</div>`;
    } else if (t.status === "rejected") {
      foot = `<div class="app-result">Rejected</div>`;
    } else if (t.status === "undone") {
      foot = `<div class="app-result">Undone${t.note ? `: ${esc(t.note)}` : ""}</div>`;
    }
    box.innerHTML = `<div class="app-card-h"><b>Team change: ${esc(t.title)}</b><small>${esc(t.why || "")}</small></div>
      <ol class="plan-steps">${(t.lines || []).map(teamOpHtml).join("")}</ol>${foot}<div class="app-result" data-team-msg hidden></div>`;
    const say = x => { const el = box.querySelector("[data-team-msg]"); el.textContent = x; el.hidden = !x; };
    const sameThread = cardStillInThread();
    const ref = () => {
      const i = Number(row.dataset.i);
      if (!sameThread() || !row.isConnected || !activeChatId || !Number.isInteger(i) || row.dataset.i === undefined) { say("Reload the thread, then try again."); return null; }
      return { chat: activeChatId, msg: i };
    };
    box.querySelectorAll("[data-team]").forEach(b => b.onclick = async () => {
      const what = b.dataset.team;
      if (busy) return busyNote();
      if (what === "reject") { box.querySelector(".app-edit").hidden = false; box.querySelector("[data-team-note]").focus(); return; }
      const r = ref();
      if (!r) return;
      try {
        if (what === "send-reject") {
          const note = box.querySelector("[data-team-note]")?.value.trim();
          await rejectWithFeedback("/api/team-change/reject", r, note,
            "No team change: leave the team as it is.", () => { t.status = "rejected"; if (sameThread()) decorateReply(row, m); }, sameThread);
        } else {
          const got = await jpost(`/api/team-change/${what}`, r);
          Object.assign(t, got.team || {}, got.team ? {} : { status: what === "approve" ? "applied" : "undone" });
          decorateReply(row, m);
          await refreshBots();
        }
      } catch (e) { say(e.message); }
    });
    return box;
  }
  // After a team change: the roster (names, on/off, skills) as the server now has it.
  async function refreshBots(){
    try {
      const d = await api(`/api/bots?ws=${encodeURIComponent(_WS)}`);
      if (d.bots) _BOTS = d.bots;
      renderRail().catch(() => {});
    } catch {}
  }

  // One left-aligned row per message. Returns the body element (.b), which
  // streaming fills; the row is its closest(".msg").
  // Who wrote a user message: `by` = an invited person (none = the owner).
  function senderOf(by, byName){
    const me = isPerson() ? _ME.id : "ceo";
    const who = by || "ceo";
    if (who === me) return { initial: "Y", name: "You" };
    const name = who === "ceo" ? "Owner" : (byName || "Teammate");
    return { initial: name[0].toUpperCase(), name };
  }
  function addMsg(role, text, bot, askedBy, ts, by, byName, handoffFrom, hop){
    const div = document.createElement("div");
    div.className = "msg " + (role === "user" ? "me" : "ai");
    div.innerHTML = `<span class="av"></span><div class="msg-main"><div class="mh"><b class="mh-name"></b><span class="mh-note"></span><time></time></div><div class="b"></div></div>
      <button type="button" class="react-add" title="Add reaction" aria-label="Add reaction">${icon("smile")}</button>`;
    div.querySelector("time").textContent = clock(ts);
    if (role === "user") {
      const who = senderOf(by, byName);
      paintSender(div, { avatar: msgAvatar(by || "ceo", who.name === "You" ? (_ME.name || "You") : who.name), name: who.name });
    }
    else if (bot === false) div.classList.add("unnamed");   // a reply the server has not named a bot for yet
    else botLabel(div, bot || roomById(activeRoomId)?.lead || "cos", handoffFrom || null, askedBy, hop);
    const bubble = div.querySelector(".b");
    setMsgContent(bubble, role, text);
    stream.appendChild(div);
    stream.scrollTop = stream.scrollHeight;
    return bubble;
  }

  // ── emoji reactions (Slack-style): chips under a message, one picker ──
  // People toggle theirs; bots add theirs with a REACT line (server side).
  const REACT_EMOJI = ["👍", "❤️", "😂", "🎉", "🙏", "👀", "✅", "🔥", "🚀", "💯",
                       "🤔", "👏", "😮", "😢", "👎", "❌", "⚠️", "💡", "📌", "⏳"];
  function myReactorId(){ return isPerson() ? _ME.id : "ceo"; }
  function reactorName(r){
    if (r.bot) return botById(r.bot)?.name || `@${r.bot}`;
    return r.by === myReactorId() ? "You" : r.by === "ceo" ? "Owner" : (r.by_name || "Teammate");
  }
  function paintReactions(row, rows){
    row.querySelector(".reacts")?.remove();
    const groups = new Map();
    (rows || []).forEach(r => { if (r?.emoji) groups.set(r.emoji, [...(groups.get(r.emoji) || []), r]); });
    if (!groups.size) return;
    const me = myReactorId();
    const box = document.createElement("div");
    box.className = "reacts";
    box.innerHTML = [...groups].map(([e, rs]) => {
      const mine = rs.some(r => !r.bot && r.by === me);
      const names = rs.map(reactorName).join(", ");
      return `<button type="button" class="react-pill${mine ? " mine" : ""}" data-emoji="${esc(e)}" title="${esc(names)}"
        aria-pressed="${mine}" aria-label="${esc(`${e} ${rs.length}: ${names}`)}"><span class="re">${esc(e)}</span><span class="rc">${rs.length}</span></button>`;
    }).join("");
    row.querySelector(".msg-main").appendChild(box);
  }
  // Function declarations only (hoisted): showChat, defined above, calls these.
  function rowHasBody(m){ return m.role === "user" || !!(m.content || m.approval || m.deliverables?.length || m.notices?.length || m.workflow_offer || m.plan || m.team); }
  function reactPicker(){   // built on first use; its row and anchor live on the function
    if (reactPicker.el) return reactPicker.el;
    const el = reactPicker.el = document.createElement("div");
    el.className = "react-picker";
    el.hidden = true;
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-label", "Add reaction");
    el.innerHTML = REACT_EMOJI.map(e => `<button type="button" data-emoji="${e}" aria-label="React ${e}">${e}</button>`).join("");
    el.addEventListener("click", e => {
      const b = e.target.closest("[data-emoji]");
      if (b && reactPicker.row) toggleReaction(reactPicker.row, b.dataset.emoji);
      closeReactPicker(!!b);
    });
    document.body.appendChild(el);
    return el;
  }
  function openReactPicker(row, anchor){
    const el = reactPicker();
    reactPicker.row = row; reactPicker.anchor = anchor;
    el.hidden = false;
    const a = anchor.getBoundingClientRect(), w = el.offsetWidth, h = el.offsetHeight;
    el.style.left = `${Math.max(8, Math.min(a.right - w, innerWidth - w - 8))}px`;
    el.style.top = `${a.bottom + 4 + h > innerHeight ? Math.max(8, a.top - h - 4) : a.bottom + 4}px`;
    el.querySelector("button")?.focus();
  }
  function reactPickerShown(){ return !!reactPicker.el && !reactPicker.el.hidden; }
  function closeReactPicker(refocus){
    if (!reactPickerShown()) return;
    if (refocus && reactPicker.anchor?.isConnected) reactPicker.anchor.focus();
    reactPicker.el.hidden = true; reactPicker.row = reactPicker.anchor = null;
  }
  async function toggleReaction(row, emoji){
    const i = Number(row.dataset.i), id = activeChatId;
    if (!id || !Number.isInteger(i)) return;
    const res = await fetch(`/api/chats/${encodeURIComponent(id)}/react`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ i, emoji }),
    }).then(r => r.ok ? r.json() : null).catch(() => null);
    if (id !== activeChatId || !row.isConnected) return;
    if (!res) { statusEl.textContent = "Reaction not saved"; return; }
    if (history[i]) history[i].reactions = res.reactions;
    paintReactions(row, res.reactions);
    if (!busy) seenSig = threadSig(history);
  }
  // Log in button in a bot's reply: open the window, then Done saves the login and tells the bot.
  stream.addEventListener("click", async e => {
    const b = e.target.closest(".chat-login");
    if (!b || b.disabled) return;
    e.stopPropagation();
    const bot = b.dataset.loginBot, host = b.dataset.loginHost, ws = _WS;
    b.disabled = true;
    try {
      if (b.dataset.open) {
        await jpost("/api/browser/login/done", { ws, bot });
        b.textContent = `Logged in to ${host}`;
        b.classList.remove("primary");
        const who = botById(bot);
        if (!busy) send(`${who ? "@" + who.handle + " " : ""}done, I logged in to ${host}`, { canned: true });
        return;
      }
      await jpost("/api/browser/login", { ws, bot, url: `https://${host}/` });
      b.dataset.open = "1";
      b.textContent = "Done";
      b.title = `Log in to ${host} in the window that opened, then press Done`;
      b.disabled = false;
    } catch (err) { toast("✗ " + err.message); b.disabled = false; }
  });
  stream.addEventListener("click", e => {
    const add = e.target.closest(".react-add"), pill = e.target.closest(".react-pill");
    const row = (add || pill)?.closest(".msg");
    if (!row?.dataset.i) return;
    e.stopPropagation();
    if (add) return reactPickerShown() && reactPicker.row === row ? closeReactPicker() : openReactPicker(row, add);
    toggleReaction(row, pill.dataset.emoji);
  });
  document.addEventListener("click", e => { if (reactPickerShown() && !reactPicker.el.contains(e.target)) closeReactPicker(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && reactPickerShown()) { e.stopPropagation(); closeReactPicker(true); } }, true);
  stream.addEventListener("scroll", () => closeReactPicker());

  // While a reply streams, a steps card sits above its text: one row per tool the bot ran,
  // the current one lit. When the reply is complete it folds to one line ("Worked through 4
  // steps · 38s") that opens again on click. Steps live on screen only: a reload drops them.
  let steps = [], stepEl = null, stepAnchor = null, stepStart = 0, stepTimer = null;

  function startTurnSteps(anchor){ steps = []; stepEl = null; stepAnchor = anchor; stepStart = 0; clearInterval(stepTimer); stepTimer = null; }

  function addStep(text){
    const view = stepView(text), last = steps[steps.length - 1];
    if (last && last.label === view.label && last.code === view.code) last.n += 1;   // same tool again: one row, ×N
    else steps.push({ ...view, n: 1 });
    if (!stepEl){
      stepStart = Date.now();
      stepEl = document.createElement("details");
      stepEl.className = "steps";
      stepEl.open = true;
      stepAnchor.before(stepEl);   // above the answer text, inside its row
      stepTimer = setInterval(() => paintSteps(false), 1000);
    }
    paintSteps(false);
    stream.scrollTop = stream.scrollHeight;
  }

  function paintSteps(done){
    if (!stepEl) return;
    const secs = Math.max(1, Math.round((Date.now() - stepStart) / 1000));
    const count = steps.reduce((t, s) => t + s.n, 0);
    const head = done ? `${icon("check")}Worked through ${count} step${count > 1 ? "s" : ""}<span class="steps-n">${secs}s</span>`
      : `${icon("clock")}Working<span class="steps-n">step ${count} · ${secs}s</span>`;
    stepEl.innerHTML = `<summary>${head}${icon("chevron", "steps-chev")}</summary><ol>${steps.map((s, i) =>
      `<li${!done && i === steps.length - 1 ? ' class="now"' : ""}><span class="step-ic">${icon(s.ic)}</span><span>${esc(s.label)}</span>${
        s.code || s.n > 1 ? `<code>${esc([s.code, s.n > 1 ? `×${s.n}` : ""].filter(Boolean).join(" "))}</code>` : ""}</li>`).join("")}</ol>`;
  }

  function finalizeSteps(){
    clearInterval(stepTimer); stepTimer = null;
    if (stepEl){ stepEl.open = false; paintSteps(true); }
    stepEl = null; steps = [];
  }

  // Token-lean context: inject heavy profile/post bodies only when the turn
  // needs them. State snapshot + osctl cover everything else.
  const CTX_VOICE_FULL = 1200, CTX_SPEC_FULL = 1500;
  const CTX_ATTACH_CAP = 12000;
  const SKILL_TAG_RE = /(?:^|\s)\/([a-z][a-z0-9-]+)/;
  const WRITE_HINT_RE = /\b(save|commit|write|create|update|fill|populate|add|generate|draft|validate|assess|design|plan|build|launch|revise|brief|memo|intake|roadmap|experiment)\b/i;
  // Marker lines the server strips (core/approvals.py MARKER_RE, server.py
  // _CONSULT_RE), hidden while a reply streams. Same shapes, so prose that
  // merely starts with "Approval" or "Consult" stays visible.
  const APPROVAL_LINE_RE = /^[ \t>*_-]*APPROVAL:.*$/gm;
  const CONSULT_LINE_RE = /^[ \t>*_-]*CONSULT[*_ \t]+@[a-z][a-z0-9-]*[*_ \t]*:.*$/gim;
  // server.py _REACT_RE: a line holding nothing but emoji
  const REACT_LINE_RE = /^[ \t>*_-]*REACT[*_ \t]*:(?:[ \t,*_]|\p{Extended_Pictographic}|\p{Emoji_Component}|‍)+$/gimu;
  // core/plans.py: a PLAN block ends the reply, so everything from its head line on is hidden.
  const PLAN_BLOCK_RE = /^[ \t>#*_-]*PLAN[*_ \t]*:[\s\S]*$/m;
  // Only a TEAM block that ends the text (head, why/numbered lines, an optional closing fence), as the
  // server cuts it (core/team_changes.extract): a TEAM line mid-reply stays visible.
  const TEAM_BLOCK_RE = /(^|\n)(?:[ \t]*(?:```|~~~)[\w-]*[ \t]*\n)?[ \t>#*_-]*TEAM[*_ \t]*:[^\n]*(?:\n[ \t>*_-]*(?:[Ww][Hh][Yy][*_ \t]*:|\d)[^\n]*|\n[ \t]*)*(?:\n[ \t]*(?:```|~~~)[ \t]*)?\s*$/;
  const hideMarkers = text => text.replace(APPROVAL_LINE_RE, "").replace(CONSULT_LINE_RE, "").replace(REACT_LINE_RE, "").replace(PLAN_BLOCK_RE, "").replace(TEAM_BLOCK_RE, "$1").trimEnd();
  const CONTINUATION_RE = /\b(yes|yep|yeah|ok|okay|sure|go ahead|save|commit|do it|approved|looks good|next tab|proceed|continue|save all)\b/i;
  const CTX_PORTFOLIO_KW = /\b(all posts|other posts|how many posts|list posts|what posts|calendar|timeline|projects?|profiles?|portfolio)\b/i;

  function hasExplicitSkillTag(text) {
    const tags = text.match(/(?:^|\s)\/([a-z][a-z0-9-]+)/g) || [];
    return tags.some(t => _SKILLS.some(s => s.name === t.slice(1)));
  }

  // An ongoing chat keeps its own topic: thread + @tags. The open tab is
  // background unless the message points at it ("this post", "on screen").
  const VIEW_DEIXIS_RE = /\b(?:this|the open|open)\s+(?:post|page|view|profile|tab|screen|carousel|brief|slide|draft|memo|section)\b|\bon (?:my |the )?screen\b|\bi'?m (?:looking at|viewing)\b/i;

  function viewIsPrimary(text, refs) {
    if (history.length <= 1) return true;   // fresh chat: view is the starting point
    if (VIEW_DEIXIS_RE.test(text)) return true;
    if (!CURRENT_POST) return false;
    return refs.some(m => m.type === "post" && m.slug === CURRENT_POST.id)
        || text.includes(OSID.post(CURRENT_POST.id));
  }

  function needsFullProfile(text, refs) {
    if (refs.some(m => m.type === "profile")) return true;
    if (STATE.view === "profileSetup") return true;
    return /(?:^|\s)\/content-brief\b/.test(text);
  }

  function needsFullOpenPost(text, refs) {
    if (!CURRENT_POST) return false;
    if (CTX_PORTFOLIO_KW.test(text)) return false;
    if (!/(?:^|\s)\/content-brief\b/.test(text)) return false;
    if (refs.some(m => m.type === "post")) return true;
    const openId = CURRENT_POST.id;
    if (text.includes("@" + openId) || text.includes(OSID.post(openId))) return true;
    return true;
  }

  async function profileContextBlock(slug, label, full){
    const d = await api("/api/profile/" + slug);
    const oid = OSID.prof(slug);
    const vCap = CTX_VOICE_FULL;
    const sCap = CTX_SPEC_FULL;
    let body = `id: ${oid}\ntopic: ${d.topic || "—"}`;
    if (full) {
      const [voicesRes, specsRes] = await Promise.all([
        api(`/api/profile/${slug}/voices`), api(`/api/profile/${slug}/brief-specs`),
      ]);
      const vc1 = (voicesRes.voices || []).find(v => v.id === "vc1") || {};
      const br1 = (specsRes.specs || []).find(s => s.id === "br1") || {};
      body += `\nvoice (vc1${voicesRes.voices.length > 1 ? ` — ${voicesRes.voices.length} total, get-voice --list for others` : ""}):\n${(vc1.text || "").slice(0, vCap)}`;
      body += `\nbrief-spec (br1${specsRes.specs.length > 1 ? ` — ${specsRes.specs.length} total, get-brief-spec --list for others` : ""}):\n`
           + (br1.text ? String(br1.text).slice(0, sCap) : "(empty)");
    } else {
      body += `\n(voice/spec omitted — @mention profile or ask about content to inline; else osctl get-brief-spec / get-voice / read-file)`;
    }
    return `\n## ${label} "${d.name || slug}" (${oid})\n${body}\n`;
  }

  function compactOpenPostBlock() {
    const slot = CURRENT_POST.slot || {};
    const oid = OSID.post(CURRENT_POST.id);
    return `\n## Post in view (${oid})\n`
         + `status: ${slot.status || "—"} · date: ${slot.date || "—"}\n`
         + `title: ${slot.working_title || slot.pillar || CURRENT_POST.id}\n`
         + `(full slot/brief omitted — ask about this post or @mention it; else osctl read-file)\n`;
  }

  function pastedCanonicalIds(text){
    const re = /@([a-z]{2,3}\d{1,3}(?:\.[a-z]{2,3}\d{1,3})*)/g;
    const out = [];
    let m;
    while ((m = re.exec(text)) !== null) out.push(m[1]);
    return [...new Set(out)];
  }

  function projectForTurn(){
    // The workspace decides, never the open canvas view or an @mention: a
    // company's rooms are bound to it (the server enforces this too) and HQ
    // binds none. Send only the slug; the server resolves any folder itself.
    return _WS !== "hq" && _TREE.some(p => p.slug === _WS) ? _WS : null;
  }

  async function buildContext(text){
    const title = document.querySelector(".title");
    const crumbs = document.querySelector(".crumbs");
    let ctx = "";
    const refs = mentions.filter(m => text.includes(m.token));
    const viewProj = canvasProject(true);
    const foreignView = _WS !== "hq" && viewProj && viewProj.slug !== _WS;
    if (foreignView) {   // isolation: another company's page stays out of this company's chat
      return "## Screen (background only)\nUser has a page from another workspace open. Ignore it.\n";
    }
    const viewPrimary = viewIsPrimary(text, refs);
    if (viewPrimary) {
      if (crumbs) ctx += "Current view: " + crumbs.textContent + "\n";
      if (title)  ctx += "Section: " + title.textContent + "\n";
    } else {
      const where = [crumbs?.textContent, title?.textContent].filter(Boolean).join(" · ");
      const open = CURRENT_POST ? ` (open post ${OSID.post(CURRENT_POST.id)})` : "";
      ctx += "## Screen (background only)\n"
           + `User has ${where || "another page"}${open} open. Not the topic: keep the thread's subject and @tags. Use it only if they refer to it.\n`;
    }
    const ECAP = 3;
    const entSeen = new Set();
    const entRefs = [];
    for (const m of refs) {
      if (m.type === "post") continue;
      const key = m.osId || (m.type + ":" + m.slug);
      if (entSeen.has(key)) continue;
      entSeen.add(key); entRefs.push(m);
    }
    const profileSlugs = new Set();
    const autoProfile = viewPrimary ? (CURRENT_PROFILE_SLUG || STATE.profile) : null;
    const wantFullProfile = needsFullProfile(text, refs);
    if (autoProfile) {
      try {
        ctx += await profileContextBlock(autoProfile, "Active profile", wantFullProfile);
        profileSlugs.add(autoProfile);
      } catch { /* optional */ }
    }
    for (const m of entRefs.slice(0, ECAP)) {
      let body = "";
      try {
        if (m.type === "profile") {
          if (profileSlugs.has(m.slug)) continue;
          ctx += await profileContextBlock(m.slug, "Referenced profile", true);
          profileSlugs.add(m.slug);
          continue;
        } else if (m.type === "channel") {
          const d = await api("/api/channel/" + m.slug + "/guidelines");
          body = `guidelines:\n${(d.text || "(none)").slice(0, 2000)}`;
        } else if (m.type === "project") {
          const d = await api("/api/project/" + m.slug);
          const e = d.entity || {};
          const memos = (d.memos || []).map(x => `${x.type}-v${x.version} [${x.status}]`).join(", ") || "none";
          const secs = Object.entries(d.sections || {}).map(([k, s]) =>
            `${k} id=${s.id} [${s.empty ? "empty" : (s.artifacts || []).length + " artifacts"}]`
          ).join("\n") || "none";
          body = `kind: ${e.subtype || e.type || ""} · priority: ${e.priority || "—"} · status: ${e.status || "—"}\nmemos: ${memos}\nsections:\n${secs}`;
        } else if (m.type === "section") {
          const ent = IdReg.resolve(m.osId || "");
          const projSlug = ent?.ref?.project || (m.slug || "").split("/")[0];
          const secKey = ent?.ref?.section || (m.slug || "").split("/")[1];
          const d = await api("/api/project/" + projSlug);
          const sec = (d.sections || {})[secKey];
          if (sec) {
            const arts = (sec.artifacts || []).map(a =>
              `- ${a.id || a.kind}: ${a.label}${a.path ? ` (${a.path})` : ""}`
            ).join("\n") || "(none)";
            const hint = sec.skill ? `skill:${sec.skill}` : (sec.skills || []).map(s => `skill:${s}`).join(", ");
            body = `id: ${sec.id}\nlabel: ${sec.label}\nempty: ${sec.empty}\nartifacts:\n${arts}${hint ? `\nhints: ${hint}` : ""}`;
          } else {
            body = `(section not found: ${m.osId})`;
          }
        }
      } catch { body = "(could not load content)"; }
      ctx += `\n## Referenced ${m.type} "${m.name}" (slug: ${m.slug})\n${body}\n`;
    }
    for (const m of entRefs.slice(ECAP)) {
      ctx += `\n## Referenced ${m.type} "${m.name}" (slug: ${m.slug})\n`;
    }
    // post mentions: inline full slot+brief. Dedupe (incl. the open post) and cap.
    const seen = new Set(CURRENT_POST && viewPrimary ? [CURRENT_POST.id] : []);
    const postRefs = [];
    for (const m of refs) {
      if (m.type !== "post" || seen.has(m.slug)) continue;
      seen.add(m.slug); postRefs.push(m);
    }
    const CAP = 5;
    for (const m of postRefs.slice(0, CAP)) {
      let body;
      try {
        const d = await api("/api/post/" + m.slug);
        body = "Full content:\n```json\n"
             + JSON.stringify({ slot: d.slot, brief: d.brief }, null, 2)
             + "\n```\n";
      } catch {
        body = "(could not load content)\n";
      }
      ctx += `\n## Referenced post (id: ${m.slug})\n` + body;
    }
    for (const m of postRefs.slice(CAP)) {
      ctx += `\n## Referenced post (id: ${m.slug})\n${m.name}\n`;
    }
    const pasted = pastedCanonicalIds(text).filter(id => !refs.some(m => (m.osId || m.token.slice(1)) === id));
    for (const id of pasted.slice(0, 8)) {
      const ent = IdReg.resolve(id);
      const ref = ent?.ref || {};
      if (ent?.kind === "brief" && ref.post) {
        const pid = ref.post;
        if (seen.has(pid)) continue;
        seen.add(pid);
        try {
          const d = await api("/api/post/" + pid);
          ctx += `\n## Pasted ${id} (brief)\n\`\`\`json\n`
               + JSON.stringify({ brief: d.brief }, null, 2) + "\n\`\`\`\n";
        } catch { ctx += `\n## Pasted ${id}\n(could not load)\n`; }
      } else if (ref.post && !ref.field) {
        const pid = ref.post;
        if (seen.has(pid)) continue;
        seen.add(pid);
        try {
          const d = await api("/api/post/" + pid);
          ctx += `\n## Pasted ${id}\n\`\`\`json\n`
               + JSON.stringify({ slot: d.slot, brief: d.brief }, null, 2) + "\n\`\`\`\n";
        } catch { ctx += `\n## Pasted ${id}\n(could not load)\n`; }
      } else if (ref.post && ref.field) {
        const pid = ref.post, field = ref.field;
        try {
          const d = await api("/api/post/" + pid);
          const brief = d.brief || {};
          let val = brief[field];
          if (field.startsWith("slide-")) {
            const n = parseInt(field.split("-")[1], 10);
            const slide = (brief.slide_overlays || []).find(s => (s.slide ?? 0) === n);
            val = slide ? slide.overlay : null;
          } else if (field.startsWith("gen-prompt-")) {
            const n = parseInt(field.split("-")[2], 10);
            val = (brief.gen_prompts || [])[n - 1];
          }
          ctx += `\n## Pasted ${id}\npost: ${pid}\nfield: ${field}\nvalue:\n${val != null ? String(val) : "(empty)"}\n`;
        } catch { ctx += `\n## Pasted ${id}\n(could not load)\n`; }
      } else if (ref.project && ref.section) {
        try {
          const d = await api("/api/project/" + ref.project);
          const sec = (d.sections || {})[ref.section];
          if (sec) {
            const arts = (sec.artifacts || []).map(a =>
              `- ${a.id || a.kind}: ${a.label}${a.path ? ` (${a.path})` : ""}`
            ).join("\n") || "(none)";
            ctx += `\n## Pasted ${id}\n${arts}\n`;
          }
        } catch { /* skip */ }
      }
    }
    if (CURRENT_POST && viewPrimary) {
      if (needsFullOpenPost(text, refs)) {
        ctx += `\n## Post currently open (${OSID.post(CURRENT_POST.id)})\n`
             + "Brief edits: `update-brief --id " + CURRENT_POST.id + "`. Slot fields: `update-post`. Full content:\n```json\n"
             + JSON.stringify({ slot: CURRENT_POST.slot, brief: CURRENT_POST.brief }, null, 2)
             + "\n```\n";
      } else {
        ctx += compactOpenPostBlock();
      }
    }
    if (attachedFiles.length) {
      ctx += "\n## Attached files\n" + attachedFiles.map(f =>
        `### ${f.name}\n\`\`\`\n${f.content}\n\`\`\``
      ).join("\n\n");
    }
    return ctx;
  }

  async function send(override, extra, sameThread){
    const text = (typeof override === "string" ? override : input.value).trim();
    const feedback = extra?.reply_in_thread === true;
    if (!text || busy || (sameThread && !sameThread())) return;
    if (!feedback) stopDictation(true);   // feedback on a card leaves the message being dictated alone
    if (roomById(activeRoomId)?.kind === "self") return sendNote(text);
    busy = true; document.documentElement.classList.toggle("chat-busy", true);   // new-thread buttons dim
    if (typeof override !== "string") input.value = "";
    const hadPending = _APPROVALS.some(a => a.chat === activeChatId);
    let heldThisTurn = false;
    stream.querySelectorAll(".approval-bar:not(.app-card)").forEach(el => el.remove());   // any reply answers it; app cards stay
    if (!feedback) input.style.height = "";
    statusEl.textContent = "thinking…";
    sendBtn.disabled = true;

    const fileNote = !feedback && attachedFiles.length ? ` [+${attachedFiles.length} file${attachedFiles.length>1?"s":""}]` : "";
    history.push({ role: "user", content: text });
    const userEl = addMsg("user", text + fileNote, null, null, Date.now() / 1000).closest(".msg");

    const projectSlug = feedback ? null : projectForTurn(text);
    const ctx = feedback ? "" : await buildContext(text);
    if (sameThread && !sameThread()) {
      if (userEl.isConnected) { history.pop(); userEl.remove(); }
      busy = false;
      sendBtn.disabled = false;
      return;
    }
    if (!feedback) {
      attachedFiles = []; renderAttachments();
      mentions = [];
    }

    // One message per bot this turn: the lead, teammates it pulls in, its follow-up.
    const replies = [];
    let bubble, full = "", turnMeta;
    const startReply = info => {
      if (bubble) {
        finalizeSteps();
        if (full) history.push({ role: "assistant", content: full });
        decorateReply(bubble.closest(".msg"), turnMeta);
        bubble.closest(".msg").classList.remove("streaming");
      }
      // The server picks who answers (a tag, the last bot to speak, a skill's owner): the row shows
      // no bot until its bot event names one, never a guess. A DM answers only as its own bot.
      const room = roomById(activeRoomId);
      bubble = addMsg("assistant", "", room?.kind === "dm" ? room.lead : false, null, Date.now() / 1000);
      bubble.innerHTML = ""; full = ""; turnMeta = {};
      bubble.closest(".msg").classList.add("streaming");   // typing dots until text arrives
      replies.push({ bubble, meta: turnMeta });
      startTurnSteps(bubble);
      if (info) { botLabel(bubble.closest(".msg"), info, info.handoff_from || null, info.asked_by || null, info.hop); turnMeta.bot = info.id; }
    };
    startReply(null);
    const replyAt = i => (Number.isInteger(i) && replies[i]) || replies[replies.length - 1];
    let pendingBreak = false, reload = false, stored = false, wfNext = null, aborted = false;
    if (extra?.workflow) paintWorkflow(wfView && { ...wfView, status: "running" });

    chatAbort = new AbortController();
    try {
      const payload = { messages: [{ role: "user", content: text }], context: ctx, ...(extra || {}) };
      if (projectSlug) payload.project_slug = projectSlug;
      if (activeChatId) payload.chat_id = activeChatId;
      payload.room_id = activeRoomId;
      const resp = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: chatAbort.signal
      });

      if (!resp.ok) {
        const j = await resp.json().catch(() => ({}));
        bubble.innerHTML = formatChatText("Error: " + (j.error || resp.status));
        history.pop(); return;
      }

      const reader = resp.body.getReader();
      const dec = new TextDecoder(); let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const lines = buf.split("\n"); buf = lines.pop();
        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          const raw = line.slice(6).trim();
          if (raw === "[DONE]") break;
          try {
            const obj = JSON.parse(raw);
            if (obj.chat_id) {
              // Server started a different chat (project scope changed): old one stays saved.
              if (activeChatId && obj.chat_id !== activeChatId) {
                // Show only what the new chat holds; the old chat is still in Threads.
                while (stream.firstChild && stream.firstChild !== userEl) stream.removeChild(stream.firstChild);
                history.splice(0, history.length - 1);
                const note = document.createElement("div");
                note.className = "tool-chip";
                note.textContent = `↺ New chat for ${obj.project || "all projects"}. Previous chat saved in Threads`;
                stream.insertBefore(note, userEl);
              }
              setActiveChat(obj.chat_id, obj.title, obj.project);
              stored = true;
            }
            if (obj.bot) { botLabel(bubble.closest(".msg"), obj.bot, obj.bot.handoff_from, null); turnMeta.bot = obj.bot.id; }
            if (obj.msg_start) { startReply(obj.msg_start); pendingBreak = false; }
            if (obj.suggest) replyAt(obj.msg).meta.suggest = obj.suggest;
            if (obj.deliverables) { const r = replyAt(obj.msg); r.meta.deliverables = obj.deliverables; r.bubble.closest(".msg").hidden = false; }
            if (obj.usage) {
              turnMeta.tokens = obj.usage.tokens; turnMeta.cost = obj.usage.cost;
              turnMeta.engine = obj.usage.engine; turnMeta.engine_label = obj.usage.engine_label;
              threadUsage.tokens += obj.usage.tokens || 0; threadUsage.cost += obj.usage.cost || 0;
            }
            if (obj.clean !== undefined) {
              const r = replyAt(obj.msg);
              r.bubble.innerHTML = formatChatText(obj.clean);
              r.bubble.closest(".msg").hidden = !rowHasBody({ ...r.meta, content: obj.clean });   // only a reaction
              if (r.bubble === bubble) full = obj.clean;
            }
            if (obj.reactions) paintReactions(userEl, obj.reactions);
            if (obj.workflow) wfNext = obj.workflow;
            if (obj.workflow_live) paintWorkflow(obj.workflow_live);   // step under way: Stop workflow works now
            if (obj.plan) { const r = replyAt(obj.msg); r.meta.plan = obj.plan; r.bubble.closest(".msg").hidden = false; }
            if (obj.team) { const r = replyAt(obj.msg); r.meta.team = obj.team; r.bubble.closest(".msg").hidden = false; }
            if (obj.approval) {
              const r = replyAt(obj.msg);
              _APPROVALS.unshift(obj.approval); r.meta.approval = obj.approval; r.bubble.closest(".msg").hidden = false;
            }
            if (obj.job_receipts) {
              obj.job_receipts.forEach(x => { if (!_RECEIPTS.some(y => y.id === x.id)) _RECEIPTS.unshift(x); });
              renderAppCards();
            }
            if (obj.app_actions) {
              obj.app_actions.forEach(a => { if (!_APPROVALS.some(x => x.id === a.id)) _APPROVALS.unshift(a); });
              heldThisTurn = true;
            }
            if (obj.notice) {   // a cap note: under the reply, never in place of it
              const r = replyAt(obj.msg);
              (r.meta.notices ||= []).push(obj.notice);
              const row = r.bubble.closest(".msg");
              decorateReply(row, r.meta); row.hidden = false;
            }
            if (obj.error) { bubble.innerHTML = formatChatText("Error: " + obj.error); reader.cancel().catch(() => {}); return; }
            if (obj.delta) {
              // A tool call ran between two narration segments — start the next
              // one on a fresh line so thoughts don't run together ("week.14").
              if (pendingBreak && full && !full.endsWith("\n")) full += "\n";
              pendingBreak = false;
              full += obj.delta; bubble.innerHTML = formatChatText(hideMarkers(full)); stream.scrollTop = stream.scrollHeight;
            }
            if (obj.tool)  { addStep(obj.tool); pendingBreak = true; }
          } catch {}
        }
      }

      if (full) history.push({ role: "assistant", content: full });
      reload = stored;   // a zero-model note (allowance, no index) is not in the saved thread: keep it on screen
      await refreshChatStatus("Ready");
    } catch(e) {
      if (e.name === "AbortError") {
        aborted = true;
        bubble.innerHTML = formatChatText(full ? full + "  ⏹ stopped" : "⏹ stopped");
        if (full) history.push({ role: "assistant", content: full });
        statusEl.textContent = "Stopped";
      } else {
        bubble.innerHTML = formatChatText("Error: " + e.message);
        history.pop(); statusEl.textContent = "Error";
      }
    } finally {
      chatAbort = null;
      finalizeSteps();                // the reply is complete: the steps card folds to one line
      busy = false; document.documentElement.classList.toggle("chat-busy", false); sendBtn.disabled = false; input.focus();
      refreshViews().catch(()=>{});   // act directly → show result
      replies.forEach(r => {
        const row = r.bubble.closest(".msg");
        row.classList.remove("streaming");
        // No bot event came (a zero-model line, an error, a Stop before it): the room speaks.
        if (row.classList.contains("unnamed")) botLabel(row, roomById(activeRoomId)?.lead || "cos");
        decorateReply(row, r.meta);
      });
      // You approved and the teammate saved it: show you the result.
      const saved = replies.flatMap(r => r.meta.deliverables || []);
      if (saved.some(d => d.kind === "canvas")) {   // a bot made or changed a canvas: tabs and page follow
        refreshCanvasPins();
        requestCanvasReload();
      }
      if (extra?.approval === "approved" && saved.length)
        openDeliverable({ ...saved[0], bot: replies.find(r => r.meta.deliverables?.length)?.meta.bot });
      if (hadPending || heldThisTurn || replies.some(r => r.meta.approval)) renderRail().catch(() => {});   // inbox count
      renderAppCards();
      // Re-read the saved thread: this turn's rows get their index (reactions) and final form.
      if (reload) { seenSig = null; pollThread(); }
      // A workflow step ended: the server runs the next one itself; the bar follows it (pollThread).
      if (wfNext) paintWorkflow(wfNext);
      if (aborted || (extra?.workflow && !wfNext)) setTimeout(loadWorkflow, aborted ? 1500 : 0);   // a refusal or Stop: show where it is
    }
  }

  sendBtn.onclick = send;
  input.addEventListener("keydown", e => {
    if (e.key === "Escape" && busy) { e.preventDefault(); e.stopPropagation(); stopChat(); return; }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
  });
  // Global ESC also stops a streaming turn (when focus isn't in the textarea).
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && busy) stopChat();
  });
  input.addEventListener("input", () => {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 160) + "px";
  });

  function showWelcome(){
    const room = roomById(activeRoomId);
    if (room?.kind === "self") {
      const el = document.createElement("div");
      el.className = "empty";
      el.textContent = "This is your space. Jot down notes, drafts, links. Only you see it here, and no bot answers.";
      stream.appendChild(el);
      return;
    }
    const lead = botById(room?.lead || "cos");
    const wsName = wsById(_WS)?.name || "HQ";
    const hello = room?.kind === "dm"
      ? `Hey, ${lead?.name || "I"} here. What do you need?`
      : _WS === "hq"
        ? `I'm ${lead?.name || "Leo"}. What needs your attention across projects today?`
        : `I'm ${lead?.name || "Leo"}. What should we work on in ${wsName}?`;
    addMsg("assistant", hello, lead?.id);
    const cmds = (room?.members || []).map(botById).filter(b => b?.active).slice(0, 4)
      .map(b => [botDisplayLabel(b), `@${b.handle} `]);
    const wrap = document.createElement("div");
    wrap.className = "sugs";
    cmds.forEach(([label, cmd]) => {
      const b = document.createElement("button");
      b.className = "sug";
      b.type = "button";
      b.textContent = label;
      b.onclick = () => { input.value = cmd; input.focus(); input.dispatchEvent(new Event("input")); };
      wrap.appendChild(b);
    });
    stream.appendChild(wrap);
    stream.scrollTop = stream.scrollHeight;
  }
})();

boot();
