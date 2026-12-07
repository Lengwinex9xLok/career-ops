"use strict";
const $=id=>document.getElementById(id);
const msg=(id,t)=>$(id).textContent=t;
const state={data:null,selected:null,version:0,token:"",roleId:""};
const laneNames={"Insurance risk":"保险与灾害风险","Risk and markets":"市场与模型风险","Applied AI":"应用 AI","Other":"其他方向"};
const flags={"possible no sponsorship; read exact clause":"职位可能不提供签证担保，请核对官网原文。","possible 3+ years requirement; verify":"职位描述可能要求至少 3 年经验，请核对。","graduate/program title":"标题看起来是毕业生项目，确认毕业和入职窗口。"};
const jobSource=j=>j.source==="resume-discovery"?"简历搜索":j.also_discovered?"简历搜索 · 已收录":j.source==="curated"?"手动加入":j.source==="board+curated"?"固定官网 · 手动补充":"固定官网";
const rejectNames={inactive_or_not_fulltime:"已下架或非全职",missing_jd:"缺 JD",location:"不在美国或地点无从确认",clearance_or_citizenship:"要求安全许可或公民身份",already_applied:"疑似与已投记录重复",title_or_scope:"职级或方向不符合筛选",sponsorship:"JD 标明不担保",experience:"经验门槛至少 3 年",weak_match:"和简历的匹配依据不足"};
const node=(tag,t)=>{const n=document.createElement(tag); n.textContent=t;return n;};
Object.assign(rejectNames,{non_vacancy:"测试占位或人才库登记",location:"与地点偏好不符",sponsorship:"与签证担保偏好不符",employment:"未匹配所选用工类型",work_mode:"未匹配所选工作方式",experience:"超过所选经验门槛",graduation_deadline:"毕业日期不符合岗位截止条件",inactive_or_not_fulltime:"已关闭或未公开"});
async function api(path,body){
 const opts=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-Career-Token":state.token},body:JSON.stringify(body)};
 const res=await fetch(path,opts);const data=await res.json();
 if(!res.ok)throw Error(data.error||"操作失败");return data;
}
function key(j){return JSON.stringify([j.company,j.id]);}
const evidenceLabels={direct:"直接支持",transferable:"可迁移",confirm:"需确认",not_found:"未找到",unparsed:"未完整解析"};
// Share one local evidence request between a visible card and its detail panel.
let evidenceRequests=new Map();
function jobEvidence(job){
 const cache=evidenceRequests,id=key(job);
 if(!cache.has(id)){
  cache.set(id,api("/api/job-evidence",{id:job.id,company:job.company,sample:state.data.sample})
   .catch(error=>{cache.delete(id);throw error;}));
 }
 return cache.get(id);
}
function evidenceCounts(items){
 const counts={direct:0,transferable:0,confirm:0,not_found:0,unparsed:0};
 for(const row of items)counts[row.display_verdict||row.verdict]++;
 return counts;
}
function evidenceBar(counts){
 const bar=node("span","");bar.className="evidence-bar";
 bar.setAttribute("role","img");
 bar.setAttribute("aria-label",Object.entries(counts).map(([k,n])=>evidenceLabels[k]+" "+n+" 条").join("，"));
 for(const [k,n] of Object.entries(counts)){
  if(!n)continue;
  const part=node("span","");part.dataset.verdict=k;part.style.flexGrow=n;bar.append(part);
 }
 return bar;
}
const visibleJobs=new IntersectionObserver(entries=>{
 for(const entry of entries){
  if(!entry.isIntersecting)continue;
  const card=entry.target;visibleJobs.unobserve(card);
  if(card.isConnected)card.loadChart();
 }
});
const atsLabels={greenhouse:"Greenhouse","greenhouse-eu":"Greenhouse EU",ashby:"Ashby",lever:"Lever","lever-eu":"Lever EU",workday:"Workday",smartrecruiters:"SmartRecruiters",workable:"Workable",personio:"Personio"};
function sourceText(job){
 if(state.data.sample)return "虚构演示岗位";
 if(job.source!=="resume-discovery")return "来源："+jobSource(job)+" · 岗位号 "+job.id;
 const date=new Date(job.verified_at);
 const checked=job.verified_at&&Number.isFinite(date.getTime())?" · 上次读取官网 "+date.toLocaleString():"";
 return "来源："+(atsLabels[job.ats]||"公开招聘系统")+" · 岗位号 "+job.id+checked;
}
function locateRequirement(source,row){
 const {jd_start:start,jd_end:end,jd_text:text}=row;
 // API offsets count Unicode code points, including any emoji before the requirement.
 const chars=Array.from(source);
 const jd=$("jd");
 if(!Number.isInteger(start)||!Number.isInteger(end)||start<0||end<=start||end>chars.length||
    chars.slice(start,end).join("")!==text){
  jd.textContent=source;
  msg("fit-status","无法定位这条要求，请对照职位原文。");
  jd.closest("details").open=true;
  jd.scrollIntoView({block:"center"});
  return;
 }
 const mark=node("mark",text);
 mark.tabIndex=-1;
 jd.replaceChildren(chars.slice(0,start).join(""),mark,chars.slice(end).join(""));
 jd.closest("details").open=true;
 mark.focus({preventScroll:true});
 mark.scrollIntoView({block:"center"});
}
function jdLink(source,row){
 const link=node("button",row.jd_text);
 link.type="button";link.className="jd-locate";
 link.title="在职位原文中定位";link.setAttribute("aria-controls","jd");
 link.onclick=()=>locateRequirement(source,row);
 return link;
}
async function showEvidence(j,v){
 const panel=$("fit-items");
 try{
  const d=await jobEvidence(j);
  if(v!==state.version)return;
  const context=d.context||[];
  $("fit-context").hidden=!context.length;
  msg("fit-context-label","岗位背景 · "+context.length+" 段");
  const contextLabels={company:"公司介绍",tech_stack:"公司技术栈",workplace:"地点与工作方式",general:"待遇与其他说明"};
  $("fit-context-list").replaceChildren(...context.map(row=>{
   const li=node("li","");li.append(node("small",contextLabels[row.kind]),jdLink(j.description||"",row));return li;
  }));
  if(d.status!=="ready"){
   const onlyStack=context.length>0 && context.every(row=>row.kind==="tech_stack");
   msg("fit-status",d.status==="needs_resume"?"先在「我的简历」确认提取的正文，再查看逐条证据。":
       onlyStack?"这段 JD 只列出了公司技术栈，可展开岗位背景查看原文。":"没有解析到职位要求，请看官网原文。");
   return;
  }
  const counts=evidenceCounts(d.items);
  msg("fit-status",[
    (state.data.sample?"虚构简历示例":"已确认的简历")+" · "+(d.truncated?"前 ":"共 ")+d.items.length+" 条 JD 要求",
    d.jd_format==="flattened"?"JD 未保留列表排版，要求划分请对照原文。":"",
  ].filter(Boolean).join(" "));
  $("fit-chart").replaceChildren(evidenceBar(counts));
  const filters=$("fit-filters");
  const pageSize=10;
  let filtered=d.items,page=0;
  function showPage(next){
   page=next;
   const pages=Math.ceil(filtered.length/pageSize);
   const first=page*pageSize;
   panel.replaceChildren(...filtered.slice(first,first+pageSize).map(renderRow));
   $("fit-pages").hidden=pages<=1;
   $("fit-prev").disabled=page===0;
   $("fit-next").disabled=page+1>=pages;
   msg("fit-page-label","第 "+(page+1)+" / "+pages+" 页 · 共 "+filtered.length+" 条");
  }
  $("fit-prev").onclick=()=>showPage(page-1);
  $("fit-next").onclick=()=>showPage(page+1);
  function filterRows(selected){
   filtered=selected?d.items.filter(row=>(row.display_verdict||row.verdict)===selected):d.items;
   showPage(0);
   for(const b of filters.children)b.setAttribute("aria-pressed",String(b.dataset.verdict===selected));
   $("fit-breakdown").open=true;
   msg("fit-breakdown-label",selected?evidenceLabels[selected]+" · "+counts[selected]+" 条要求":"查看全部 "+d.items.length+" 条岗位要求");
  }
  const buttons=Object.entries(counts).map(([k,n])=>{
   const b=node("button",evidenceLabels[k]+" "+n);b.type="button";b.dataset.verdict=k;b.disabled=!n;
   b.setAttribute("aria-controls","fit-items");b.setAttribute("aria-pressed","false");
   b.onclick=()=>filterRows(b.getAttribute("aria-pressed")==="true"?"":k);
   return b;
  });
  const all=node("button","全部");all.type="button";all.dataset.verdict="";all.setAttribute("aria-controls","fit-items");
  all.setAttribute("aria-pressed","true");all.onclick=()=>filterRows("");
  filters.replaceChildren(all,...buttons);
  $("fit-breakdown").hidden=false;
  msg("fit-breakdown-label","查看全部 "+d.items.length+" 条岗位要求");
  function renderRow(row){
   const display=row.display_verdict||row.verdict;
   const li=node("li","");li.dataset.verdict=display;
   const h=node("div","");h.className="fit-heading";
   const badge=node("strong",evidenceLabels[display]);badge.className="fit-badge";badge.dataset.verdict=display;
   if(row.verdict==="confirm" && row.confirmation){
    const details=document.createElement("details");
    const summary=document.createElement("summary");
    const scopeNote={manual_requirement:row.confirmation.experience_policy?"核对年限口径":"核对岗位条件",
      partial_evidence:"核对经历证据"};
    summary.append(badge," · "+(display==="unparsed"?"查看解析说明":(scopeNote[row.rule]||"查看补证说明")));
    details.append(summary,node("small",display==="unparsed"?"解析范围":"待核对"),node("p",row.confirmation.gap));
    const policy=row.confirmation.experience_policy;
    if(policy){
     details.append(node("small","JD 年限口径"),node("p",policy.summary));
     for(const citation of policy.citations){
      const quote=node("blockquote","");quote.className="fit-quote";
      quote.append(jdLink(j.description||"",citation));details.append(quote);
      if(citation.candidates.length){
       details.append(node("p","请核对这句说明适用于哪些年限要求。"));
       const candidates=node("ul","");
       candidates.append(...citation.candidates.map(text=>node("li",text)));
       details.append(candidates);
      }
     }
    }
    if(display!=="unparsed")details.append(node("small","可以查看的证据"),node("p",row.confirmation.evidence_to_check));
    h.append(details);
   }else{
    h.append(badge);
   }
   h.append(node("small",({required:"必需",preferred:"优先",responsibility:"岗位职责"})[row.priority]||""));
   li.append(h,jdLink(j.description||"",row));
   for(const src of row.evidence){
    const quote=node("blockquote",src.text);quote.className="fit-quote";
    li.append(node("small","简历 · "+src.section+" · 第 "+src.line_id+(src.end_line!==src.line_id?"–"+src.end_line:"")+" 行"),quote);
   }
   if(!row.confirmation){
    li.append(node("small",row.reason+(row.missing.length?" 未找到："+row.missing.join("、")+"。":"")));
   }
   return li;
  }
  showPage(0);
 }catch(e){if(v===state.version)msg("fit-status",e.message);}
}
function show(j){
 state.selected=j;state.version++;
 $("fit-chart").replaceChildren();$("fit-filters").replaceChildren();
 $("fit-breakdown").hidden=true;$("fit-breakdown").open=false;
 $("fit-context").hidden=true;$("fit-context").open=false;$("fit-context-list").replaceChildren();
 $("fit-pages").hidden=true;
 $("empty").hidden=!!j;$("detail").hidden=!j;
 $("bullets").replaceChildren();msg("draft-status","");$("generate").disabled=false;msg("form-status","");$("form-fields").replaceChildren();$("form-preview").disabled=false;$("form-preview").hidden=!j||!!state.data?.sample||!/^\d+$/.test(j.id)||j.source==="curated";
 if(!j){$("fit-items").replaceChildren();return;}
 msg("company",j.company+" / "+(laneNames[j.lane]||j.lane));msg("title",j.title);msg("loc",(j.location||"地点待确认")+" · "+sourceText(j));
 $("add-review").hidden=state.data.sample;msg("match",j.matched?(j.source==="resume-discovery"?"经历 / JD 匹配："+j.matched:"标题命中："+j.matched)+" · "+(laneNames[j.lane]||j.lane):"筛选方向："+(laneNames[j.lane]||j.lane));
 if(j.title_only_match)msg("match","仅职位标题命中："+j.matched+"。JD 正文尚未命中该方向词或简历技能，请核对实际职责。");
 $("resume-fit").hidden=false;
 $("fit-items").replaceChildren();
 msg("fit-status","正在对照已确认的简历…");
 const evidenceReady=showEvidence(j,state.version);
 msg("job-note",j.notes||"");$("job-note").hidden=!j.notes;
 const a=$("official");a.hidden=true;a.removeAttribute("href");
 try{const u=new URL(j.url);if(u.protocol==="https:"){a.href=u.href;a.hidden=false;}}catch{}
 const visa={yes:"官网明确提供签证担保",no:"官网明确不提供签证担保",unknown:"未识别到明确的签证担保说明"};
 $("checks").replaceChildren(...[visa[j.sponsorship_status]||"签证担保请核对官网原文。",...(j.flags||[]).map(f=>flags[f]||"有一项要求需要核对，请查看官网职位描述。")].map(t=>node("li",t)));
 msg("jd",j.description||"没有抓到完整 JD，请看官网。");
 return evidenceReady;
}
function render(){
 const data=state.data;if(!data)return;
 const q=$("search").value.trim().toLowerCase(), lane=$("lane").value;
 const waiting=state.roleId && data.discovery?.direction!==state.roleId;
 const rows=waiting?[]:state.roleId?data.jobs.filter(j=>j.source==="resume-discovery"||j.also_discovered):data.jobs;
 for(const [key,id,label] of [["location_review","location-review","地点待核对"],["experience_review","experience-review","年限待核对"],["education_review","education-review","学历待核对"],["language_review","language-review","开发语言待核对"],["talent_pool","talent-pool","人才池"]]){
  const group=$(id);
  const jobs=(waiting?[]:data.discovery?.[key]||[]).filter(j=>!state.roleId||j.source==="resume-discovery"||j.also_discovered);
  group.hidden=!jobs.length;
  group.querySelector("summary").textContent=label+"（"+jobs.length+"）";
  group.querySelector("ul").replaceChildren(...jobs.map(j=>{
   const li=node("li",""),title=j.company+" · "+j.title;
   try{const url=new URL(j.url);
    if(url.protocol!=="https:")throw new Error();
    const link=node("a",title);link.href=url.href;link.target="_blank";link.rel="noopener noreferrer";li.append(link);
   }catch{li.append(title);}
   if(key==="experience_review"){
    li.append(node("p","你的经验年限刚好在上限。一处包含这一年限，另一处要求低于它，请向招聘方核对。"));
    for(const quote of j.routing_quotes)li.append(node("blockquote",quote));
   }else if(key==="education_review"){
    li.append(node("p","岗位列出计算机科学硕士。请核对简历中的学位和专业，或确认招聘方接受的替代条件。"),node("blockquote",j.routing_quote));
   }else if(key==="language_review"){
    const guidance=j.missing_topics?.length
     ? "请核对课程、项目或工作经历。以下 C++ 基础还缺少简历证据："+j.missing_topics.join("、")+"。"
     : "请核对一条实际使用 "+(j.language_options||["C++","Java"]).join("、")+" 中任一语言的经历，并对照下方原文确认经历类型。";
    li.append(node("p",guidance),node("blockquote",j.routing_quote));
   }else{
    li.append(node("p",(key==="location_review"?"地点字段："+j.location+"。":"")+"招聘原文："+j.routing_quote));
   }
   return li;
  }));
 }
 const reviewCount=["location_review","experience_review","education_review","language_review"].reduce((n,k)=>n+(data.discovery?.[k]||[]).length,0);
 msg("held",(data.scan?.excluded||[]).length+(data.curatedHeld||0)+(waiting?0:reviewCount));
 msg("count",waiting||data.sample?"—":rows.length);
 showDiscovery(waiting?{status:"not_run"}:data.discovery||{});
 const list=rows.filter(j=>(!lane||j.lane===lane)&&[j.company,j.title,j.location].join(" ").toLowerCase().includes(q));
 if(!state.selected||!list.some(j=>key(j)===key(state.selected)))show(list[0]||null);
 visibleJobs.disconnect();
 const cards=list.map(j=>{
  const b=node("button","");b.type="button";b.className="job";b.setAttribute("aria-pressed",String(key(j)===key(state.selected)));
  const summary=node("small","正在核对简历证据…");
  b.append(node("strong",j.title),node("small",j.company+" · "+(j.location||"地点未注明")+" · "+(data.sample?"虚构示例":jobSource(j))),summary);
  b.loadChart=async()=>{
   try{
    const d=await jobEvidence(j);
    if(!b.isConnected)return;
    if(d.status!=="ready"){summary.textContent=d.status==="needs_resume"?"确认简历后可看匹配图":"尚无可解析的岗位要求";return;}
    const counts=evidenceCounts(d.items);
    summary.textContent=(d.truncated?"前 ":"共 ")+d.items.length+" 条要求 · 直接支持 "+counts.direct+" · 可迁移 "+counts.transferable;
    summary.append(evidenceBar(counts));
   }catch{summary.textContent="证据暂未载入，可点开岗位重试";}
  };
  visibleJobs.observe(b);
  b.onclick=()=>{show(j);for(const c of $("jobs").children)c.setAttribute("aria-pressed",String(c===b));};return b;
 });
 if(!cards.length){const n=node("p",waiting?"点击「联网搜索」查看这个方向的岗位。":rows.length?"没有符合当前页面筛选的岗位。":"当前候选为 0，可在简历区查看本轮搜索结果和过滤原因。");n.className="rail-head";cards.push(n);}
 $("jobs").replaceChildren(...cards);
}
function loadData(d){
 evidenceRequests=new Map();
 state.data=d;state.token=d.token||state.token;
 msg("count",d.sample?"—":d.jobs.length);msg("history",d.history);
 msg("status",d.scan.allFailed?"这次扫描未成功；保留先前结果。":d.sample?"当前没有实际候选岗位。":(d.scan.time?"最近扫描："+new Date(d.scan.time).toLocaleString():"已加载本地岗位。"));
 const errors=d.scan.errors||[];$("issues").hidden=!errors.length;$("errors").replaceChildren(...errors.map(t=>node("li",t)));
 show(null);render();
}
$("search").oninput=render;$("lane").onchange=render;
$("scan").onclick=async()=>{
 $("scan").disabled=true;msg("status","正在读公开招聘板，可能要等几秒…");
 try{loadData(await api("/api/scan",{}));await settings();showBatch(await api("/api/batch"));}catch(e){msg("status",e.message);}finally{$("scan").disabled=false;}
};
$("generate").onclick=async()=>{
 const j=state.selected;if(!j)return;const v=state.version;
 $("generate").disabled=true;$("bullets").replaceChildren();msg("draft-status","正在匹配经历…");
 try{
  const d=await api("/api/draft",{id:j.id,company:j.company,sample:state.data.sample});
  if(v!==state.version)return;
  msg("draft-status",d.bullets.length?"按方向匹配以下经历，投之前复核。":"还没有为这个方向配置经历。");
  $("bullets").replaceChildren(...d.bullets.map(b=>{const li=node("li","");li.append(node("strong",b.id+" "),document.createTextNode(b.text));return li;}));
 }catch(e){if(v===state.version)msg("draft-status",e.message);}
 finally{if(v===state.version)$("generate").disabled=false;}
};
api("/api/jobs").then(async d=>{
 if(d.evidenceDemo){
  document.body.classList.add("evidence-demo");
  document.title="逐条简历证据演示 · Career Ops";
  document.querySelector(".hero h1").textContent="逐条简历证据演示";
  document.querySelector(".hero p:last-child").textContent="选择虚构岗位，展开补证说明，点击引文查看职位原文。";
  loadData(d);
  msg("status","");
  return;
 }
 loadData(d);
 settings();
 const [plan,prefs]=await Promise.all([api("/api/workbench-plan",{}),api("/api/preferences",{})]);
 showPlan(plan);showPreferenceSummary(prefs);
 await loadResume();
 showBatch(await api("/api/batch"));
}).catch(e=>msg("status","读不到队列："+e.message));

