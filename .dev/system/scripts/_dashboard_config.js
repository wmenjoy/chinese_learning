
(function(){
  var data = window.__CFG__;
  var csrf = window.__CSRF__;
  var api = window.__API__;
  var app = document.getElementById("app");
  var banner = document.getElementById("banner");
  function el(tag, attrs, kids){
    var n = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function(k){
      if (k === "className") n.className = attrs[k];
      else if (k === "text") n.textContent = attrs[k];
      else if (k.indexOf("on") === 0) n.addEventListener(k.slice(2).toLowerCase(), attrs[k]);
      else n.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function(c){ if (c!=null) n.appendChild(typeof c==="string"?document.createTextNode(c):c); });
    return n;
  }
  function show(kind, msg){ banner.innerHTML=""; banner.appendChild(el("div",{className:"banner "+kind,text:msg})); }
  function field(label, control){ return el("div",{className:"row"},[el("label",{className:"f",text:label}),control]); }
  function input(name, value, type){ return el("input",{type:type||"text",name:name,value:value==null?"":String(value)}); }
  function checkbox(name, checked){ var i=el("input",{type:"checkbox",name:name}); i.checked=!!checked; return i; }
  function toolsList(){
    var names={};
    (data.status.supported_engines||[]).forEach(function(e){names[e.name]=1;});
    (data.status.usable_engines||[]).forEach(function(e){names[e.name]=1;});
    Object.keys((data.models&&data.models.tools)||{}).forEach(function(k){names[k]=1;});
    return Object.keys(names).sort();
  }
  function modelsOf(tool){ return (((data.models||{}).tools||{})[tool]||{}).models||[]; }
  function famOf(tool, model){
    var map=(data.models||{}).model_map||{};
    var s=((model||map[tool]||tool)||"").toLowerCase();
    if (/deepseek|dsh/.test(s)) return "deepseek";
    if (/claude|sonnet|opus|haiku/.test(s)) return "anthropic";
    if (/gpt|o3|o4|codex/.test(s)) return "openai";
    if (/gemini/.test(s)) return "google";
    var t=((data.models||{}).tools||{})[tool]||{};
    return t.family_effective||t.family_default||"unknown";
  }
  function selectTool(value, tools){
    var s=el("select",{});
    s.appendChild(el("option",{value:"host_subagent",text:"host_subagent（宿主子代理）"}));
    (tools||[]).forEach(function(t){ var o=el("option",{value:t,text:t}); if(t===value)o.selected=true; s.appendChild(o); });
    if (value && value!=="host_subagent" && (tools||[]).indexOf(value)<0){
      var o=el("option",{value:value,text:value+"（当前）"}); o.selected=true; s.appendChild(o);
    }
    s.value = value || "host_subagent";
    return s;
  }
  function selectModel(value, models){
    var wrap=el("div",{});
    var s=el("select",{});
    s.appendChild(el("option",{value:"",text:"跟随 CLI 默认（留空）"}));
    (models||[]).forEach(function(m){ s.appendChild(el("option",{value:m,text:m})); });
    s.appendChild(el("option",{value:"__custom__",text:"手填…"}));
    var hand=input("custom","", "text"); hand.style.display="none";
    if (value){
      var found=false;
      for (var i=0;i<s.options.length;i++) if (s.options[i].value===value){ s.value=value; found=true; break; }
      if (!found){ s.value="__custom__"; hand.style.display="block"; hand.value=value; }
    }
    s.addEventListener("change", function(){ hand.style.display = s.value==="__custom__"?"block":"none"; });
    wrap.appendChild(s); wrap.appendChild(hand);
    wrap.getValue=function(){ return s.value==="__custom__"?hand.value:s.value; };
    wrap.setModels=function(ms, keep){
      var cur = keep != null ? keep : wrap.getValue();
      while (s.options.length) s.remove(0);
      s.appendChild(el("option",{value:"",text:"跟随 CLI 默认（留空）"}));
      (ms||[]).forEach(function(m){ s.appendChild(el("option",{value:m,text:m})); });
      s.appendChild(el("option",{value:"__custom__",text:"手填…"}));
      var found=false;
      for (var i=0;i<s.options.length;i++) if (s.options[i].value===cur){ s.value=cur; found=true; break; }
      if (cur && !found){ s.value="__custom__"; hand.style.display="block"; hand.value=cur; }
      else { hand.style.display = s.value==="__custom__"?"block":"none"; }
    };
    return wrap;
  }
  function slotEditors(slot, tools){
    slot = slot || {};
    var toolSel = selectTool(slot.tool||"host_subagent", tools);
    var modelBox = selectModel(slot.model||"", modelsOf(slot.tool||""));
    var effort = input("effort", slot.effort||"");
    toolSel.addEventListener("change", function(){ modelBox.setModels(modelsOf(toolSel.value), ""); });
    var box = el("div",{className:"cfg-grid"},[field("工具",toolSel), field("模型",modelBox), field("effort（可选）",effort)]);
    box.getValue=function(){ return {tool:toolSel.value, model:modelBox.getValue(), effort:effort.value}; };
    box.toolSel=toolSel; box.modelBox=modelBox;
    return box;
  }
  function post(path, body){
    return fetch(api+path,{method:"POST",headers:{"Content-Type":"application/json","X-Dev-Dashboard-Token":csrf},body:JSON.stringify(body||{})})
      .then(function(r){ return r.json().then(function(j){ return {status:r.status, body:j}; }); });
  }
  function projVal(path, fallback){
    var cur=data.project_parsed||{}; var parts=path.split(".");
    for (var i=0;i<parts.length;i++){ if(cur==null) return fallback; cur=cur[parts[i]]; }
    return cur==null?fallback:cur;
  }

  
  // --- v31: switcher + project routing follow-global ---
  function renderSwitcher(app){
    var sw = el('div',{className:'cfg-card',id:'switcher'});
    sw.appendChild(el('h3',{text:'项目切换'}));
    sw.appendChild(el('p',{className:'muted',text:'~/.dev-system/projects.yaml 只记路径；全局配置也在 ~/.dev-system/。项目级：.dev/system/scripts/dashboard.py；用户级：~/.dev-system/scripts/dashboard.py'}));
    var row = el('div',{});
    var g = el('button',{className:'btn sec',type:'button',text:'仅全局配置'});
    g.onclick=function(){ location.href='/p/global/config'; };
    row.appendChild(g);
    (data.projects||[]).forEach(function(it){
      var label=(it.name||it.path)+'（'+(it.status||'')+'）';
      if(it.has_dev && it.key){
        var b=el('button',{className:'btn sec',type:'button',text:label});
        b.onclick=function(){ location.href='/p/'+it.key+'/config'; };
        row.appendChild(b);
      } else {
        row.appendChild(el('span',{className:'muted',text:label+' '}));
        var rm=el('button',{className:'btn warn',type:'button',text:'移除登记'});
        rm.onclick=function(){ post('unregister-project',{path:it.path}).then(function(res){ if(res.body&&res.body.ok){ data=res.body.data||data; show('ok','已移除'); render(); } else show('err',JSON.stringify(res.body)); }); };
        row.appendChild(rm);
      }
    });
    sw.appendChild(row);
    app.appendChild(sw);
  }
  function routingOverridden(path){
    var r=data.project_routing||{};
    var cur=r; var parts=path.split('.');
    for(var i=0;i<parts.length;i++){ if(cur==null||typeof cur!=='object'||!(parts[i] in cur)) return false; cur=cur[parts[i]]; }
    return true;
  }
  function globalRoutingVal(path){
    // map routing.enabled -> roles.external_routing.enabled etc.
    var roles=data.roles||{};
    if(path==='enabled') return (roles.external_routing||{}).enabled;
    var cur=roles; var parts=path.split('.');
    for(var i=0;i<parts.length;i++){ if(cur==null) return undefined; cur=cur[parts[i]]; }
    return cur;
  }
  function renderProjectRouting(pcard){
    if(!data.project_mode){ pcard.appendChild(el('p',{className:'banner info',text:data.project_config_note||''})); return; }
    pcard.appendChild(el('h3',{text:'项目路由覆盖 routing:'}));
    pcard.appendChild(el('p',{className:'muted',text:'未覆盖的项跟随全局（下方显示全局当前值）。只有改过的项会写入本项目 .dev/config.yaml。'}));
    function rowFor(path, label){
      var overridden = routingOverridden(path);
      var box=el('div',{className:'row'});
      var title=el('label',{className:'f',text:label});
      box.appendChild(title);
      if(overridden){
        var pill=el('span',{className:'pill ov',text:'本项目覆盖'});
        title.appendChild(pill);
        var cur=(function(){ var r=data.project_routing||{}, c=r, ps=path.split('.'); for(var i=0;i<ps.length;i++){c=c[ps[i]];} return c; })();
        var inp=input('rt.'+path, cur===true||cur===false?String(cur): (cur==null?'':cur));
        box.appendChild(inp);
        var clr=el('button',{className:'btn warn',type:'button',text:'恢复跟随全局'});
        clr.onclick=function(){ post('save-project-routing',{clear_keys:[path]}).then(function(res){ if(res.body&&res.body.ok){ data=res.body.data||data; show('ok','已恢复跟随全局：'+path); render(); } else show('err',JSON.stringify(res.body)); }); };
        box.appendChild(clr);
      } else {
        var gval=globalRoutingVal(path);
        box.appendChild(el('p',{className:'muted',text:'跟随全局：'+String(gval)}));
        var en=el('button',{className:'btn sec',type:'button',text:'改为本项目覆盖'});
        en.onclick=function(){
          var v = prompt('为本项目设置 '+path+'（true/false 或值）', String(gval==null?'':gval));
          if(v==null) return;
          var parsed=v;
          if(v==='true'||v==='false') parsed=(v==='true');
          var set={}; set[path]=parsed;
          post('save-project-routing',{set:set}).then(function(res){ if(res.body&&res.body.ok){ data=res.body.data||data; show('ok','已覆盖 '+path); render(); } else show('err',JSON.stringify(res.body)); });
        };
        box.appendChild(en);
      }
      pcard.appendChild(box);
    }
    rowFor('enabled','routing.enabled');
    rowFor('external_routing.enabled','routing.external_routing.enabled');
    // note: deeper tiers/stages/domains can be edited via raw YAML; enabled is the main switch UX
    pcard.appendChild(el('p',{className:'muted',text:'更细的档位/阶段/领域覆盖请在下方原始 YAML 的 routing: 中编辑；保存后仍只改本项目文件。'}));
  }

  var _orig_render_body_start = true;
  function render(){
    // switcher first
    // (injected call below after app.innerHTML clear)

    app.innerHTML="";
    renderSwitcher(app);
    // project routing section hooked when project card builds

    var tools=toolsList();
    var roles=data.roles||{};
    var er=roles.external_routing||{};
    var feats=er.features||{};

    var modelsCard=el("div",{className:"cfg-card",id:"models"});
    modelsCard.appendChild(el("h3",{text:"本机 CLI 与真实模型"}));
    modelsCard.appendChild(el("p",{className:"muted",text:"只读扫描；不展示任何密钥。拉不到列表时请用「跟随 CLI 默认」。"}));
    var mt=el("table",{className:"cfg"});
    mt.appendChild(el("tr",{},[el("th",{text:"工具"}),el("th",{text:"健康"}),el("th",{text:"真实模型"}),el("th",{text:"有效家族"}),el("th",{text:"来源"})]));
    var toolStatus=data.status.tools||{};
    Object.keys((data.models&&data.models.tools)||{}).sort().forEach(function(name){
      var t=data.models.tools[name]; var st=toolStatus[name]||{};
      mt.appendChild(el("tr",{},[
        el("td",{text:name}), el("td",{text:st.status||"—"}),
        el("td",{text:(t.models&&t.models.length)?t.models.join(", "):"（未拉到）"}),
        el("td",{text:t.family_effective||t.family_default||""}), el("td",{text:t.source||""})
      ]));
    });
    modelsCard.appendChild(mt);
    var scanBtn=el("button",{className:"btn sec",type:"button",text:"重新扫描 / 拉模型"});
    scanBtn.onclick=function(){ scanBtn.disabled=true; post("scan",{}).then(function(res){ scanBtn.disabled=false; if(res.body&&res.body.ok){ data=res.body.data; show("ok","已重新扫描"); render(); } else show("err",(res.body&&res.body.error)||"扫描失败"); }); };
    var probeTool=selectTool(tools[0]||"claude", tools);
    var probeBtn=el("button",{className:"btn sec",type:"button",text:"单条实测探活"});
    probeBtn.onclick=function(){ probeBtn.disabled=true; post("probe",{tool:probeTool.value}).then(function(res){ probeBtn.disabled=false; if(res.body&&res.body.ok){ show("ok","探活完成"); data=res.body.data||data; render(); } else show("err",(res.body&&res.body.error)||"探活失败"); }); };
    modelsCard.appendChild(el("div",{},[scanBtn, probeTool, probeBtn]));
    app.appendChild(modelsCard);

    var g=el("div",{className:"cfg-card",id:"global"});
    g.appendChild(el("h3",{text:"本机全局配置（对所有项目生效）"}));
    g.appendChild(el("p",{className:"muted",text:data.roles_path||""}));
    var en=checkbox("enabled", er.enabled); var dt=checkbox("dt", feats.dynamic_tiers!==false);
    var ae=checkbox("ae", feats.auto_escalation!==false); var dh=checkbox("dh", feats.drift_hints!==false);
    var mp=input("mp", er.max_parallel_workers||4, "number");
    var mr=input("mr", er.max_retries_per_task||2, "number");
    var stale=input("stale", roles.stale_after_days||30, "number");
    g.appendChild(el("div",{className:"cfg-grid"},[
      field("总开关 enabled",en), field("dynamic_tiers",dt), field("auto_escalation",ae), field("drift_hints",dh),
      field("max_parallel_workers",mp), field("max_retries_per_task",mr), field("stale_after_days",stale)
    ]));

    g.appendChild(el("h3",{text:"三档主力"}));
    var tierBoxes={};
    ["light","standard","deep"].forEach(function(tn){
      var block=(roles.tiers||{})[tn]||{};
      var card=el("div",{}); card.appendChild(el("p",{text:"档位 "+tn}));
      card.appendChild(el("p",{className:"muted",text:"primary"})); var p=slotEditors(block.primary, tools); card.appendChild(p);
      card.appendChild(el("p",{className:"muted",text:"fallback"})); var f=slotEditors(block.fallback, tools); card.appendChild(f);
      tierBoxes[tn]={p:p,f:f}; g.appendChild(card);
    });

    g.appendChild(el("h3",{text:"六个阶段"}));
    var stageBoxes={}; var stageNames=["planning","research","implement","debug","verify","review"];
    stageNames.forEach(function(st){
      var block=(roles.stages||{})[st]||{};
      var card=el("div",{}); card.appendChild(el("p",{text:"阶段 "+st}));
      var minTier=el("select",{}); ["light","standard","deep"].forEach(function(t){ var o=el("option",{value:t,text:t}); if((block.min_tier||"")==t)o.selected=true; minTier.appendChild(o); });
      card.appendChild(field("min_tier", minTier));
      var pcf=null;
      if (st==="review"){ pcf=checkbox("pcf", block.prefer_cross_family!==false); card.appendChild(field("prefer_cross_family", pcf)); }
      card.appendChild(el("p",{className:"muted",text:"primary"})); var p=slotEditors(block.primary, tools); card.appendChild(p);
      card.appendChild(el("p",{className:"muted",text:"fallback"})); var f=slotEditors(block.fallback, tools); card.appendChild(f);
      var note=el("div",{className:"same-fam"});
      function upd(){ var ps=p.getValue(), fs=f.getValue(); var fa=famOf(ps.tool,ps.model), fb=famOf(fs.tool,fs.model); note.textContent=(fa!=="unknown"&&fa===fb)?("异厂提醒：双方真实底层家族同为 "+fa):""; }
      p.toolSel.addEventListener("change", upd); f.toolSel.addEventListener("change", upd); upd();
      card.appendChild(note);
      stageBoxes[st]={p:p,f:f,minTier:minTier,pcf:pcf}; g.appendChild(card);
    });

    g.appendChild(el("h3",{text:"领域 domains"}));
    var domainWrap=el("div",{}); var domainState=[];
    function addDomainRow(name, block){
      block=block||{};
      var row=el("div",{className:"cfg-card"});
      var nameInput=input("dn", name||"");
      var enabled=checkbox("de", block.enabled!==false);
      row.appendChild(field("领域名", nameInput)); row.appendChild(field("启用", enabled));
      var p=slotEditors(block.primary, tools); var f=slotEditors(block.fallback, tools);
      row.appendChild(el("p",{className:"muted",text:"primary"})); row.appendChild(p);
      row.appendChild(el("p",{className:"muted",text:"fallback"})); row.appendChild(f);
      var del=el("button",{className:"btn warn",type:"button",text:"删除此领域"});
      del.onclick=function(){ domainWrap.removeChild(row); domainState=domainState.filter(function(x){return x.row!==row;}); };
      row.appendChild(del); domainWrap.appendChild(row);
      domainState.push({row:row,nameInput:nameInput,enabled:enabled,p:p,f:f});
    }
    Object.keys(roles.domains||{}).forEach(function(dn){ addDomainRow(dn, roles.domains[dn]); });
    var addDom=el("button",{className:"btn sec",type:"button",text:"+ 新增领域"});
    addDom.onclick=function(){ addDomainRow("", {enabled:true, primary:{tool:"host_subagent",model:""}, fallback:{tool:"host_subagent",model:""}}); };
    g.appendChild(domainWrap); g.appendChild(addDom);

    g.appendChild(el("h3",{text:"自定义 tools（JSON，禁密钥）"}));
    var toolsArea=el("textarea",{}); toolsArea.value=JSON.stringify(roles.tools||{}, null, 2); g.appendChild(toolsArea);
    var skipProbe=checkbox("skip", false); g.appendChild(field("跳过模型实测（不推荐）", skipProbe));

    var recommendBtn=el("button",{className:"btn sec",type:"button",text:"一键填入本机推荐默认值（仅预览）"});
    recommendBtn.onclick=function(){ post("recommend",{}).then(function(res){ if(res.body&&res.body.ok){ data.roles=res.body.recommend; show("info","已填入推荐，尚未保存"); render(); } else show("err",(res.body&&res.body.error)||"失败"); }); };
    var saveGlobal=el("button",{className:"btn",type:"button",text:"保存本机全局配置"});
    saveGlobal.onclick=function(){
      var updates={
        "external_routing.enabled":!!en.checked,
        "external_routing.features.dynamic_tiers":!!dt.checked,
        "external_routing.features.auto_escalation":!!ae.checked,
        "external_routing.features.drift_hints":!!dh.checked,
        "external_routing.max_parallel_workers":parseInt(mp.value,10)||4,
        "external_routing.max_retries_per_task":parseInt(mr.value,10)||2,
        "stale_after_days":parseInt(stale.value,10)||30
      };
      ["light","standard","deep"].forEach(function(tn){
        var s=tierBoxes[tn].p.getValue(), f=tierBoxes[tn].f.getValue();
        updates["tiers."+tn+".primary.tool"]=s.tool; updates["tiers."+tn+".primary.model"]=s.model; updates["tiers."+tn+".primary.effort"]=s.effort;
        updates["tiers."+tn+".fallback.tool"]=f.tool; updates["tiers."+tn+".fallback.model"]=f.model; updates["tiers."+tn+".fallback.effort"]=f.effort;
      });
      stageNames.forEach(function(st){
        var s=stageBoxes[st].p.getValue(), f=stageBoxes[st].f.getValue();
        updates["stages."+st+".primary.tool"]=s.tool; updates["stages."+st+".primary.model"]=s.model; updates["stages."+st+".primary.effort"]=s.effort;
        updates["stages."+st+".fallback.tool"]=f.tool; updates["stages."+st+".fallback.model"]=f.model; updates["stages."+st+".fallback.effort"]=f.effort;
        updates["stages."+st+".min_tier"]=stageBoxes[st].minTier.value;
        if (st==="review" && stageBoxes[st].pcf) updates["stages.review.prefer_cross_family"]=!!stageBoxes[st].pcf.checked;
      });
      var domains={};
      domainState.forEach(function(d){ var name=(d.nameInput.value||"").trim(); if(!name) return; domains[name]={enabled:!!d.enabled.checked, primary:d.p.getValue(), fallback:d.f.getValue()}; });
      var toolsObj={}; try{ toolsObj=JSON.parse(toolsArea.value||"{}"); }catch(e){ show("err","tools JSON 无效"); return; }
      saveGlobal.disabled=true;
      post("save-roles",{updates:updates, domains:domains, tools:toolsObj, skip_probe:!!skipProbe.checked}).then(function(res){
        saveGlobal.disabled=false;
        if(res.body&&res.body.ok){ show("ok","已保存全局配置"+(res.body.backup?"；备份："+res.body.backup:"")); data=res.body.data||data; }
        else show("err","保存失败："+JSON.stringify((res.body&&res.body.errors)||res.body||res.status));
      });
    };
    g.appendChild(el("div",{},[recommendBtn, saveGlobal]));
    var rawDetails=el("details",{className:"raw"}); rawDetails.appendChild(el("summary",{text:"原始 YAML（本机全局）"}));
    var rawArea=el("textarea",{}); rawArea.value=data.roles_text||""; rawDetails.appendChild(rawArea);
    var saveRaw=el("button",{className:"btn",type:"button",text:"保存原始 YAML"});
    saveRaw.onclick=function(){ post("save-roles-raw",{text:rawArea.value, skip_probe:!!skipProbe.checked}).then(function(res){ if(res.body&&res.body.ok){ show("ok","已保存原始 YAML"); data=res.body.data||data; } else show("err",JSON.stringify((res.body&&res.body.errors)||res.body)); }); };
    rawDetails.appendChild(saveRaw); g.appendChild(rawDetails); app.appendChild(g);

    var pcard=el("div",{className:"cfg-card",id:"project"});
    pcard.appendChild(el("h3",{text:"当前项目配置"}));
    pcard.appendChild(el("p",{className:"muted",text:data.project_config_path||""}));
    if (!data.project_config_exists){
      pcard.appendChild(el("p",{className:"banner info",text:data.project_config_note||"项目没有 .dev/config.yaml"}));
      app.appendChild(pcard); return;
    }
    var fields={};
    function addProj(path, label, type){
      var v=projVal(path, type==="checkbox"?false:"");
      var ctrl=(type==="checkbox")?checkbox(path, !!v):input(path, v, type==="number"?"number":"text");
      fields[path]=ctrl; pcard.appendChild(field(label, ctrl));
    }
    pcard.appendChild(el("h3",{text:"routing / execution / sessions"}));
    addProj("routing.enabled","routing.enabled","checkbox");
    addProj("execution.default","execution.default");
    addProj("execution.review_depth","execution.review_depth");
    addProj("execution.silent","execution.silent","checkbox");
    addProj("sessions.split","sessions.split");
    addProj("sessions.model_tier","sessions.model_tier");
    addProj("sessions.relay","sessions.relay");
    addProj("sessions.rotate_transcript_kb","sessions.rotate_transcript_kb","number");
    pcard.appendChild(el("h3",{text:"guard"}));
    addProj("guard.mode","guard.mode");
    addProj("guard.rules.block-prompt-secrets","block-prompt-secrets","checkbox");
    addProj("guard.rules.block-dangerous-commands","block-dangerous-commands","checkbox");
    addProj("guard.rules.block-read-write-secrets","block-read-write-secrets","checkbox");
    addProj("guard.rules.block-edit-key-files","block-edit-key-files","checkbox");
    var keyFiles=el("textarea",{}); keyFiles.value=(projVal("guard.key_files",[])||[]).join("\n");
    pcard.appendChild(field("guard.key_files（每行一个）", keyFiles));
    pcard.appendChild(el("h3",{text:"quality_gates"}));
    addProj("quality_gates.commands.build","commands.build");
    addProj("quality_gates.commands.lint","commands.lint");
    addProj("quality_gates.commands.typecheck","commands.typecheck");
    addProj("quality_gates.commands.test","commands.test");
    addProj("quality_gates.coverage.enabled","coverage.enabled","checkbox");
    addProj("quality_gates.coverage.format","coverage.format");
    addProj("quality_gates.coverage.report","coverage.report");
    addProj("quality_gates.coverage.threshold","coverage.threshold");
    addProj("quality_gates.scope.enabled","scope.enabled","checkbox");
    addProj("quality_gates.hidden_tests.enabled","hidden_tests.enabled","checkbox");
    pcard.appendChild(el("h3",{text:"observability / knowledge / issue_tracker / packs"}));
    addProj("observability.events","observability.events");
    addProj("knowledge.review_every","knowledge.review_every","number");
    addProj("knowledge.confirm_shared","knowledge.confirm_shared","checkbox");
    addProj("issue_tracker.provider","issue_tracker.provider（勿填凭证）");
    addProj("issue_tracker.mcp_server_name","issue_tracker.mcp_server_name");
    addProj("issue_tracker.label_prefix","issue_tracker.label_prefix");
    addProj("issue_tracker.fallback","issue_tracker.fallback");
    var packs=el("textarea",{}); packs.value=(projVal("packs",[])||[]).join("\n");
    pcard.appendChild(field("packs（每行一个）", packs));
    pcard.appendChild(el("p",{className:"muted",text:"context / rules / layout 请在原始 YAML 中编辑。"}));
    var saveProj=el("button",{className:"btn",type:"button",text:"保存项目配置"});
    saveProj.onclick=function(){
      var updates={};
      Object.keys(fields).forEach(function(path){ var ctrl=fields[path]; updates[path]=(ctrl.type==="checkbox")?!!ctrl.checked:ctrl.value; });
      var kf=keyFiles.value.split("\n").map(function(s){return s.trim();}).filter(Boolean);
      var pk=packs.value.split("\n").map(function(s){return s.trim();}).filter(Boolean);
      post("save-project",{updates:updates, key_files:kf, packs:pk}).then(function(res){
        if(res.body&&res.body.ok){ show("ok","已保存项目配置"+(res.body.backup?"；备份："+res.body.backup:"")); data=res.body.data||data; }
        else show("err","保存失败："+JSON.stringify((res.body&&(res.body.errors||res.body.error))||res.body));
      });
    };
    pcard.appendChild(saveProj);
    var praw=el("details",{}); praw.appendChild(el("summary",{text:"原始 YAML（项目 config.yaml）"}));
    var prawArea=el("textarea",{}); prawArea.value=data.project_config_text||""; praw.appendChild(prawArea);
    var savePraw=el("button",{className:"btn",type:"button",text:"保存项目原始 YAML"});
    savePraw.onclick=function(){ post("save-project-raw",{text:prawArea.value}).then(function(res){ if(res.body&&res.body.ok){ show("ok","已保存项目原始 YAML"); data=res.body.data||data; } else show("err",JSON.stringify((res.body&&res.body.errors)||res.body)); }); };
    praw.appendChild(savePraw); pcard.appendChild(praw); app.appendChild(pcard);
  }
  render();
})();
