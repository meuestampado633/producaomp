"use strict";
const V8="/v8";
const v8Methods=["PIX","Transferência","Cartão de crédito","Cartão de débito","Dinheiro","Boleto","Outro"];
function v8PaymentPanel(d){
 const p=d.order_payment, can=!d.archived;
 return `<section class="payment-panel mp-payment no-print"><div class="split"><div><h2>Financeiro do pedido</h2><small>Recebimentos confirmados manualmente</small></div><span class="badge ${p.status==="Pago"?"status-9":p.status==="Parcial"?"status-7":"status-1"}">${esc(p.status)}</span></div>
 <div class="mp-pay-grid"><div><small>Valor da venda</small><strong>${p.total_cents?money(p.total_cents):"Não informado"}</strong></div><div><small>Recebido</small><strong class="mp-green">${money(p.received_cents)}</strong></div><div><small>Saldo a receber</small><strong>${money(p.remaining_cents)}</strong></div></div>
 <div class="progress"><div style="width:${p.total_cents?Math.min(100,p.received_cents/p.total_cents*100):0}%"></div></div>
 <div class="mp-terms"><div><small>Condição negociada</small><strong>${esc(p.terms||"Não definida")}</strong></div><div><small>Vencimento</small><strong class="${p.overdue?"late":""}">${dateBR(p.due_date)}${p.overdue?" · Em atraso":""}</strong></div>${can?'<button id="mp-terms" class="small">Editar condição</button>':""}</div>
 ${can&&p.remaining_cents>0?'<button id="mp-receipt" class="primary">+ Registrar recebimento</button>':""}
 ${p.total_cents===0?'<p class="notice">Informe o preço dos itens em Editar para habilitar recebimentos.</p>':""}
 <h3 class="mp-pay-heading">Histórico de recebimentos</h3>
 ${p.receipts.length?`<div class="table-wrap"><table class="mp-fin-table"><thead><tr><th>Data</th><th>Forma</th><th>Valor</th><th>Referência</th><th></th></tr></thead><tbody>${p.receipts.map(r=>`<tr class="${r.voided_at?"mp-void":""}"><td>${dateBR(r.received_date)}</td><td>${esc(r.method)}</td><td><strong>${money(r.amount_cents)}</strong></td><td>${esc(r.reference||"—")}${r.voided_at?`<small>Correção: ${esc(r.void_reason)}</small>`:""}</td><td>${r.voided_at?'<span class="badge">Anulado</span>':can?`<button class="small danger" data-void-payment="${r.id}">Corrigir</button>`:""}</td></tr>`).join("")}</tbody></table></div>`:'<p class="muted">Nenhum recebimento registrado.</p>'}
 </section>`
}
function v8BindPayment(d){
 const p=d.order_payment, refresh=r=>{lastData=JSON.stringify(r);drawDetail(r)};
 $("#mp-terms")?.addEventListener("click",()=>showModal("Condições de pagamento",field("Condição negociada","terms",p.terms,"text",false,'maxlength="300"')+field("Data de vencimento","due_date",p.due_date||"","date"),"Salvar condição",async x=>{refresh(await api(V8+"/orders/"+d.id+"/terms",{method:"PUT",body:{terms:x.terms,due_date:x.due_date||null}}));notify("Condição salva.")}));
 $("#mp-receipt")?.addEventListener("click",()=>{
  const request_id=uid();
  showModal("Registrar recebimento",`<p class="muted">Registre somente um valor que já entrou. Saldo: <strong>${money(p.remaining_cents)}</strong>.</p><div class="grid">${field("Valor recebido (R$)","amount",(p.remaining_cents/100).toFixed(2),"number",true,'min=".01" step=".01" max="'+(p.remaining_cents/100).toFixed(2)+'"')}${field("Data do recebimento","received_date",localToday(),"date",true,'max="'+localToday()+'"')}<label>Forma de pagamento<select name="method">${opts(v8Methods,"PIX")}</select></label>${field("Referência / comprovante","reference","","text",false,'maxlength="200"')}</div>`,"Confirmar recebimento",async x=>{refresh(await api(V8+"/orders/"+d.id+"/receipts",{method:"POST",body:{amount_cents:Math.round(Number(x.amount)*100),received_date:x.received_date,method:x.method,reference:x.reference,request_id}}));notify("Recebimento registrado.")});
 });
 $$("[data-void-payment]").forEach(b=>b.onclick=()=>showModal("Corrigir lançamento",'<p>Use apenas para corrigir um lançamento incorreto. Isso não efetua estorno bancário nem devolução de dinheiro.</p><label>Motivo da correção<textarea name="reason" minlength="4" maxlength="300" required></textarea></label>',"Anular registro",async x=>{refresh(await api(V8+"/orders/"+d.id+"/receipts/"+b.dataset.voidPayment+"/void",{method:"POST",body:x}));notify("Registro anulado, histórico preservado.")}));
}
let v8Period={start:"",end:"",preset:"month"};
function v8Range(mode){
 const end=localToday(), [y,m]=end.split("-").map(Number);
 if(mode==="month")return [end.slice(0,7)+"-01",end];
 if(mode==="year")return [y+"-01-01",end];
 if(mode==="previous"){const prev=new Date(Date.UTC(y,m-1,0));return [prev.toISOString().slice(0,7)+"-01",prev.toISOString().slice(0,10)]}
 const d=new Date(end+"T12:00:00Z");d.setUTCDate(d.getUTCDate()-(mode==="90"?89:29));return [d.toISOString().slice(0,10),end]
}
function v8Delta(a,b){if(!b)return a?'<span class="mp-delta">Sem base anterior</span>':'<span class="mp-delta">Sem movimentação</span>';const pct=(a-b)/b*100;return `<span class="mp-delta ${pct>=0?"mp-green":"mp-red"}">${pct>=0?"+":""}${pct.toLocaleString("pt-BR",{maximumFractionDigits:1})}% vs. anterior</span>`}
function v8Label(s){return s.length===7? s.slice(5)+"/"+s.slice(0,4):s.slice(8)+"/"+s.slice(5,7)}
async function v8Dashboard(){
 const g=generation;if(!v8Period.start){[v8Period.start,v8Period.end]=v8Range(v8Period.preset)}
 const obj=await api(V8+"/dashboard?"+new URLSearchParams({start:v8Period.start,end:v8Period.end}));if(g!==generation)return;
 const d=obj,p=d.period,prev=d.previous,max=Math.max(10000,Math.ceil(Math.max(0,...d.series.flatMap(r=>[r.sales_cents,r.received_cents]))/10000)*10000),methodTotal=d.methods.reduce((a,r)=>a+r.amount_cents,0);
 const card=(label,value,note,color="")=>`<div class="panel mp-kpi ${color}"><span>${label}</span><strong>${value}</strong><div>${note}</div></div>`;
 const dateRange=dateBR(d.start)+" a "+dateBR(d.end);
 setContent(`<div class="mp-dashboard"><header class="top mp-dash-top"><div><h1>Painel de gestão</h1><p>Vendas e recebimentos · Estamparia MP</p></div><button id="mp-refresh">Atualizar dados</button></header>
 <form id="mp-period" class="mp-period panel"><label>Período<select id="mp-preset">${opts([["month","Este mês"],["previous","Mês anterior"],["30","Últimos 30 dias"],["90","Últimos 90 dias"],["year","Este ano"],["custom","Personalizado"]],v8Period.preset)}</select></label><label>De<input name="start" type="date" required value="${esc(d.start)}"></label><label>Até<input name="end" type="date" required max="${localToday()}" value="${esc(d.end)}"></label><button class="primary">Aplicar filtros</button><small>Comparação: ${dateBR(d.previous_start)} a ${dateBR(d.previous_end)}</small></form>
 <div class="mp-kpis">${card("Vendas contratadas",money(p.sales_cents),v8Delta(p.sales_cents,prev.sales_cents),"mp-blue-edge")}${card("Recebido no período",money(p.received_cents),v8Delta(p.received_cents,prev.received_cents),"mp-green-edge")}${card("Saldo a receber",money(d.outstanding_cents),d.outstanding_count+" venda(s) com saldo até "+dateBR(d.end),"mp-amber-edge")}${card("Ticket médio",p.sales_count>p.unpriced_count?money(Math.round(p.sales_cents/(p.sales_count-p.unpriced_count))):"—",p.sales_count+" vendas · "+p.unpriced_count+" sem preço")}</div>
 <div class="mp-chart-grid"><section class="panel mp-chart-panel"><div class="split"><div><h2>Evolução de vendas e recebimentos</h2><small>${dateRange} · ${d.granularity==="monthly"?"Por mês":d.granularity==="weekly"?"Semanas de 7 dias a partir da data inicial":"Por dia"}</small></div><div class="mp-legend"><span><i class="mp-dot mp-blue"></i>Contratado</span><span><i class="mp-dot mp-mint"></i>Recebido</span></div></div>
 <div class="mp-chart-wrap"><div class="mp-chart-y">${[1,.75,.5,.25,0].map(v=>`<span>${money(Math.round(max*v))}</span>`).join("")}</div><div class="mp-chart-scroll"><div class="mp-chart-bars" style="min-width:${Math.max(270,d.series.length*34)}px">${d.series.map(r=>`<div class="mp-bar-group" title="${v8Label(r.label)} | Vendas: ${money(r.sales_cents)} | Recebido: ${money(r.received_cents)}"><div class="mp-bar-pair"><div class="mp-bar mp-blue" style="height:${r.sales_cents/max*100}%"></div><div class="mp-bar mp-mint" style="height:${r.received_cents/max*100}%"></div></div><span>${v8Label(r.label)}</span></div>`).join("")}</div></div></div>
 ${!p.sales_cents&&!p.received_cents?'<p class="muted">Sem valores registrados neste período. Ao registrar vendas e recebimentos, o gráfico será preenchido.</p>':""}
 <details class="mp-data"><summary>Ver valores do gráfico</summary><div class="table-wrap"><table class="mp-fin-table"><thead><tr><th>Período</th><th>Contratado</th><th>Recebido</th></tr></thead><tbody>${d.series.map(r=>`<tr><td>${v8Label(r.label)}</td><td>${money(r.sales_cents)}</td><td>${money(r.received_cents)}</td></tr>`).join("")}</tbody></table></div></details></section>
 <section class="panel mp-methods"><h2>Formas de recebimento</h2><small>Valores confirmados no período</small>${d.methods.length?d.methods.map(r=>`<div class="mp-method"><div class="split"><strong>${esc(r.method)}</strong><span>${money(r.amount_cents)}</span></div><div class="mp-method-track"><div style="width:${methodTotal?r.amount_cents/methodTotal*100:0}%"></div></div></div>`).join(""):'<div class="mp-chart-empty">Sem recebimentos</div>'}</section></div>
 <div class="mp-kpis mp-secondary">${card("Orçamentos no período",p.quotes_count,money(p.quotes_cents)+" em propostas")}${card("Orçamentos aguardando entrada",d.pending_quotes,"Posição atual")}${card("Pedidos em produção",d.production_open,"Posição atual")}${card("Pedidos concluídos",d.production_completed,"Posição atual")}</div>
 <div class="mp-chart-grid mp-bottom-grid"><section class="panel"><div class="split"><div><h2>Contas a receber</h2><small>Saldo até ${dateBR(d.end)} · exibindo até 50 maiores saldos</small></div></div><div class="table-wrap"><table class="mp-fin-table"><thead><tr><th>Pedido</th><th>Cliente</th><th>Recebido</th><th>Saldo</th></tr></thead><tbody>${d.outstanding.length?d.outstanding.map(r=>`<tr><td><button class="small mp-table-link" data-fin-doc="${r.id}">${r.kind==="quote"?"ORC-":"#"}${String(r.number).padStart(4,"0")}</button>${r.archived?'<small>Arquivado</small>':""}</td><td>${esc(r.customer)}</td><td>${money(r.received_cents)}</td><td><strong>${money(r.remaining_cents)}</strong></td></tr>`).join(""):'<tr><td colspan="4" class="muted">Nenhum saldo a receber.</td></tr>'}</tbody></table></div></section>
 <section class="panel"><h2>Mercado Livre · Olist</h2><small>Vendas importadas no período, separadas das vendas locais.</small>${d.market.length?d.market.map(m=>`<div class="mp-market-card"><strong>${esc(m.account)}</strong><div>${m.count} vendas <b>${money(m.gross_cents)}</b></div><small>${m.missing_price?m.missing_price+" sem valor — sincronize novamente":"Valor bruto informado pelo Olist"}</small></div>`).join(""):'<div class="mp-chart-empty">Nenhuma venda importada neste período.</div>'}<small>Não representa repasse líquido, taxas ou saldo bancário. Não somado ao caixa MP para evitar duplicidade.</small><button id="mp-market-open" class="small">Abrir Mercado Livre</button></section></div>
 <p class="mp-dashboard-note">Vendas locais pela data do pedido ou da entrada do orçamento; recebimentos pela data registrada. Registros arquivados mantêm os valores históricos. Orçamentos não confirmados não são vendas. Não inclui despesas, lucro, taxas, repasses ou conciliação bancária.${d.undated_legacy_cents?" Pagamentos legados sem data ("+money(d.undated_legacy_cents)+") não aparecem nos gráficos por período; considerados no saldo atual.":""}</p></div>`);
 function reload(){action(async()=>{await v8Dashboard()})}
 $("#mp-preset").onchange=e=>{v8Period.preset=e.target.value;if(v8Period.preset!=="custom"){[v8Period.start,v8Period.end]=v8Range(v8Period.preset);reload()}};
 $("#mp-period").onsubmit=e=>{e.preventDefault();const fd=new FormData(e.target);v8Period={preset:$("#mp-preset").value,start:fd.get("start"),end:fd.get("end")};reload()};
 $$("[name=start],[name=end]",$("#mp-period")).forEach(el=>el.onchange=()=>$("#mp-preset").value="custom");
 $("#mp-refresh").onclick=reload;$("#mp-market-open").onclick=()=>navigate("market");$$("[data-fin-doc]").forEach(b=>b.onclick=()=>navigate("detail",Number(b.dataset.finDoc)));
}
function v8AssistantLanding(){
 setContent(`<header class="top"><div><h1>Assistente IA</h1><p>Transforme mensagens e documentos em registros de produção.</p></div></header><section class="panel mp-ai-landing"><div class="mp-ai-mark">MP<span>✦</span></div><h2>Como posso ajudar na produção?</h2><p class="muted">Envie texto, foto ou documento. A IA sugere os dados e você confirma antes de salvar.</p><div class="mp-ai-actions"><button class="primary" id="ai-order">Criar pedido com IA</button><button id="ai-quote">Criar orçamento com IA</button>${user.role==="admin"?'<button id="ai-bid">Abrir licitações</button>':""}</div></section>`);
 $("#ai-order").onclick=()=>{navigate("new-order");$("#open-ai")?.click()};$("#ai-quote").onclick=()=>{navigate("new-quote");$("#open-ai")?.click()};$("#ai-bid")?.addEventListener("click",()=>navigate("bids"));
}
function v8AI(){
 const p=$("#ai-panel");if(!p)return;
 p.innerHTML=`<section class="panel mp-ai-entry"><div class="mp-ai-mark">MP<span>✦</span></div><div><h2>Assistente MP</h2><small>Converse, envie referências e preencha os dados do ${form.kind==="quote"?"orçamento":"pedido"}.</small></div><button type="button" class="primary" id="open-ai">Iniciar conversa</button></section>`;
 $("#open-ai").onclick=()=>{capture();v8Chat("commercial",(r,attachments)=>{
  const target=form;
  for(const k of ["customer_name","customer_company","customer_phone","notes"])if(typeof r[k]==="string"&&r[k].trim())target[k]=r[k].slice(0,k==="notes"?5000:k==="customer_phone"?60:200);
  if(target.kind==="order"&&user.role==="admin"&&!target.linked_quote){
   if(typeof r.payment_terms==="string"&&r.payment_terms.trim())target.payment_terms=r.payment_terms.slice(0,300);
   if(typeof r.payment_due==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(r.payment_due))target.payment_due=r.payment_due;
  }
  if(r.delivery_date&&/^\d{4}-\d{2}-\d{2}$/.test(r.delivery_date))target.delivery_date=r.delivery_date;
  else if(!target.dirty)target.delivery_date="";
  if(r.items?.length){target.items=r.items.slice(0,100).map(i=>{
   const sizes=[];for(const s of i.sizes||[]){let gr=Object.hasOwn(GRADES,s.grade)?s.grade:"custom";let sz=String(s.size||"").toUpperCase().slice(0,30);if(!sz)continue;if(gr!=="custom"&&!GRADES[gr].includes(sz))gr="custom";const qty=Number.isInteger(s.quantity)&&s.quantity>=0&&s.quantity<=1000000?s.quantity:0;const prev=sizes.find(x=>x.grade===gr&&x.size===sz);if(prev)prev.quantity=Math.min(1000000,prev.quantity+qty);else sizes.push({grade:gr,size:sz,quantity:qty})}
   const a={...blankItem(),grade:"custom",model:String(i.model||"").slice(0,150),fabric:String(i.fabric||"").slice(0,150),color:String(i.color||"").slice(0,100),printing:String(i.printing||"").slice(0,150),finishing:String(i.finishing||"").slice(0,1000),notes:String(i.notes||"").slice(0,4000),unit_cents:Number.isInteger(i.unit_cents)&&i.unit_cents>=0&&i.unit_cents<=100000000?i.unit_cents:0,sizes:sizes.length?sizes:[{grade:"custom",size:"",quantity:0}],images:[]};a.sizes=completeSizes(a);return a})}
  for(const a of attachments){const targets=a.item==="all"?target.items:[target.items[Number(a.item)]];for(const i of targets)if(i){i.images.push({...a.image,label:"Referência IA — conferir"})}}
  target.dirty=true;drawForm();const warn=document.createElement("div");warn.className="notice";warn.textContent="Revise todos os campos e imagens antes de salvar. "+(r.warnings||[]).join(" • ");$("#ai-panel").append(warn);
 })};
}
function v8Chat(mode,apply){
 const g=generation, imageFile=file=>/\.(png|jpe?g|webp)$/i.test(file.name), title=mode==="bid"?"Assistente de licitações":"Assistente MP";
 v7Modal(title,`<div class="mp-chat"><div class="mp-chat-thread" id="mp-thread" role="log" aria-live="polite"><div class="mp-chat-line"><div class="mp-ai-mark">MP<span>✦</span></div><div class="mp-chat-message"><strong>${title}</strong><p>${mode==="bid"?"Envie o edital ou os itens para extrair as especificações.":"Olá! Envie a mensagem do cliente, uma foto ou um documento. Vou organizar os dados e sugerir o preenchimento."}</p><small>O conteúdo enviado é processado pela API da OpenAI. Use somente dados necessários e autorizados.</small></div></div></div>
 <div id="mp-chat-result"></div><form id="mp-chat-form" class="mp-composer"><div id="mp-file-preview"></div><textarea name="text" rows="3" maxlength="100000" aria-label="Mensagem para o assistente" placeholder="Escreva os dados ou peça uma correção…"></textarea><div class="split"><div class="actions"><input hidden type="file" id="mp-chat-file" accept=".pdf,.xlsx,.png,.jpg,.jpeg,.webp,.txt,.csv"><button type="button" id="mp-attach">＋ Anexar arquivo</button><small>Até 10 MB por envio</small></div><button class="primary" type="submit">Enviar ↑</button></div></form></div>`);
 modal.classList.add("mp-chat-modal");
 const imageURLs=new Map();const imageURL=file=>{if(!imageURLs.has(file))imageURLs.set(file,URL.createObjectURL(file));return imageURLs.get(file)};
 const thread=$("#mp-thread"),resultBox=$("#mp-chat-result"),chat=$("#mp-chat-form"),input=$("#mp-chat-file"),area=$("textarea",chat),preview=$("#mp-file-preview");
 let current=null,lastFile=null,lastResult=null,context=[],sources=[],locked=false;
 const alive=()=>g===generation&&modal.open&&chat.isConnected;
 function append(role,html){
  const entry=document.createElement("div");entry.className="mp-chat-line "+(role==="you"?"mp-you":"");entry.innerHTML=(role==="you"?"":'<div class="mp-ai-mark">MP<span>✦</span></div>')+'<div class="mp-chat-message">'+html+'</div>';thread.append(entry);thread.scrollTop=thread.scrollHeight;return entry;
 }
 function pick(file){if(!file)return;if(!file.size||file.size>10*1024*1024){notify("Selecione um arquivo de até 10 MB.",true);return}current=file;preview.innerHTML=`<div class="mp-file-chip">${imageFile(file)?`<img src="${imageURL(file)}" alt="Prévia do anexo">`:""}${esc(file.name)} <button type="button" class="small" id="mp-drop-file" aria-label="Remover anexo">×</button></div>`;$("#mp-drop-file").onclick=()=>{current=null;input.value="";preview.textContent=""}}
 $("#mp-attach").onclick=()=>input.click();input.onchange=()=>pick(input.files[0]);
 area.addEventListener("paste",e=>{const file=[...(e.clipboardData?.files||[])].find(f=>/^image\/(png|jpeg|webp)$/.test(f.type));if(file&&!locked){e.preventDefault();const ext=file.type.split("/")[1];pick(new File([file],"imagem-colada."+ext,{type:file.type}))}});
 area.addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();chat.requestSubmit()}});
 chat.ondragover=e=>e.preventDefault();chat.ondrop=e=>{e.preventDefault();if(!locked)pick(e.dataTransfer.files[0])};
 function display(r){
  const items=r.items||[], lines=mode==="commercial"?items.map(i=>[i.model||"Produto a conferir",(i.sizes||[]).map(s=>(GRADE_LABELS[s.grade]||s.grade)+" "+s.size+": "+(s.quantity??"a conferir")).join(", "),i.unit_cents==null?"Preço a conferir":money(i.unit_cents)]):items.map(i=>[i.code+" · "+i.description,i.source,String(i.quantity??"Quantidade a conferir")]);
  const eligibleSources=mode==="commercial"?sources.filter(a=>imageFile(a.file)):[];
  resultBox.innerHTML=`<div class="mp-review"><div class="split"><strong>Prévia para conferência</strong><span class="badge">${items.length} item(ns)</span></div><div class="mp-review-scroll"><p>${esc(mode==="commercial"?(r.customer_name||"Cliente a conferir"):r.title||"Edital a conferir")}</p>${mode==="commercial"&&(r.payment_terms||r.payment_due)?`<p class="muted">Condição informada: ${esc(r.payment_terms||"—")} · Vencimento: ${dateBR(r.payment_due)} (não registra baixa)</p>`:""}${lines.map(l=>`<div class="mp-review-row"><strong>${esc(l[0])}</strong><small>${esc(l[1])} · ${esc(l[2])}</small></div>`).join("")}
  ${eligibleSources.length?`<h4>Imagens originais — vínculo com o pedido</h4>${eligibleSources.map((a,j)=>`<div class="mp-source"><span>${esc(a.file.name)}</span><select aria-label="Destino da imagem ${j+1}" data-source="${j}">${opts([["0",items.length?"Item 1 — "+(items[0].model||"a conferir"):"Primeiro item"],...items.slice(1).map((i,k)=>[String(k+1),"Item "+(k+2)+" — "+(i.model||"a conferir")]),...(items.length>1?[["all","Todos os itens"]]:[]),["none","Não anexar"]],"0")}</select></div>`).join("")}<small>As imagens selecionadas serão anexadas ao salvar o registro. Ajuste a associação antes de aplicar.</small>`:""}
  <p class="muted">${esc((r.warnings||[]).join(" • ")||"Confira as informações com o original.")}</p></div><div class="actions"><button id="apply-ai" class="primary" type="button">Aplicar ao formulário</button><small>O registro ainda não será salvo.</small></div></div>`;
  $("#apply-ai").onclick=async()=>{
   if(locked||!alive())return;
   if(mode==="commercial"&&form?.dirty&&r.items?.length&&!confirm("Substituir itens atuais pela sugestão? Se houver artes existentes, revise-as antes de continuar."))return;
   const selections=$$("[data-source]",resultBox).map(e=>({source:eligibleSources[Number(e.dataset.source)],item:e.value})).filter(a=>a.item!=="none");
   const counts={};for(const a of selections){for(const k of a.item==="all"?items.map((_,i)=>String(i)):[a.item])counts[k]=(counts[k]||0)+1}
   if(Object.values(counts).some(n=>n>20)){notify("Máximo de 20 imagens por item.",true);return}
   locked=true;chat.inert=true;resultBox.inert=true;$("#v7-close").disabled=true;
   try{
    const attachments=[];
    for(const a of selections){
     if(!a.source.uploaded){const fd=new FormData();fd.append("file",a.source.file);a.source.uploaded=await api("/images",{method:"POST",body:fd})}
     if(!alive())return;
     attachments.push({image:a.source.uploaded,item:a.item})
    }
    if(!alive())return;modal.close();apply(r,attachments);
   }catch(e){notify("Imagem não anexada: "+e.message,true)}finally{locked=false;chat.inert=false;resultBox.inert=false;if(alive())$("#v7-close").disabled=false}
  };
 }
 chat.onsubmit=async e=>{
  e.preventDefault();if(locked||!alive())return;const text=area.value.trim(),file=current;if(!text&&!file){notify("Escreva uma mensagem ou anexe um arquivo.",true);return}
  if(file&&sources.length>=20){notify("Limite de 20 arquivos por conversa. Aplique e continue no formulário.",true);return}
  // O resultado anterior é apenas contexto, nunca uma baixa ou alteração automática.
  const prior=lastResult?"\n\nDADOS EXTRAÍDOS ANTERIORMENTE (revise, não invente): "+JSON.stringify(lastResult):"";
  const combined=(context.length?"MENSAGENS ANTERIORES DO OPERADOR:\n"+context.join("\n").slice(-45000)+prior.slice(0,35000)+"\n\nMENSAGEM ATUAL:\n":"")+text;
  if(combined.length>100000){notify("Conversa extensa. Aplique a sugestão e comece uma nova conversa.",true);return}
  const fd=new FormData();fd.set("mode",mode);fd.set("text",combined);if(file||lastFile)fd.append("file",file||lastFile);
  append("you",`<strong>Você</strong>${text?`<p class="preserve">${esc(text)}</p>`:""}${file?`<p class="mp-chat-attachment">▤ ${esc(file.name)}</p>${imageFile(file)?`<img class="mp-chat-image" src="${imageURL(file)}" alt="Imagem enviada">`:""}`:""}`);
  const pending=append("ai","<strong>Assistente</strong><p>Interpretando os dados…</p>");
  locked=true;chat.inert=true;resultBox.inert=true;$("#v7-close").disabled=true;
  try{
   const r=await api(V7+"/extract",{method:"POST",body:fd});if(!alive())return;
   if(text)context.push(text);if(file){lastFile=file;sources.push({file,uploaded:null});current=null;input.value="";preview.textContent=""}
   area.value="";lastResult=r;
   $(".mp-chat-message",pending).innerHTML=`<strong>Assistente</strong><p>Organizei ${(r.items||[]).length} item(ns). ${mode==="commercial"?"Confira a prévia e indique a qual item pertence cada imagem.":"Confira as especificações e as quantidades."} Você pode pedir ajustes nesta conversa antes de aplicar.</p>`;
   display(r);
  }catch(e){if(alive()){$(".mp-chat-message",pending).innerHTML="<strong>Assistente</strong><p>"+esc(e.message)+"</p>";notify(e.message,true)}}
  finally{locked=false;chat.inert=false;resultBox.inert=false;if(alive()){$("#v7-close").disabled=false;area.focus()}}
 };
 const cancel=e=>{if(locked)e.preventDefault()};modal.addEventListener("cancel",cancel);modal.addEventListener("close",()=>{modal.removeEventListener("cancel",cancel);for(const url of imageURLs.values())URL.revokeObjectURL(url)},{once:true});area.focus();
}
