# Validação V9

- `python -m unittest discover -s tests -v`: 27 testes aprovados.
- `node tests/test_v8_frontend.js` e `node tests/test_v9_frontend.js`: aprovados.
- Migração testada de um banco produzido pelo código V8, preservando pedido, valor e login.
- Nenhum acesso ao banco de produção. Conferir a interface no navegador após a implantação.

---

# Validação — versão 3
Oito testes de integração automatizados passaram: criação, checklist,
numeração concorrente, autenticação/autorização, CSRF, quantidades,
pagamentos em duas parcelas, upload, PDF, edição, duplicação, preservação
de separações e mistura de grades Masculino/Babylook/Infantil.
Teste específico: P Masculino e P Babylook com quantidades independentes
no mesmo produto; duplicidade dentro da mesma grade rejeitada; total
comercial calculado; conversão em pedido; separação independente, edição
e duplicação. Migração de bancos simulados da V1 e V2 testada usando
os ZIPs anteriores, preservando IDs, grades, quantidades e conferências.
PDF gerado e texto inspecionado com as 22 opções das três grades.
Python compilado; JavaScript verificado sintaticamente.
Interface visual e prévia de impressão ainda requerem teste no navegador
real. Não há auditoria de segurança externa nem teste de carga real.

## Validação — versão 4
Nove testes automatizados de integração passaram. O novo teste verificou
um orçamento com dois itens e três imagens, produzindo quatro páginas A4
(uma comercial, três de anexo), com as três imagens incorporadas ao PDF.
O documento de validação foi convertido em imagens e inspecionado página
a página, com rodapé vermelho legível e sem interferência nos dados
comerciais, artes horizontal, vertical e quadrada ajustadas sem corte.

## Validação — versão 5
Dez testes automatizados de integração passaram, incluindo o fluxo de
anexo Excel: autenticação, upload, visualização de abas, paginação,
download fiel ao arquivo original, transferência de orçamento para pedido,
anexos posteriores à conversão, desvinculação e inclusão em backup.
PDF de exemplo com dois produtos e três imagens, incluindo todos os
22 tamanhos das grades Masculino/Babylook/Infantil, renderizado e
inspecionado nas quatro páginas: informações abaixo de cada imagem,
resumo comercial e nota vermelha exclusivamente na última página.
Python compilado e JavaScript verificado sintaticamente. A interface
interativa ainda deve ser confirmada no navegador do usuário.
Migração de uma base simulada V4 para V5 verificada com orçamento e
pedido existentes: IDs, cliente, quantidades e grades preservados.

## Validação — versão 6
Onze testes automatizados de integração passaram, incluindo:
- Anexo de múltiplas planilhas durante o cadastro de um orçamento;
- Criação de pedido direto com anexo e edição de ambos com anexos novos;
- Preservação de anexos anteriores, reenvio idempotente e transmissão à produção;
- Rejeição de planilha alheia, arquivo inválido e reutilização não autorizada;
- Transação de cadastro revertida se um anexo for inválido (sem registro parcial).
JavaScript verificado sintaticamente; removidas as telas e blocos do histórico
de atividades do frontend, sem apagar a auditoria do banco. Não há navegador
executável neste ambiente; o teste visual deve ser realizado após a instalação.

## Edição Railway — validação local
14 testes automatizados passaram: os 11 anteriores e 3 novos de migração.
Foram executadas criação de backup real com orçamento pago, ordem de
produção, usuário, imagem e Excel, importação e reinicialização simulada
em processos separados, autenticação HTTPS e conferência do PDF e anexos.
Também foram testadas recusa de sobrescrita, ZIP malicioso, backup que não
contém arquivos referenciados e ausência de volume no inicializador.
JavaScript validado sintaticamente. A imagem Docker não foi construída
neste ambiente e a conta Railway não foi acessada: implantação, rede,
volume e DNS reais precisam ser validados no painel do usuário.
