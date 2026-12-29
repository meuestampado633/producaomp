# MP Gestão Inteligente — V7
Atualização incremental do MP Produção V6. Não é uma instalação do zero.

## Antes de atualizar o Railway
1. No Railway, abra o projeto **luz encantadora / endearing-light**, serviço **producaomp**. Não crie outro projeto e não exclua o volume.
2. Faça um backup em **Backups** do volume, se disponível no plano. Preferencialmente faça também o backup do aplicativo no Console do serviço em funcionamento (antes de enviar o código):
   `python backup.py --destino /data/backups`
   Guarde a cópia em local seguro fora do servidor; não coloque o ZIP de dados no GitHub. O backup contém dados de clientes, login e imagens. Mantenha o backup privado. No Railway, o caminho persistente atual é /data/mp_producao.
3. Verifique que o volume está montado em **/data**. Não defina MP_INICIAR_VAZIO=1; não altere MP_DATA_DIR nem apague dados. Não execute railway_restore.py, setup_admin.py ou scripts que recriem dados.
4. Extraia este ZIP em **uma pasta nova**, sem misturar com arquivos antigos. Faça commit da pasta do projeto (não do ZIP). No GitHub, repositório meuestampado633/producaomp, branch main, use Add file > Upload files e arraste os arquivos e pastas **de dentro** do ZIP, na raiz do repositório. Dockerfile, app.py, v7.py, v7_ai.py, v7_bids.py, v7_olist.py, static/ e requirements.txt devem ficar no mesmo nível do Dockerfile, não dentro de uma segunda pasta. Confirme que os arquivos novos ficaram no GitHub. Se preferir git no VS Code, copie os arquivos para o clone, confira git status, faça commit e push. Não envie .venv, data/, .env ou backups.
5. O Railway conectado à main costuma implantar automaticamente. Veja **Implantações** > última implantação; confirme que consta o commit novo. Se necessário, peça redeploy da versão correta. Mantenha o Dockerfile e `python start_railway.py`; não configure `uvicorn main:app`. Mantenha uma réplica.
6. Quando estiver online, entre pelo endereço anterior https://producaomp.up.railway.app, saia e entre novamente (OAuth exige o cookie de login atualizado). Atualize o navegador com Ctrl+F5. Devem surgir Mercado Livre, Painel de gestão, Licitações e Integrações. A V7 cria apenas tabelas novas com IF NOT EXISTS no mesmo SQLite; a validação anterior do volume permanece. Confira pedidos, usuários, orçamentos, imagens e anexos existentes. Se a implantação falhar, preserve volume e backup, encaminhe logs da implantação; pode retornar à versão V6 anterior sem excluir volume, embora as funções V7 só apareçam com V7.