async function downloadPacket(j,path="/api/review-packet"){
 const res=await fetch(path,{method:"POST",
   headers:{"Content-Type":"application/json","X-Career-Token":state.token},
   body:JSON.stringify({id:j.id,company:j.company,sample:false})});
 if(!res.ok){const d=await res.json();throw Error(d.error||"无法导出 PDF，请重试。");}
 const url=URL.createObjectURL(await res.blob());
 const a=node("a","");a.href=url;
 a.download=/filename="([^"]+)"/.exec(res.headers.get("Content-Disposition")||"")?.[1]||"review-packet.pdf";
 document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),3000);
}
function showBatch(d){
 $("suggest-batch").disabled=d.items.length>=3||!!state.data?.sample;
 msg("batch-count",d.items.length+" / 3");
 const section=$("batch-items");
 section.replaceChildren(...d.items.map(j=>{
   const a=node("article",""), row=node("div","");row.className="row";
   row.append(node("strong",j.company+" · "+j.title));
   const remove=node("button","移除");remove.type="button";remove.className="secondary";
   remove.onclick=()=>changeBatch({op:"remove",id:j.id,company:j.company});
   row.append(remove);a.append(row);
   const still=state.data?.jobs.some(x=>key(x)===key(j));
   a.append(node("p",(j.location||"地点待确认")+(still?"":" · 最新候选未见，请复核官网")));
   for(const f of j.flags||[])a.append(node("p",flags[f]||"有一项要求需要核对，请查看官网职位描述。"));
   const preview=node("details","");preview.append(node("summary","查看英文简历要点和表单预览"));
   const list=node("ul","");
   for(const b of j.bullets||[]){
     const item=node("li",b.id+" | "+b.text);
     if(b.matches?.length)item.append(node("small"," ("+b.matches.join(", ")+")"));
     list.append(item);
   }
   if(!list.childElementCount)list.append(node("li","还没有配置此方向的简历要点。"));
   preview.append(list);
   const missing=[];
   for(const [k,v] of Object.entries(d.fields)){
    if(d.answers[k])preview.append(node("p",v+"："+d.answers[k]));
    else missing.push(v);
   }
   if(missing.length){
    const fields=node("details","");
    fields.append(node("summary","尚未填写的本地资料 · "+missing.length+" 项"),node("p",missing.join("、")));
    preview.append(fields);
   }
   a.append(preview);
   const pdf=node("button","\u4e0b\u8f7d\u5f85\u5ba1\u5305 PDF");pdf.type="button";pdf.className="secondary";pdf.disabled=!still;
   pdf.onclick=async()=>{pdf.disabled=true;try{await downloadPacket(j);msg("batch-status","\u5df2\u751f\u6210\u5f85\u5ba1\u5305\uff0c\u6ca1\u6709\u63d0\u4ea4\u3002");}catch(e){msg("batch-status",e.message);}finally{pdf.disabled=false;}};
   const resume=node("button","下载英文简历 PDF");resume.type="button";resume.className="secondary";resume.disabled=!still;
   resume.onclick=async()=>{resume.disabled=true;try{await downloadPacket(j,"/api/resume-pdf");msg("batch-status","简历已下载，未投递。");}catch(e){msg("batch-status",e.message);}finally{resume.disabled=false;}};
   const guide=node("section","");guide.className="apply-guide";guide.setAttribute("aria-label","自己投递");
   const stages={in_progress:"正在填写",awaiting_receipt:"已手动提交，待回执"};
   guide.append(node("strong","自己投递 · "+(stages[j.apply_stage]||"待准备")),
     node("p","下载简历 → 去官网填写并由你提交 → 回来记回执。没有回执不会进入已投记录。"));
   const actions=node("div","");actions.className="apply-actions";
   const action=(label,op)=>{const b=node("button",label);b.type="button";b.className="secondary";b.onclick=()=>changeBatch({op,id:j.id,company:j.company,sample:false});return b;};
   if(!j.apply_stage&&still)actions.append(action("标记正在填写","start_apply"));
   if(j.apply_stage==="in_progress")actions.append(action("已手动提交，等回执","finish_apply"));
   try{
    const u=new URL(j.url);
    if(u.protocol==="https:"&&!u.username&&!u.password){
      const apply=node("a","打开官网职位 / 申请 ↗");
      apply.href=u.href;apply.target="_blank";apply.rel="noopener noreferrer";actions.append(apply);
    }
   }catch{}
   actions.append(resume);guide.append(actions);
   const plainFields=["first_name","last_name","email","phone"].filter(k=>d.answers[k]);
   const contacts=node("details","");contacts.append(node("summary","复制本地已保存的基本资料"));
   if(!plainFields.length)contacts.append(node("p","还没保存基本资料。到下面的「本地表单答案」填一次。"));
   for(const k of plainFields){
     const row=node("div","");row.className="apply-actions";
     const button=node("button","复制");button.type="button";button.className="secondary";
     button.onclick=async()=>{try{await navigator.clipboard.writeText(d.answers[k]);msg("batch-status","已复制 "+d.fields[k]+"。");}catch{msg("batch-status","无法写入剪贴板，可以直接选中文本手动复制。");}};
     row.append(node("span",d.fields[k]+" "+d.answers[k]),button);contacts.append(row);
   }
   contacts.append(node("p","工作授权、签证担保和声明按该岗位原题手动填写，不自动套用。"));
   guide.append(contacts);a.append(guide,pdf);
   const receipt=node("details","");
   receipt.append(node("summary","已收到回执？记录为已投"));
   const rf=node("form",""), label=node("label","回执号或确认邮件主题"), input=node("input","");
   input.type="text";input.required=true;input.maxLength=300;input.minLength=5;label.append(input);
   const verified=node("label",""), check=node("input","");check.type="checkbox";check.required=true;
   verified.append(check,document.createTextNode(" 我已提交并收到雇主回执"));
   const btn=node("button","存入已投记录");btn.className="secondary";
   rf.append(label,verified,btn);
   rf.onsubmit=async e=>{
    e.preventDefault();btn.disabled=true;
    try{
      await api("/api/batch",{op:"record_receipt",id:j.id,company:j.company,confirmed:check.checked,receipt:input.value});
      loadData(await api("/api/jobs"));showBatch(await api("/api/batch"));
      msg("batch-status","根据你确认的回执记为已投。");
    }catch(err){msg("batch-status",err.message);btn.disabled=false;}
   };
   receipt.append(rf);a.append(receipt);


   return a;
 }));
 if(!d.items.length)section.append(node("p","在岗位详情里加最多 3 个真实岗位；这不是已投记录。"));
 const form=$("answers");
 if(!form.childElementCount){
   for(const [k,v] of Object.entries(d.fields)){
     const label=node("label",v),input=node("input","");
     input.type="text";input.name=k;input.maxLength=300;input.value=d.answers[k]||"";
     label.append(input);form.append(label);
   }
   const save=node("button","保存本地答案");save.className="primary";form.append(save);
 }
}
async function changeBatch(b){
 try{showBatch(await api("/api/batch",b));msg("batch-status","已更新本地预览，没有提交。");}
 catch(e){msg("batch-status",e.message);}
}
$("suggest-batch").onclick=async()=>{
 const button=$("suggest-batch");button.disabled=true;
 try{
   const before=Number($("batch-count").textContent.split("/")[0]);
   const d=await api("/api/batch",{op:"suggest"});
   showBatch(d);
   const added=d.items.length-before;
   msg("batch-status",added>0?("\u5df2\u52a0\u5165 "+added+" \u4e2a\u5f85\u5ba1\u5c97\u4f4d\uff0c\u6ca1\u6709\u63d0\u4ea4\u3002"):
     "\u6ca1\u6709\u65b0\u7684\u5f85\u5ba1\u5339\u914d\u3002");
 }catch(e){msg("batch-status",e.message);button.disabled=false;}
};
$("add-review").onclick=async()=>{
 const j=state.selected;if(!j)return;
 await changeBatch({op:"add",id:j.id,company:j.company,sample:state.data.sample});
 $("batch-count").scrollIntoView({block:"nearest"});
};
$("answers").onsubmit=e=>{e.preventDefault();changeBatch({op:"save_answers",answers:Object.fromEntries(new FormData(e.target))});};
async function settings(){
 try{
  const d=await api("/api/settings"),{rules,boards}=d;
  $("lane").replaceChildren(new Option("全部方向",""),...[...new Set([...Object.keys(rules.lanes),...(state.data?.jobs||[]).map(j=>j.lane)])].map(k=>new Option(laneNames[k]||k,k)));
  const items=[
   boards.length?"关注的招聘板："+boards.map(b=>b.company+" ("+b.ats+" / "+b.token+")").join("、"):"尚未配置额外关注的招聘板。",
  ];
  $("scan").hidden=!boards.length;
  $("board-section").hidden=!boards.length;
  $("settings").replaceChildren(...items.map(t=>node("li",t)));render();
 }catch(e){$("settings").replaceChildren(node("li",e.message));}
}

