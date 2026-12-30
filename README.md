# MP Gestão Inteligente V9 — Estoque e Costura

**Para atualizar o sistema em produção, siga ATUALIZACAO_V9.md.** As seções de versões anteriores abaixo são históricas. O módulo Mercado Livre foi desativado; o Olist fiscal permanece opcional.

---

# MP Gestão Inteligente V8 — Financeiro e Assistente MP

**Para atualizar o sistema já ativo no Railway, leia primeiro ATUALIZACAO_V8.md.** Não faça uma instalação inicial, nem crie outro volume ou banco.

---

# Atualização V7 — MP Gestão Inteligente

**Leia ATUALIZACAO_V7.md antes de publicar.** A atualização mantém o banco V6 e acrescenta IA, licitações, Mercado Livre e NF-e opcional por Olist. Não repita a instalação inicial de produção.

---

# MP Produção — Estamparia MP

Aplicação web com backend Python (FastAPI), SQLite persistente, HTML/CSS/JavaScript e interface em português. Não é necessário instalar Node.js ou contratar API de IA. Projeto editável no Visual Studio Code.

## 1. Instalação no Windows

1. Instale Python 3.12 (marque **Add Python to PATH** na instalação) e Visual Studio Code. Instale a extensão Python da Microsoft no VS Code.
2. Extraia o ZIP em uma pasta permanente, por exemplo `C:\MP_Producao`.
3. Abra a pasta no VS Code (Arquivo > Abrir Pasta). Abra o terminal integrado.
4. Execute, em PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_admin.py
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

5. Após a criação do administrador, acesse **http://127.0.0.1:8000** e entre com seu e-mail e senha escolhidos. Não existe senha padrão. A partir da próxima execução, não rode novamente o setup.

Também é possível executar **configurar_admin.bat** uma única vez e depois **iniciar.bat** para instalação/inicialização local. No VS Code, selecione o interpretador `.venv\Scripts\python.exe` (Ctrl+Shift+P > Python: Select Interpreter). A configuração de depuração fica em .vscode/launch.json.

Linux/macOS: `python3 -m venv .venv`, `source .venv/bin/activate`, `python -m pip install -r requirements.txt`, `python setup_admin.py`, `python -m uvicorn app:app --host 127.0.0.1 --port 8000`.

## 2. Cadastrar a equipe
Acesse Colaboradores > Novo colaborador. Informe nome, e-mail, senha inicial (10 caracteres ou mais) e perfil Colaborador. Cadastre os dez usuários individualmente. A conta admin é a única que pode gerir usuários, arquivar, restaurar, exportar, configurar os dados da empresa e dar baixa em pagamento. O colaborador pode alterar a própria senha. Não compartilhe a conta administrativa.

## 3. Orçamentos para clientes — versão 6
* Configure nome, e-mail, WhatsApp, endereço e condições comerciais em Configurações.
* Novo Orçamento: preencha cliente, validade, prazo e itens. Cada item pode ter modelo, tecido, cor, impressão, acabamento, observações e imagens, além de várias grades simultâneas (Masculino, Babylook, Infantil e Personalizada). Clique nos botões de grade para adicionar as variações sem repetir o produto e suas imagens. A quantidade é somada entre grades, mantendo cada tamanho independente. O preço unitário é comum ao item: se houver preço diferente entre modelos, adicione um item separado. O total e desconto são calculados em centavos no servidor.
* Salve e baixe o PDF comercial A4: cada arte ocupa uma página com os detalhes, as grades de tamanhos e as quantidades diretamente abaixo. A última página contém o resumo, as duas parcelas e a nota comercial em vermelho no rodapé. Artes complementares aparecem separadamente e não duplicam valores. Itens muito extensos podem continuar em outra página. O botão WhatsApp abre uma mensagem pré-preenchida; o PDF deve ser anexado manualmente.
* Entrada: 50% do total (quando há centavo ímpar, ele fica na entrada). O administrador confirma o recebimento da entrada efetivamente pago. O pedido é gerado automaticamente uma única vez, copiando os dados, itens, quantidades, grades, imagens e planilhas anexadas. Fica com status **Entrada paga**, saldo pendente.
* Entrega: 50% restantes. O administrador confirma a segunda parcela pelo orçamento ou pelo pedido vinculado. A baixa quita o saldo sem criar outro pedido. As parcelas têm valores, meios de pagamento, data e referência independentes. Após a entrada, alterações comerciais no orçamento são bloqueadas para preservar o valor contratado. O pagamento não é processado pelo sistema.
* Orçamentos pagos integralmente antes da versão 2 continuam quitados; registros anteriores mantêm suas grades como Personalizada para não alterar os tamanhos e quantidades por inferência.
* A produção possui as oito etapas desmarcadas no pedido recém-gerado. Permite também cadastro direto (para migração ou pedidos avulsos), conforme projeto original. Não há emissão fiscal, estorno, pagamento parcial menor que a entrada estabelecida ou integração financeira.

