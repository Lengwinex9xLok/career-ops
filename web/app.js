"use strict";
const $=id=>document.getElementById(id);
const msg=(id,t)=>$(id).textContent=t;
const state={data:null,selected:null,version:0,token:""};
const laneNames={"Insurance risk":"保险与灾害风险","Risk and markets":"市场与模型风险","Applied AI":"应用 AI","Other":"其他方向"};
const flags={"possible no sponsorship; read exact clause":"职位可能不提供签证担保，请核对官网原文。","possible 3+ years requirement; verify":"职位描述可能要求至少 3 年经验，请核对。","graduate/program title":"标题看起来是毕业生项目，确认毕业和入职窗口。"};
const jobSource=j=>j.source==="resume-discovery"?"简历搜索":j.also_discovered?"简历搜索 · 已收录":j.source==="curated"?"手动加入":j.source==="board+curated"?"固定官网 · 手动补充":"固定官网";
const rejectNames={inactive_or_not_fulltime:"已下架或非全职",missing_jd:"缺 JD",location:"不在美国或地点无从确认",clearance_or_citizenship:"要求安全许可或公民身份",already_applied:"疑似与已投记录重复",title_or_scope:"职级或方向不符合筛选",sponsorship:"JD 标明不担保",experience:"经验门槛至少 3 年",weak_match:"和简历的匹配依据不足"};
const node=(tag,t)=>{const n=document.createElement(tag); n.textContent=t;return n;};
async function api(path,body){
 const opts=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-Career-Token":state.token},body:JSON.stringify(body)};
 const res=await fetch(path,opts);const data=await res.json();
 if(!res.ok)throw Error(data.error||"操作失败");return data;
}
function key(j){return JSON.stringify([j.company,j.id]);}
function show(j){
 state.selected=j;state.version++;
 $("empty").hidden=!!j;$("detail").hidden=!j;
 $("bullets").replaceChildren();msg("draft-status","");$("generate").disabled=false;msg("form-status","");$("form-fields").replaceChildren();$("form-preview").disabled=false;$("form-preview").hidden=!j||!!state.data?.sample||!/^\d+$/.test(j.id)||j.source==="curated";
 if(!j)return;
 msg("company",j.company+" / "+(laneNames[j.lane]||j.lane));msg("title",j.title);msg("loc",j.location||"地点待确认");
 $("add-review").hidden=state.data.sample;msg("match",j.matched?(j.source==="resume-discovery"?"经历 / JD 匹配："+j.matched:"标题命中："+j.matched)+" · "+(laneNames[j.lane]||j.lane):"筛选方向："+(laneNames[j.lane]||j.lane));
 const fit=j.resume_match;
 $("resume-fit").hidden=!fit;
 if(fit){
  msg("fit-count",fit.total?"简历匹配："+fit.overlap+" / "+fit.total+" 个识别词":"简历匹配：JD 未识别到可比较的词");
  msg("fit-hits",fit.hits.length?"命中："+fit.hits.join("、"):"未找到共同词。");
  msg("fit-gaps",fit.gaps.length?"JD 有，简历未写明："+fit.gaps.join("、"):"");
  msg("fit-eligibility",fit.eligibility?"单独核对："+(rejectNames[fit.eligibility]||fit.eligibility):"");
 }
 msg("job-note",j.notes||"");$("job-note").hidden=!j.notes;
 const a=$("official");a.hidden=true;a.removeAttribute("href");
 try{const u=new URL(j.url);if(u.protocol==="https:"){a.href=u.href;a.hidden=false;}}catch{}
 $("checks").replaceChildren(...["核对毕业窗口、入职日期及雇主的签证政策。",...(j.flags||[]).map(f=>flags[f]||"有一项要求需要核对，请查看官网职位描述。")].map(t=>node("li",t)));
 msg("jd",j.description||"没有抓到完整 JD，请看官网。");
}
function render(){
 const data=state.data;if(!data)return;
 const q=$("search").value.trim().toLowerCase(), lane=$("lane").value;
 const list=data.jobs.filter(j=>(!lane||j.lane===lane)&&[j.company,j.title,j.location].join(" ").toLowerCase().includes(q));
 if(!state.selected||!list.some(j=>key(j)===key(state.selected)))show(list[0]||null);
 const cards=list.map(j=>{
  const b=node("button","");b.type="button";b.className="job";b.setAttribute("aria-pressed",String(key(j)===key(state.selected)));
  b.append(node("strong",j.title),node("small",j.company+" · "+(j.location||"地点待确认")+(!data.sample?" · "+jobSource(j):"")));
  if(j.resume_match?.total)b.append(node("small","简历匹配 "+j.resume_match.overlap+"/"+j.resume_match.total));
  b.onclick=()=>{show(j);for(const c of $("jobs").children)c.setAttribute("aria-pressed",String(c===b));};return b;
 });
 if(!cards.length){const n=node("p","没有匹配岗位。可以改一下筛选。");n.className="rail-head";cards.push(n);}
 $("jobs").replaceChildren(...cards);
}
function loadData(d){
 state.data=d;state.token=d.token||state.token;
 msg("count",d.sample?"—":d.jobs.length);msg("history",d.history);msg("held",(d.scan.excluded||[]).length+(d.curatedHeld||0));
 msg("status",d.scan.allFailed?"这次扫描未成功；保留先前结果。":d.sample?"目前是示例。点扫描读取公开岗位。":(d.scan.time?"最近扫描："+new Date(d.scan.time).toLocaleString():"已加载本地岗位。"));
 showDiscovery(d.discovery||{});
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
api("/api/jobs").then(async d=>{loadData(d);await loadResume();showBatch(await api("/api/batch"));}).catch(e=>msg("status","读不到队列："+e.message));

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
   for(const [k,v] of Object.entries(d.fields))preview.append(node("p",v+"："+(d.answers[k]||"待确认")));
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
     input.type="text";input.name=k;input.maxLength=300;input.placeholder="待确认";input.value=d.answers[k]||"";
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
   "官网来源："+boards.map(b=>b.company+" ("+b.ats+" / "+b.token+")").join("、"),
   ...Object.entries(rules.lanes).map(([k,v])=>(laneNames[k]||k)+"："+[...(v.include||[]),v.regex].filter(Boolean).join(" / ")),
   "排除标题："+(rules.exclude_title||[]).join("、"),
   "地点："+(rules.location_include?.length?rules.location_include.join("、"):"默认排除脚本识别到的主要美国以外地点"),
   rules.hide_possible_no_sponsorship?"疑似不提供签证担保 放入待核对，不进候选。":"保留疑似不提供签证担保 的岗位，并显示提醒。"
  ];
  $("settings").replaceChildren(...items.map(t=>node("li",t)));render();
 }catch(e){$("settings").replaceChildren(node("li",e.message));}
}

