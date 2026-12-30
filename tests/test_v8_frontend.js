// Teste unitário do vínculo da imagem recebida pelo assistente ao item do formulário.
// Não usa navegador nem chave externa; a API de upload/persistência é testada em test_v8.py.
const assert=require("node:assert/strict");
const fs=require("node:fs"),vm=require("node:vm");
const sandbox={console,URLSearchParams};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync("static/v8.js","utf8"),sandbox);
vm.runInContext(`
const GRADES={male:["P","M","G"],baby:["P","M","G"],child:["02"],custom:["ÚNICO"]};
const GRADE_LABELS={male:"Masculino",baby:"Babylook",child:"Infantil",custom:"Personalizada"};
let form={kind:"order",items:[],dirty:false},user={role:"admin"};
let panel={innerHTML:"",append(){}},btn={};
function $(s){return s==="#open-ai"?btn:panel}
function capture(){}
function blankItem(){return {images:[],sizes:[],grade:"male"}}
function completeSizes(i){return i.sizes}
function drawForm(){}
const document={createElement(){return {}}};
let apply;
v8Chat=(mode,fn)=>{if(mode!=="commercial")throw Error("modo");apply=fn};
v8AI();btn.onclick();
apply({customer_name:"Ana",payment_terms:"PIX, 50% entrada",payment_due:"2027-01-05",delivery_date:"2027-01-10",items:[{model:"Dryfit",sizes:[{grade:"male",size:"M",quantity:5}],unit_cents:3500},{model:"Regata",sizes:[{grade:"custom",size:"G",quantity:2}],unit_cents:3000}]},[{image:{id:"abc",original_name:"mockup.png"},item:"1"}]);
globalThis.output={items:form.items,terms:form.payment_terms,due:form.payment_due,dirty:form.dirty};
`,sandbox);
assert.equal(sandbox.output.items[0].images.length,0);
assert.equal(sandbox.output.items[1].images[0].id,"abc");
assert.equal(sandbox.output.items[1].images[0].original_name,"mockup.png");
assert.equal(sandbox.output.terms,"PIX, 50% entrada");
assert.equal(sandbox.output.due,"2027-01-05");
assert.equal(sandbox.output.dirty,true);
console.log("V8: vínculo do anexo e condições de pagamento no formulário OK");