### Planilhas de detalhamento
Ao criar ou editar um orçamento ou pedido, abaixo dos dados do cliente, use **+ Anexar planilha Excel** no painel **Planilhas Excel** para selecionar um ou mais arquivos .xlsx (até 20 MB por arquivo, até 30 anexos por registro). Os arquivos selecionados ficam listados no formulário e podem ser removidos antes de salvar. Ao salvar, a aplicação valida e vincula as planilhas junto ao registro; se houver erro, mantém o formulário para correção. Anexos anteriores são preservados. Também é possível adicionar arquivos pela seção **Planilhas anexadas** nos detalhes do registro salvo. **Visualizar**, disponível após salvar, abre as abas e células em uma tabela paginada, somente para leitura. **Baixar Excel** permite abrir o arquivo original no Excel. A visualização não reproduz formatação, gráficos ou imagens da planilha e exibe apenas os valores calculados já salvos no arquivo, sem executar fórmulas. Arquivos antigos .xls e arquivos com macros .xlsm não são aceitos.
Os anexos do orçamento acompanham automaticamente o pedido gerado após a baixa da entrada; novos anexos do orçamento pago também são vinculados ao pedido. Planilhas anexadas diretamente ao pedido são internas a ele. A remoção administrativa desvincula o arquivo do registro atual; os vínculos dos outros registros são preservados. Duplicar um registro não copia as planilhas. Os anexos não aparecem no PDF comercial ou na impressão da OP.

## 4. Produção e separação
A lista vertical é ordenada por prazo. Busque por número, nome (sem distinção de acentos) e produto; filtre situação, prazo e período. Abra uma linha para ver o checklist, artes, especificações e tamanhos. O Histórico de Atividades não é mais exibido no menu nem nos detalhes, mas os registros técnicos de auditoria continuam no banco. Marque as etapas manualmente, em qualquer ordem: o status é a primeira etapa pendente. Marcando todas, o pedido vai para Concluídos. Desmarque uma etapa para retornar o pedido à produção, com registro de responsável.

Cada item possui uma ou várias grades e imagens próprias, apresentadas lado a lado em telas de computador. Na impressão da ordem de produção, o checklist ocupa o canto direito; pedidos extensos podem ocupar mais de uma folha. Em cada tamanho, informe quantas peças foram separadas; o saldo é calculado automaticamente. Use Confirmar todas as peças do item após conferência física. O sistema permite marcar a etapa Separação mesmo com saldo, mas solicita confirmação (para respeitar a liberdade de marcar etapas fora de ordem do projeto). Quantidades negativas, decimais e superiores à quantidade pedida são rejeitadas pelo servidor. A separação é independente por grade e tamanho: por exemplo, P Masculino e P Babylook nunca são somados em uma única linha. A primeira imagem é principal e as outras são complementares. Clique na arte para abrir o arquivo original.

Imprimir OP utiliza a impressão do navegador, inclusive Salvar como PDF. Duplicar cria outro registro com novo prazo e checklist reiniciado. CSV respeita os filtros e usa delimitador ponto e vírgula.

## 5. Uso compartilhado na Estamparia MP
Uma única máquina/servidor deve executar o backend e guardar a pasta data. Os outros computadores, tablets e celulares não precisam de Python; usam o navegador. Não execute cópias separadas do sistema em cada computador.