let resumeRow={};
let savedPlan={stage:"",title:""};
function showPlan(plan){
 savedPlan=plan;
 msg("plan-summary",[plan.stage,plan.title].filter(Boolean).join(" · ")||"可以先写下目标，也可以从简历里的经历找方向。");
}
function showPreferenceSummary(p){
 const labels=["market","level","work_mode","employment","sponsorship"].filter(k=>p[k] && p[k]!=="any").map(k=>
  Array.from(prefForm.elements.namedItem(k).options).find(o=>o.value===p[k])?.textContent);
 if(p.locations.length)labels.push(p.locations.join(" / "));
 if(p.years!==null)labels.push("经验门槛 ≤ "+p.years+" 年");
 if(p.exclude_titles.length)labels.push("排除 "+p.exclude_titles.length+" 个标题词");
 if(p.hide_clearance)labels.push("排除公民身份或许可要求");
 msg("plan-prefs",labels.filter(Boolean).join(" · ")||"暂不限条件");
}
$("plan-open").onclick=()=>{ $("plan-stage").value=savedPlan.stage;$("plan-title").value=savedPlan.title;msg("plan-error","");$("plan-dialog").showModal(); };
$("plan-cancel").onclick=()=>$("plan-dialog").close();
$("plan-form").onsubmit=async e=>{
 e.preventDefault();const btn=e.submitter;btn.disabled=true;
 try{
  const draft=$("resume-evidence").value, dirty=resumeRow.name && draft!==(resumeRow.confirmed_text||resumeRow.text||"");
  const priorTitle=savedPlan.title,priorRole=state.roleId;
  const plan=await api("/api/workbench-plan",{stage:$("plan-stage").value,title:$("plan-title").value});
  showPlan(plan);loadData(await api("/api/jobs"));showResume(await api("/api/my-resume",{}));
  if(dirty){$("resume-evidence").value=draft;selectRole("");}
  else if(priorTitle===plan.title && resumeRow.role_options?.some(o=>o.id===priorRole))selectRole(priorRole);
  $("plan-dialog").close();
 }catch(err){msg("plan-error",err.message);}finally{btn.disabled=false;}
};
const prefForm=$("preferences-form"),prefDialog=$("preferences-dialog");
$("preferences-open").onclick=async()=>{
 try{
  const p=await api("/api/preferences",{});
  for(const [name,value] of Object.entries(p)){
   const field=prefForm.elements.namedItem(name);
   if(field.type==="checkbox")field.checked=value;
   else field.value=Array.isArray(value)?value.join(", "):(value??"");
  }
  msg("preferences-feedback","");prefDialog.showModal();
 }catch(e){msg("preferences-status",e.message);}
};
$("preferences-cancel").onclick=()=>prefDialog.close();
$("preferences-source-open").onclick=$("preferences-open").onclick;
prefForm.onsubmit=async e=>{
 e.preventDefault();const button=e.submitter;button.disabled=true;
 try{
  const values=Object.fromEntries(new FormData(prefForm));
  for(const key of ["locations","exclude_titles"])values[key]=values[key].split(/[,，\n]/).map(t=>t.trim()).filter(Boolean);
  values.years=values.years===""?null:Number(values.years);
  values.hide_clearance=prefForm.elements.hide_clearance.checked;
  const draft=$("resume-evidence").value,dirty=!!resumeRow.name && draft!==(resumeRow.confirmed_text||resumeRow.text||"");
  const role=state.roleId;
  showPreferenceSummary(await api("/api/preferences",{preferences:values}));
  const data=await api("/api/jobs");loadData(data);
  showResume(await api("/api/my-resume",{}));
  if(dirty){$("resume-evidence").value=draft;selectRole("");}
  else if(resumeRow.role_options?.some(r=>r.id===role))selectRole(role);
  prefDialog.close();msg("preferences-status","偏好已保存到本机。下次联网找岗或扫描关注的招聘板时按新条件查找。");
 }catch(err){msg("preferences-feedback",err.message);}finally{button.disabled=false;}
};
let discovering=false;
function showDiscovery(d){
 const at=d.last_success?" · 上次完整搜索 "+new Date(d.last_success).toLocaleString():"";
 const hints={not_run:"尚未按这份简历搜索。",missing_key:"按简历找岗需要配置 TAVILY_API_KEY。",no_text:"没读到文字，请用可复制文字的 PDF 或 Word。",no_signals:"没找到可搜索的经历或技能。可以补充后再搜。",provider_error:"搜索服务或官网验证失败，保留先前结果。",resume_changed:"已换简历，请对新简历重搜。"};
 const result=d.reclassified?"已按当前筛选规则复核本地结果，主列表保留 "+(d.diagnostics?.qualified||0)+" 个岗位":"找到名单外公司 "+(d.new_companies||0)+" 家，本次新增匹配岗位 "+(d.added||0)+" 个";
 const line=d.status==="ready"?result+"。":d.status==="partial"?"部分来源无法核对。"+result+"。":hints[d.status]||"确认经历后可预览搜索词。";
 msg("discovery-status",line+at);
 const audit=d.diagnostics;
 $("discovery-audit").hidden=!audit;
 if(audit){
  msg("discovery-totals","搜索 "+d.queries+" 次 · "+audit.leads+" 个可识别岗位链接 · "+audit.checked+" 个在官方招聘列表核对到 · "+(audit.qualified||0)+" 个符合筛选");
  const reasons=Object.entries(audit.rejected||{}).map(([k,n])=>(rejectNames[k]||k)+"："+n);
  const channels=Object.entries(audit.candidates_by_source||{});
  if(channels.length)reasons.unshift("本轮候选来源："+channels.map(([source,n])=>source+" "+n+" 个").join("、"));
  if(audit.leads>audit.checked)reasons.push("未在本轮官方列表核对到："+(audit.leads-audit.checked));
  if(audit.already_in_queue)reasons.push("已经在候选队列或上一轮发现："+audit.already_in_queue);
  if(audit.workday_leads){
   let details="Workday 找到 "+audit.workday_leads+" 个链接，官网已核实 "+audit.workday_checked+" 个，尝试后未核实 "+audit.workday_unavailable+" 个";
   if(audit.workday_duplicates)details+="，同一岗位的其他链接 "+audit.workday_duplicates+" 个";
   if(audit.workday_unchecked)details+="，受本轮核对额度限制尚未检查 "+audit.workday_unchecked+" 个";
   reasons.push(details+"。");
  }
  if(audit.failures)reasons.push("搜索或官网请求异常："+audit.failures);
  $("discovery-reasons").replaceChildren(...reasons.map(t=>node("li",t)));
  const links=d.workday_pending||[];
  $("workday-pending").hidden=!links.length;
  $("workday-links").replaceChildren(...links.flatMap(j=>{
   try{const u=new URL(j.url);
    if(u.protocol!=="https:"||!/^[-a-z0-9]+\.wd\d+\.myworkdayjobs\.com$/i.test(u.host))return [];
    const a=node("a",j.company+" · "+j.title);a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";
    const li=node("li","");li.append(a,document.createTextNode(j.reason==="unreachable"?" · 官网暂不可读":" · 未核实 JD"));
    return [li];
   }catch{return [];}
  }));
 }
 msg("company-count",d.roles?.length?"方向："+d.roles.join(" / "):"");
}
async function discoverResume(){
 if(discovering||$("resume-discover").disabled)return;
 discovering=true; const btn=$("resume-discover");btn.disabled=true;
 msg("discovery-status","正在从简历提取方向、搜索新公司并核对官方 JD…");
 try{loadData(await api("/api/discover",{revision:resumeRow.revision,direction:state.roleId}));}
 catch(e){msg("discovery-status",e.message);}
 finally{discovering=false;updateSearchPreview();}
}
$("resume-discover").onclick=discoverResume;
const roleLabels={software:"软件工程师",backend:"后端软件工程师",frontend:"前端工程师","audio-software":"音频软件工程师","signal-processing":"信号处理工程师（DSP）",database:"数据库开发工程师","ai-evaluation":"AI 模型评测","data-engineering":"数据工程师",analytics:"数据分析师"};
const roleLabel=role=>roleLabels[role.id]||role.role;