## Teste no Windows (sem mexer no Railway)
Use uma cópia separada dos arquivos, abra no VS Code. No terminal PowerShell:
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_admin.py
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```
Abra http://127.0.0.1:8000. O setup_admin é **apenas para uma base de teste nova, local**. Não execute no servidor já em uso.
Teste automatizado: `python -m unittest discover -s tests -q` (base temporária isolada, API simulada; não usa produção).

## 1. Inteligência artificial
No serviço Railway > Variables, adicione **OPENAI_API_KEY**, com chave criada em https://platform.openai.com/api-keys (API com faturamento próprio). Não cole a chave no GitHub ou chat.
Opcional: MP_AI_MODEL (padrão gpt-6-luna), MP_IMAGE_MODEL (padrão gpt-image-2.5-flare), MP_AI_DAILY_LIMIT (padrão 100 solicitações de extração/dia em São Paulo) e MP_MOCKUP_DAILY_LIMIT (20/dia). Configure também limites e alertas de gastos do projeto OpenAI; contagem de requisições não é teto financeiro.
No Novo Pedido ou Novo Orçamento, clique **Preencher com IA**, cole texto e/ou anexe um arquivo: PDF (até 40 páginas), imagem JPG/PNG/WEBP, XLSX, TXT/CSV (até 10 MB). Para arquivos extensos, divida em partes. Cada chamada envia os dados selecionados à OpenAI; confirme tratamento de dados pessoais e limite informações ao necessário. O sistema apresenta sugestão e alertas, não salva nem emite nada. Confira preços, quantidades, grades, data, nome e demais campos. Imagens e planilhas da OP continuam anexadas pelo formulário V6; o arquivo usado para extração não é anexado automaticamente. Caso a IA não identifique gênero/modelagem, utiliza grade personalizada. Valores não informados não são presumidos; campos vazios/zero são para conferência.
Nos orçamentos o preço unitário é obrigatório; em pedidos diretos é opcional, mas exigido para vincular venda fiscal.

## 2. Licitações
Admin > Licitações > Nova licitação. Insira manualmente ou clique Extrair edital com IA, selecione arquivos e confirme a origem. A extração é assistida; não substitui leitura integral do edital. Quantidades precisam ser inteiras nesta versão. Edite cada item, marque SIM ou NÃO, informe custos por unidade (incluindo frete rateado) e marque Custos revisados.
Padrões editáveis: 6% imposto, 2% comissão e 15% margem sobre venda. Preço-alvo = custo / (1 - 0,06 - 0,02 - 0,15). Exemplo: custo R$ 15,00, preço-alvo mínimo R$ 19,49 (arredondado para cima). Estes percentuais são parâmetros de simulação, não cálculo tributário oficial. Informe preço realmente ofertado/contratado. Salve antes de exportar Excel (todos os itens) ou catálogo PDF (somente SIM). Novo mockup é opcional, por item já salvo, consome API de imagem; descreve visual ilustrativo, não prova de conformidade técnica. Confira e revise.
Após adjudicação, marque somente itens adjudicados e SIM, revise custos, registre valor contratado, órgão, empenho/autorização e situação Autorizada. Salve, clique Gerar pedido autorizado, informe prazo e confirmação. Gera uma OP local única; não simula entrada de pagamento, não gera NF-e. Informações de tamanhos detalhadas e artes finais da OP podem ser completadas separadamente. O registro licitatório fica preservado depois da conversão.

## 3. Olist ERP V3
Pré-requisitos: conta já ativa, plano com API V3, aplicativo cadastrado em Configurações > Aplicativos / Gestão de aplicativos, permissões mínimas conforme documentação atual. Comece com leitura de pedidos e notas; habilite escrita fiscal apenas após validar o fluxo com contador e confirmar ausência de automações de emissão duplicadas. Não compartilhe certificado A1: fica no ERP.
Variáveis privadas no Railway:
- OLIST_CLIENT_ID e OLIST_CLIENT_SECRET: credenciais do aplicativo oficial.
- OLIST_REDIRECT_URI: https://producaomp.up.railway.app/api/v7/olist/callback (ou o subdomínio próprio **se já estiver funcionando com HTTPS**). Deve coincidir exatamente com o cadastro Olist e o endereço usado ao entrar no MP.
- OLIST_TOKEN_KEY: chave Fernet aleatória estável — gere no Console, depois copie apenas para a variável privada: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Guarde em cofre seguro; não troque a chave durante redeploy. A chave permite recuperar tokens criptografados do SQLite, mantenha-a separada do backup.
- OLIST_FISCAL_ENABLED=0 (recomendado até conclusão da validação).
Entre novamente no MP, abra Integrações > Conectar Olist, autorize como administrador no Olist e retorne ao MP. O sistema mantém token criptografado, tenta renovação quando necessário. Reconecte se expirado. O primeiro usuário Olist autorizado permanece associado à instalação; utilize a mesma credencial de aplicativo e conta. O botão Credencial armazenada não garante que a API está ativa: valide com leitura.
Documentação: https://api-docs.erp.olist.com/ e https://ajuda.olist.com/hubs-e-plataformas-via-api/aplicativos-api-v3-configuracoes-e-utilizacao

## 4. Mercado Livre (somente leitura do Olist)
Aba Mercado Livre > Buscar pedidos no Olist. Pesquise janela de 14 dias (ajustável até 90); o sistema percorre até 15 vendas por clique. Os IDs de canais encontrados aparecem no painel. Confirme os IDs no Olist e vincule **Meu Estampado Vânia** e **Meu Estampado Claudete** em Integrações. Volte à primeira página e busque novamente; clique para próximas páginas até finalizar. Apenas canais vinculados são importados.
Vendas duplicadas são evitadas pelo ID, situação externa é atualizada, etapa local preservada (mudanças de itens voltam a conferir quando aplicável). Canceladas e não elegíveis saem dos lotes. Sincronização manual: não é webhook nem atualização automática em tempo real. Faça a busca antes de produzir e confira no ERP pedidos mais antigos, alterações e logística: Full só é identificado quando a informação está presente. Se não for fabricar, marque Não produzir. Não modifique produtos, estoque, logística ou situação externa através desta integração.
Produtos internos: cadastre modelo + variação exata; o MP gera código interno. Na venda, associe manualmente o item com ID Olist/SKU ao produto, mesmo sem SKU se o ID existir. Itens sem ambos ficam sem vínculo e não entram em agrupamentos. A referência da foto pode ser anexada ao produto interno, não é uma biblioteca de arquivos de impressão. Lotes sugeridos incluem apenas pedidos elegíveis na etapa A produzir com associação confirmada. Mantenha uma revisão humana para distinguir tamanhos, cor, medidas e arte. Status próprios e responsável ficam no MP.

## 5. Nota fiscal de produto — opcional e manual
Não há emissão ao salvar pedido, dar baixa, aprovar licitação ou concluir produção. Somente administrador, pedido ativo, venda não marketplace, com preço total igual ao do ERP e confirmação textual. Para emitir, primeiro localize/cadastre a venda no Olist **manualmente**, revise a configuração fiscal e seus gatilhos, e anote o ID. O MP não cria a venda no Olist automaticamente. Na OP, botão Nota fiscal / NF-e → Consultar pedido → confira cliente, itens, valores → Confirmar vínculo. Nota existente pode ser consultada/baixada (XML e DANFE conforme disponibilidade).
Somente após validação em ambiente adequado com contador e aprovação expressa para habilitar emissão, defina OLIST_FISCAL_ENABLED=1. O botão Gerar NF-e cria modelo 55 por API mediante digitação GERAR NF-E. No Olist, confira todos os campos fiscais (cadastro, endereço, CFOP, NCM, natureza, tributos e certificado A1). Retorne, atualize situação; se pendente, e se a geração foi solicitada por este sistema com ID confirmado, botão Emitir NF-e (SEFAZ) exige digitar EMITIR NF-E. Ao autorizar, confira situação da SEFAZ. A operação pode exigir permissão da conta e configuração adicional; não faça testes emitindo documentos reais. Situações pendentes/falhas bloqueiam reenvio automático. Confirme no ERP antes de qualquer correção; se necessário, finalize manualmente no Olist.
Emissão de notas do Mercado Livre continua nas rotinas já configuradas no ERP e não é alterada.
Valide obrigações fiscais com o contador: "opcional" significa controle do clique no MP; não dispensa documentos exigidos por lei.

## 6. Painel de gestão
Indicadores locais: orçamentos ativos, valores comerciais registrados, recebimento registrado de orçamentos, saldo de contratos com entrada paga, pedidos e licitações e vendas de marketplace. Não é DRE ou conciliação bancária. O Olist permanece fonte oficial de fiscal, estoque e financeiro.

## Validação e limites
- Mantida a V6: pagamentos, grades mistas, vários itens, imagens, PDF, planilha, checklist e usuários. Novas rotas sem credenciais permitem cadastro manual de licitações, custos, exportação e produtos internos.
- Testes automatizados com SQLite isolado e API Olist/IA simulada; não foi acessada a conta real nem emitida NF-e. Não há teste real de OAuth, importação em conta, cobrança OpenAI ou SEFAZ nesta entrega. Configure e teste fase a fase, com dados de exemplo e sem habilitar emissão durante os testes.
- Nunca envie banco SQLite, ZIP de backup, chaves ou certificado digital ao GitHub.