let resumeRow={};
let discovering=false;
function showDiscovery(d){
 const at=d.last_success?" · 上次完整搜索 "+new Date(d.last_success).toLocaleString():"";
 const hints={not_run:"尚未按这份简历搜索。",missing_key:"简历搜索未连接：需要配置 Tavily API key。固定官网扫描仍可用。",no_text:"没读到文字，请用可复制文字的 PDF 或 Word。",no_signals:"没找到可搜索的经历或技能。可以补充后再搜。",provider_error:"搜索服务或官网验证失败，保留先前结果。",resume_changed:"已换简历，请对新简历重搜。"};
 const result="找到名单外公司 "+(d.new_companies||0)+" 家，本次新增匹配岗位 "+(d.added||0)+" 个";
 const line=d.status==="ready"?result+"。":d.status==="partial"?"部分来源无法核对。"+result+"。":hints[d.status]||"导入后自动找岗，也可以随时重搜。";
 msg("discovery-status",line+at);
 const audit=d.diagnostics;
 $("discovery-audit").hidden=!audit;
 if(audit){
  msg("discovery-totals","搜索 "+d.queries+" 次 · "+audit.leads+" 个可识别岗位链接 · "+audit.checked+" 个在官方招聘列表核对到 · "+(audit.qualified||0)+" 个符合筛选");
  const reasons=Object.entries(audit.rejected||{}).map(([k,n])=>(rejectNames[k]||k)+"："+n);
  if(audit.leads>audit.checked)reasons.push("未在本轮官方列表核对到："+(audit.leads-audit.checked));
  if(audit.already_in_queue)reasons.push("已经在候选队列或上一轮发现："+audit.already_in_queue);
  if(audit.workday_leads)reasons.push("Workday：发现 "+audit.workday_leads+" 个链接，核对到 "+audit.workday_checked+" 个；本轮无法读取 "+audit.workday_unavailable+" 个。");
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
 if(discovering)return;
 discovering=true; const btn=$("resume-discover");btn.disabled=true;
 msg("discovery-status","正在从简历提取方向、搜索新公司并核对官方 JD…");
 try{loadData(await api("/api/discover",{}));}
 catch(e){msg("discovery-status",e.message);}
 finally{btn.disabled=false;discovering=false;}
}
$("resume-discover").onclick=discoverResume;

function showResume(row,open=false){
 resumeRow=row; const exists=!!row.name;
 msg("my-resume-meta",exists?row.name+" · "+(row.confirmed?"经历已确认":"经历待核对"):"还没导入原简历。");
 $("my-resume-details").hidden=!exists;
 $("resume-view").hidden=row.kind!=="pdf";
 $("resume-evidence").value=row.confirmed?row.confirmed_text:(row.text||"");
 const directions=row.direction_evidence||[];
 $("resume-directions").hidden=!exists;
 const steps=directions.map(d=>node("li",d.role+(d.adjacent?"（相邻方向）":"")+"："+d.keywords.join("、")));
 $("resume-directions").replaceChildren(node("strong","本机从这份简历提取的找岗依据"),steps.length?node("ul",""):node("p","暂未识别到搜索方向。"));
 if(steps.length){
  for(const [i,li] of steps.entries()){
   const url=new URL("https://www.linkedin.com/jobs/search/");
   url.searchParams.set("keywords",directions[i].role);
   url.searchParams.set("location","United States");
   const a=node("a","去 LinkedIn 搜 ↗");a.href=url.href;a.target="_blank";a.rel="noopener noreferrer";
   li.append(document.createTextNode(" · "),a);
  }
  $("resume-directions").lastElementChild.append(...steps);
 }
 if(open)$("resume-review").open=true;
}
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
  showResume(row,true);e.target.reset();
  msg("resume-library-status",row.text?"原件已保存在本机。正在按提取结果找岗。":"原件已保存，但未识别到文字。");
  if(row.text)await discoverResume();
 }catch(e){msg("resume-library-status",e.message);}finally{action.disabled=false;}
};
$("resume-confirm").onclick=async()=>{
 const btn=$("resume-confirm");btn.disabled=true;
 try{
  showResume(await api("/api/my-resume/confirm",{revision:resumeRow.imported,text:$("resume-evidence").value}));
  msg("resume-library-status","已保存确认的经历，正在重新找岗。");
   await discoverResume();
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

settings();

$("form-preview").onclick=async()=>{
 const j=state.selected,v=state.version;if(!j)return;
 $("form-preview").disabled=true; msg("form-status","正在读取公开表单字段…"); $("form-fields").replaceChildren();
 try{
   const r=await api("/api/form-preview",{id:j.id,company:j.company,sample:state.data.sample});
   if(v!==state.version)return;
   msg("form-status","仅本地预览。没有填入官网、上传或提交。"+(r.has_extra?" 官网另有附加问题，需到官网核对。":""));
   $("form-fields").replaceChildren(...r.fields.map(x=>node("li",x.label+(x.required?" *":"")+"："+(x.value||x.state))));
 }catch(e){if(v===state.version)msg("form-status",e.message);}
 finally{if(v===state.version)$("form-preview").disabled=false;}
};