$("start-discovery").onclick=()=>{
 if(!resumeRow.name){$("resume-file").focus();return;}
 if(!resumeRow.confirmed||$("resume-evidence").value!==resumeRow.confirmed_text){
  $("resume-review").open=true;$("resume-evidence").focus();return;
 }
 $("direction-heading").focus();
};

function selectRole(id){
 if(id!==state.roleId){$("lane").value="";$("search").value="";$("role-more").open=false;}
 state.roleId=id;
 $("role-choice").value=id;
 for(const button of $("role-cards").querySelectorAll("button")){
  button.setAttribute("aria-pressed",String(button.dataset.role===id));
 }
 updateSearchPreview();render();
}
$("role-choice").onchange=e=>selectRole(e.target.value);

function updateSearchPreview(){
 const confirmed=resumeRow.confirmed && $("resume-evidence").value===resumeRow.confirmed_text;
 $("resume-directions").hidden=!confirmed;
 const role=confirmed && resumeRow.role_options?.find(option=>option.id===state.roleId);
 const queries=role?role.queries:[];
 const original=(resumeRow.confirmed_text||"").split(/\r?\n/);
 const quotes=(role?.lines||[]).map(n=>"简历第 "+n+" 行 · "+original[Number(n)-1]);
 $("role-context").hidden=!role;
 msg("role-selected",role?"已选方向 · "+roleLabel(role):"");
 msg("role-evidence",quotes[0]||(role?.id==="my-target"?"来自你填写的求职目标。":"从职位目录手动选择。"));
 $("role-more").hidden=quotes.length<2;
 msg("role-more-label","查看其余 "+Math.max(0,quotes.length-1)+" 行简历依据");
 $("role-more-lines").replaceChildren(...quotes.slice(1).map(t=>node("li",t)));
 $("query-preview").hidden=!queries.length;
 $("query-list").replaceChildren(...queries.map(q=>node("li",q)));
 $("resume-discover").disabled=discovering||!queries.length;
 $("resume-discover").textContent=role?"联网搜索 · "+roleLabel(role):"联网找岗";
 const link=$("role-linkedin");link.hidden=!role;
 if(role){
  const url=new URL("https://www.linkedin.com/jobs/search/");
  url.searchParams.set("keywords",role.role);if(resumeRow.search_market)url.searchParams.set("location",resumeRow.search_market);link.href=url.href;
 }else{link.removeAttribute("href");}
}
$("resume-evidence").oninput=()=>{if(state.roleId)selectRole("");else updateSearchPreview();};

