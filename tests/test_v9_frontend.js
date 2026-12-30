const fs=require("fs"),vm=require("vm"),assert=require("assert");
const nodes={};const node=s=>nodes[s]??={addEventListener(event,fn){this["on"+event]=fn},onclick:null,onsubmit:null};
let html="";
const ctx=vm.createContext({console,user:{role:"admin"},view:"orders",filters:{},page:1,
 esc:x=>String(x??""),tag:d=>"#"+d.number,dateBR:s=>s,money:n=>"R$ "+n,badge:s=>s,
 v7Header:(a,b,c)=>a+c,opts:a=>a.map(x=>Array.isArray(x)?x[1]:x).join("|"),urgency:()=>"",
 STEPS:["Atendimento"],DONE:"Concluído/Entregue",setContent:s=>{html=s},$:node,$$:()=>[],
 notify(){},navigate(){},loadList(){},showModal(){},URLSearchParams,confirm:()=>true});
vm.runInContext(fs.readFileSync("static/v9.js","utf8"),ctx);
const data={total:1,stats:{active:1,in_production:0,urgent:0,late:0,completed:0},rows:[{id:5,number:9,thumbnail:"123",customer_name:"Cliente",product:"Dryfit",status:"Atendimento",finance:{status:"Parcial"},total_quantity:12,delivery_date:"2026-12-31"}]};
ctx.d=data;
vm.runInContext("v9DrawList(d)",ctx);
assert(html.includes("Status de pagamento"));assert(html.includes("Parcial"));assert(html.includes("/api/images/123?thumb=true"));assert(!html.includes('name="start"'));assert(!html.includes(">Progresso<"));
nodes["#view-cards"].onclick();assert(html.includes("v9-order-card"));assert(html.includes("Abrir pedido"));
ctx.view="archived";ctx.d.archived_count=8;vm.runInContext("v9DrawList(d)",ctx);
assert(html.includes("Excluir todos (8)"));assert(html.includes('data-delete="5"'));
console.log("V9: lista, pagamento, miniatura, cartões e exclusão OK");
