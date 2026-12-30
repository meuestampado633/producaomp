"use strict";
const root=document.querySelector("#app"), toast=document.querySelector("#toast"), modal=document.querySelector("#modal");
const STEPS=["Atendimento","Desenvolvimento","Impressão","Estampa","Corte","Costura","Separação","Entrega"], DONE="Concluído/Entregue";
const GRADES={male:["P","M","G","GG","XG","G1","G2","G3","G4"],baby:["P","M","G","GG","XG"],child:["02","04","06","08","10","12","14","16"],custom:["ÚNICO"]};
const GRADE_LABELS={male:"Masculino",baby:"Babylook",child:"Infantil",custom:"Personalizada"};
const sizeGrade=(i,s)=>s.grade||i.grade||"custom";
const groups=(i,onlyPositive=false)=>Object.keys(GRADE_LABELS).map(grade=>({grade,rows:i.sizes.map((s,k)=>({...s,k})).filter(s=>sizeGrade(i,s)===grade&&(!onlyPositive||s.quantity>0))})).filter(g=>g.rows.length);
const gradeLabel=i=>groups(i,true).map(g=>GRADE_LABELS[g.grade]).join(" · ")||"Personalizada";
const sizeRows=(grade)=>GRADES[grade].map(size=>({grade,size,quantity:0}));
function completeSizes(i){return groups(i).flatMap(g=>g.grade==="custom"?g.rows.map(({k,...s})=>s):GRADES[g.grade].map(size=>{const prev=g.rows.find(s=>s.size===size);return {grade:g.grade,size,quantity:prev?.quantity||0}}))}
const products=["Camiseta Dryfit","Camiseta Tradicional","Camiseta Oversized","Camiseta Polo","Camiseta Gola Padre","Regata","Uniforme Esportivo","Uniforme Empresarial","Shorts","Jaqueta","Bandeira","Wind Banner","Painel Têxtil"];
const esc=(v)=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const $=(s,el=document)=>el.querySelector(s), $$=(s,el=document)=>Array.from(el.querySelectorAll(s));
const money=c=>new Intl.NumberFormat("pt-BR",{style:"currency",currency:"BRL"}).format((c||0)/100);
const dateBR=d=>d?d.slice(0,10).split("-").reverse().join("/"):"—";
const timeBR=d=>d?new Date(d).toLocaleString("pt-BR",{timeZone:"America/Sao_Paulo",dateStyle:"short",timeStyle:"short"}):"—";
const localToday=()=>new Intl.DateTimeFormat("en-CA",{timeZone:"America/Sao_Paulo",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
const tag=d=>(d.kind==="quote"?"ORC-":"#")+String(d.number).padStart(4,"0");
const uid=()=> Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,"0")).join("");
let user=null, view="orders", currentId=null, lastData="", filters={}, page=1, form=null, busy=false, pollBusy=false, generation=0, navClosed=false;
function notify(msg,fail=false){toast.textContent=msg;toast.className="show"+(fail?" fail":"");clearTimeout(notify.timer);notify.timer=setTimeout(()=>toast.className="",4500)}
async function api(path,opts={}){
 const headers={...(opts.headers||{})};if(opts.body&&!(opts.body instanceof FormData)){headers["Content-Type"]="application/json";opts.body=JSON.stringify(opts.body)}
 if(user)headers["X-CSRF-Token"]=user.csrf;
 const res=await fetch("/api"+path,{...opts,headers,credentials:"same-origin"});
 if(!res.ok){let d={};try{d=await res.json()}catch{};if(res.status===401&&path!=="/login"){user=null;loginPage()}throw Error(Array.isArray(d.detail)?d.detail.map(x=>x.loc.slice(1).join(".")+": valor inválido").join("; "):d.detail||"Não foi possível completar a ação.")}
 return res.json()
}
function brand(){return '<div class="brand"><span class="mark">MP</span><span>MP PRODUÇÃO<small>Estamparia MP</small></span></div>'}
function loginPage(){
 generation++;view="login";root.innerHTML=`<main class="login-page"><form class="login-card" id="login">${brand()}<h1>Acesso à produção</h1><p class="muted">Entre com sua conta de colaborador.</p><label>E-mail<input type="email" name="email" required autocomplete="username"></label><label>Senha<input type="password" name="password" required autocomplete="current-password"></label><label class="inline-check"><input type="checkbox" id="showpass">Mostrar senha</label><div id="loginerror"></div><button class="primary" type="submit">Entrar</button></form></main>`;
 $("#showpass").onchange=e=>$("input[name=password]").type=e.target.checked?"text":"password";
 $("#login").onsubmit=async e=>{e.preventDefault();const btn=$("button[type=submit]",e.target);btn.disabled=true;btn.textContent="Entrando…";try{user=await api("/login",{method:"POST",body:Object.fromEntries(new FormData(e.target))});navigate("orders")}catch(err){$("#loginerror").innerHTML='<div class="error">'+esc(err.message)+'</div>';btn.disabled=false;btn.textContent="Entrar"}}
}
function navBtn(id,label){return `<button data-nav="${id}" class="${view===id?"active":""}">${label}</button>`}
function shell(){
 root.innerHTML=`<div class="shell"><aside class="sidebar"><div class="split">${brand()}<button class="mobile-menu" aria-label="Abrir menu">☰</button></div><nav class="nav"><div class="category">Operação</div>${navBtn("orders","Pedidos de Produção")}${navBtn("new-order","+ Novo Pedido")}${navBtn("quotes","Orçamentos")}${navBtn("new-quote","+ Novo Orçamento")}${navBtn("completed","Pedidos Concluídos")}<div class="category">Gestão inteligente</div>${navBtn("assistant","Assistente IA") + navBtn("market","Mercado Livre")}${user.role==="admin"?navBtn("dashboard","Painel de gestão")+navBtn("bids","Licitações")+navBtn("integrations","Integrações"):""}${user.role==="admin"?'<div class="category">Administração</div>'+navBtn("archived","Arquivados")+navBtn("users","Colaboradores")+navBtn("settings","Configurações"):""}<div class="category">Conta</div>${navBtn("password","Alterar senha")}${navBtn("logout","Sair")}</nav><footer><strong>${esc(user.name)}</strong>${user.role==="admin"?"Administrador":"Colaborador"}</footer></aside><main class="main" id="main"><div id="connection"></div><div id="content" class="loading">Carregando…</div></main></div>`;
 $(".mobile-menu").onclick=()=>$(".sidebar").classList.toggle("open");
 $$("[data-nav]").forEach(b=>b.onclick=()=>navigate(b.dataset.nav));
}
function setContent(html){const el=$("#content");if(el){el.className="";el.innerHTML=html}}
function navigate(v,id=null,keep=false){
 if(view==="bids"&&typeof bidDirty!=="undefined"&&bidDirty&&!confirm("Descartar alterações da licitação?"))return;
 if(view==="bids"&&typeof bidDirty!=="undefined")bidDirty=false;
 if(view==="form"&&form?.saving){notify("Aguarde o término do salvamento.");return}
 if(view==="form"&&form?.dirty&&!confirm("Descartar alterações não salvas?"))return;
 if(v==="logout"){api("/logout",{method:"POST"}).catch(()=>{}).finally(()=>{user=null;history.replaceState(null,"","/");loginPage()});return}
 generation++;view=v;currentId=id;lastData="";form=null;
 if(!keep){filters={};page=1}
 if(v!=="detail")history.replaceState(null,"","/");
 shell();
 if(v==="orders"||v==="completed"||v==="quotes"||v==="archived")loadList();
 else if(v==="detail")loadDetail();
 else if(v==="new-order"||v==="new-quote")startForm(v==="new-quote"?"quote":"order");
 else if(v==="users")loadUsers();
 else if(v==="settings")loadSettings();
 else if(v==="password")passwordPage();
 else if(["market","dashboard","bids","integrations","assistant"].includes(v))v7Page(v);
}
function progress(n){return `<span>${n}/8</span><div class="progress"><div style="width:${n/8*100}%"></div></div>`}
function badge(status){const n=STEPS.indexOf(status)+1||((status===DONE||status==="Pago")?9:status==="Entrada paga"?7:1);return `<span class="badge status-${n}">${esc(status)}</span>`}
function urgency(d){if(d.status===DONE)return '<span class="status-9 badge">Entregue</span>';const days=Math.round((Date.parse(d.delivery_date)-Date.parse(localToday()))/86400000);if(days<0)return `<small class="late">Atrasado há ${-days} dia(s)</small>`;if(days===0)return '<small class="late">Entrega hoje</small>';if(days===1)return '<small class="urgent">Entrega amanhã</small>';if(days===2)return '<small class="urgent">Faltam 2 dias</small>';return ""}
function opts(values,selected){return values.map(v=>{const [value,label]=Array.isArray(v)?v:[v,v];return `<option value="${esc(value)}" ${value===selected?"selected":""}>${esc(label)}</option>`}).join("")}
function filterQuery(){return new URLSearchParams({kind:view==="quotes"||view==="archived"&&filters.kind==="quote"?"quote":"order",mode:view==="completed"?"completed":view==="archived"?"archived":"active",search:filters.search||"",status:filters.status||"",due:filters.due||"",sort:filters.sort||"due",start:filters.start||"",end:filters.end||"",page})}
async function loadList(poll=false){
 const g=generation;try{const data=await api("/documents?"+filterQuery());if(g!==generation)return;const str=JSON.stringify(data);if(poll&&(str===lastData||$("#filterform")?.contains(document.activeElement)))return;lastData=str;
 drawList(data)}catch(e){if(g!==generation)return;if(poll){connection(false);return}setContent(`<div class="error">${esc(e.message)}</div>`)}
}
function drawList(d){
 const quotes=view==="quotes"||view==="archived"&&filters.kind==="quote", active=view==="orders"; const title={orders:"Pedidos de Produção",completed:"Pedidos Concluídos",quotes:"Orçamentos",archived:"Registros Arquivados"}[view];
 const statuses=quotes?["Aguardando entrada","Entrada paga","Pago"]:STEPS.concat(DONE);
 setContent(`<header class="top"><div><h1>${title}</h1><p>${quotes?"Orçamentos comerciais e pagamentos confirmados":"Acompanhe os prazos e etapas da produção."}</p></div><div class="actions">${user.role==="admin"?'<button id="export">Exportar CSV</button>':""}${view!=="archived"&&view!=="completed"?`<button class="primary" id="new">+ Novo ${quotes?"Orçamento":"Pedido"}</button>`:""}</div></header>
 ${active?`<div class="metrics">${[["active","Ativos","",""],["in_production","Em produção","progress",""],["urgent","Urgentes","urgent","urgent"],["late","Atrasados","late","late"],["completed","Concluídos","completed",""]].map(([k,l,f,cl])=>`<button class="metric ${cl}" data-metric="${f}"><strong>${d.stats[k]}</strong><span>${l}</span></button>`).join("")}</div>`:""}
 <form id="filterform" class="panel filters">${view==="archived"?`<label>Tipo<select name="kind">${opts([["order","Pedidos"],["quote","Orçamentos"]],filters.kind||"order")}</select></label>`:""}<label class="search">Buscar<input name="search" value="${esc(filters.search||"")}" placeholder="Número, cliente ou produto"></label><label>Status<select name="status">${opts([["","Todos"],...statuses],filters.status||"")}</select></label>${!quotes&&view!=="completed"?`<label>Prazo<select name="due">${opts([["","Todos"],["late","Atrasados"],["today","Entrega hoje"],["urgent","Urgentes"],["week","Próximos 7 dias"],["progress","Em produção"]],filters.due||"")}</select></label>`:""}<label>De<input name="start" type="date" value="${esc(filters.start||"")}"></label><label>Até<input name="end" type="date" value="${esc(filters.end||"")}"></label><label>Ordenar<select name="sort">${opts([["due","Prazo mais próximo"],["recent","Mais recentes"],["old","Mais antigos"],["number","Número"],["customer","Cliente"]],filters.sort||"due")}</select></label><button type="submit" class="primary">Filtrar</button><button type="button" id="clear">Limpar</button></form>
 <div class="list"><div class="listrow header"><span>${quotes?"Orçamento":"Pedido"}</span><span>Cliente</span><span>Produto / modelo</span><span>Peças</span><span>Prazo</span><span>Status</span><span>${quotes?"Valor":"Progresso"}</span><span></span></div>
 ${d.rows.length?d.rows.map(r=>`<button class="listrow" data-id="${r.id}"><strong class="rnum">${tag(r)}</strong><span class="rclient">${esc(r.customer_name)}</span><span class="rproduct">${esc(r.product)}</span><span class="rqty">${r.total_quantity}<small> pç.</small></span><span class="rdue">${dateBR(r.delivery_date)}<br>${view==="completed"?'<small>Concluído em '+dateBR(r.completed_at)+'</small>':quotes?"":urgency(r)}</span><span class="rstatus">${badge(r.status)}${r.finance?'<small class="row-payment">'+esc(r.finance.status)+' · '+money(r.finance.remaining_cents)+' a receber</small>':""}</span><span class="rprogress">${quotes?money(r.total_cents):progress(r.progress)}</span><span class="rarrow">›</span></button>`).join(""):'<div class="empty">Nenhum registro encontrado.</div>'}</div>
 <div class="pagination"><span class="muted">${d.total} registro(s) • Página ${page} de ${Math.max(1,Math.ceil(d.total/30))}</span><div class="actions"><button id="prev" ${page<=1?"disabled":""}>Anterior</button><button id="next" ${page*30>=d.total?"disabled":""}>Próxima</button></div></div>`);
 $("#filterform").onsubmit=e=>{e.preventDefault();filters=Object.fromEntries(new FormData(e.target));page=1;loadList()};
 $("#clear").onclick=()=>{filters={};page=1;loadList()};
 $("#new")?.addEventListener("click",()=>navigate(quotes?"new-quote":"new-order"));
 $("#export")?.addEventListener("click",()=>location.href="/api/export?"+filterQuery());
 $$("[data-metric]").forEach(b=>b.onclick=()=>{if(b.dataset.metric==="completed")navigate("completed");else{filters={due:b.dataset.metric};page=1;loadList()}});
 $$("[data-id]").forEach(b=>b.onclick=()=>{const listView=view;const f={...filters};const p=page;navigate("detail",Number(b.dataset.id));backState={view:listView,filters:f,page:p}});
 $("#prev").onclick=()=>{page--;loadList()};$("#next").onclick=()=>{page++;loadList()};
}
let backState=null;
function back(){const b=backState;backState=null;if(b){filters=b.filters;page=b.page;navigate(b.view,null,true)}else navigate("orders")}
async function loadDetail(poll=false){
 const g=generation;try{const d=await api("/documents/"+currentId);if(g!==generation)return;const str=JSON.stringify(d);if(poll&&(str===lastData||document.activeElement?.matches(".sep-input")||busy))return;lastData=str;drawDetail(d)}catch(e){if(g!==generation)return;if(!poll)setContent('<div class="error">'+esc(e.message)+'</div>')}
}
function drawDetail(d){
 const q=d.kind==="quote", archived=!!d.archived, editable=!archived&&!(q&&["Pago","Entrada paga"].includes(d.status));
 if(!q&&location.pathname!=="/pedidos/"+d.number)history.replaceState(null,"","/pedidos/"+d.number);else if(q&&location.pathname!=="/")history.replaceState(null,"","/");
 const thumbs=i=>i.images.length?`<div class="imgs">${i.images.map((im,j)=>`<div class="thumb"><a href="/api/images/${im.id}" target="_blank" rel="noopener"><img loading="lazy" src="/api/images/${im.id}?thumb=true" alt="${esc(im.label||"Arte do produto")}"></a><small>${esc(im.label||(j===0?"Principal":"Complementar"))}</small></div>`).join("")}</div>`:'<p class="muted">Nenhuma imagem cadastrada para este item.</p>';
 const items=d.items.map((i,j)=>`<section class="item"><div class="item-title"><div><h3>${j+1}. ${esc(i.model)}</h3><small>${esc(gradeLabel(i))}</small></div><strong>${i.sizes.reduce((s,x)=>s+x.quantity,0)} peças</strong></div>
 <div class="item-layout"><div class="item-visual">${thumbs(i)}</div><div class="item-grade"><h4>Tamanhos e quantidades</h4><table class="size-table"><thead><tr><th>Tam.</th><th>Qtd.</th>${q?"":"<th>Sep.</th><th>Falta</th>"}</tr></thead><tbody>${groups(i,true).map(g=>`<tr class="grade-band"><th colspan="${q?2:4}">${GRADE_LABELS[g.grade]} <span>${g.rows.reduce((a,s)=>a+s.quantity,0)} peças</span></th></tr>${g.rows.map(s=>`<tr><td><strong>${esc(s.size)}</strong></td><td>${s.quantity}</td>${q?"":`<td>${editable?`<input class="sep-input" type="number" min="0" max="${s.quantity}" step="1" value="${s.separated}" data-size="${s.id}" aria-label="Separadas ${esc(i.model)} ${GRADE_LABELS[g.grade]} ${esc(s.size)}">`:s.separated}</td><td>${s.quantity-s.separated}</td>`}</tr>`).join("")}`).join("")}<tr class="total-row"><td>Total</td><td>${i.sizes.reduce((a,s)=>a+s.quantity,0)}</td>${q?"":`<td>${i.sizes.reduce((a,s)=>a+s.separated,0)}</td><td>${i.sizes.reduce((a,s)=>a+s.quantity-s.separated,0)}</td>`}</tr></tbody></table>
 ${!q&&editable?`<button class="small no-print" data-sep-all="${i.id}">Conferir item completo</button>`:""}</div></div>
 <div class="item-specs grid">${[["Tecido",i.fabric],["Cor",i.color],["Impressão",i.printing],["Acabamento",i.finishing]].filter(([k,v])=>v).map(([k,v])=>`<div><small>${k}</small><div class="preserve">${esc(v)}</div></div>`).join("")}${i.notes?`<div class="wide"><small>Observações técnicas</small><div class="preserve">${esc(i.notes)}</div></div>`:""}</div>
 ${q?`<div class="split item-cost"><span>Unitário: ${money(i.unit_cents)}</span><strong>Subtotal: ${money(i.unit_cents*i.sizes.reduce((a,s)=>a+s.quantity,0))}</strong></div>`:""}</section>`).join("");
 const pay=d.payment;
 const payHtml=d.order_payment&&user.role==="admin"?v8PaymentPanel(d):pay?`<section class="payment-panel ${!q?"no-print":""}"><div class="split"><h2>Pagamento ${!q?"do orçamento ORC-"+String(pay.quote_number).padStart(4,"0"):""}</h2>${badge(pay.status)}</div><div class="payment-grid">${pay.parcels.map(p=>`<div class="installment"><div class="split"><strong>${p.label}</strong><span class="badge status-${p.paid?9:1}">${p.paid?"Pago":"Pendente"}</span></div><div class="installment-value">${money(p.amount_cents)}</div><small>${p.paid&&p.paid_at?timeBR(p.paid_at)+(p.method?" · "+esc(p.method):""):p.stage==="entry"?"Antes da produção":"Na entrega"}</small>${!p.paid&&!archived&&!pay.archived&&user.role==="admin"&&(p.stage==="entry"||pay.parcels[0].paid)?`<button class="primary small no-print" data-pay="${p.stage}">${p.stage==="entry"?"Dar baixa na entrada e gerar pedido":"Dar baixa na entrega"}</button>`:""}</div>`).join("")}</div><div class="payment-totals"><span>Total <strong>${money(pay.total_cents)}</strong></span><span>Recebido <strong>${money(pay.received_cents)}</strong></span><span>Saldo <strong>${money(pay.remaining_cents)}</strong></span></div>${pay.legacy?'<small>Quitado integralmente antes desta atualização.</small>':""}${q&&d.converted_order?`<div class="linked-order">Pedido gerado: <strong>#${String(d.converted_order.number).padStart(4,"0")}</strong> <button class="small no-print" id="openconverted">Abrir pedido</button></div>`:""}</section>`:"";
 const sheets=d.spreadsheets||[];
 const sheetHtml=`<section class="panel attachments no-print"><div class="split"><div><h2>Planilhas anexadas</h2><small>Arquivos auxiliares de conferência e detalhes do pedido.</small></div>${archived?"":'<button class="primary" id="attach-excel">+ Anexar planilha Excel</button><input type="file" id="excel-file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hidden>'}</div>${sheets.length?sheets.map(f=>`<div class="attachment-row"><div class="excel-icon">X</div><div class="attachment-name"><strong>${esc(f.original_name)}</strong><small>${(f.byte_size/1024).toFixed(1)} KB · ${esc(f.user_name)} · ${timeBR(f.attached_at)}</small></div><div class="actions"><button class="small primary" data-view-excel="${f.id}">Visualizar</button><a class="link-button small" href="/api/documents/${d.id}/spreadsheets/${f.id}/download">Baixar Excel</a>${user.role==="admin"&&!archived?`<button class="small danger" data-unlink-excel="${f.id}">Remover</button>`:""}</div></div>`).join(""):'<div class="attachment-empty">Nenhuma planilha anexada.</div>'}</section>`;
 setContent(`<div class="no-print"><button id="back" class="small">← Voltar</button></div><header class="top" style="margin-top:14px"><div><p class="print-only">Estamparia MP — Ordem de Produção • ${dateBR(localToday())}</p><h1>${q?"Orçamento":"Pedido"} ${tag(d)}</h1><p>${esc(d.customer_name)}${d.customer_company?" · "+esc(d.customer_company):""}</p></div><div class="actions no-print">${editable?'<button id="edit" class="primary">Editar</button>':""}<button id="duplicate">Duplicar</button>${q?'<button id="pdf">Baixar PDF</button><button id="whatsapp">WhatsApp</button>':'<button id="print">Imprimir OP</button>'}${user.role==="admin"?`<button id="archive" class="danger">${archived?"Restaurar":"Arquivar"}</button>`:""}</div></header>
 <section class="panel"><div class="summary"><div><small>Status</small>${badge(d.status)}</div><div><small>Total de peças</small><strong>${d.total_quantity}</strong></div><div><small>Entrega</small><strong>${dateBR(d.delivery_date)}</strong>${q?"":urgency(d)}</div>${q?`<div><small>Total comercial</small><strong>${money(d.total_cents)}</strong></div><div><small>Validade</small><strong>${dateBR(d.valid_until)}</strong></div>`:`<div><small>Separação</small><strong>${d.separated}/${d.total_quantity}</strong></div><div><small>Produção</small>${progress(d.progress)}</div>`}</div><div class="muted">${esc(d.customer_phone||"Telefone não informado")} · Cadastrado ${timeBR(d.created_at)}</div>${d.notes?`<p class="preserve">${esc(d.notes)}</p>`:""}
 ${archived?'<div class="notice">Registro arquivado — apenas consulta.</div>':""}${payHtml}</section>
 ${!q&&!archived&&user.role==="admin"?'<div class="panel no-print"><div class="split"><div><h2>Nota fiscal de produto</h2><small>Opcional · emissão manual após conferência no Olist.</small></div><button id="v7-fiscal">Nota fiscal / NF-e</button></div></div>':""}
 ${sheetHtml}<div class="detail-grid ${q?"quote-detail":"order-detail"}"><div><section class="panel"><div class="split"><h2>Itens e especificações</h2><small>${d.items.length} item(ns)</small></div>${items}${q?`<div class="quote-total">Desconto: ${money(d.discount_cents)}<br>Total: ${money(d.total_cents)}</div>`:""}</section></div>
 ${q?"":`<aside class="panel checklist"><h2>Checklist de produção</h2>${d.steps.map(s=>`<label class="step ${s.completed?"done":s.name===d.status?"current":""}"><input type="checkbox" data-step="${s.number}" ${s.completed?"checked":""} ${!editable?"disabled":""}><span><strong>${s.number}. ${esc(s.name)}</strong><small>${s.completed?"Concluído por "+esc(s.user_name)+" em "+timeBR(s.completed_at):s.name===d.status?"Etapa atual":"Pendente"}</small></span></label>`).join("")}</aside>`}</div>`);
 if(d.order_payment&&user.role==="admin")v8BindPayment(d);
 $("#v7-fiscal")?.addEventListener("click",()=>v7Fiscal(d));
 $("#back").onclick=back;$("#edit")?.addEventListener("click",()=>startForm(d.kind,d));$("#print")?.addEventListener("click",()=>window.print());$("#pdf")?.addEventListener("click",()=>location.href="/api/quotes/"+d.id+"/pdf");
 $("#whatsapp")?.addEventListener("click",()=>{const text="Olá, "+d.customer_name+"! Segue orçamento "+tag(d)+" da Estamparia MP: "+d.total_quantity+" peças, total "+money(d.total_cents)+", entrega prevista "+dateBR(d.delivery_date)+". Posso enviar o PDF com os detalhes.";let phone=d.customer_phone.replace(/\D/g,"");if(phone.length===10||phone.length===11)phone="55"+phone;window.open("https://wa.me/"+phone+"?text="+encodeURIComponent(text),"_blank","noopener")});
 $("#archive")?.addEventListener("click",async()=>{if(!confirm((archived?"Restaurar":"Arquivar")+" este registro?"))return;await action(async()=>{await api("/documents/"+d.id+"/archive",{method:"PUT",body:{completed:!archived}});notify("Registro atualizado.");back()})});
 $("#attach-excel")?.addEventListener("click",()=>$("#excel-file")?.click());
 $("#excel-file")?.addEventListener("change",async e=>{const file=e.target.files[0];if(!file)return;if(!file.name.toLowerCase().endsWith(".xlsx")){notify("Selecione um arquivo Excel .xlsx.",true);e.target.value="";return}if(file.size>20*1024*1024){notify("Arquivo maior que 20 MB.",true);e.target.value="";return}
  const btn=$("#attach-excel");btn.disabled=true;btn.textContent="Anexando…";await action(async()=>{const fd=new FormData();fd.append("file",file);const result=await api("/documents/"+d.id+"/spreadsheets",{method:"POST",body:fd});lastData=JSON.stringify(result);drawDetail(result);notify("Planilha anexada.")},()=>{btn.disabled=false;btn.textContent="+ Anexar planilha Excel";e.target.value=""})});
 $$("[data-view-excel]").forEach(b=>b.onclick=()=>openSpreadsheet(d,sheets.find(f=>f.id===b.dataset.viewExcel)));
 $$("[data-unlink-excel]").forEach(b=>b.onclick=async()=>{if(!confirm("Remover o vínculo desta planilha com este registro? Outros pedidos não serão alterados."))return;await action(async()=>{const result=await api("/documents/"+d.id+"/spreadsheets/"+b.dataset.unlinkExcel,{method:"DELETE"});lastData=JSON.stringify(result);drawDetail(result);notify("Planilha desvinculada.")})});
 $("#duplicate").onclick=()=>duplicateDialog(d);$$("[data-pay]").forEach(b=>b.onclick=()=>paymentDialog(d,b.dataset.pay));$("#openconverted")?.addEventListener("click",()=>navigate("detail",d.converted_order.id));
 $$("[data-step]").forEach(el=>el.onchange=async()=>{const checked=el.checked;if(!checked&&!confirm("Deseja reabrir a etapa "+STEPS[Number(el.dataset.step)-1]+"?")){el.checked=true;return}
 if(checked&&Number(el.dataset.step)===7&&d.separated<d.total_quantity&&!confirm("Ainda há peças não registradas como separadas. Confirmar a etapa mesmo assim?")){el.checked=false;return}
 el.disabled=true;await action(async()=>{const result=await api("/documents/"+d.id+"/steps/"+el.dataset.step,{method:"PUT",body:{completed:checked}});lastData=JSON.stringify(result);drawDetail(result);notify("Etapa atualizada. Status: "+result.status)},()=>{el.checked=!checked;el.disabled=false})});
 $$(".sep-input").forEach(el=>el.onchange=async()=>{if(!el.checkValidity()){notify("Quantidade inválida.",true);return}const val=Number(el.value);await action(async()=>{const result=await api("/documents/"+d.id+"/sizes/"+el.dataset.size+"/separate",{method:"PUT",body:{separated:val}});drawDetail(result);notify("Separação registrada.")},()=>loadDetail())});
 $$("[data-sep-all]").forEach(b=>b.onclick=async()=>{if(!confirm("Confirmar todas as quantidades deste item?"))return;await action(async()=>{const item=d.items.find(i=>i.id===Number(b.dataset.sepAll));for(const s of item.sizes){if(s.separated!==s.quantity)await api("/documents/"+d.id+"/sizes/"+s.id+"/separate",{method:"PUT",body:{separated:s.quantity}})}await loadDetail();notify("Item conferido.")})});
}
function openSpreadsheet(d,file){
 if(!file)return;
 modal.classList.add("excel-modal");modal.innerHTML=`<div class="split"><div><h2>${esc(file.original_name)}</h2><small>Visualização somente leitura · ${tag(d)}</small></div><button type="button" id="closeexcel">Fechar</button></div><div id="excel-preview"><p class="loading">Carregando planilha…</p></div><div class="actions"><a class="link-button" href="/api/documents/${d.id}/spreadsheets/${file.id}/download">Baixar arquivo original</a></div>`;
 modal.showModal();$("#closeexcel").onclick=()=>modal.close();
 let request=0;
 async function show(sheet=0,page=1,colpage=1){
  const prev=$("#excel-preview"),token=++request;prev.innerHTML='<p class="loading">Carregando planilha…</p>';
  try{const data=await api("/documents/"+d.id+"/spreadsheets/"+file.id+"/preview?"+new URLSearchParams({sheet,page,colpage}));if(token!==request||!modal.open||!prev.isConnected)return;
    const count=data.rows.length,cols=data.headers.length;
    prev.innerHTML=`<div class="excel-toolbar"><label>Aba da planilha<select id="excel-sheet">${opts(data.sheets.map((name,i)=>[String(i),name]),String(data.sheet))}</select></label><small>Linhas ${count?data.row_start+"–"+(data.row_start+count-1):"0"}${data.total_rows?" de "+data.total_rows:""} · Colunas ${cols?data.headers[0]+"–"+data.headers[cols-1]:"—"}</small></div><div class="excel-table-wrap" tabindex="0" aria-label="Tabela da planilha"><table class="excel-table"><thead><tr><th>#</th>${data.headers.map(h=>`<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${data.rows.map((row,i)=>`<tr><th>${data.row_start+i}</th>${row.map(v=>`<td>${esc(v)}</td>`).join("")}</tr>`).join("")}</tbody></table>${count?"":'<p class="muted">Nenhum dado nesta faixa.</p>'}</div><div class="excel-pagination"><div class="actions"><button class="small" id="prev-rows" ${page>1?"":"disabled"}>← Linhas</button><button class="small" id="next-rows" ${data.more_rows?"":"disabled"}>Linhas →</button></div><div class="actions"><button class="small" id="prev-cols" ${colpage>1?"":"disabled"}>← Colunas</button><button class="small" id="next-cols" ${data.more_cols?"":"disabled"}>Colunas →</button></div></div><p class="muted">A prévia apresenta os valores salvos no Excel, sem executar fórmulas. Para formatação completa ou células fora da prévia, baixe o arquivo original.</p>`;
    $("#excel-sheet").onchange=e=>show(Number(e.target.value),1,1);
    $("#prev-rows").onclick=()=>show(sheet,page-1,colpage);$("#next-rows").onclick=()=>show(sheet,page+1,colpage);
    $("#prev-cols").onclick=()=>show(sheet,page,colpage-1);$("#next-cols").onclick=()=>show(sheet,page,colpage+1);
  }catch(e){if(token===request&&prev.isConnected)prev.innerHTML='<div class="error">'+esc(e.message)+'</div>'}
 }
 show();
}
modal.addEventListener("close",()=>{modal.classList.remove("excel-modal","v7-modal","mp-chat-modal")});
async function action(fn,onerror){if(busy)return;busy=true;try{await fn()}catch(e){notify(e.message,true);onerror?.()}finally{busy=false}}
function showModal(title,body,submit,handler){modal.innerHTML=`<form id="modalform"><div class="split"><h2>${esc(title)}</h2><button type="button" id="closemodal">✕</button></div>${body}<div class="actions" style="margin-top:15px"><button class="primary" type="submit">${esc(submit)}</button><button type="button" id="cancelmodal">Cancelar</button></div></form>`;modal.showModal();$("#closemodal").onclick=$("#cancelmodal").onclick=()=>modal.close();$("#modalform").onsubmit=e=>{e.preventDefault();const b=$("button[type=submit]",e.target);b.disabled=true;action(async()=>{await handler(Object.fromEntries(new FormData(e.target)));modal.close()},()=>b.disabled=false)}}
function duplicateDialog(d){showModal("Duplicar "+tag(d),'<label>Novo prazo de entrega<input type="date" name="delivery_date" required value="'+esc(localToday())+'"></label>',"Duplicar",async data=>{const r=await api("/documents/"+d.id+"/duplicate",{method:"POST",body:{...data,request_id:uid()}});navigate("detail",r.id);notify("Registro duplicado.")})}
function paymentDialog(d,stage){
 const pay=d.payment, parcel=pay.parcels.find(p=>p.stage===stage);
 if(stage==="entry"&&d.valid_until&&d.valid_until<localToday()&&!confirm("A validade do orçamento expirou. Confirmar mesmo assim?"))return;
 showModal("Confirmar "+parcel.label,`<p>Confirme somente se o valor de <strong>${money(parcel.amount_cents)}</strong> já foi recebido. ${stage==="entry"?"A confirmação da entrada criará o pedido de produção.":"A confirmação quitará o saldo do orçamento."}</p><label>Valor recebido (R$)<input name="amount" required type="number" step=".01" min=".01" value="${(parcel.amount_cents/100).toFixed(2)}"></label><label>Data do recebimento<input name="received_date" type="date" required max="${localToday()}" value="${localToday()}"></label><label>Forma de pagamento<select name="method">${opts(["PIX","Transferência","Cartão","Dinheiro","Boleto","Outro"],"PIX")}</select></label><label>Referência / comprovante (opcional)<input name="reference" maxlength="200"></label>`,"Confirmar baixa",async data=>{const r=await api("/quotes/"+pay.quote_id+"/pay",{method:"POST",body:{stage,amount_cents:Math.round(Number(data.amount)*100),method:data.method,reference:data.reference,received_date:data.received_date}});navigate("detail",d.kind==="quote"&&stage==="delivery"?d.id:r.id);notify(stage==="entry"?"Entrada confirmada. Pedido gerado: "+tag(r):"Saldo quitado com sucesso.")})
}
function blankItem(){return {model:"",grade:"male",fabric:"",color:"",printing:"",finishing:"",notes:"",unit_cents:0,sizes:sizeRows("male"),images:[]}}
function startForm(kind,d=null){
 generation++;view="form";currentId=d?.id||null;lastData="";
 form={kind,customer_name:d?.customer_name||"",customer_company:d?.customer_company||"",customer_phone:d?.customer_phone||"",delivery_date:d?.delivery_date||localToday(),valid_until:d?.valid_until||"",notes:d?.notes||"",discount_cents:d?.discount_cents||0,items:d?d.items.map(i=>({id:i.id,model:i.model,grade:i.grade||"custom",fabric:i.fabric,color:i.color,printing:i.printing,finishing:i.finishing,notes:i.notes,unit_cents:i.unit_cents,sizes:i.sizes.map(s=>({grade:sizeGrade(i,s),size:s.size,quantity:s.quantity})),images:i.images.map(im=>({id:im.id,label:im.label,original_name:im.original_name}))})): [blankItem()],version:d?.version,request_id:uid(),dirty:false,saving:false,existing_sheets:d?.spreadsheets||[],pending_sheets:[],document_number:d?.number,linked_quote:!!d?.quote_id,payment_terms:d?.order_payment?.terms||"",payment_due:d?.order_payment?.due_date||""};
 form.items.forEach(i=>{i.sizes=completeSizes(i)});
 drawForm();
}
const field=(label,name,value,type="text",req=false,extra="")=>`<label>${label}<input name="${name}" type="${type}" value="${esc(value)}" ${req?"required":""} ${extra}></label>`;
function formSpreadsheetPanel(){
 const existing=form.existing_sheets.map(f=>`<div class="attachment-row"><div class="excel-icon">X</div><div class="attachment-name"><strong>${esc(f.original_name)}</strong><small>${(f.byte_size/1024).toFixed(1)} KB · Já anexada</small></div><div class="actions"><button type="button" class="small primary" data-form-view-excel="${f.id}">Visualizar</button><a class="link-button small" href="/api/documents/${currentId}/spreadsheets/${f.id}/download">Baixar Excel</a></div></div>`).join("");
 const pending=form.pending_sheets.map((f,i)=>`<div class="attachment-row"><div class="excel-icon">X</div><div class="attachment-name"><strong>${esc(f.file.name)}</strong><small>${(f.file.size/1024).toFixed(1)} KB · Será anexada ao salvar</small></div><button type="button" class="small danger" data-remove-pending-sheet="${i}">Remover</button></div>`).join("");
 return `<section class="panel attachments no-print"><div class="split"><div><h2>Planilhas Excel</h2><small>Selecione os arquivos .xlsx com os detalhes do pedido (até 20 MB cada).</small></div><button type="button" class="primary" id="form-attach-excel">+ Anexar planilha Excel</button><input hidden type="file" id="form-excel-files" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" multiple></div>${existing+pending||'<div class="attachment-empty">Nenhuma planilha selecionada.</div>'}<small>Selecione antes de salvar. As novas planilhas ficarão disponíveis para visualização após o salvamento.</small></section>`
}
function drawForm(){
 const q=form.kind==="quote";
 const showTerms=!q&&user.role==="admin"&&!form.linked_quote;
 setContent(`<header class="top"><div><h1>${currentId?"Editar": "Novo"} ${q?"orçamento":"pedido"}</h1><p>Adicione os produtos, quantidades e artes de cada item.</p></div></header>
 <div id="ai-panel" class="no-print"></div><form id="docform"><section class="panel"><h2>Dados do cliente</h2><div class="grid">${field("Nome do cliente *","customer_name",form.customer_name,"text",true,'maxlength="200"')}${field("Empresa","customer_company",form.customer_company,"text",false,'maxlength="200"')}${field("Telefone / WhatsApp","customer_phone",form.customer_phone,"tel",false,'maxlength="60"')}${field("Prazo de entrega *","delivery_date",form.delivery_date,"date",true)}${q?field("Validade do orçamento","valid_until",form.valid_until,"date"):""}<label class="wide">Observações gerais<textarea name="notes" maxlength="5000">${esc(form.notes)}</textarea></label></div></section>
 ${showTerms?`<section class="panel"><h2>Condições de pagamento</h2><div class="grid">${field("Condição negociada","payment_terms",form.payment_terms,"text",false,'maxlength="300" placeholder="Ex.: 50% de entrada e 50% na entrega"')}${field("Vencimento do saldo","payment_due",form.payment_due,"date")}</div><small>Depois de salvar, registre cada valor efetivamente recebido no pedido.</small></section>`:""}
 ${formSpreadsheetPanel()}
 <section class="panel"><div class="split"><h2>Itens do ${q?"orçamento":"pedido"}</h2><button type="button" id="additem">+ Adicionar item</button></div><datalist id="products">${products.map(p=>`<option value="${p}">`).join("")}</datalist><datalist id="printtypes">${["Sublimação Total","Sublimação Localizada","DTF","Outros"].map(p=>`<option value="${p}">`).join("")}</datalist>
 ${form.items.map((i,j)=>`<section class="item" data-item="${j}"><div class="item-title"><h3>Item ${j+1} <small class="item-qty"></small></h3><button type="button" class="small danger" data-removeitem="${j}" ${form.items.length===1?"disabled":""}>Remover item</button></div><div class="grid">
 ${field("Produto / modelo *","model",i.model,"text",true,'list="products" maxlength="150"')}${field("Tecido","fabric",i.fabric,"text",false,'maxlength="150"')}${field("Cor","color",i.color,"text",false,'maxlength="100"')}${field("Tipo de impressão","printing",i.printing,"text",false,'list="printtypes" maxlength="150"')}${field("Acabamento","finishing",i.finishing,"text",false,'maxlength="1000"')}${field(q?"Preço unitário (R$) *":"Preço unitário (R$) — opcional","unit",(i.unit_cents/100).toFixed(2),"number",q,q?'min=".01" step=".01" max="1000000"':'min="0" step=".01" max="1000000"')}<label class="wide">Observações técnicas<textarea name="itemnotes" maxlength="4000">${esc(i.notes)}</textarea></label></div>
 <div class="form-item-layout"><div> <h3>Artes / mockups</h3><p class="muted">A primeira imagem é a principal. Adicione frente, costas, mangas ou referências.</p><div class="imgs">${i.images.map((im,k)=>`<div class="thumb" data-image-index="${k}"><a href="/api/images/${im.id}" target="_blank" rel="noopener"><img src="/api/images/${im.id}?thumb=true" alt="Arte ${k+1}"></a><input name="imagelabel" maxlength="80" value="${esc(im.label||"")}" placeholder="Frente, costas..." aria-label="Descrição da imagem">${k?'<button class="small" type="button" data-mainimage="'+k+'">Tornar principal</button>':"<small>Imagem principal</small>"}<button class="small danger" type="button" data-removeimage="${k}">Remover</button></div>`).join("")}</div>
 <div class="upload"><label>Selecionar imagens (JPG, PNG, WEBP; até 20 MB)<input type="file" class="files" accept="image/jpeg,image/png,image/webp" multiple></label><small>Ou arraste os arquivos até aqui.</small></div></div><div> <h3>Grades de tamanhos</h3><div class="grade-picker"><span class="muted">Adicione as grades do mesmo produto.</span><div class="actions">${Object.entries(GRADE_LABELS).map(([grade,label])=>`<button type="button" class="small ${groups(i).some(g=>g.grade===grade)?"grade-added":""}" data-addgrade="${grade}" ${groups(i).some(g=>g.grade===grade)?"disabled":""}>${groups(i).some(g=>g.grade===grade)?"✓ ":"+ "}${label}</button>`).join("")}</div></div>
 ${groups(i).map(g=>`<section class="grade-editor"><div class="split grade-section-head"><strong>${GRADE_LABELS[g.grade]}</strong><span class="grade-subtotal" data-grade-subtotal="${g.grade}"></span><button type="button" class="small danger" data-removegrade="${g.grade}" ${groups(i).length===1?"disabled":""}>Remover grade</button></div><div class="size-row"><small>Tamanho</small><small>Quantidade</small><span></span></div>${g.rows.map(s=>`<div class="size-row" data-size-index="${s.k}"><input name="size" required maxlength="30" value="${esc(s.size)}" ${g.grade!=="custom"?"readonly":""} aria-label="${GRADE_LABELS[g.grade]} tamanho"><input name="quantity" required type="number" min="0" max="1000000" step="1" value="${s.quantity}" aria-label="${GRADE_LABELS[g.grade]} ${esc(s.size)} quantidade">${g.grade==="custom"?`<button type="button" class="danger" data-removesize="${s.k}" aria-label="Remover tamanho">×</button>`:"<span></span>"}</div>`).join("")}${g.grade==="custom"?'<button type="button" class="small" data-addsize>+ Tamanho personalizado</button>':""}</section>`).join("")}

</div></div><div class="quote-total item-price"></div></section>`).join("")}</section>
 <section class="panel"><div class="split"><div><h2>Resumo</h2><strong id="totalqty"></strong></div><label>Desconto (R$)<input name="discount" type="number" min="0" step=".01" value="${(form.discount_cents/100).toFixed(2)}"></label><div><div id="totalprice" class="quote-total"></div>${q?'<div id="installment-preview"></div>':""}</div></div></section>
 <div class="actions"><button type="submit" class="primary" id="save">Salvar ${q?"Orçamento":"Pedido"}</button><button type="button" id="cancel">Cancelar</button><span id="save-error" role="alert"></span></div></form>`);
 if(!currentId) v7AI();
 const el=$("#docform");el.addEventListener("input",()=>{capture();form.dirty=true;calcTotals()});
 $("#form-attach-excel").onclick=()=>$("#form-excel-files").click();
 $("#form-excel-files").onchange=e=>{
  capture();const errors=[];
  for(const file of Array.from(e.target.files)){
   if(!file.name.toLowerCase().endsWith(".xlsx")){errors.push(file.name+": selecione .xlsx");continue}
   if(!file.size||file.size>20*1024*1024){errors.push(file.name+": arquivo vazio ou acima de 20 MB");continue}
   if(form.existing_sheets.length+form.pending_sheets.length>=30){errors.push("Máximo de 30 planilhas por registro.");break}
   if(form.pending_sheets.some(f=>f.file.name===file.name&&f.file.size===file.size&&f.file.lastModified===file.lastModified))continue;
   form.pending_sheets.push({file,staged_id:null});form.dirty=true;
  }
  drawForm();if(errors.length)notify(errors.join(" · "),true);
 };
 $$("[data-remove-pending-sheet]").forEach(b=>b.onclick=()=>{capture();form.pending_sheets.splice(Number(b.dataset.removePendingSheet),1);form.dirty=true;drawForm()});
 $$("[data-form-view-excel]").forEach(b=>b.onclick=()=>openSpreadsheet({id:currentId,kind:form.kind,number:form.document_number},form.existing_sheets.find(f=>f.id===b.dataset.formViewExcel)));
 $("#additem").onclick=()=>{capture();form.items.push(blankItem());form.dirty=true;drawForm()};
 $$("[data-item]").forEach(section=>{
 const j=Number(section.dataset.item),i=form.items[j];
 $("[data-removeitem]",section).onclick=()=>{capture();if(confirm("Remover o item?")){form.items.splice(j,1);form.dirty=true;drawForm()}};
 $$("[data-addgrade]",section).forEach(b=>b.onclick=()=>{capture();const grade=b.dataset.addgrade;if(groups(i).some(g=>g.grade===grade))return;i.sizes.push(...sizeRows(grade));form.dirty=true;drawForm()});
 $$("[data-removegrade]",section).forEach(b=>b.onclick=()=>{capture();const grade=b.dataset.removegrade;if(groups(i).length===1)return;if(i.sizes.some(s=>sizeGrade(i,s)===grade&&s.quantity>0)&&!confirm("Remover "+GRADE_LABELS[grade]+" e suas quantidades?"))return;i.sizes=i.sizes.filter(s=>sizeGrade(i,s)!==grade);form.dirty=true;drawForm()});
 $("[data-addsize]",section)?.addEventListener("click",()=>{capture();i.sizes.push({grade:"custom",size:"",quantity:0});form.dirty=true;drawForm()});
 $$("[data-removesize]",section).forEach(b=>b.onclick=()=>{capture();const k=Number(b.dataset.removesize);if(i.sizes[k]?.quantity>0&&!confirm("Remover este tamanho e sua quantidade?"))return;if(i.sizes.length===1){notify("Mantenha pelo menos um tamanho.",true);return}i.sizes.splice(k,1);form.dirty=true;drawForm()});
 $$("[data-removeimage]",section).forEach(b=>b.onclick=()=>{capture();i.images.splice(Number(b.dataset.removeimage),1);form.dirty=true;drawForm()});
 $$("[data-mainimage]",section).forEach(b=>b.onclick=()=>{capture();i.images.unshift(i.images.splice(Number(b.dataset.mainimage),1)[0]);form.dirty=true;drawForm()});
 const zone=$(".upload",section),file=$(".files",section);file.onchange=()=>uploadFiles(j,Array.from(file.files));
 zone.ondragover=e=>{e.preventDefault();zone.classList.add("drag")};zone.ondragleave=()=>zone.classList.remove("drag");zone.ondrop=e=>{e.preventDefault();zone.classList.remove("drag");uploadFiles(j,Array.from(e.dataTransfer.files))}
 });
 $("#cancel").onclick=()=>{if(currentId){if(form.dirty&&!confirm("Descartar alterações?"))return;form.dirty=false;navigate("detail",currentId)}else navigate(q?"quotes":"orders")};
 el.onsubmit=async e=>{
  e.preventDefault();if(busy||form.saving)return;capture();const f=form,id=currentId;
  if(f.delivery_date<localToday()&&!confirm("O prazo está no passado. Deseja continuar?"))return;
  const {dirty,saving,existing_sheets,pending_sheets,document_number,linked_quote,payment_terms,payment_due,...fields}=f;
  const data={...fields,items:f.items.map(i=>({...i,grade:groups(i).length>1?"mixed":groups(i)[0]?.grade||"custom",images:i.images.map(im=>({id:im.id,label:im.label||""}))})),valid_until:f.valid_until||null,spreadsheet_ids:[],...(showTerms?{payment_terms,payment_due:payment_due||null}:{})};
  f.saving=true;const save=$("#save");save.disabled=true;el.inert=true;
  await action(async()=>{
   for(let i=0;i<pending_sheets.length;i++){
    const sheet=pending_sheets[i];
    save.textContent="Anexando planilha "+(i+1)+"/"+pending_sheets.length+"…";
    if(!sheet.staged_id){
     const fd=new FormData();fd.append("file",sheet.file);
     try{const staged=await api("/spreadsheets/stage",{method:"POST",body:fd});sheet.staged_id=staged.id}
     catch(err){throw Error(sheet.file.name+": "+err.message)}
    }
    data.spreadsheet_ids.push(sheet.staged_id);
   }
   save.textContent="Salvando…";
   const r=await api("/documents"+(id?"/"+id:""),{method:id?"PUT":"POST",body:data});
   f.saving=false;f.dirty=false;navigate("detail",r.id);notify(tag(r)+" salvo com sucesso.");
  },()=>{f.saving=false;if(form===f&&el.isConnected){el.inert=false;save.disabled=false;save.textContent="Salvar "+(q?"Orçamento":"Pedido");$("#save-error").textContent="Não foi possível salvar. Confira a mensagem e tente novamente."}});
 };

 calcTotals();
}
function capture(){
 if(!form||!$("#docform"))return;
 const el=$("#docform");
 for(const k of ["customer_name","customer_company","customer_phone","delivery_date","valid_until","notes","payment_terms","payment_due"]){const node=$('[name="'+k+'"]',el);if(node)form[k]=node.value}
 const discount=$('[name="discount"]',el);if(discount)form.discount_cents=Math.round(Number(discount.value)*100);
 $$("[data-item]",el).forEach(section=>{const i=form.items[Number(section.dataset.item)];
 for(const k of ["model","fabric","color","printing","finishing"]){i[k]=$('[name="'+k+'"]',section).value}
 i.notes=$('[name="itemnotes"]',section).value;
 const unit=$('[name="unit"]',section);if(unit)i.unit_cents=Math.round(Number(unit.value)*100);
 $$("[data-size-index]",section).forEach(row=>{const s=i.sizes[Number(row.dataset.sizeIndex)];s.size=$('[name="size"]',row).value;s.quantity=Number($('[name="quantity"]',row).value)});
 $$("[data-image-index]",section).forEach(row=>{i.images[Number(row.dataset.imageIndex)].label=$('[name="imagelabel"]',row).value})
 });
}
function calcTotals(){let qty=0,price=0;$$("[data-item]").forEach(sec=>{const i=form.items[Number(sec.dataset.item)];const n=i.sizes.reduce((a,s)=>a+(Number(s.quantity)||0),0);qty+=n;price+=n*i.unit_cents;$(".item-qty",sec).textContent="• "+n+" peças";$$("[data-grade-subtotal]",sec).forEach(el=>{el.textContent=i.sizes.filter(s=>sizeGrade(i,s)===el.dataset.gradeSubtotal).reduce((a,s)=>a+(Number(s.quantity)||0),0)+" peças"});const p=$(".item-price",sec);if(p)p.textContent="Subtotal "+money(n*i.unit_cents)});$("#totalqty").textContent=qty+" peças";if($("#totalprice")){const total=price-form.discount_cents,entry=Math.ceil(total/2);$("#totalprice").textContent="Total: "+money(total);if($("#installment-preview"))$("#installment-preview").textContent="Entrada (50%): "+money(entry)+" · Entrega (50%): "+money(total-entry)}}
async function uploadFiles(j,files){
 if(busy)return;capture();form.dirty=true;const f=form;const g=generation;
 await action(async()=>{const save=$("#save");save.disabled=true;try{for(const file of files){if(file.size>20*1024*1024)throw Error("Arquivo acima de 20 MB: "+file.name);if(f.items[j].images.length>=20)throw Error("Máximo de 20 imagens por item.");const data=new FormData();data.append("file",file);const im=await api("/images",{method:"POST",body:data});if(g!==generation)return;f.items[j].images.push(im)}notify("Imagem(ns) carregada(s).")}finally{if(g===generation){capture();drawForm()}}})
}
async function loadUsers(){
 try{const rows=await api("/users");if(view!=="users")return;setContent(`<header class="top"><div><h1>Colaboradores</h1><p>Contas individuais e permissões de acesso.</p></div><button id="adduser" class="primary">+ Novo colaborador</button></header><section class="panel">${rows.map(u=>`<div class="user-grid"><strong>${esc(u.name)}</strong><span>${esc(u.email)}</span><span>${u.role==="admin"?"Administrador":"Colaborador"}</span><div><span class="badge status-${u.active?9:1}">${u.active?"Ativo":"Inativo"}</span><small style="display:block">${timeBR(u.last_login_at)}</small></div><button data-user="${u.id}" class="small">Editar</button></div>`).join("")}</section>`);$("#adduser").onclick=()=>userDialog();$$("[data-user]").forEach(b=>b.onclick=()=>userDialog(rows.find(u=>u.id===Number(b.dataset.user))))
 }catch(e){setContent('<div class="error">'+esc(e.message)+'</div>')}
}
function userDialog(u){showModal(u?"Editar colaborador":"Cadastrar colaborador",`<div class="grid">${field("Nome","name",u?.name||"","text",true)}${field("E-mail","email",u?.email||"","email",true)}<label>Perfil<select name="role">${opts([["colaborador","Colaborador"],["admin","Administrador"]],u?.role||"colaborador")}</select></label><label>Situação<select name="active">${opts([["true","Ativo"],["false","Inativo"]],u?.active===0?"false":"true")}</select></label><label class="wide">${u?"Nova senha (deixe em branco para manter)":"Senha inicial"}<input type="password" name="password" minlength="10" maxlength="128" ${u?"":"required"}></label></div>`,"Salvar",async p=>{p.active=p.active==="true";p.password=p.password||null;await api("/users"+(u?"/"+u.id:""),{method:u?"PUT":"POST",body:p});notify("Colaborador salvo.");loadUsers()})}
async function loadSettings(){try{const s=await api("/settings");if(view!=="settings")return;setContent(`<header class="top"><h1>Configurações comerciais</h1></header><form id="settingsform" class="panel"><div class="grid">${field("Empresa","company",s.company,"text",true)}${field("WhatsApp","phone",s.phone)}${field("E-mail","email",s.email)}${field("Endereço","address",s.address)}<label class="wide">Condições comerciais impressas no orçamento<textarea name="quote_terms">${esc(s.quote_terms)}</textarea></label></div><button class="primary" style="margin-top:15px">Salvar configurações</button></form>`);$("#settingsform").onsubmit=e=>{e.preventDefault();action(async()=>{await api("/settings",{method:"PUT",body:Object.fromEntries(new FormData(e.target))});notify("Configurações salvas.")})}}catch(e){notify(e.message,true)}}
function passwordPage(){setContent(`<header class="top"><h1>Alterar minha senha</h1></header><form id="passform" class="panel"><div class="grid">${field("Senha atual","old","","password",true)}${field("Nova senha (mínimo 10 caracteres)","new","","password",true,'minlength="10" maxlength="128"')}</div><button class="primary" style="margin-top:15px">Alterar senha</button></form>`);$("#passform").onsubmit=e=>{e.preventDefault();action(async()=>{await api("/password",{method:"POST",body:Object.fromEntries(new FormData(e.target))});notify("Senha alterada. Entre novamente.");user=null;loginPage()})}}
function connection(ok){const c=$("#connection");if(c)c.innerHTML=ok?"":'<div class="notice">Conexão interrompida. Tentando reconectar…</div>'}
window.addEventListener("beforeunload",e=>{if(view==="form"&&form?.dirty){e.preventDefault();e.returnValue=""}});
window.addEventListener("offline",()=>connection(false));
window.addEventListener("online",()=>{connection(true);poll()});
async function poll(){if(!user||busy||pollBusy||document.hidden||modal.open)return;pollBusy=true;try{await api("/me");connection(true);if(["orders","completed","quotes","archived"].includes(view))await loadList(true);else if(view==="detail")await loadDetail(true)}catch{connection(false)}finally{pollBusy=false}}
setInterval(poll,1800);
(async()=>{try{user=await api("/me");const match=location.pathname.match(/^\/pedidos\/(\d+)$/);if(match){const r=await api("/orders/number/"+Number(match[1]));navigate("detail",r.id)}else navigate(location.search.includes("integracoes=1")&&user.role==="admin"?"integrations":"orders")}catch{loginPage()}})();