function showResume(row,open=false){
 resumeRow=row; const exists=!!row.name;
 msg("my-resume-meta",exists?row.name+" · "+(row.confirmed?"经历已确认":"经历待核对"):"还没导入原简历。");
 $("my-resume-details").hidden=!exists;
 $("resume-view").hidden=row.kind!=="pdf";
 $("resume-evidence").value=row.confirmed?row.confirmed_text:(row.text||"");
 msg("plan-resume",exists?row.name+" · "+(row.confirmed?"已确认":"待确认"):"尚未导入");
 const focus=row.focus_lines||[];
 msg("focus-summary",focus.length?"用于推荐的经历 · 已选 "+focus.length+" 行":"用于推荐的经历 · 全部已确认正文");
 $("focus-lines").replaceChildren();
 (row.confirmed_text||"").split(/\r?\n/).forEach((t,i)=>{
  if(!t.trim())return;
  const label=node("label",""),box=document.createElement("input");
  box.type="checkbox";box.value=i+1;box.checked=focus.includes(i+1);
  label.append(box,document.createTextNode((i+1)+". "+t));$("focus-lines").append(label);
 });
 const roles=row.role_options||[],cards=$("role-cards"),menu=$("role-choice");
 const placeholder=node("option","请选择职位方向");placeholder.value="";
 cards.replaceChildren();menu.replaceChildren(placeholder);
 for(const role of roles){
  const option=node("option",roleLabel(role));option.value=role.id;menu.append(option);
  if(!role.lines.length)continue;
  const b=node("button","");b.type="button";b.className="job";b.dataset.role=role.id;
  b.append(node("strong",roleLabel(role)+(role.adjacent?"（相邻方向）":"")),
           node("small",role.keywords.join("、")+" · 简历第 "+role.lines.slice(0,3).join("、")+" 行"));
  b.onclick=()=>selectRole(role.id);cards.append(b);
 }
 if(!cards.childElementCount)cards.append(node("p","暂未识别到推荐方向，可以从下面的列表自行选择。"));
 const last=state.data?.discovery?.direction;
 selectRole(!open && roles.some(r=>r.id===last)?last:(roles.some(r=>r.id==="my-target")?"my-target":""));
 if(open)$("resume-review").open=true;
}
$("save-focus").onclick=async e=>{
 const btn=e.currentTarget;btn.disabled=true;
 try{
  const lines=Array.from($("focus-lines").querySelectorAll("input:checked"),c=>Number(c.value));
  const updated=await api("/api/my-resume/focus",{revision:resumeRow.revision,lines});
  loadData(await api("/api/jobs"));showResume(updated,true);$("focus-details").open=false;
  msg("resume-library-status","推荐方向已按本次经历选择更新。");
 }catch(err){msg("resume-library-status",err.message);}finally{btn.disabled=false;}
};
async function loadResume(){
 try{showResume(await api("/api/my-resume",{}));}
 catch(e){msg("my-resume-meta","加载简历区失败。如果刚更新过工具，请重启本地服务。");}
}
$("resume-import").onsubmit=async e=>{
 e.preventDefault();
 const f=$("resume-file").files[0], action=e.submitter;
 if(!f)return;
 if(f.size>5*1024*1024){msg("resume-library-status","文件超过 5 MB，请精简后重试。");return;}
 if(!/\.(pdf|docx)$/i.test(f.name)){msg("resume-library-status","请选择 PDF 或 DOCX。");return;}
 if(resumeRow.name&&!window.confirm("要替换 App 里保存的原件和已核对经历吗？电脑上的原文件不会改变。"))return;
 action.disabled=true;
 try{
  const reader=new FileReader();
  const b64=await new Promise((resolve,reject)=>{reader.onload=()=>resolve(String(reader.result).split(",",2)[1]);reader.onerror=()=>reject(Error("无法读取文件。"));reader.readAsDataURL(f);});
  const row=await api("/api/my-resume/import",{name:f.name,content:b64});
  showResume(row,true);e.target.reset();loadData(await api("/api/jobs"));
  msg("resume-library-status",row.text?"原件已保存到本机。请核对并确认正文。":"原件已保存，但未识别到文字。");
 }catch(e){msg("resume-library-status",e.message);}finally{action.disabled=false;}
};
$("resume-confirm").onclick=async()=>{
 const btn=$("resume-confirm");btn.disabled=true;
 try{
  showResume(await api("/api/my-resume/confirm",{revision:resumeRow.imported,text:$("resume-evidence").value}));
  loadData(await api("/api/jobs"));
  msg("resume-library-status","经历已保存。请选择要搜索的职位方向。");
 }catch(e){msg("resume-library-status",e.message);}finally{btn.disabled=false;}
};
async function getOriginal(view){
 const preview=view?window.open("about:blank","_blank"):null;
 if(view&&!preview){msg("resume-library-status","浏览器拦截了预览，请使用「下载原件」。");return;}
 if(preview)preview.opener=null;
 try{
  const res=await fetch("/api/my-resume/original",{method:"POST",headers:{"Content-Type":"application/json","X-Career-Token":state.token},body:"{}"});
  if(!res.ok)throw Error((await res.json()).error||"暂时无法读取原件。");
  const url=URL.createObjectURL(await res.blob());
  if(preview)preview.location.replace(url);
  else{const a=node("a","");a.href=url;a.download=resumeRow.name;document.body.append(a);a.click();a.remove();}
  setTimeout(()=>URL.revokeObjectURL(url),60000);
 }catch(e){if(preview)preview.close();msg("resume-library-status",e.message);}
}
$("resume-original").onclick=()=>getOriginal(false);
$("resume-view").onclick=()=>getOriginal(true);
$("resume-delete").onclick=async()=>{
 if(!window.confirm("删除 App 中的简历副本、提取和确认的正文，以及这份简历的搜索缓存？"))return;
 try{
  showResume(await api("/api/my-resume/delete",{revision:resumeRow.revision}));
  loadData(await api("/api/jobs"));showBatch(await api("/api/batch"));
  msg("resume-library-status","本地简历副本和搜索缓存已删除。");
 }catch(e){msg("resume-library-status",e.message);}
};

$("form-preview").onclick=async()=>{
 const j=state.selected,v=state.version;if(!j)return;
 $("form-preview").disabled=true; msg("form-status","正在读取公开表单字段…"); $("form-fields").replaceChildren();
 try{
   const r=await api("/api/form-preview",{id:j.id,company:j.company,sample:state.data.sample});
   if(v!==state.version)return;
   msg("form-status","仅本地预览。没有填入官网、上传或提交。"+(r.has_extra?" 官网另有附加问题，需到官网核对。":""));
   const formRows=[],unanswered=[];
   for(const field of r.fields){
    const label=field.label+(field.required?"（必填）":"");
    if(!field.value && field.state==="待确认")unanswered.push(node("li",label));
    else formRows.push(node("li",label+"："+(field.value||field.state)));
   }
   if(unanswered.length){
    const group=node("details",""),list=node("ul",""),item=node("li","");
    list.append(...unanswered);group.append(node("summary","待填写的官网问题 · "+unanswered.length+" 项"),list);
    item.append(group);formRows.push(item);
   }
   $("form-fields").replaceChildren(...formRows);
 }catch(e){if(v===state.version)msg("form-status",e.message);}
 finally{if(v===state.version)$("form-preview").disabled=false;}
};