Para teste na rede interna e confiável, no computador principal, execute:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 0.0.0.0 --port 8000
ipconfig
```

Identifique o IPv4 do computador (ex.: 192.168.1.100). Nos demais dispositivos conectados à mesma rede, abra `http://IP-DO-COMPUTADOR:8000`. Autorize a porta TCP 8000 apenas no firewall da rede privada, se necessário. Não exponha a porta à internet. O servidor precisa permanecer ligado. O navegador consulta o backend aproximadamente a cada 1,8 s quando ativo para atualizar listas e detalhes (polling; não usa WebSocket). Se perder conexão, tenta novamente. A versão do registro protege edições técnicas contra sobrescrita simultânea; transações preservam numeração e checklist.

## 6. Banco, segurança e backup
* A pasta `data/` é criada automaticamente (mp.sqlite3 e uploads/). Não apagar, copiar só parcialmente ou armazenar em pasta sincronizada por múltiplos computadores. Variável MP_DATA_DIR permite escolher uma pasta de dados permanente.
* Sessões com cookies HttpOnly/SameSite, token CSRF, expiração de 12 horas, senhas com hash **scrypt**, validação de imagem, limitação de login por IP/e-mail, permissões em backend e auditoria. Scrypt foi escolhido por estar na biblioteca padrão do Python (não bcrypt ou Argon2). Nenhum dado ou senha de teste acompanha a entrega.
* Antes de acesso remoto ou produção pública, hospede em servidor protegido com HTTPS e proxy reverso, configure MP_SECURE_COOKIE=1, restrinja acesso e firewall, limite tamanho de requisições no proxy e mantenha dependências atualizadas. Não use HTTP para dados reais em redes não confiáveis. Não foi realizada auditoria de segurança externa nem teste de carga com dez colaboradores.
* Backup consistente: execute `python backup.py --destino backups` usando o ambiente virtual. A rotina usa a API de backup do SQLite e inclui as imagens e as planilhas referenciadas no snapshot. Proteja os ZIPs (dados pessoais), copie para local seguro e teste restauração. Para restaurar, pare o servidor e mova a pasta data atual para um local protegido. Extraia o backup em uma nova pasta data, preservando mp.sqlite3 e uploads/. Reinicie e confira os pedidos. Nunca sobrescreva a única cópia.
* A pasta de imagens mantém originais e miniaturas. Imagens removidas ou enviadas em formulários descartados e planilhas desvinculadas ou preparadas em tentativas de salvamento incompletas podem permanecer no armazenamento para eventual manutenção/backup.

## 7. Código-fonte
- app.py: endpoints FastAPI, autenticação, permissões, operações e regras.
- db.py: esquema SQLite, transações, hash, contador e auditoria.
- pdf_quote.py: exportação comercial em PDF.
- excel_attachment.py: validação e visualização paginada de planilhas Excel.
- static/index.html, style.css, app.js: frontend responsivo sem etapa de compilação.
- setup_admin.py: primeiro administrador por terminal.
- backup.py: backup consistente.
- tests/test_system.py: testes isolados de integração.
- .vscode/launch.json: depuração.

## 8. Testar
`python -m unittest discover -s tests -v`

Os testes criam uma base temporária isolada. Veja TESTES.md para resultados e limites. Antes de usar diariamente, faça homologação com a equipe, incluindo navegador de celulares e tablets, volume real, backups, regras comerciais e rede local. O código é uma base funcional para desenvolvimento evolutivo e não uma implantação já configurada.

## 9. Hospedagem Railway — edição V6
Esta distribuição inclui Dockerfile Python 3.12, inicialização segura
para Railway e importação inicial de um backup local. Siga
**INSTALACAO_RAILWAY.txt**. Não copie o banco real para o repositório.
O volume /data é obrigatório, com dados ativos em /data/mp_producao.
O inicializador aguarda um backup no volume privado, sem criar base vazia
automaticamente; realiza importação inicial verificada e nunca sobrescreve
um banco existente. Cookies seguros exigem HTTPS em Railway. O projeto
local Windows continua usando seu método anterior de inicialização.
